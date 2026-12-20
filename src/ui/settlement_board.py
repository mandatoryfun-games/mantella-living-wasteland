"""Settlement Public Board — browse and edit NPC diary entries and memories.

Mounted as a Gradio app at /diary. Reads directly from the conversation DB.
Record editing writes back to the DB; background editing writes a personal
character_overrides file and updates the live character table when the game
is running.
"""
import datetime
import sqlite3
from pathlib import Path

import gradio as gr
import pandas as pd

from src.config.config_loader import ConfigLoader
import src.utils as utils

logger = utils.get_logger()


def _game_folder(config: ConfigLoader) -> str:
    return "Fallout4" if "fallout" in str(config.game).lower() else "Skyrim"


def _get_db_path(config: ConfigLoader) -> Path:
    return Path(config.save_folder) / "data" / _game_folder(config) / "conversations" / "conversations.db"


def _where(world: str | None) -> tuple[str, tuple]:
    """The filter to one playthrough; no world, no filter."""
    return ("WHERE world_id = ?", (world,)) if world else ("", ())


def _read_character_arcs(db_path: Path, world: str | None = None) -> list[dict]:
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(f"""
            SELECT npc_name, npc_ref_id, content, game_days_from, game_days_to, created_at
            FROM character_arcs {_where(world)[0]}
            ORDER BY game_days_to DESC
        """, _where(world)[1])
        return [dict(row) for row in cur.fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def _read_diary_entries(db_path: Path, world: str | None = None) -> list[dict]:
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(f"""
            SELECT npc_name, npc_ref_id, content, game_days_from, game_days_to, created_at, location
            FROM diary_entries {_where(world)[0]}
            ORDER BY game_days_to DESC
        """, _where(world)[1])
        return [dict(row) for row in cur.fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def _read_recent_summaries(db_path: Path, world: str | None = None) -> list[dict]:
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(f"""
            SELECT npc_name, npc_ref_id, content, from_ts, to_ts, created_at
            FROM summaries {_where(world)[0]}
            ORDER BY to_ts DESC
        """, _where(world)[1])
        return [dict(row) for row in cur.fetchall()]
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def _get_npc_list(db_path: Path, world: str | None = None) -> list[str]:
    """Get unique NPC names that have diary entries or summaries."""
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    try:
        names = set()
        for table in ["character_arcs", "diary_entries", "summaries"]:
            try:
                clause, args = _where(world)
                cur = conn.execute(f"SELECT DISTINCT npc_name FROM {table} {clause}", args)
                names.update(row[0] for row in cur.fetchall())
            except sqlite3.OperationalError:
                pass
        return sorted(names)
    finally:
        conn.close()


def _format_game_days(game_days: float) -> str:
    days = int(game_days)
    hours = int((game_days - days) * 24)
    time_12h = hours - 12 if hours > 12 else hours
    period = utils.get_time_group(hours) if hasattr(utils, 'get_time_group') else ""
    return f"Day {days}, {time_12h} {period}".strip()


def _build_board_html(db_path: Path, npc_filter: str = "All", view: str = "All", world: str | None = None,
                      due: tuple[int, int] = (3, 5)) -> str:
    arcs = _read_character_arcs(db_path, world) if view in ("Character Arcs", "All") else []
    diary_entries = _read_diary_entries(db_path, world) if view in ("Diary Entries", "All") else []
    summaries = _read_recent_summaries(db_path, world) if view in ("Recent Memories", "All") else []

    if npc_filter and npc_filter != "All":
        arcs = [a for a in arcs if a["npc_name"] == npc_filter]
        diary_entries = [d for d in diary_entries if d["npc_name"] == npc_filter]
        summaries = [s for s in summaries if s["npc_name"] == npc_filter]

    # the plain pages' look (src/ui/nav.py): the same cards and palette; the headings take their type and
    # colour from the pages' stylesheet (nav.PAGE_CSS, .mt-board)
    from src.ui.nav import PAGE_TEXT, PAGE_DIM, PAGE_BRIGHT, CARD_BG, CARD_BORDER, CARD_RADIUS, CHIP_BG, PAGE_FONT, CONTROL_RADIUS
    card = f"background: {CARD_BG}; border: 1px solid {CARD_BORDER}; border-radius: {CARD_RADIUS}; padding: 18px 22px; margin-bottom: 18px;"
    sub = f"color: {PAGE_DIM}; font-size: 0.85em; margin: 0 0 12px;"

    def entry(name: str, when: str, body: str) -> str:
        return (f'<div style="margin: 12px 0; padding: 14px 18px; background: {CHIP_BG}; border-left: 3px solid {CARD_BORDER}; '
                f'border-radius: {CONTROL_RADIUS};"><div style="display: flex; justify-content: space-between; gap: 12px; margin-bottom: 6px;">'
                f'<strong class="who" style="color: {PAGE_BRIGHT};">{name}</strong>'
                f'<span style="color: {PAGE_DIM}; font-size: 0.85em; white-space: nowrap;">{when}</span></div>'
                f'<div style="color: {PAGE_TEXT}; line-height: 1.5; max-width: 72ch;">{body}</div></div>')

    html = f"""<div class="mt-board" style="font-family: {PAGE_FONT}; color: {PAGE_TEXT};">"""

    if arcs:
        html += f"""<section style="{card}"><h2>Character Arcs</h2>
            <p style="{sub}">Long-term character development</p>"""
        for arc in arcs:
            days_range = f"{_format_game_days(arc['game_days_from'])} to {_format_game_days(arc['game_days_to'])}"
            html += entry(arc["npc_name"], days_range, arc["content"].replace("\n", "<br>"))
        html += "</section>"

    if diary_entries:
        html += f"""<section style="{card}"><h2 style="margin-bottom: 12px;">Diary Entries</h2>"""
        for e in diary_entries:
            loc = e.get("location", "")
            days_range = f"{_format_game_days(e['game_days_from'])} to {_format_game_days(e['game_days_to'])}"
            if loc:
                days_range += f", {loc}"
            html += entry(e["npc_name"], days_range, e["content"].replace("\n", "<br>"))
        html += "</section>"

    if summaries:
        html += f"""<section style="{card}"><h2>Recent Memories</h2>
            <p style="{sub}">Not yet consolidated into diary entries</p>"""
        for s in summaries:
            html += entry(s["npc_name"], "", s["content"].replace("\n", "<br>"))
        html += "</section>"

    if not arcs and not diary_entries and not summaries:
        html += f"""<section style="{card} text-align: center; color: {PAGE_DIM};">
            <p style="color: {PAGE_TEXT}; font-weight: 700;">The board is empty.</p>
            <p>Someone writes a diary entry once you have talked to them {due[0]} times and {due[1]} days have passed
            in the game.</p>
        </section>"""

    html += "</div>"
    return html


# --- Record editing -----------------------------------------------------------

# table -> (display kind, NPC-name column)
_EDIT_TABLES = {
    "character_arcs": ("Character Arc", "npc_name"),
    "diary_entries": ("Diary Entry", "npc_name"),
    "summaries": ("Memory", "npc_name"),
    "faction_rumors": ("Faction Rumor", "source_npc_name"),
}


def _format_created_at(ts) -> str:
    try:
        return datetime.datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError):
        return "?"


def _list_editable_records(db_path: Path, npc_name: str, world: str | None = None) -> list[tuple[str, str]]:
    """Return (label, "table:id") choices for all editable records of an NPC."""
    if not db_path.exists() or not npc_name or npc_name == "All":
        return []
    choices = []
    conn = sqlite3.connect(str(db_path))
    try:
        for table, (kind, npc_col) in _EDIT_TABLES.items():
            try:
                only = " AND world_id = ?" if world else ""
                cur = conn.execute(
                    f"SELECT id, content, created_at FROM {table} WHERE {npc_col} = ?{only} ORDER BY created_at DESC",
                    (npc_name, world) if world else (npc_name,),
                )
                for rec_id, content, created_at in cur.fetchall():
                    snippet = " ".join((content or "").split())[:70]
                    label = f"{kind} #{rec_id} · {_format_created_at(created_at)} · {snippet}…"
                    choices.append((label, f"{table}:{rec_id}"))
            except sqlite3.OperationalError:
                pass
    finally:
        conn.close()
    return choices


def _parse_record_key(record_key: str) -> tuple[str, int] | None:
    if not record_key or ":" not in record_key:
        return None
    table, _, rec_id = record_key.partition(":")
    if table not in _EDIT_TABLES or not rec_id.isdigit():
        return None
    return table, int(rec_id)


def _load_record(db_path: Path, record_key: str) -> str:
    parsed = _parse_record_key(record_key)
    if not parsed or not db_path.exists():
        return ""
    table, rec_id = parsed
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute(f"SELECT content FROM {table} WHERE id = ?", (rec_id,)).fetchone()
        return row[0] if row else ""
    finally:
        conn.close()


def _save_record(db_path: Path, record_key: str, content: str) -> str:
    parsed = _parse_record_key(record_key)
    if not parsed:
        return "Select a record to edit first."
    if not content or not content.strip():
        return "Content is empty — use Delete to remove a record."
    table, rec_id = parsed
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(f"UPDATE {table} SET content = ? WHERE id = ?", (content, rec_id))
        conn.commit()
        if cur.rowcount == 0:
            return f"Record #{rec_id} no longer exists."
        logger.info(f"Diary dashboard: updated {table} record #{rec_id}")
        return f"Saved {_EDIT_TABLES[table][0]} #{rec_id}."
    finally:
        conn.close()


def _delete_record(db_path: Path, record_key: str) -> str:
    parsed = _parse_record_key(record_key)
    if not parsed:
        return "Select a record to delete first."
    table, rec_id = parsed
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (rec_id,))
        conn.commit()
        if cur.rowcount == 0:
            return f"Record #{rec_id} no longer exists."
        logger.info(f"Diary dashboard: deleted {table} record #{rec_id}")
        return f"Deleted {_EDIT_TABLES[table][0]} #{rec_id}."
    finally:
        conn.close()


# --- Character background editing ----------------------------------------------

def _characters_csv_path(config: ConfigLoader) -> Path:
    folder = _game_folder(config)
    return Path("data") / folder / f"{folder.lower()}_characters.csv"


def _resolve_background(config: ConfigLoader, npc_name: str, world: str | None = None) -> tuple[str, str]:
    """Return (background_text, source_note) for the NPC in this playthrough (None: the one the pages show) —
    live game data if the game is running in it, otherwise the player's own change there, otherwise the
    characters CSV."""
    if not npc_name or npc_name == "All":
        return "", "Select an NPC to view their background."
    from src.games.gameable import get_active_game
    from src.ui.viewed_world import viewed
    world = world or viewed(config.save_folder)
    game = get_active_game()
    if game and game.characters_world == world:
        bio = game.get_character_bio(npc_name)
        if bio is None:
            return "", f"'{npc_name}' not found in the live character table (generic NPCs have no stored background)."
        return bio, "Source: live game data. Saved edits apply from the next conversation."
    from src import character_store
    for entry in character_store.load(config.save_folder, _game_folder(config), world):
        if str(entry.get("name", "")).strip().lower() == npc_name.strip().lower() and entry.get("bio"):
            return str(entry["bio"]), "Source: your own change. Saved edits apply the next time you play this playthrough."
    csv_path = _characters_csv_path(config)
    if csv_path.exists():
        try:
            df = pd.read_csv(csv_path, engine="python", encoding=utils.get_file_encoding(str(csv_path)))
            matches = df.loc[df["name"].astype(str).str.strip().str.lower() == npc_name.strip().lower()]
            if matches.shape[0] > 0:
                bio = matches.iloc[0].get("bio", "")
                return ("" if pd.isna(bio) else str(bio)), \
                    "Source: characters CSV. Saved edits apply the next time you play this playthrough."
        except Exception as e:
            logger.warning(f"Diary dashboard: could not read characters CSV: {e}")
    return "", f"'{npc_name}' not found in the characters CSV."


def _save_background(config: ConfigLoader, npc_name: str, text: str, world: str | None = None) -> str:
    """world: the playthrough the background was shown for (None: the one the pages show)."""
    if not npc_name or npc_name == "All":
        return "Select an NPC first."
    if not text or not text.strip():
        return "Background is empty — not saved."
    # Kept with the player's other character changes in this playthrough (src/character_store.py)
    from src import character_store
    from src.ui.viewed_world import viewed
    world = world or viewed(config.save_folder)
    try:
        character_store.upsert(config.save_folder, _game_folder(config), {"name": npc_name, "bio": text}, world=world)
    except Exception as e:
        logger.error(f"Diary dashboard: the background could not be stored: {e}")
        return f"The background could not be stored: {e}"

    # Apply to the running game so the next conversation uses it
    from src.games.gameable import get_active_game
    game = get_active_game()
    if game and game.characters_world == world:
        game.character_changes_stored(world)
        logger.info(f"Diary dashboard: updated background for {npc_name} (live and stored)")
        return f"Saved. Applies from the next conversation with {npc_name}."
    logger.info(f"Diary dashboard: stored background for {npc_name} (its playthrough is not running)")
    return "Saved. Applies the next time you play this playthrough."


def armed_after_pick(picked: str, armed: str) -> str:
    """Which entry a first press on Delete still names once an entry is picked: the same one keeps it, any
    other clears it. The pick can be handled after the first press, so it must not clear its own entry."""
    return armed if armed and armed == picked else ""


def create_settlement_board(config: ConfigLoader) -> gr.Blocks:
    db_path = _get_db_path(config)
    from src.ui.nav import nav_block, page_theme, NAV_CSS, PAGE_CSS, PAGE_HEAD
    from src.ui.viewed_world import viewed

    def due() -> tuple[int, int]:
        """Talks and game days before someone writes in their diary."""
        return config.diary_min_summaries, config.diary_interval_days

    def shown() -> str:
        return viewed(config.save_folder)

    # the same look as the other pages - it was green monospace on black
    with gr.Blocks(
        title="Settlement Board - Mantella",
        analytics_enabled=False,
        theme=page_theme(),
        css=PAGE_CSS + NAV_CSS,
        head=PAGE_HEAD,
    ) as board:
        nav_block("/diary")
        # the page's title and what it is, before the boxes that narrow it down
        gr.Markdown("# Settlement Board\nWhat the people you talk to have been up to, in their own words. "
                    "Narrow it to one person or one kind of entry with the two boxes.")
        with gr.Row():
            npc_dropdown = gr.Dropdown(
                choices=["All"] + _get_npc_list(db_path, shown()),
                value="All",
                label="Whose entries",
                interactive=True,
            )
            view_dropdown = gr.Dropdown(
                choices=["All", "Character Arcs", "Diary Entries", "Recent Memories"],
                value="All",
                label="Show",
                interactive=True,
            )
            refresh_btn = gr.Button("Refresh", size="sm", scale=0, min_width=160, elem_classes="mt-refresh")

        with gr.Accordion("Correct what someone remembers", open=False):
            gr.Markdown("When someone has remembered something wrong: pick them, pick the entry, then rewrite "
                        "it or delete it. Used from their next conversation.")
            edit_npc = gr.Dropdown(
                choices=_get_npc_list(db_path, shown()),
                value=None,
                label="1. Who",
                interactive=True,
            )
            record_dropdown = gr.Dropdown(choices=[], value=None, label="2. Which entry", interactive=True)
            record_box = gr.Textbox(value="", label="3. What it says", lines=10, interactive=True)
            with gr.Row():
                save_record_btn = gr.Button("Save this entry", variant="primary", size="sm")
                delete_record_btn = gr.Button("Delete this entry", variant="stop", size="sm")
            record_status = gr.Markdown("")
            # the entry a first press on Delete named: only a second press on the same entry deletes it
            delete_armed = gr.State("")

        with gr.Accordion("Their background (who the character is told they are)", open=False):
            bio_source = gr.Markdown("Pick someone under \"Correct what someone remembers\" to see their background.")
            bio_box = gr.Textbox(value="", label="Background", lines=12, interactive=True)
            bio_world = gr.State("")        # the playthrough it was shown for: another save may be loaded meanwhile
            save_bio_btn = gr.Button("Save background", variant="primary", size="sm")
            bio_status = gr.Markdown("")

        board_html = gr.HTML(value=_build_board_html(db_path, world=shown(), due=due()))

        def update_board(npc_filter, view):
            fresh_db_path = _get_db_path(config)
            npcs = ["All"] + _get_npc_list(fresh_db_path, shown())
            html = _build_board_html(fresh_db_path, npc_filter, view, shown(), due())
            return gr.update(choices=npcs, value=npc_filter), html

        npc_dropdown.change(
            fn=update_board,
            inputs=[npc_dropdown, view_dropdown],
            outputs=[npc_dropdown, board_html],
        )
        view_dropdown.change(
            fn=update_board,
            inputs=[npc_dropdown, view_dropdown],
            outputs=[npc_dropdown, board_html],
        )

        def refresh_all(npc_filter, view, edit_npc_value):
            fresh_db_path = _get_db_path(config)
            npcs = ["All"] + _get_npc_list(fresh_db_path, shown())
            html = _build_board_html(fresh_db_path, npc_filter, view, shown(), due())
            return (gr.update(choices=npcs, value=npc_filter), html,
                    gr.update(choices=_get_npc_list(fresh_db_path, shown()), value=edit_npc_value))

        refresh_btn.click(
            fn=refresh_all,
            inputs=[npc_dropdown, view_dropdown, edit_npc],
            outputs=[npc_dropdown, board_html, edit_npc],
        )
        # the page was built at server start: opening it shows the playthrough being viewed now
        board.load(
            fn=refresh_all,
            inputs=[npc_dropdown, view_dropdown, edit_npc],
            outputs=[npc_dropdown, board_html, edit_npc],
        )

        # --- Record editing events ---
        def on_edit_npc_change(npc_name):
            fresh_db_path = _get_db_path(config)
            records = _list_editable_records(fresh_db_path, npc_name, shown())
            world = shown()
            bio, source = _resolve_background(config, npc_name, world)
            return gr.update(choices=records, value=None), "", "", source, bio, "", world

        edit_npc.change(
            fn=on_edit_npc_change,
            inputs=[edit_npc],
            outputs=[record_dropdown, record_box, record_status, bio_source, bio_box, bio_status, bio_world],
        )

        def on_record_selected(record_key):
            # the list emptied by a delete or a save is no pick: the line keeps what that press said
            if not record_key:
                return "", gr.update()
            return _load_record(_get_db_path(config), record_key), ""

        record_dropdown.change(
            fn=on_record_selected,
            inputs=[record_dropdown],
            outputs=[record_box, record_status],
        )

        def on_save_record(npc_name, record_key, content, npc_filter, view):
            fresh_db_path = _get_db_path(config)
            status = _save_record(fresh_db_path, record_key, content)
            records = _list_editable_records(fresh_db_path, npc_name, shown())
            html = _build_board_html(fresh_db_path, npc_filter, view, shown(), due())
            return status, gr.update(choices=records, value=record_key), html

        save_record_btn.click(
            fn=on_save_record,
            inputs=[edit_npc, record_dropdown, record_box, npc_dropdown, view_dropdown],
            outputs=[record_status, record_dropdown, board_html],
        )

        DELETE, DELETE_AGAIN = "Delete this entry", "Press again to delete"

        def on_delete_record(npc_name, record_key, npc_filter, view, armed):
            # a deleted entry cannot be got back: the first press only asks
            if not record_key:
                return ("Pick an entry first.", gr.update(), gr.update(), gr.update(), "", gr.update(value=DELETE))
            if armed != record_key:
                return ("**Press again to delete this entry.** It cannot be put back.", gr.update(), gr.update(),
                        gr.update(), record_key, gr.update(value=DELETE_AGAIN))
            fresh_db_path = _get_db_path(config)
            status = _delete_record(fresh_db_path, record_key)
            records = _list_editable_records(fresh_db_path, npc_name, shown())
            html = _build_board_html(fresh_db_path, npc_filter, view, shown(), due())
            return status, gr.update(choices=records, value=None), "", html, "", gr.update(value=DELETE)

        delete_record_btn.click(
            fn=on_delete_record,
            inputs=[edit_npc, record_dropdown, npc_dropdown, view_dropdown, delete_armed],
            outputs=[record_status, record_dropdown, record_box, board_html, delete_armed, delete_record_btn],
        )
        # another entry picked: the press that asked was about the one before. The same entry keeps it: this
        # event can be handled after the first press, and clearing then made the second press only ask again.
        def on_pick(picked, armed):
            kept = armed_after_pick(picked, armed)
            return kept, gr.update(value=DELETE_AGAIN if kept else DELETE)

        record_dropdown.change(on_pick, inputs=[record_dropdown, delete_armed],
                               outputs=[delete_armed, delete_record_btn])

        # --- Background editing events ---
        def on_save_bio(npc_name, text, world):
            return _save_background(config, npc_name, text, world)

        save_bio_btn.click(
            fn=on_save_bio,
            inputs=[edit_npc, bio_box, bio_world],
            outputs=[bio_status],
        )

    return board
