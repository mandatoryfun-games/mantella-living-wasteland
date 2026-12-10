"""The companion memory graph, phase 1: who and what the game world holds, and the names
they go by.

Its own file, memory_graph.db, beside conversations.db. Phase 1 fills the entity and alias
tables from game data only - no model calls:
  - people: wiki.db characters, fallout4_characters.csv, the characters table of
    conversations.db (everyone met), and the generic settler registry (assigned names);
  - places and factions: wiki.db pages with a Fallout 4 location / faction infobox;
  - missions: wiki.db quests.
The name lookup (src/remember/recollect.py) links what the player says to these entities:
"John", "Smith" and "John Smith" are one man, so a search for one finds lines with the others.

The fact tables (episode, episode_party, fact, fact_source, known_by) are created now and
filled from phase 2 on.

Roles decide who gets a memory of their own: companions, pilots and named
NPCs do; generic settlers appear in facts but have none.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import threading
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

SCHEMA_VERSION = 1
SEED_VERSION = 7            # raise to re-seed every install (seeded rows are matched by name, facts kept)
FILE_NAME = "memory_graph.db"
ANY_WORLD = "*"             # entities from game data belong to every save

COMPANIONS = {"Cait", "Codsworth", "Curie", "Paladin Danse", "Deacon", "Dogmeat", "John Hancock", "Hancock",
              "Robert MacCready", "MacCready", "Nick Valentine", "Piper", "Piper Wright", "Preston Garvey", "Strong",
              "X6-88", "Ada", "Porter Gage", "Gage", "Old Longfellow", "Longfellow"}
TITLES = {"pilot", "paladin", "elder", "knight", "doctor", "dr", "mister", "mr", "mrs", "miss", "ms", "old",
          "brother", "sister", "father", "mother", "mama", "papa", "proctor", "scribe", "lancer", "captain",
          "sergeant", "general", "lieutenant", "colonel", "commander", "sheriff", "mayor", "professor", "uncle",
          "aunt", "grandma", "grandpa", "lady", "lord", "sir", "high", "confessor", "initiate", "senior", "junior"}
# single words never used as an alias on their own
NOT_ALIASES = {"the", "of", "and", "settler", "raider", "gunner", "guard", "man", "woman", "boy", "girl", "child",
               "robot", "synth", "ghoul", "doctor", "vault", "house", "city", "station", "farm", "park", "street",
               "building", "store", "shop", "bar", "camp", "fort", "island", "point", "hill", "hills", "lake",
               "river", "bridge", "tower", "office", "school", "church", "hospital", "factory", "mine", "cave",
               "bunker", "plant", "ruins", "outpost", "red", "rocket", "national", "memorial", "old", "new",
               "north", "south", "east", "west", "big", "little", "great", "general", "jr", "sr", "family",
               "children", "church", "sons", "daughters", "united", "american", "boston", "commonwealth", "state",
               "first", "second", "third", "lower", "upper", "central", "abandoned", "ruined"}
PARTICLES = {"of", "the", "de", "van", "von", "la", "le", "du", "da", "di", "del", "and", "on", "in", "at"}


TYPE_WORDS = {"impersonator", "patrol", "guard", "guards", "soldier", "soldiers", "scavenger", "settler", "settlers",
              "trader", "merchant", "conscript", "squire", "raider", "raiders", "gunner", "gunners", "synth", "synths",
              "courser", "brahmin", "member", "members", "resident", "residents", "refugee", "refugees", "patron",
              "worker", "workers", "scientist", "agent", "operative", "initiate", "acolyte", "zealot", "ghoul",
              "mutant", "robot", "turret", "corpse", "victim", "survivor", "drifter", "wanderer", "caravan", "bandit"}


def is_type_name(name: str) -> bool:
    """A kind of person, not a person: "Brotherhood soldier", "Gunner conscript", "John
    Smith Impersonator", "Institute Patrol 1" - a word after the first that is not a particle
    starts lower case, the last word names a kind of person, or a word is a number."""
    words = name.split()
    if len(words) < 2:
        return False
    if any(w[:1].islower() and w.lower() not in PARTICLES for w in words[1:]):
        return True
    return norm(words[-1]) in TYPE_WORDS or any(norm(w).isdigit() for w in words[1:])


def bare_name(name: str) -> str:
    """The name without leading titles: "Paladin Smith" -> "Smith", "Old Jones" -> "Jones"."""
    words = name.split()
    while len(words) > 1 and norm(words[0]) in TITLES:
        words = words[1:]
    return " ".join(words)


def norm(text: str) -> str:
    """Lower case, apostrophes and dots dropped, everything else not a letter or digit a space."""
    t = (text or "").lower().replace("'", "").replace("’", "").replace(".", "")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def path_for(conversations_db_path) -> Path:
    return Path(conversations_db_path).with_name(FILE_NAME)


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS entity (
    id INTEGER PRIMARY KEY,
    world_id TEXT NOT NULL,
    kind TEXT NOT NULL,                -- person, place, mission, faction, item, event, creature
    name TEXT NOT NULL,
    norm TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',     -- people: companion, pilot, named, generic
    has_memory INTEGER NOT NULL DEFAULT 0,
    form_id TEXT, ref_id TEXT,
    description TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,              -- wiki, csv, conversations, registry, conversation
    created_at REAL NOT NULL,
    UNIQUE (world_id, kind, norm)
);
CREATE TABLE IF NOT EXISTS alias (
    entity_id INTEGER NOT NULL REFERENCES entity(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    norm TEXT NOT NULL,
    PRIMARY KEY (entity_id, norm)
);
CREATE INDEX IF NOT EXISTS alias_norm ON alias(norm);
CREATE TABLE IF NOT EXISTS episode (
    id INTEGER PRIMARY KEY,
    world_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL UNIQUE,
    game_day_from REAL, game_day_to REAL,
    location_id INTEGER REFERENCES entity(id),
    started_at REAL, ended_at REAL
);
CREATE TABLE IF NOT EXISTS episode_party (
    episode_id INTEGER NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
    entity_id INTEGER NOT NULL REFERENCES entity(id),
    role TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (episode_id, entity_id)
);
CREATE TABLE IF NOT EXISTS fact (
    id INTEGER PRIMARY KEY,
    world_id TEXT NOT NULL,
    subject_id INTEGER NOT NULL REFERENCES entity(id),
    predicate TEXT NOT NULL,
    object_id INTEGER REFERENCES entity(id),
    value TEXT,
    valid_from_day REAL, valid_to_day REAL,
    recorded_at REAL NOT NULL,
    closed_at REAL, closed_by INTEGER REFERENCES fact(id),
    importance INTEGER NOT NULL DEFAULT 2,
    feeling INTEGER NOT NULL DEFAULT 0,
    confidence REAL NOT NULL DEFAULT 1.0,
    model TEXT
);
CREATE INDEX IF NOT EXISTS fact_subject ON fact(subject_id);
CREATE INDEX IF NOT EXISTS fact_object ON fact(object_id);
CREATE TABLE IF NOT EXISTS fact_source (
    fact_id INTEGER NOT NULL REFERENCES fact(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    message_id INTEGER NOT NULL,
    PRIMARY KEY (fact_id, message_id)
);
CREATE TABLE IF NOT EXISTS known_by (
    fact_id INTEGER NOT NULL REFERENCES fact(id) ON DELETE CASCADE,
    entity_id INTEGER NOT NULL REFERENCES entity(id),
    how TEXT NOT NULL,                 -- witnessed, told, rumour
    since_day REAL,
    PRIMARY KEY (fact_id, entity_id)
);
"""


def person_aliases(name: str) -> set[str]:
    """Full name; the name without a title ("Old Jones" -> "Jones"); first and last
    word of a two- or three-word name when they are real names; the family plural ("Smiths")."""
    words = name.split()
    out = {name}
    bare = bare_name(name).split()
    if bare != words:
        out.add(" ".join(bare))
    if 2 <= len(bare) <= 3:
        first, last = bare[0], bare[-1]
        for w in (first, last):
            if len(norm(w)) >= 3 and norm(w) not in NOT_ALIASES and norm(w) not in TITLES:
                out.add(w)
        if len(norm(last)) >= 3 and norm(last) not in NOT_ALIASES:
            out.add(last + "s")
            out.add("the " + last + "s")
    return out


def is_pilot(name: str) -> bool:
    """FPV names its pilots "Pilot <surname>"; Mantella's generic check reads "Pilot" as a rank."""
    return norm(name).startswith("pilot ") and len(name.split()) == 2


def place_aliases(name: str) -> set[str]:
    """Full name; without a leading "The"; and the first word of a longer name when it is
    distinctive ("Parsons State Insane Asylum" -> "Parsons", "Brotherhood of Steel" ->
    "Brotherhood"); a first word shared with other places or people stays shared, which the
    lookup treats as ambiguous."""
    out = {name}
    rest = name.split(" ", 1)[1] if norm(name).startswith("the ") and " " in name else name
    out.add(rest)
    words = rest.split()
    if len(words) >= 2:
        first = norm(words[0])
        if len(first) >= 4 and first not in NOT_ALIASES and first not in TITLES and not first.isdigit():
            out.add(words[0])
    return out


def unjoin(value: str) -> str:
    """wiki.db runs list values together ("AcadiaThe Institute (formerly)"): a word of four or
    more letters running straight into a capitalised one, or a ")" into one, is a new item.
    Short runs stay ("McKay", "DiMA")."""
    return re.sub(r"(?:(?<=[a-z]{4})|(?<=\)))(?=[A-Z][a-z])", "; ", value or "")


def strip_parenthetical(title: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", title or "").strip()


class MemoryGraph:
    """memory_graph.db: the schema, the game-data seed, and name linking."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)
        self._set_meta("schema_version", str(SCHEMA_VERSION))
        self._aliases: dict[str, set[int]] | None = None     # norm -> entity ids, loaded on first use

    # --- small helpers ---------------------------------------------------------------
    def _set_meta(self, key, value):
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
            self._conn.commit()

    def meta(self, key, default=None):
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def seeded(self) -> bool:
        return self.meta("seed_version") == str(SEED_VERSION)

    def close(self):
        with self._lock:
            self._conn.close()

    # --- writing entities ------------------------------------------------------------
    def add_entity(self, kind: str, name: str, *, world_id: str = ANY_WORLD, role: str = "", has_memory: bool = False,
                   form_id: str | None = None, ref_id: str | None = None, description: str = "", source: str,
                   aliases: set[str] | None = None) -> int | None:
        """The entity's id, made or found (same world, kind and name). A known entity keeps its
        row; a stronger role (companion > pilot > named > generic) and missing ids are filled in."""
        n = norm(name)
        if not n:
            return None
        cur = self._conn.execute("SELECT id, role, form_id, ref_id, description FROM entity WHERE world_id=? AND kind=? AND norm=?",
                                 (world_id, kind, n)).fetchone()
        if cur is None and kind == "person":
            # "Paladin Smith" (csv) and "Smith" (wiki) are one man: same name once the title
            # is off, on either side, and only when exactly one person matches
            nb = norm(bare_name(name))
            rows = self._conn.execute(
                "SELECT id, role, form_id, ref_id, description, name FROM entity WHERE world_id=? AND kind='person' "
                "AND (norm=? OR id IN (SELECT entity_id FROM alias WHERE norm=?))", (world_id, nb, n)).fetchall()
            rows = [r for r in rows if norm(bare_name(r[5])) == nb]
            if not rows and " " not in n:
                # companions go by one of their names: a first name alone or a surname alone
                # stands for the full name
                rows = self._conn.execute(
                    "SELECT id, role, form_id, ref_id, description, name FROM entity WHERE world_id=? AND kind='person' "
                    "AND role='companion' AND (norm LIKE ? OR norm LIKE ?)", (world_id, n + " %", "% " + n)).fetchall()
            if len(rows) == 1:
                cur = rows[0][:5]
        rank = {"": 0, "generic": 1, "named": 2, "pilot": 3, "companion": 4}
        if cur:
            eid, old_role, old_form, old_ref, old_desc = cur
            new_role = role if rank.get(role, 0) > rank.get(old_role, 0) else old_role
            self._conn.execute("UPDATE entity SET role=?, has_memory=MAX(has_memory, ?), form_id=COALESCE(form_id, ?), "
                               "ref_id=COALESCE(ref_id, ?), description=CASE WHEN description='' THEN ? ELSE description END "
                               "WHERE id=?", (new_role, int(has_memory), form_id, ref_id, description, eid))
        else:
            eid = self._conn.execute(
                "INSERT INTO entity(world_id, kind, name, norm, role, has_memory, form_id, ref_id, description, source, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (world_id, kind, name, n, role, int(has_memory), form_id, ref_id, description, source, time.time())).lastrowid
        for a in (aliases or {name}) | {name}:
            an = norm(a)
            if an and (len(an) >= 3 or an == n):
                self._conn.execute("INSERT OR IGNORE INTO alias(entity_id, alias, norm) VALUES (?,?,?)", (eid, a, an))
        return eid

    # --- the seed ----------------------------------------------------------------------
    def seed(self, wiki_db=None, characters_csv=None, conversations_db=None, registry_json=None) -> dict:
        """Fill entities and aliases from game data. Safe to run again: rows are matched by
        world, kind and name. Returns counts per source."""
        counts = {}
        t0 = time.perf_counter()
        with self._lock:
            if wiki_db and Path(wiki_db).exists():
                counts.update(self._seed_wiki(Path(wiki_db)))
            if characters_csv and Path(characters_csv).exists():
                counts["csv people"] = self._seed_csv(Path(characters_csv))
            if conversations_db and Path(conversations_db).exists():
                counts["people met"] = self._seed_met(Path(conversations_db))
            if registry_json and Path(registry_json).exists():
                counts["generic settlers"] = self._seed_registry(Path(registry_json))
            # whoever has no memory of their own (any more) knows no facts
            self._conn.execute("DELETE FROM known_by WHERE entity_id IN (SELECT id FROM entity WHERE has_memory=0)")
            self._conn.commit()
        self._aliases = None
        self._set_meta("seed_version", str(SEED_VERSION))
        self._set_meta("seeded_at", str(time.time()))
        counts["seconds"] = round(time.perf_counter() - t0, 2)
        logger.info(f"Memory graph seeded: {counts}")
        return counts

    def _role_for(self, name: str, wiki_role: str = "") -> tuple[str, bool]:
        if name in COMPANIONS or "companion" in (wiki_role or "").lower():
            return "companion", True
        if is_pilot(name):
            return "pilot", True
        return "named", True

    def _seed_wiki(self, path: Path) -> dict:
        w = sqlite3.connect(str(path))
        n_people = n_missions = n_places = n_factions = 0
        for name, formid, role, location, affiliation in w.execute(
                "SELECT name, formid, role, location, affiliation FROM characters"):
            name = strip_parenthetical(name)
            if not name:
                continue
            desc = "; ".join(unjoin(x) for x in (affiliation, location) if x)[:200]
            if is_type_name(name):
                r, mem, al = "generic", False, {name}
            else:
                r, mem = self._role_for(name, role)
                al = person_aliases(name)
            if self.add_entity("person", name, role=r, has_memory=mem, form_id=formid or None, description=desc,
                               source="wiki", aliases=al):
                n_people += 1
        for title, location in w.execute("SELECT title, location FROM quests"):
            title = strip_parenthetical(title)
            if title and self.add_entity("mission", title, description=(location or "")[:200], source="wiki"):
                n_missions += 1
        for title, content in w.execute(
                "SELECT title, wiki_content FROM pages WHERE wiki_content LIKE '%{{Infobox location%' "
                "OR wiki_content LIKE '%{{Infobox faction%'"):
            head = (content or "")[:1500]
            games = re.search(r"\|\s*games\s*=([^\n|]*)", head)
            if not games or "FO4" not in games.group(1):
                continue
            name = strip_parenthetical(title)
            if not name or ":" in title:
                continue
            if "{{Infobox faction" in head:
                if self.add_entity("faction", name, source="wiki", aliases=place_aliases(name)):
                    n_factions += 1
            else:
                part = re.search(r"\|\s*part of\s*=\s*\[\[([^\]|]+)", head)
                if self.add_entity("place", name, source="wiki", aliases=place_aliases(name),
                                   description=(f"part of {strip_parenthetical(part.group(1))}" if part else "")):
                    n_places += 1
        w.close()
        return {"wiki people": n_people, "missions": n_missions, "places": n_places, "factions": n_factions}

    def _seed_csv(self, path: Path) -> int:
        n = 0
        with open(path, encoding="utf-8", errors="replace", newline="") as f:
            for row in csv.DictReader(f):
                name = (row.get("name") or "").strip()
                if not name:
                    continue
                from src.generic_npc_registry import is_generic_name
                generic = is_generic_name(name) or is_type_name(name)
                r, mem = ("generic", False) if generic else self._role_for(name)
                if self.add_entity("person", name, role=r, has_memory=mem, form_id=(row.get("base_id") or None),
                                   ref_id=(row.get("ref_id") or None), source="csv",
                                   aliases=person_aliases(name) if not generic else {name}):
                    n += 1
        return n

    def _seed_met(self, path: Path) -> int:
        c = sqlite3.connect(str(path))
        n = 0
        try:
            rows = c.execute("SELECT npc_name, npc_ref_id, faction FROM characters").fetchall()
        except sqlite3.Error:
            rows = []
        try:
            # anyone with lines of their own: mod characters (FPV's pilots) are in no game list
            rows += c.execute("SELECT npc_name, MAX(npc_ref_id), NULL FROM messages GROUP BY npc_name "
                              "HAVING COUNT(*) >= 5").fetchall()
        except sqlite3.Error:
            pass
        c.close()
        from src.generic_npc_registry import is_generic_name
        for name, ref, faction in rows:
            name = (name or "").strip()
            if not name or ((is_generic_name(name) or is_type_name(name)) and not is_pilot(name)):
                continue
            r, mem = ("companion", True) if (faction or "").lower() == "companion" else self._role_for(name)
            if self.add_entity("person", name, role=r, has_memory=mem, ref_id=ref or None, source="conversations",
                               aliases=person_aliases(name)):
                n += 1
        return n

    def _seed_registry(self, path: Path) -> int:
        """Generic settlers by the names Mantella gave them: in facts later, no memory of their own."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return 0
        entries = data.get("entries", data) if isinstance(data, dict) else {}
        n = 0
        for ref, e in (entries.items() if isinstance(entries, dict) else []):
            name = ((e.get("assigned_name") if isinstance(e, dict) else None) or "").strip()
            if not name:
                continue
            if is_pilot(name):              # the vertibird pilots are registered as generic NPCs
                ok = self.add_entity("person", name, role="pilot", has_memory=True, ref_id=str(ref),
                                     source="registry", aliases=person_aliases(name))
            else:
                ok = self.add_entity("person", name, role="generic", has_memory=False, ref_id=str(ref),
                                     source="registry", aliases={name})
                # a settler Mantella named is generic, whatever else listed them: someone with
                # lines of their own was seeded as a named NPC first (and was then taken for a
                # witness)
                if ok:
                    self._conn.execute("UPDATE entity SET role='generic', has_memory=0 WHERE id=? AND role='named'", (ok,))
            if ok:
                n += 1
        return n

    # --- reading ----------------------------------------------------------------------
    def _alias_map(self) -> dict[str, set[int]]:
        m = self._aliases          # read once (a writer could set it to None between)
        if m is None:
            with self._lock:
                return self._alias_map_unlocked()
        return m

    def _alias_map_unlocked(self) -> dict[str, set[int]]:
        """The same, for a caller that holds the lock already (the fact writer)."""
        if self._aliases is None:
            m: dict[str, set[int]] = {}
            for eid, n in self._conn.execute("SELECT entity_id, norm FROM alias"):
                m.setdefault(n, set()).add(eid)
            self._aliases = m
        return self._aliases

    def entities_for(self, term: str) -> list[dict]:
        """Every entity a name can mean: the whole term, else its last word, else its first."""
        m = self._alias_map()
        n = norm(term)
        ids = m.get(n)
        if not ids and " " in n:
            ids = m.get(n.split()[-1]) or m.get(n.split()[0])
        return [self.entity(i) for i in sorted(ids or ())]

    def entity(self, eid: int) -> dict:
        with self._lock:
            row = self._conn.execute("SELECT id, kind, name, role, has_memory, description FROM entity WHERE id=?",
                                     (eid,)).fetchone()
        return {"id": row[0], "kind": row[1], "name": row[2], "role": row[3], "has_memory": bool(row[4]),
                "description": row[5]} if row else {}

    def names_of(self, eid: int, only_own: bool = True) -> list[str]:
        """The names an entity goes by, longest first. only_own: leave out names shared with
        another entity (a family name several people share)."""
        m = self._alias_map()
        out = []
        with self._lock:
            rows = self._conn.execute("SELECT alias, norm FROM alias WHERE entity_id=?", (eid,)).fetchall()
        for alias, n in rows:
            if not only_own or m.get(n, set()) == {eid}:
                out.append(alias)
        return sorted(set(out), key=lambda a: (-len(a), a))


_graph: MemoryGraph | None = None
_graph_lock = threading.Lock()
_seeding = threading.Lock()          # one seed at a time (open_graph)


def open_graph(conversations_db_path, *, seed_in_background: bool = True) -> MemoryGraph | None:
    """The process's graph beside this conversations.db, made on first use; seeded from game
    data in a background thread when it never was (the lookup works without it meanwhile)."""
    global _graph
    with _graph_lock:
        if _graph is not None:
            return _graph
        try:
            _graph = MemoryGraph(path_for(conversations_db_path))
        except Exception as e:
            logger.warning(f"Memory graph could not be opened: {e}")
            return None
        g = _graph
    if not g.seeded():
        # one seed at a time: every call while unseeded started another
        if not _seeding.acquire(blocking=False):
            return g

        def run():
            try:
                g.seed(**default_sources(conversations_db_path))
            except Exception as e:
                logger.warning(f"Memory graph seed failed: {e}")
            finally:
                _seeding.release()
        if seed_in_background:
            threading.Thread(target=run, daemon=True, name="memory-graph-seed").start()
        else:
            run()
    return g


def default_sources(conversations_db_path) -> dict:
    """Where the game data lives on this install."""
    root = Path(utils.resolve_path())
    conv = Path(conversations_db_path)
    save_folder = conv.parents[3] if len(conv.parents) > 3 else conv.parent       # Documents/My Games/Mantella
    return {"wiki_db": root / "data" / "Fallout4" / "wiki.db",
            "characters_csv": root / "data" / "Fallout4" / "fallout4_characters.csv",
            "conversations_db": conv,
            "registry_json": save_folder / "generic_npc_registry.json"}
