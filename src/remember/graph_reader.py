"""The companion memory graph, phase 3: what an NPC remembers, in the prompt.

Only with config.ini memory_graph = Write and use. Each player turn, every companion, pilot
and named NPC in the conversation gets a short note of facts THEY know (known_by: they were
there, or were told), chosen from what the player's line names, the place they are in, and
the people present - and true on the save's game day: a fact from a later day does not exist
yet, one that ended is true again on a save from before it ended. No model call: local reads
only. Each topic once per conversation, about six facts per NPC.
"""
from __future__ import annotations

import time

import src.utils as utils

logger = utils.get_logger()

MAX_FACTS = 6
MAX_FACTS_UNNAMED = 2         # a turn that names nothing: only a little about the place and people here
MAX_NOTE_CHARS = 900
GRACE_DAYS = 0.25             # same-day facts are not "the future"
WEIGHT_NAMED, WEIGHT_PLACE, WEIGHT_PRESENT = 3.0, 1.0, 1.0

PHRASES = {"met": "met", "travelled_with": "travelled with", "helped": "helped", "worked_for": "worked for",
           "hired": "hired", "fought": "fought", "killed": "killed", "saved": "saved", "gave": "gave",
           "received": "got something from", "promised": "made a promise to", "asked": "asked",
           "told_about": "talked about", "visited": "went to", "lives_at": "lives at", "works_at": "works at",
           "member_of": "is a member of", "leads": "leads", "related_to": "is family of",
           "feels_about": "has feelings about", "finished_mission": "finished the job", "started_mission": "took on the job",
           "found": "found", "lost": "lost", "is": "is"}
FEELINGS = {-2: "hates", -1: "dislikes", 1: "likes", 2: "loves"}


def ago(day: float | None, today: float | None) -> str:
    if day is None:
        return "some time ago"
    if not isinstance(today, (int, float)) or today <= 1:
        return f"on day {day:.0f}"
    n = today - day
    if n < 1:
        return "today"
    if n < 2:
        return "yesterday"
    if n < 14:
        return f"{n:.0f} days ago"
    if n < 60:
        return f"{n / 7:.0f} weeks ago"
    return f"{n / 30:.0f} months ago"


def render(subject: str, predicate: str, obj: str | None, value: str | None, feeling: int) -> str:
    if predicate == "other":
        # an "other" fact with no words of its own says nothing: "Jane Doe - John Smith"
        return f"{subject}: {value}" + (f" (about {obj})" if obj else "") if value else ""
    if predicate == "feels_about" and obj and not value and feeling in FEELINGS:
        return f"{subject} {FEELINGS[feeling]} {obj}"            # "Jane Doe hates John Smith"
    text = f"{subject} {PHRASES.get(predicate, predicate.replace('_', ' '))} {obj or value or ''}".strip()
    if obj and value:
        text += f" ({value})"
    return text


def _npc_entity(graph, name: str) -> int | None:
    from src.remember.graph import norm
    ents = [e for e in graph.entities_for(name) if e.get("kind") == "person" and e.get("has_memory")]
    exact = [e for e in ents if norm(e["name"]) == norm(name)]
    pick = exact or ents
    return pick[0]["id"] if len(pick) == 1 or exact else None


def memory_note(graph, world_id: str, npc_names: list[str], player_name: str, player_text: str,
                location: str | None, game_day: float | None, already: set | None = None) -> str:
    """The in-game event text for this turn, "" when nothing new. already: (npc entity, fact id)
    pairs noted earlier in this conversation; updated in place."""
    if graph is None or not npc_names:
        return ""
    from src.remember.recollect import candidate_terms
    already = already if already is not None else set()
    t0 = time.perf_counter()
    exclude = {n.lower() for n in npc_names} | {(player_name or "").lower()}
    for n in npc_names:
        exclude |= {p.lower() for p in n.split()}
    seeds: dict[int, float] = {}
    for term in candidate_terms(player_text or "", exclude)[:4]:
        for e in graph.entities_for(term)[:5]:
            seeds[e["id"]] = max(seeds.get(e["id"], 0.0), WEIGHT_NAMED)
    if location:
        for e in graph.entities_for(location)[:2]:
            if e.get("kind") == "place":
                seeds[e["id"]] = max(seeds.get(e["id"], 0.0), WEIGHT_PLACE)
    present = {}
    for n in npc_names:
        pid = _npc_entity(graph, n)
        if pid is not None:
            present[n] = pid
    for pid in present.values():
        seeds.setdefault(pid, WEIGHT_PRESENT)
    if not seeds or not present:
        return ""
    day = game_day if isinstance(game_day, (int, float)) and game_day > 1 else None
    # a line that names someone or something gets facts about THAT only: in a group, a companion
    # handed a fact about another member on a question about someone else answered as if the
    # question were about that fact. The place and the people present fill in only
    # on turns that name nothing, and only a little.
    named_turn = any(w >= WEIGHT_NAMED for w in seeds.values())
    limit = MAX_FACTS if named_turn else MAX_FACTS_UNNAMED
    parts = []
    for npc, pid in present.items():
        others = {s: w for s, w in seeds.items() if s != pid or w >= WEIGHT_NAMED}
        if not others:
            continue
        marks = ",".join("?" * len(others))
        sql = ("SELECT f.id, s.name, f.predicate, o.name, f.value, f.valid_from_day, f.importance, f.feeling, k.how, "
               "f.subject_id, f.object_id FROM fact f JOIN known_by k ON k.fact_id=f.id AND k.entity_id=? "
               "JOIN entity s ON s.id=f.subject_id LEFT JOIN entity o ON o.id=f.object_id "
               f"WHERE f.world_id=? AND (f.subject_id IN ({marks}) OR f.object_id IN ({marks})) ")
        args = [pid, world_id, *others, *others]
        if day is not None:
            # the save's own day: later facts do not exist yet, ended ones are true again before their end
            sql += "AND (f.valid_from_day IS NULL OR f.valid_from_day <= ?) AND (f.valid_to_day IS NULL OR f.valid_to_day > ?) "
            args += [day + GRACE_DAYS, day]
        else:
            sql += "AND f.closed_at IS NULL "
        with graph._lock:
            rows = graph._conn.execute(sql, args).fetchall()
        scored = []
        for fid, s, p, o, v, d, imp, feel, how, sid, oid in rows:
            if (pid, fid) in already:
                continue
            relevance = max(others.get(sid, 0.0), others.get(oid, 0.0) if oid else 0.0)
            if named_turn and relevance < WEIGHT_NAMED:
                continue
            recency = 0.0 if d is None or day is None else max(0.0, 1.0 - (day - d) / 120.0)
            scored.append((relevance * 2 + (imp or 2) + recency, fid, s, p, o, v, d, feel, how))
        scored.sort(key=lambda r: r[0], reverse=True)
        lines, size = [], 0
        for _, fid, s, p, o, v, d, feel, how in scored[:limit]:
            text = render(s, p, o, v, feel or 0)
            if not text:
                continue
            text = f"{text}, {ago(d, day)}" + (" (heard about it)" if how != "witnessed" else "")
            if size + len(text) > MAX_NOTE_CHARS // max(1, len(present)):
                break
            lines.append(text)
            size += len(text)
            already.add((pid, fid))
        if lines:
            parts.append(f"{npc} remembers: " + "; ".join(lines) + ".")
    if not parts:
        return ""
    note = (" ".join(parts) + " (Real memories - use them in your own words if they fit; do not read out how long ago "
            "unless asked.)")
    logger.log(23, f"Memory graph note for {', '.join(present)}: {sum(p.count(';') + 1 for p in parts)} fact(s), "
                   f"{(time.perf_counter() - t0) * 1000:.0f} ms")
    return note
