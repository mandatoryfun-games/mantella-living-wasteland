"""The facts a news bulletin may use, gathered from what Mantella already stores.

Every fact comes out of the data with what happened, who did it and when; where it happened is only ever
what the data says (a place in the fact's own words, a singer's settlement from the registry). A fact without
a known place is told without one - the writer is never left a gap to fill.

Sources:
  - the memory graph (memory_graph.db): public kinds of fact only. Feelings, promises, what someone told
    or asked someone stay out: a radio station does not know them.
  - the rumour mill (conversations.db, faction_rumors): told as hearsay.
  - the bar singers (singers_state.json + the NPC registry + the song packs): adverts.

The player is never named: their names in the graph are replaced, in the subject and in the words.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

# Facts a news desk could hear about: things done out in the world, in front of others. Deals, gifts,
# hiring, who travels with whom, feelings and promises are between the people involved.
PUBLIC_PREDICATES = ("fought", "killed", "saved", "finished_mission", "found", "visited", "lost", "helped")
# Never on the radio, whatever the source: adult content, and people's private lives.
_NOT_FOR_BROADCAST = re.compile(
    r"\b(sex\w*|nud(e|ity)|naked|undress\w*|strip\w*|intima\w*|aroused|orgasm\w*|lust\w*|seduc\w*|"
    r"bed(ded|room)|in bed|slept with|sleeping with|make out|made out|making out|kiss\w*|"
    r"romanc\w*|lover\w*|affair|crush|flirt\w*|love\w*|too close for comfort|"
    r"struggl\w*|trauma\w*|grief|griev\w*|depress\w*|addict\w*|nightmare\w*|confess\w*|"
    r"feel(s|ings)?|heart|secret\w*)\b", re.IGNORECASE)
# Hours of game time between the latest known moment and the end of a bulletin's window: news reaches
# the station late, never as it happens.
DEFAULT_LAG_HOURS = 12.0
PLAYER_STAND_IN = "a certain traveller"
# The player's companions and pilots are private people a news desk would not name; these few are public figures
# in the Commonwealth (a newspaper's reporter, the Minutemen's general, a town's mayor, a known detective).
COMPANION_STAND_IN = "one of the traveller's companions"
PUBLIC_FIGURES = {"piper", "piper wright", "preston garvey", "hancock", "john hancock", "nick valentine"}
# Mantella's rumour mill keeps gossip about the companions themselves (their private lives) under this faction
PRIVATE_RUMOUR_FACTIONS = {"companion"}
MAX_GRAPH_FACTS = 12
MAX_RUMOURS = 3
MAX_ADVERTS = 2
ARCHIVE_MIN_AGE_DAYS = 30
ARCHIVE_MIN_IMPORTANCE = 4      # the graph rates importance 1-5
ARCHIVE_POOL = 40


@dataclass(frozen=True)
class NewsFact:
    kind: str          # "event", "rumour" or "advert"
    text: str          # what happened, in plain words, the player already replaced
    day: float | None  # game day, when known
    place: str = ""    # only when the data names it
    ago: str = ""      # archive items: how long ago, in words ("about a year ago")

    def line(self) -> str:
        where = f" (at {self.place})" if self.place else ""
        label = f"{self.kind}, {self.ago}" if self.ago else self.kind
        return f"- [{label}] {self.text}{where}"


def broadcastable(text: str) -> bool:
    """False for anything adult or private (see _NOT_FOR_BROADCAST)."""
    return not _NOT_FOR_BROADCAST.search(text or "")


def window(now_day: float, days: float, lag_hours: float = DEFAULT_LAG_HOURS) -> tuple[float, float]:
    """[from, to) of game days for a bulletin: `days` long, ending `lag_hours` before `now_day`."""
    day_to = now_day - max(lag_hours, 0.0) / 24.0
    return day_to - days, day_to


def _scrub(text: str, player_names: list[str]) -> str:
    for name in sorted((n for n in player_names if n), key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", PLAYER_STAND_IN, text, flags=re.IGNORECASE)
    return text


def _unname(text: str, private_names: list[str]) -> str:
    """Companions and pilots who are not public figures, as the news would know them: not by name."""
    for name in sorted((n for n in private_names if n), key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(name)}\b", COMPANION_STAND_IN, text, flags=re.IGNORECASE)
    return text


def private_names(graph_db: Path, world_id: str) -> list[str]:
    """Every name - and alias - of the companions and pilots who are not public figures. The memory graph keeps
    most of them under the shared world "*" (seeded for every playthrough), the rest under the playthrough's own."""
    if not Path(graph_db).exists():
        return []
    con = sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True)
    try:
        people = con.execute("select id, name from entity where world_id in (?, '*') and kind = 'person' "
                             "and role in ('companion', 'pilot')", (world_id,)).fetchall()
        private = {pid: name for pid, name in people if name and name.strip().lower() not in PUBLIC_FIGURES}
        names = set(private.values())
        try:
            for pid, alias in con.execute("select entity_id, alias from alias"):
                if pid in private and alias and len(alias.strip()) >= 3:
                    names.add(alias.strip())
        except sqlite3.OperationalError:
            pass                                        # a graph without the alias table
    finally:
        con.close()
    return sorted(names, key=len, reverse=True)


def _public_facts(graph_db: Path, world_id: str, where: str, params: tuple, player_names: list[str],
                  limit: int, keep_names: bool = False) -> list[tuple[NewsFact, int]]:
    """Public, broadcastable facts matching `where`, most important first, with their ids."""
    names = list(player_names) + ["the player"]
    private = private_names(graph_db, world_id)
    con = sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True)
    try:
        marks = ",".join("?" * len(PUBLIC_PREDICATES))
        rows = con.execute(
            f"""select f.id, s.name, f.predicate, o.name, o.kind, o.description, f.value, f.valid_from_day
                from fact f join entity s on s.id = f.subject_id
                left join entity o on o.id = f.object_id
                where f.world_id = ? and f.predicate in ({marks}) and f.valid_from_day is not null and {where}
                order by coalesce(f.importance, 0) desc, f.valid_from_day desc""",
            (world_id, *PUBLIC_PREDICATES, *params)).fetchall()
    finally:
        con.close()
    out = []
    for fid, subject, predicate, obj, obj_kind, obj_desc, value, day in rows:
        parts = [subject, predicate.replace("_", " ")]
        if obj and obj_kind != "place":
            parts.append(obj)
        if value:
            parts.append(f"- {value}")
        text = " ".join(parts)
        place = _place_words(obj, obj_desc) if obj_kind == "place" else ""
        if not broadcastable(text) or not broadcastable(place):
            continue
        if not keep_names:
            # on air nobody is named; a friend ringing the player about it knows everyone involved
            text, place = _unname(_scrub(text, names), private), _unname(_scrub(place, names), private)
        out.append((NewsFact("event", text, day, place), fid))
        if len(out) >= limit:
            break
    return out


def _place_words(name: str | None, description: str | None) -> str:
    """A place as the data has it: its name, and its description when there is one ("part of the Glowing
    Sea") - so a place that is really a wreck or a ruin says so, and the writer can use it."""
    name = (name or "").strip()
    desc = (description or "").strip()
    if not name:
        return ""
    return f"{name}, {desc}" if desc and desc.lower() != name.lower() else name


def place_description(graph_db: Path, world_id: str, name: str) -> str:
    """What the memory graph says a place is ("a lakeside farm"), by its name or an alias; "" when nothing,
    or when it is not for broadcast."""
    from src.remember.graph import ANY_WORLD, norm
    n = norm(name or "")
    if not n or not Path(graph_db).exists():
        return ""
    try:
        con = sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True)
        try:
            row = con.execute(
                "select description from entity where kind = 'place' and world_id in (?, ?) and description != '' "
                "and (norm = ? or id in (select entity_id from alias where norm = ?)) "
                "order by world_id = ? desc limit 1", (world_id, ANY_WORLD, n, n, world_id)).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return ""
    desc = (row[0] if row else "") or ""
    return desc if broadcastable(desc) else ""


def graph_facts(graph_db: Path, world_id: str, day_from: float, day_to: float,
                player_names: list[str], keep_names: bool = False) -> list[NewsFact]:
    """The most important public facts that began in [day_from, day_to)."""
    found = _public_facts(graph_db, world_id, "f.valid_from_day >= ? and f.valid_from_day < ?",
                          (day_from, day_to), player_names, MAX_GRAPH_FACTS, keep_names)
    return sorted((f for f, _ in found), key=lambda f: f.day or 0)


def archive_facts(graph_db: Path, world_id: str, day_from: float, player_names: list[str],
                  rotation: int = 0) -> list[NewsFact]:
    """One look back for the bulletin. An anniversary first - a public deed from a whole number of game
    years before the window - and otherwise a notable older deed, taking turns by `rotation`. Nothing from
    the last ARCHIVE_MIN_AGE_DAYS: that is still news, not history."""
    for years in range(1, 6):
        centre = day_from - 365.0 * years
        found = _public_facts(graph_db, world_id, "f.valid_from_day >= ? and f.valid_from_day < ?",
                              (centre - 1.0, centre + 1.0), player_names, 1)
        if found:
            fact = found[0][0]
            return [NewsFact("on this day", fact.text, fact.day, fact.place, _ago(day_from - fact.day))]
    found = _public_facts(graph_db, world_id, "f.valid_from_day < ? and coalesce(f.importance, 0) >= ?",
                          (day_from - ARCHIVE_MIN_AGE_DAYS, ARCHIVE_MIN_IMPORTANCE), player_names,
                          ARCHIVE_POOL)
    if not found:
        return []
    fact = found[rotation % len(found)][0]
    return [NewsFact("from the archives", fact.text, fact.day, fact.place, _ago(day_from - fact.day))]


def _ago(days: float) -> str:
    """Game days as a rough span in words."""
    if days < 45:
        return f"about {max(1, round(days / 7))} weeks ago" if days >= 10 else "a few days ago"
    if days < 330:
        return f"about {round(days / 30)} months ago"
    years = round(days / 365)
    return "about a year ago" if years <= 1 else f"about {years} years ago"


def rumours(conversations_db: Path, world_id: str, day_from: float, day_to: float,
            player_names: list[str], private: list[str] | None = None) -> list[NewsFact]:
    """The latest rumours of the window, as hearsay - never the companions' gossip about themselves."""
    names = list(player_names) + ["the player"]
    con = sqlite3.connect(f"file:{conversations_db}?mode=ro", uri=True)
    try:
        rows = con.execute(
            """select content, game_days, faction from faction_rumors
               where world_id = ? and game_days >= ? and game_days < ?
               order by game_days desc""",
            (world_id, day_from, day_to)).fetchall()
    finally:
        con.close()
    # gossip about the companions' own lives is not news
    kept = [(text, day) for text, day, faction in rows
            if broadcastable(text) and (faction or "").strip().lower() not in PRIVATE_RUMOUR_FACTIONS][:MAX_RUMOURS]
    return [NewsFact("rumour", _unname(_scrub(text, names), private or []), day) for text, day in reversed(kept)]


def singer_adverts(state_file: Path, registry_file: Path, packs_root: Path, rotation: int = 0,
                   limit: int = MAX_ADVERTS, world: str = "") -> list[NewsFact]:
    """Adverts for up to `limit` bar singers, taking turns by `rotation` (e.g. the bulletin's game day):
    their name, the act, and the settlement the registry last saw them in. The show is every night; its
    hour is the mod's setting and is not known here."""
    every = _all_singer_adverts(state_file, registry_file, packs_root, world)
    if len(every) <= limit:
        return every
    start = (rotation * limit) % len(every)
    return [every[(start + i) % len(every)] for i in range(limit)]


def _all_singer_adverts(state_file: Path, registry_file: Path, packs_root: Path, world: str = "") -> list[NewsFact]:
    try:
        state = json.loads(Path(state_file).read_text(encoding="utf-8"))
        registry = json.loads(Path(registry_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for ref_id, entry in state.items():
        pack = (entry or {}).get("pack") or ""
        person = registry.get(ref_id) if isinstance(registry, dict) else None
        if not pack or not isinstance(person, dict):
            continue
        # a singer last seen in another playthrough is not advertised in this one (unknown: kept)
        # the acts are kept per playthrough under the registry key: "<ref>@<world>", or the bare ref of
        # the first playthrough ("default"), which the last sighting may name otherwise
        seen_in = ref_id.split("@", 1)[1] if "@" in ref_id else (person.get("last_seen_world") or "default")
        if world and seen_in != world:
            continue
        name = person.get("assigned_name") or ""
        stage = _stage_name(Path(packs_root), pack)
        if not name or not stage:
            continue
        settlement = person.get("last_seen_settlement") or ""
        out.append(NewsFact("advert", f"{name} sings as {stage} at the bar, every night", None, settlement))
    return out


def _stage_name(packs_root: Path, pack: str) -> str:
    for f in (packs_root / pack / "singer.json", packs_root / pack / "_built" / "songs.json"):
        try:
            name = json.loads(f.read_text(encoding="utf-8")).get("stage_name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(name, str) and name.strip():
            return name.strip()
    return ""


def player_names(graph_db: Path, world_id: str) -> list[str]:
    """The player's name as the memory graph has it - kept off the air: the person who starts and finishes the most
    missions is the player. Companions and pilots - the people Mantella keeps memories for - never are."""
    con = sqlite3.connect(f"file:{graph_db}?mode=ro", uri=True)
    try:
        row = con.execute("""select s.name from fact f join entity s on s.id = f.subject_id
                             where f.world_id = ? and f.predicate in ('started_mission', 'finished_mission')
                               and s.norm != 'the player' and s.has_memory = 0
                               and s.role not in ('companion', 'pilot')
                             group by s.id order by count(*) desc limit 1""", (world_id,)).fetchone()
    finally:
        con.close()
    return [row[0]] if row else []


def latest_game_day(conversations_db: Path, world_id: str) -> float | None:
    """The latest game day Mantella has seen in this world: the newest conversation's."""
    con = sqlite3.connect(f"file:{conversations_db}?mode=ro", uri=True)
    try:
        row = con.execute("select max(game_days) from conversations where world_id = ?", (world_id,)).fetchone()
    finally:
        con.close()
    return row[0] if row else None
