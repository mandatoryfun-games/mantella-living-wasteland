"""A save loaded from before the server's last known moment: the memories dated after it.

Memories are stamped with the game day they happened on, as a float (744.13 = day 744, a little after 3 am).
When the player loads a save made before the latest stamp the server holds, those later records belong to a
stretch of play the player has abandoned - the five minutes before a plasma grenade. Left in place they are
"remembered" as if they had happened: NPCs bring them up, the radio reports them, and as the clock passes
their day they merge into history for good. SkyrimNet does the same check on load ("timeline continuity")
and, when the player agrees, deletes everything dated after the loaded moment. So does this: the game sends
the loaded day, the server counts what is dated after it, the player answers a two-button message, and a
"delete" removes those rows from every memory table, after a backup copy of each database.

Hard delete by game day, no flag column anywhere: every record type already carries its day, so one
statement per table is the whole change, and the reads stay as they are. What has no day of its own - a
conversation the game crashed in, its lines, its episode, a fact told in it about something "before" - is
placed by wall-clock order against the dated conversations: started after the newest one kept, it is of
the dead stretch.
"""
from __future__ import annotations

import contextlib
import logging
import sqlite3
import time
from pathlib import Path

logger = logging.getLogger("Mantella")

BUFFER_DAYS = 5.0 / 1440.0      # five game minutes, SkyrimNet's buffer: a stamp a hair later than the save is
                                 # the save itself - for the decision AND for what goes

CONVERSATIONS = "conversations.db"
GRAPH = "memory_graph.db"


def _open(path: Path):
    """A connection that is closed on leaving the block (sqlite3's own context manager only commits)."""
    return contextlib.closing(sqlite3.connect(str(path), timeout=10))


def _max(con: sqlite3.Connection, sql: str, args: tuple) -> float | None:
    try:
        row = con.execute(sql, args).fetchone()
    except sqlite3.Error:
        return None
    return float(row[0]) if row and isinstance(row[0], (int, float)) else None


def cut_day(loaded_day: float) -> float:
    """Records stamped after this are of the dead stretch."""
    return loaded_day + BUFFER_DAYS


def latest_day(conversations_dir, radio_db, world_id: str) -> float | None:
    """The latest game day any memory of this world is stamped with; None when there is none."""
    conv, graph, radio = Path(conversations_dir) / CONVERSATIONS, Path(conversations_dir) / GRAPH, Path(radio_db or "")
    found: list[float] = []
    if conv.exists():
        with _open(conv) as c:
            for sql in ("select max(game_days) from conversations where world_id=? and game_days > 1",
                        "select max(game_days) from summaries where world_id=? and game_days > 1",
                        # by their start, as they are removed: an entry that began before the save stays
                        "select max(game_days_from) from diary_entries where world_id=? and game_days_from > 1",
                        "select max(game_days_from) from character_arcs where world_id=? and game_days_from > 1",
                        "select max(game_days) from faction_rumors where world_id=? and game_days > 1"):
                v = _max(c, sql, (world_id,))
                if v is not None:
                    found.append(v)
    if graph.exists():
        with _open(graph) as g:
            for sql in ("select max(valid_from_day) from fact where world_id=? and valid_from_day > 1",
                        "select max(valid_to_day) from fact where world_id=? and valid_to_day > 1",
                        "select max(k.since_day) from known_by k join fact f on f.id=k.fact_id where f.world_id=? and k.since_day > 1",
                        "select max(game_day_to) from episode where world_id=? and game_day_to > 1"):
                v = _max(g, sql, (world_id,))
                if v is not None:
                    found.append(v)
    if radio_db and radio.exists():
        with _open(radio) as r:
            for sql in ("select max(started_day) from attacks where world=? and started_day > 1",
                        "select max(ended_day) from attacks where world=? and ended_day > 1"):
                v = _max(r, sql, (world_id,))
                if v is not None:
                    found.append(v)
    return max(found) if found else None


def behind(latest: float | None, loaded_day: float) -> bool:
    """Whether a save at `loaded_day` is behind the server's latest stamp by more than the buffer."""
    return latest is not None and latest > cut_day(loaded_day)


def _dead_conversations(c: sqlite3.Connection, world_id: str, cut: float) -> list:
    """Ids of this world's conversations of the dead stretch: dated after the cut, or undated (the game crashed
    in them) and started, by the clock, after the newest conversation dated at or before the cut."""
    dated = [r[0] for r in c.execute("select id from conversations where world_id=? and game_days > ?", (world_id, cut))]
    row = c.execute("select max(started_at) from conversations where world_id=? and game_days > 1 and game_days <= ?",
                    (world_id, cut)).fetchone()
    newest_kept = row[0] if row and row[0] is not None else None
    undated: list = []
    if newest_kept is not None:
        undated = [r[0] for r in c.execute(
            "select id from conversations where world_id=? and (game_days is null or game_days <= 1) and started_at > ?",
            (world_id, newest_kept))]
    return dated + undated


def _marks(ids: list) -> str:
    return ",".join("?" * len(ids))


def _count(con: sqlite3.Connection, sql: str, args: tuple) -> int:
    return int(con.execute(sql, args).fetchone()[0])


def count_after(conversations_dir, radio_db, world_id: str, day: float) -> dict[str, int]:
    """How many rows of each kind a rollback to `day` would remove - the same choices delete_after makes."""
    cut = cut_day(day)
    out: dict[str, int] = {}
    conv, graph, radio = Path(conversations_dir) / CONVERSATIONS, Path(conversations_dir) / GRAPH, Path(radio_db or "")
    dead: list = []
    if conv.exists():
        with _open(conv) as c:
            dead = _dead_conversations(c, world_id, cut)
            out["conversations"] = len(dead)
            out["messages"] = _count(c, f"select count(*) from messages where conversation_id in ({_marks(dead)})", tuple(dead)) if dead else 0
            out["summaries"] = _count(c, "select count(*) from summaries where world_id=? and game_days > ?", (world_id, cut))
            # a diary entry or arc that BEGAN after the save: one that began before keeps its contaminated tail -
            # the summaries a diary is written from are gone the moment it is written, so there is nothing to
            # rebuild it from
            out["diary_entries"] = _count(c, "select count(*) from diary_entries where world_id=? and game_days_from > ?", (world_id, cut))
            out["character_arcs"] = _count(c, "select count(*) from character_arcs where world_id=? and game_days_from > ?", (world_id, cut))
            out["faction_rumors"] = _count(c, "select count(*) from faction_rumors where world_id=? and game_days > ?", (world_id, cut))
    if graph.exists():
        with _open(graph) as g:
            out["facts"] = len(_dead_facts(g, world_id, cut, dead))
            out["episodes"] = len(_dead_episodes(g, world_id, cut, dead))
    if radio_db and radio.exists():
        with _open(radio) as r:
            # an attack row is written when the attack ends; one that ended after the save was still running then
            out["attacks"] = _count(r, "select count(*) from attacks where world=? and ended_day > ?", (world_id, cut))
    return out


def _dead_facts(g: sqlite3.Connection, world_id: str, cut: float, dead_conversations: list) -> list:
    """Facts that began after the cut, plus facts whose every source is a dead conversation."""
    ids = {r[0] for r in g.execute("select id from fact where world_id=? and valid_from_day > ?", (world_id, cut))}
    if dead_conversations:
        marks = _marks(dead_conversations)
        sourced = g.execute(
            f"select distinct f.id from fact f join fact_source s on s.fact_id=f.id where f.world_id=? "
            f"and s.conversation_id in ({marks}) and not exists (select 1 from fact_source o where o.fact_id=f.id "
            f"and o.conversation_id not in ({marks}))", (world_id, *dead_conversations, *dead_conversations))
        ids |= {r[0] for r in sourced}
    return sorted(ids)


def _dead_episodes(g: sqlite3.Connection, world_id: str, cut: float, dead_conversations: list) -> list:
    ids = {r[0] for r in g.execute("select id from episode where world_id=? and game_day_from > ?", (world_id, cut))}
    if dead_conversations:
        ids |= {r[0] for r in g.execute(
            f"select id from episode where world_id=? and conversation_id in ({_marks(dead_conversations)})",
            (world_id, *dead_conversations))}
    return sorted(ids)


def backup(conversations_dir, radio_db) -> list[Path]:
    """A dated copy of each database beside it, made through SQLite's own backup so a write-ahead log is
    included. The safety net for a wrong button press: swap the file back."""
    now = time.time()
    stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(now)) + f"_{int((now % 1) * 1e6):06d}"
    copies: list[Path] = []
    paths = [Path(conversations_dir) / CONVERSATIONS, Path(conversations_dir) / GRAPH]
    if radio_db:
        paths.append(Path(radio_db))
    for path in paths:
        if not path.exists():
            continue
        target = path.with_name(f"{path.stem}.rollback-{stamp}{path.suffix}")
        with _open(path) as src, contextlib.closing(sqlite3.connect(str(target))) as dst:
            src.backup(dst)
        copies.append(target)
    return copies


def _delete_ids(con: sqlite3.Connection, table: str, column: str, ids: list) -> int:
    gone = 0
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        gone += con.execute(f"delete from {table} where {column} in ({_marks(chunk)})", chunk).rowcount
    return gone


def delete_after(conversations_dir, radio_db, world_id: str, day: float) -> dict:
    """Remove every memory of this world of the dead stretch after `day`, after backing the databases up.
    A graph fact that began before the save but was closed after it is reopened: at the save it was still true.
    Returns what was removed by kind, with an "errors" list when a database could not be fully cleared - the
    others are still done, and the caller reports a partial result rather than "kept"."""
    cut = cut_day(day)
    out: dict = {"errors": []}
    backup(conversations_dir, radio_db)
    conv, graph = Path(conversations_dir) / CONVERSATIONS, Path(conversations_dir) / GRAPH
    dead: list = []
    if conv.exists():
        try:
            with _open(conv) as c:
                dead = _dead_conversations(c, world_id, cut)
                out["messages"] = _delete_ids(c, "messages", "conversation_id", dead)
                out["conversations"] = _delete_ids(c, "conversations", "id", dead)
                for table, sql in (("summaries", "delete from summaries where world_id=? and game_days > ?"),
                                   ("diary_entries", "delete from diary_entries where world_id=? and game_days_from > ?"),
                                   ("character_arcs", "delete from character_arcs where world_id=? and game_days_from > ?"),
                                   ("faction_rumors", "delete from faction_rumors where world_id=? and game_days > ?")):
                    out[table] = c.execute(sql, (world_id, cut)).rowcount
                c.commit()
        except sqlite3.Error as e:
            out["errors"].append(f"{CONVERSATIONS}: {e}")
            logger.warning(f"Rollback: {CONVERSATIONS} not fully cleared ({e})")
    if graph.exists():
        try:
            with _open(graph) as g:
                facts = _dead_facts(g, world_id, cut, dead)
                _delete_ids(g, "fact_source", "fact_id", facts)
                _delete_ids(g, "known_by", "fact_id", facts)
                out["facts"] = _delete_ids(g, "fact", "id", facts)
                if dead:
                    # a kept fact's citation of a dead line points at nothing: dropped
                    g.execute(f"delete from fact_source where conversation_id in ({_marks(dead)})", dead)
                out["facts_reopened"] = g.execute(
                    "update fact set valid_to_day=NULL, closed_at=NULL, closed_by=NULL where world_id=? and valid_to_day > ?",
                    (world_id, cut)).rowcount
                g.execute("delete from known_by where since_day > ? and fact_id in (select id from fact where world_id=?)",
                          (cut, world_id))
                episodes = _dead_episodes(g, world_id, cut, dead)
                _delete_ids(g, "episode_party", "episode_id", episodes)
                out["episodes"] = _delete_ids(g, "episode", "id", episodes)
                g.commit()
        except sqlite3.Error as e:
            out["errors"].append(f"{GRAPH}: {e}")
            logger.warning(f"Rollback: {GRAPH} not fully cleared ({e})")
    radio = Path(radio_db) if radio_db else None
    if radio is not None and radio.exists():
        try:
            with _open(radio) as r:
                out["attacks"] = r.execute("delete from attacks where world=? and ended_day > ?", (world_id, cut)).rowcount
                r.commit()
        except sqlite3.Error as e:
            out["errors"].append(f"{radio.name}: {e}")
            logger.warning(f"Rollback: attacks not cleared ({e})")
    return out


def removed_total(result: dict) -> int:
    return sum(v for k, v in result.items() if isinstance(v, int) and not k.endswith("_reopened"))
