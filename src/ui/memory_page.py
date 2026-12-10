"""The memory page: what the memory graph holds, with every person, place and
mission linked to its own page (view only).

Served at /memory (who remembers what, the most linked names, a search) and
/memory/e/<id> (one entity: what is known about it, what it remembers if it
has a memory of its own, and everything it is linked to through facts).
Read fresh per request from memory_graph.db (src/remember/graph.py) opened
read-only, so the server's writer is never held up; the lines a fact came
from are read from conversations.db, also read-only.
"""
import html as _html
import sqlite3
from pathlib import Path

from src.ui.nav import SHARED_CSS

_e = _html.escape

PERSON_ORDER = "CASE e.role WHEN 'companion' THEN 0 WHEN 'pilot' THEN 1 WHEN 'named' THEN 2 ELSE 3 END"
FACT_SQL = ("SELECT f.id, f.subject_id, s.name, f.predicate, f.object_id, o.name, f.value, f.valid_from_day, "
            "f.valid_to_day, f.importance, f.feeling FROM fact f JOIN entity s ON s.id=f.subject_id "
            "LEFT JOIN entity o ON o.id=f.object_id ")
# each in a span the shared stylesheet tints, so a colour picture does not sit in a one-colour page
KIND_ICON = {kind: f'<span class="ico">{sign}</span>' for kind, sign in {
    "person": "&#129489;", "place": "&#128205;", "mission": "&#128220;", "faction": "&#9873;",
    "item": "&#128230;", "creature": "&#128062;", "event": "&#9889;"}.items()}


def find_graph(save_folder) -> tuple[Path | None, Path | None]:
    """memory_graph.db and conversations.db under <save folder>/data/<game>/conversations."""
    best = None
    for p in Path(save_folder).glob("data/*/conversations/memory_graph.db"):
        if best is None or p.stat().st_mtime > best.stat().st_mtime:
            best = p
    if best is None:
        return None, None
    conv = best.with_name("conversations.db")
    return best, conv if conv.exists() else None


def _ro(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def _link(eid, name) -> str:
    return f'<a href="/memory/e/{int(eid)}">{_e(name)}</a>' if eid else _e(name or "")


def _page(title: str, body: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)} - Mantella</title>
<style>
{SHARED_CSS}
  /* a name is a link, and the whole of its box is what is pressed */
  .chip {{ display: inline-flex; align-items: center; background: var(--mt-chip); border: 1px solid var(--mt-line);
          border-radius: var(--mt-ctl-radius); padding: 0 0.6em; }}
  .chip a {{ display: inline-flex; align-items: center; min-height: 44px; text-decoration: none; }}
  .chip a:hover {{ text-decoration: underline; }}
  .chip .ico {{ margin-right: 0.3em; }}
  .chip .n {{ font-family: var(--mt-mono); color: var(--mt-dim); font-size: 0.85em; margin-left: 0.4em; }}
  .fact {{ padding: 0.4em 0 0.4em 6em; border-top: 1px solid var(--mt-rule); }}
  .fact:first-of-type {{ border-top: 0; }}
  .fact.closed {{ color: var(--mt-dim); }}
  .day {{ display: inline-block; width: 6em; margin-left: -6em; color: var(--mt-dim); font-size: 0.85em; }}
  .meta {{ font-size: 0.85em; color: var(--mt-dim); }}
  .fact details {{ font-size: 0.85em; }} .fact summary {{ color: var(--mt-dim); }}
  .q {{ border-left: 3px solid var(--mt-line); padding-left: 0.5em; margin: 0.25em 0; color: var(--mt-bright); }}
  form {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.4em 0.6em; margin: 0; }}
  form input {{ flex: 1 1 12em; min-width: 0; }}
  .back {{ display: inline-flex; align-items: center; min-height: 44px; }}
  details.more {{ margin-top: 0.5em; }}
  details.more > summary {{ color: var(--mt-link); font-weight: 600; }}
  details.more .chips {{ margin-top: 0.45em; }}
  @media (max-width: 700px) {{ .fact {{ padding-left: 0; }} .day {{ display: block; width: auto; margin-left: 0; }} }}
</style></head><body><main>{body}</main></body></html>"""


def _missing(save_folder) -> str:
    return _page("Memory Links", f"<h1>Memory Links</h1><section>No memory graph yet under "
                 f"<code>{_e(str(save_folder))}\\data\\...\\conversations</code>. It is made by the "
                 f"memory_graph setting (Prompts) once conversations have been written.</section>")


def _search_form(q: str = "") -> str:
    return (f'<section><form action="/memory" method="get" role="search"><label for="q">Find</label>'
            f'<input type="search" id="q" name="q" value="{_e(q)}" placeholder="a name, place or mission"> '
            f'<button type="submit">Find</button></form></section>')


def build_memory_index(gpath: Path | None, q: str = "", save_folder="", world: str = "default") -> str:
    if gpath is None or not gpath.exists():
        return _missing(save_folder)
    c = _ro(gpath)
    try:
        facts = c.execute("SELECT COUNT(*) FROM fact WHERE world_id=?", (world,)).fetchone()[0]
        episodes = c.execute("SELECT COUNT(*) FROM episode WHERE world_id=?", (world,)).fetchone()[0]
        parts = [f"<h1>Memory Links</h1><p class=sub>What your companions remember: {facts} facts from "
                 f"{episodes} conversations. Press a name to see who knows it and what it is tied to. "
                 f"Nothing here can be changed.</p>", _search_form(q)]
        if q.strip():
            like = f"%{' '.join(q.lower().split())}%"
            rows = c.execute("SELECT DISTINCT e.id, e.name, e.kind, e.role, "
                             "(SELECT COUNT(*) FROM fact f WHERE f.subject_id=e.id OR f.object_id=e.id) n "
                             "FROM entity e JOIN alias a ON a.entity_id=e.id "
                             "WHERE e.world_id=? AND (a.norm LIKE ? OR e.norm LIKE ?) "
                             "ORDER BY n DESC, e.name LIMIT 60", (world, like, like)).fetchall()
            chips = "".join(f'<span class=chip>{KIND_ICON.get(k, "")} {_link(i, n)}<span class=n>{cnt}</span></span>'
                            for i, n, k, r, cnt in rows)
            parts.append(f"<section><h2>Found for &ldquo;{_e(q)}&rdquo;</h2>"
                         f"<div class=chips>{chips or '<span class=dim>nothing</span>'}</div></section>")
        people = c.execute("SELECT e.id, e.name, e.role, COUNT(k.fact_id) n FROM entity e JOIN known_by k "
                           f"ON k.entity_id=e.id WHERE e.world_id=? GROUP BY e.id ORDER BY {PERSON_ORDER}, n DESC",
                           (world,)).fetchall()
        chips = "".join(f'<span class=chip>{_link(i, n)}<span class=n>{cnt}</span></span>' for i, n, r, cnt in people)
        parts.append(f"<section><h2>Who remembers</h2><p class=hint>Companions, pilots and named people "
                     f"with a memory of their own; the number is how many facts they know.</p>"
                     f"<div class=chips>{chips or '<span class=dim>nobody yet</span>'}</div></section>")
        for kind, title in (("person", "People most talked about"), ("place", "Places"),
                            ("mission", "Missions"), ("faction", "Factions")):
            rows = c.execute("SELECT e.id, e.name, COUNT(f.id) n FROM entity e JOIN fact f "
                             "ON f.subject_id=e.id OR f.object_id=e.id WHERE e.kind=? AND e.world_id=? GROUP BY e.id "
                             "ORDER BY n DESC, e.name LIMIT 40", (kind, world)).fetchall()
            if rows:
                chips = "".join(f'<span class=chip>{_link(i, n)}<span class=n>{cnt}</span></span>' for i, n, cnt in rows)
                parts.append(f"<section><h2>{KIND_ICON[kind]} {title}</h2><div class=chips>{chips}</div></section>")
        return _page("Memory Links", "".join(parts))
    finally:
        c.close()


def _fact_html(c, conv, row, quotes: bool = True) -> str:
    fid, sid, s, p, oid, o, v, d0, d1, imp, feel = row
    if p == "other":
        what = f"{_link(sid, s)}: {_e(v or '')}" + (f" <span class=dim>(about {_link(oid, o)})</span>" if oid else "")
    else:
        what = f"{_link(sid, s)} {_e(p.replace('_', ' '))} " + (_link(oid, o) if oid else f"<b>{_e(v or '')}</b>")
        if oid and v:
            what += f" <span class=dim>({_e(v)})</span>"
    day = f"day {d0:.0f}" if d0 is not None else "earlier"
    if d1 is not None:
        day += f"&ndash;{d1:.0f}"
    known = c.execute("SELECT e.id, e.name, k.how FROM known_by k JOIN entity e ON e.id=k.entity_id "
                      "WHERE k.fact_id=? ORDER BY e.name", (fid,)).fetchall()
    knows = ", ".join(_link(i, n) + ("" if how == "witnessed" else f" <span class=dim>({_e(how)})</span>")
                      for i, n, how in known)
    feel_txt = {-2: "hated", -1: "disliked", 1: "liked", 2: "loved"}.get(int(feel or 0), "")
    meta = f"importance {'&#9733;' * int(imp or 0)}" + (f" &middot; {feel_txt}" if feel_txt else "") + \
           (f" &middot; known by {knows}" if knows else " &middot; known by nobody with a memory")
    q = ""
    if quotes and conv is not None:
        mids = [r[0] for r in c.execute("SELECT message_id FROM fact_source WHERE fact_id=? ORDER BY message_id", (fid,))]
        lines = []
        for mid in mids[:4]:
            r = conv.execute("SELECT npc_name, role, content FROM messages WHERE id=?", (mid,)).fetchone()
            if r:
                who = "You" if r[1] == "user" else r[0]
                lines.append(f"<div class=q><b>{_e(who)}:</b> {_e(' '.join(str(r[2]).split())[:300])}</div>")
        if lines:
            q = f"<details><summary>what was said ({len(mids)} line{'s' if len(mids) != 1 else ''})</summary>{''.join(lines)}</details>"
    return (f'<div class="fact{" closed" if d1 is not None else ""}"><span class=day>{day}</span>{what}'
            f'<div class=meta>{meta}</div>{q}</div>')


# how much of a long list an entity's page shows before the rest is asked for
FACTS_SHOWN = 40
LINKS_SHOWN = 60


def _first_then_rest(items: list, shown: int, what: str, wrap: str = "{}") -> str:
    """A list as HTML: all of a short one; of a long one the first part, and the rest shut under a line that
    says how many more there are. One name was tied to 790 facts - a page 110,000 pixels high."""
    if len(items) <= shown:
        return wrap.format("".join(items))
    rest = len(items) - shown
    return (wrap.format("".join(items[:shown]))
            + f"<details class=more><summary>Show the other {rest} {what}</summary>"
            + wrap.format("".join(items[shown:])) + "</details>")


def build_memory_entity(gpath: Path | None, cpath: Path | None, eid: int, save_folder="",
                        world: str = "default") -> str:
    if gpath is None or not gpath.exists():
        return _missing(save_folder)
    c = _ro(gpath)
    conv = _ro(cpath) if cpath and cpath.exists() else None
    try:
        row = c.execute("SELECT id, name, kind, role, has_memory, description FROM entity WHERE id=? AND world_id=?",
                        (eid, world)).fetchone()
        if not row:
            return _page("Memory Links", f'<h1>Memory Links</h1><section>No entry {int(eid)}. '
                                         f'<a href="/memory">Back to the list</a></section>')
        _, name, kind, role, has_memory, desc = row
        aliases = [a for (a,) in c.execute("SELECT alias FROM alias WHERE entity_id=? ORDER BY alias", (eid,))
                   if a.lower() != name.lower()]
        head = (f'<div class=sub><a class=back href="/memory">&larr; Memory Links</a> &middot; '
                f'{KIND_ICON.get(kind, "")} {_e(kind)}'
                + (f" &middot; {_e(role)}" if role else "")
                + (f" &middot; also: {_e(', '.join(aliases[:8]))}" if aliases else "") + "</div>")
        parts = [f"<h1>{_e(name)}</h1>{head}"]
        if desc:
            parts.append(f"<section><div class=dim>From the game data</div>{_e(desc[:600])}</section>")
        # the links: every entity tied to this one by a fact, most facts first
        linked = c.execute(
            "SELECT e.id, e.name, e.kind, COUNT(*) n FROM fact f JOIN entity e "
            "ON e.id = CASE WHEN f.subject_id=? THEN f.object_id ELSE f.subject_id END "
            "WHERE (f.subject_id=? OR f.object_id=?) AND e.id<>? GROUP BY e.id ORDER BY n DESC, e.name",
            (eid, eid, eid, eid)).fetchall()
        if linked:
            chips = [f'<span class=chip>{KIND_ICON.get(k, "")} {_link(i, n)}<span class=n>{cnt}</span></span>'
                     for i, n, k, cnt in linked]
            parts.append("<section><h2>Linked to</h2>"
                         + _first_then_rest(chips, LINKS_SHOWN, "names", "<div class=chips>{}</div>") + "</section>")
        about = c.execute(FACT_SQL + "WHERE f.subject_id=? OR f.object_id=? ORDER BY f.valid_from_day IS NULL DESC, "
                          "f.valid_from_day, f.id", (eid, eid)).fetchall()
        parts.append(f"<section><h2>About {_e(name)} <span class=dim>({len(about)})</span></h2>"
                     + (_first_then_rest([_fact_html(c, conv, r) for r in about], FACTS_SHOWN, "facts")
                        or "<span class=dim>Nothing recorded yet.</span>")
                     + "</section>")
        if has_memory:
            mine = c.execute(FACT_SQL + "JOIN known_by k ON k.fact_id=f.id WHERE k.entity_id=? "
                             "AND f.subject_id<>? AND (f.object_id IS NULL OR f.object_id<>?) "
                             "ORDER BY f.valid_from_day IS NULL DESC, f.valid_from_day, f.id", (eid, eid, eid)).fetchall()
            parts.append(f"<section><h2>{_e(name)} remembers <span class=dim>({len(mine)} more)</span></h2>"
                         + (_first_then_rest([_fact_html(c, conv, r) for r in mine], FACTS_SHOWN, "facts")
                            or "<span class=dim>Nothing else yet.</span>")
                         + "</section>")
        return _page(f"{name} - Memory Links", "".join(parts))
    finally:
        c.close()
        if conv is not None:
            conv.close()
