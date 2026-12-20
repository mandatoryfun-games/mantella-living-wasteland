"""The companion memory graph, phase 2: facts written after conversations.

Conversations that ended are batched (about 5k tokens of lines, or whatever is waiting once
the oldest has waited six hours - the session before) and sent to the "memory" model of
data/model_table.json (in a phase 0 comparison: Llama ~70% true, Sonnet ~85-90%, Opus ~90%). Every fact must cite the ids of the lines that state it; a fact whose
lines do not name its subject and object is dropped. Kept facts go into memory_graph.db with
their source lines, the game day, and who knew them: everyone with a memory of their own who
took part in that conversation ("witnessed").

No "memory" entry in the model table = nothing is extracted. Conversations that ended before
phase 2 first ran are left for the history rebuild (phase 4). At most MAX_CALLS_PER_DAY model
calls a day, so a fault can never run up a bill.
"""
from __future__ import annotations

import datetime
import json
import re
import threading
import time

import src.utils as utils

logger = utils.get_logger()

BATCH_CHARS = 20000                 # ~5k tokens of lines per call
STALE_SECONDS = 6 * 3600            # a batch smaller than that goes once its oldest has waited this long
MAX_CALLS_PER_DAY = 60
MAX_CALLS_PER_RUN = 6
LINE_CHARS = 400
# Conversations held through Mantella (source NULL) and the game's own dialogue the subtitle feed
# records (src/subtitle_feed.py): the dialogue trees and quest talk, which hold most of the story
SOURCES_SQL = "(source IS NULL OR source = 'vanilla_capture')"


def graph_mode(config) -> str:
    """config.ini's memory_graph: "off", "write" or "use" (write and use). Anything unknown, or
    no setting at all, is off - nobody pays for it without choosing it."""
    value = str(getattr(config, "memory_graph", "") or "").strip().lower()
    return {"write only": "write", "write and use": "use"}.get(value, "off")


UNREADABLE_TRIES = 3          # runs an unreadable batch is tried before it is given up


class RequestFailed(Exception):
    """The model could not be reached (no answer at all): the batch stays waiting."""
REASONING_MODELS = ("anthropic/claude-opus-5", "anthropic/claude-sonnet-5")   # refuse reasoning off

GROUP_REPLY = re.compile(r"^[A-Z][\w.' -]{1,40}: ")

PREDICATES = ["met", "travelled_with", "helped", "worked_for", "hired", "fought", "killed", "saved",
              "gave", "received", "promised", "asked", "told_about", "visited", "lives_at", "works_at",
              "member_of", "leads", "related_to", "feels_about", "finished_mission", "started_mission",
              "found", "lost", "is", "other"]
SINGLE_ANSWER = {"lives_at", "works_at", "leads"}      # a new one closes the old one
TYPES = ["person", "place", "mission", "faction", "item", "event", "creature"]

PROMPT = """You extract long-term memory facts from conversation transcripts set in Fallout 4.
The player is {player}. Each conversation says who took part; the facts become the memories of
the people who were there.

Read the numbered lines and return ONLY a JSON object, no prose, in this shape:
{{
  "entities": [{{"name": "...", "type": "{types}", "aliases": ["..."], "description": "one short clause"}}],
  "facts": [{{"subject": "entity name", "predicate": "{preds}", "object": "entity name or null",
             "value": "short text when there is no object entity, else null",
             "importance": 1-5, "feeling": -2..2, "when": "now|before", "lines": [line ids as integers]}}]
}}

Rules:
- Keep what someone would still remember months later: people met for the first time, jobs
  (missions) taken, done or failed, who did what for whom, discoveries, deaths, promises,
  betrayals, where someone lives or works when a line SAYS so, and what the speakers feel about a
  person, place or faction.
- Leave out: clothes, armour and gear being worn or swapped; ordinary travel and vertibird trips;
  resting, staying the night, the weather, the radio; greetings ("Hey Cait" is not meeting her);
  combat with nameless enemies unless it mattered to a job; anything only planned or imagined.
- Use ONLY these predicates: {preds}. If none fits, use "other" and say it in "value".
- "met" is only for a first meeting. "lives_at" / "member_of" only when a line states it, never
  because someone is standing somewhere or wearing a faction's gear.
- One fact per thing that happened: no repeats of the same subject, predicate and object.
- Every fact MUST list the ids of the lines that state it. If no line states it, leave it out.
- Use full names when the lines give them ("Jack Cabot", not "Jack"); put short forms and
  misheard spellings ("Imogen" for "Emogene") in aliases of the same entity.
- "{player}" is the player; "you" in an NPC's lines usually means {player}.
- "when": "now" if it happens, or is first found out, in this conversation; "before" if the lines
  recall or retell something that happened earlier ("remember when...", "you got your revenge").
- importance: 5 = life-changing (a death, a betrayal, joining a faction), 1 = trivial.
- feeling: how the speaker feels about it, -2 (hates) to 2 (loves), 0 if neutral or unknown.
- At most 15 facts per transcript; prefer the important ones. Most everyday conversations hold
  nothing worth keeping: an empty "facts" list is a good answer. Return valid JSON only.
"""
# Everyday relations kept only when they mattered: otherwise every "visited <place>" and
# "asked <pilot> to fly" from ordinary play is logged
LOW_VALUE = {"visited", "travelled_with", "asked", "told_about"}
MIN_IMPORTANCE_LOW_VALUE = 3


# A conversation the player took no part in (settlers talking among themselves) knows them only by these. They
# are the playthrough's own player all the same: one person in the graph, under the name the player chose and
# with the player's ids in the game.
PLACEHOLDER_PLAYERS = ("the player", "player")
PLAYER_FORM_ID, PLAYER_REF_ID = "00000007", "000014"


def is_placeholder_player(name) -> bool:
    return " ".join(str(name or "").lower().split()) in PLACEHOLDER_PLAYERS


def fold_placeholder_player(graph, world_id: str, player_id: int) -> int:
    """Whatever the graph holds about "the player" of this playthrough becomes the named player's: facts about
    them, the conversations they were in, what they know. The placeholder goes. How many were folded in.
    Called with the graph lock held; the caller commits."""
    from src.remember.graph import norm
    c = graph._conn
    marks = ",".join("?" for _ in PLACEHOLDER_PLAYERS)
    old_ids = [row[0] for row in c.execute(
        f"SELECT id FROM entity WHERE world_id=? AND kind='person' AND norm IN ({marks}) AND id<>?",
        (world_id, *[norm(p) for p in PLACEHOLDER_PLAYERS], player_id)).fetchall()]
    for old in old_ids:
        c.execute("UPDATE fact SET subject_id=? WHERE subject_id=?", (player_id, old))
        c.execute("UPDATE fact SET object_id=? WHERE object_id=?", (player_id, old))
        # a row both of them have (the same conversation, the same fact known) is kept once
        for table in ("episode_party", "known_by", "alias"):
            c.execute(f"UPDATE OR IGNORE {table} SET entity_id=? WHERE entity_id=?", (player_id, old))
            c.execute(f"DELETE FROM {table} WHERE entity_id=?", (old,))
        c.execute("DELETE FROM entity WHERE id=?", (old,))
        graph._aliases = None           # the names were read into memory: they name the one who is gone
        logger.log(23, f"Memory graph: \"the player\" of this playthrough is the player themselves now (entity {player_id})")
    return len(old_ids)


def words(name: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z'\-]+", name or "") if len(w) >= 3]


def parse_json(text: str):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("no JSON object in the reply")
    return json.loads(text[i:j + 1])


def check(fact: dict, by_id: dict[int, str], party_names: set[str], entities: list[dict], player: str) -> str:
    """"" when the fact stands on its cited lines, else why not."""
    lines = fact.get("lines") or []
    if not isinstance(lines, (list, tuple)):
        lines = [lines]          # "lines": 12 raised TypeError mid-batch
    cited = [by_id[l] for l in lines if isinstance(l, int) and l in by_id]
    if not lines:
        return "cites no line"
    if not cited:
        return f"cites lines not in this batch: {lines}"
    if fact.get("predicate") not in PREDICATES:
        return f"predicate not in the list: {fact.get('predicate')}"
    aliases = {str(e.get("name", "")).lower(): [e.get("name", "")] + list(e.get("aliases") or []) for e in entities}
    blob = " ".join(cited).lower()
    present = {n.lower() for n in party_names} | {player.lower(), "player", "the player", "you"}

    def named(name):
        if not name:
            return True
        if str(name).lower() in present:
            return True
        forms = aliases.get(str(name).lower(), [name])
        return any(w in blob for f in forms for w in words(str(f)))

    missing = [n for n in (fact.get("subject"), fact.get("object")) if not named(n)]
    return f"not named in the cited lines: {missing}" if missing else ""


def unsupported_names(value: str, cited: list[str], keep: set[str], person_words: set[str] | None = None,
                      known_names: set[str] | None = None) -> list[str]:
    """People named in a fact's free-text detail whom its cited lines never mention. The check
    above covers subject and object only; "killed X (revenge for his son Y)" passed although
    the cited lines only said "your son" and named nobody.
    Only PEOPLE are held to the lines: places, missions and factions the game knows ("got her
    out of the Combat Zone", "at Charles View Amphitheater") are correct knowledge the lines
    need not spell out - the first version of this check would have stripped 168 such details.
    person_words: one-word names of people in the graph; known_names: multi-word names of
    places, missions and factions (lower case). Without person_words every capitalised word
    is checked. keep: names allowed anyway (subject, object, the people present)."""
    if not value:
        return []
    blob = " ".join(cited).lower()
    allowed = {w for n in keep for w in words(str(n))}
    text = value
    low = " ".join(re.sub(r"[^a-z0-9']+", " ", value.lower()).split())
    for name in known_names or ():
        if name in low:                         # "Combat Zone", "Red Rocket": masked out
            text = re.sub(re.escape(name), " ", text, flags=re.IGNORECASE)
    out = []
    for i, w in enumerate(re.findall(r"[A-Za-z][A-Za-z'\-]+", text)):
        lw = w.lower()
        if lw.endswith("'s"):
            lw = lw[:-2]
        if not w[0].isupper() or len(lw) < 3 or i == 0:
            continue
        if lw in allowed or lw in blob:
            continue
        if person_words is not None and lw not in person_words:
            continue                            # not a person's name: not held to the lines
        out.append(w)
    return out


def name_sets(graph) -> tuple[set[str], set[str]]:
    """(one-word names of people, multi-word names of places / missions / factions), lower case."""
    with graph._lock:
        people = {r[0] for r in graph._conn.execute(
            "SELECT a.norm FROM alias a JOIN entity e ON e.id=a.entity_id WHERE e.kind='person' AND a.norm NOT LIKE '% %'")}
        others = {r[0] for r in graph._conn.execute(
            "SELECT a.norm FROM alias a JOIN entity e ON e.id=a.entity_id WHERE e.kind!='person' AND a.norm LIKE '% %'")}
    return people, others


class GraphWriter:
    """Batches ended conversations into memory_graph.db facts."""

    _run_lock = threading.Lock()        # one extraction at a time per process

    def __init__(self, conversation_db, graph, client, config):
        self.db = conversation_db
        self.graph = graph
        self.client = client
        self.config = config

    # --- what is waiting ---------------------------------------------------------------
    def _watermark(self, world_id: str) -> float:
        key = f"extract_after:{world_id}"
        value = self.graph.meta(key)
        if value is None:
            # phase 2 starts here: earlier conversations are the history rebuild's (phase 4)
            value = str(time.time())
            self.graph._set_meta(key, value)
        return float(value)

    def pending(self, world_id: str) -> list[dict]:
        """Ended conversations after the watermark that have no episode yet, oldest first."""
        after = self._watermark(world_id)
        with self.graph._lock:
            done = {r[0] for r in self.graph._conn.execute("SELECT conversation_id FROM episode WHERE world_id=?",
                                                           (world_id,))}
        rows = self.db.conn.execute(
            "SELECT id, game_days, started_at, ended_at FROM conversations WHERE world_id=? AND ended_at IS NOT NULL "
            f"AND ended_at > ? AND {SOURCES_SQL} ORDER BY ended_at", (world_id, after)).fetchall()
        out = []
        for cid, days, started, ended in rows:
            if cid in done:
                continue
            conv = self._conversation(cid, world_id)
            conv.update(day=days if isinstance(days, (int, float)) and days > 1 else None, started=started, ended=ended)
            out.append(conv)
        return out

    def _conversation(self, cid: str, world_id: str) -> dict:
        rows = self.db.conn.execute(
            "SELECT id, npc_name, role, content FROM messages WHERE conversation_id=? AND world_id=? "
            "AND COALESCE(is_system_generated,0)=0 AND content NOT LIKE '[SYSTEM%' ORDER BY created_at, id",
            (cid, world_id)).fetchall()
        lines, seen, party = [], set(), set()
        for mid, who, role, content in rows:
            text = " ".join(str(content).split())
            if not text or (role, text) in seen:
                continue
            seen.add((role, text))
            if len(text) > LINE_CHARS:
                text = text[:LINE_CHARS] + "..."
            if role == "user":
                lines.append((mid, "{player}: " + text))
            elif GROUP_REPLY.match(text):
                # a group reply: saved once, every speaker's line after "Name: "
                from src.remember.recollect import _SPEAKER
                parts = _SPEAKER.split(text)
                party.update(parts[i] for i in range(1, len(parts) - 1, 2))
                lines.append((mid, text))
            else:
                party.add(who)
                lines.append((mid, f"{who}: {text}"))
        return {"id": cid, "lines": lines, "party": sorted(p for p in party if p),
                "chars": sum(len(t) + 12 for _, t in lines)}

    # --- the run ------------------------------------------------------------------------
    def player_of(self, world_id: str, player: str) -> str:
        """The player's own name in this playthrough. A conversation they were not in passes "the player": the
        playthrough's register (src/worlds.py) has the name they chose, once the game has sent it."""
        if not is_placeholder_player(player):
            return player
        try:
            from src import worlds
            for world, info in worlds.played(self.config.save_folder):
                if world == world_id and (info or {}).get("player"):
                    return str(info["player"])
        except Exception as e:
            logger.debug(f"Memory graph: the player's name was not looked up: {e}")
        return player

    def maybe_extract(self, world_id: str, player: str, now: float | None = None) -> int:
        """Extract what is waiting when a batch is due. Returns facts written."""
        if not self._run_lock.acquire(blocking=False):
            return 0
        player = self.player_of(world_id, player)
        try:
            from src import model_table
            model, _params = model_table.for_task("memory", None, client=self.client)
            if not model:
                return 0                                        # no "memory" entry: switched off
            now = now if now is not None else time.time()
            waiting = [c for c in self.pending(world_id) if c["lines"]]
            if not waiting:
                return 0
            total = sum(c["chars"] for c in waiting)
            oldest = min(c["ended"] or now for c in waiting)
            if total < BATCH_CHARS and now - oldest < STALE_SECONDS:
                return 0
            written, calls = 0, 0
            while waiting and calls < MAX_CALLS_PER_RUN:
                if not self._spend_one_call(now):
                    logger.warning(f"Memory graph: {MAX_CALLS_PER_DAY} extraction calls today - the rest waits for tomorrow")
                    break
                batch, size = [], 0
                while waiting and (not batch or size + waiting[0]["chars"] <= BATCH_CHARS):
                    size += waiting[0]["chars"]
                    batch.append(waiting.pop(0))
                try:
                    written += self.extract(world_id, player, batch, model)
                except RequestFailed as e:
                    logger.warning(f"Memory graph: {e} - the batch waits for the next run")
                    break
                calls += 1
            return written
        except Exception as e:
            logger.warning(f"Memory graph extraction failed: {e}")
            return 0
        finally:
            self._run_lock.release()

    def _spend_one_call(self, now: float) -> bool:
        key = "calls_on:" + datetime.date.fromtimestamp(now).isoformat()
        used = int(self.graph.meta(key, "0"))
        if used >= MAX_CALLS_PER_DAY:
            return False
        self.graph._set_meta(key, str(used + 1))
        return True

    def transcript(self, batch: list[dict], player: str) -> str:
        parts = []
        for c in batch:
            day = f"game day {c['day']:.0f}" if c.get("day") else "game day unknown"
            who = ", ".join([player] + [p for p in c["party"] if p != player])
            parts.append(f"--- conversation ({day}; present: {who}) ---")
            parts.extend(f"[{mid}] {text.replace('{player}', player)}" for mid, text in c["lines"])
        return "\n".join(parts)

    def _request_overrides(self, model: str) -> dict:
        over = {"max_tokens": 3000, "temperature": 0.1, "stop": [], "response_format": {"type": "json_object"}}
        if model.startswith(REASONING_MODELS):
            # config.ini turns reasoning off for dialogue speed; Sonnet / Opus 5.x refuse that
            base = dict((getattr(self.client, "_request_params", None) or {}).get("extra_body") or {})
            base["reasoning"] = {"effort": "low"}
            over.update(extra_body=base, max_tokens=12000)
        return over

    def extract(self, world_id: str, player: str, batch: list[dict], model: str) -> int:
        """One model call for a batch; the facts that stand on their lines are written. Every
        conversation of the batch gets its episode row either way, so none is sent twice."""
        from src.llm.message_thread import message_thread
        from src.llm.messages import UserMessage
        t0 = time.perf_counter()
        prompt = PROMPT.format(player=player, types="|".join(TYPES), preds="|".join(PREDICATES))
        cfg = self.config
        data = None
        answered = False
        for attempt in (1, 2):
            thread = message_thread(cfg, prompt)
            thread.add_message(UserMessage(cfg, self.transcript(batch, player)))
            from src import model_table
            api, key_file = model_table.api_for("memory")
            if not api:
                # an entry without its own server runs on the main service, as the table says - this
                # client is the summary one, and a local summary server got the memory model's calls.
                # With the main service's key: the summary client's own key file is the local server's
                api = getattr(cfg, "llm_api", None)
                key_file = key_file or model_table.api_for("dialogue")[1] or getattr(cfg, "secret_key_file", None)
            routed = {"api_override": api, "key_file_override": key_file} if api else {}
            with self.client.override_params(**self._request_overrides(model)):
                reply = self.client.request_call(thread, model_override=model, **routed)
            answered = answered or reply is not None
            try:
                data = parse_json(reply)
                break
            except Exception as e:
                logger.warning(f"Memory graph: reply was not JSON (try {attempt}): {e}")
        if not answered:
            # no answer at all (no connection, no credit): nothing is marked done
            raise RequestFailed(f"no answer from {model}")
        if not isinstance(data, dict):
            # answered but never readable JSON (a reply cut off at max_tokens):
            # marking the batch done at once lost its facts for good. Tried again on later runs,
            # UNREADABLE_TRIES in all, then given up as before - a batch the model always fails
            # on must not cost a call every run.
            # counted in the graph itself: a writer is made per extraction run (and per server
            # start), and a count kept on it never got past one - the batch blocked every later one
            key = f"unreadable:{world_id}:{batch[0]['id'] if batch else ''}"
            try:
                tries = int(self.graph.meta(key, "0") or 0) + 1
            except (TypeError, ValueError):
                tries = 1
            self.graph._set_meta(key, str(tries))
            if tries < UNREADABLE_TRIES:
                raise RequestFailed(f"no readable reply from {model} (run {tries} of {UNREADABLE_TRIES})")
            logger.warning(f"Memory graph: no readable reply for this batch in {tries} runs - given up")
            self._write_episodes(world_id, player, batch)
            return 0
        episodes = self._write_episodes(world_id, player, batch)
        by_id = {mid: text.replace("{player}", player) for c in batch for mid, text in c["lines"]}
        conv_of = {mid: c for c in batch for mid, _ in c["lines"]}
        entities = [e for e in data.get("entities", []) if isinstance(e, dict)]
        kept = dropped = 0
        seen = set()
        names = None
        for f in data.get("facts", []):
            if not isinstance(f, dict):
                continue
            key = (str(f.get("subject")).lower(), str(f.get("predicate")), str(f.get("object") or f.get("value")).lower())
            if key in seen:
                continue
            seen.add(key)
            cited = [l for l in f.get("lines") or [] if isinstance(l, int) and l in by_id]
            conv = conv_of[cited[0]] if cited else None
            reason = check(f, by_id, set(conv["party"]) if conv else set(), entities, player)
            if not reason and f.get("predicate") in LOW_VALUE and not (
                    isinstance(f.get("importance"), int) and f["importance"] >= MIN_IMPORTANCE_LOW_VALUE):
                reason = "an everyday fact of low importance"
            if reason:
                dropped += 1
                logger.debug(f"Memory graph: fact dropped ({reason}): {f}")
                continue
            if names is None:
                names = name_sets(self.graph)
            # held to the whole batch the model read: a person named in the detail must be named
            # somewhere in it ("Thomas" was nowhere; "Kasumi" in Kenji's plea was)
            bad = unsupported_names(str(f.get("value") or ""), list(by_id.values()),
                                    {str(f.get("subject") or ""), str(f.get("object") or ""), player} | set(conv["party"]),
                                    person_words=names[0], known_names=names[1])
            if bad:
                if f.get("predicate") == "other" and not f.get("object"):
                    dropped += 1                    # the detail is the whole fact
                    logger.debug(f"Memory graph: fact dropped (names not in its lines: {bad}): {f}")
                    continue
                logger.debug(f"Memory graph: detail removed (names not in its lines: {bad}): {f.get('value')}")
                f = dict(f, value=None)
            self._write_fact(world_id, player, f, entities, conv, episodes[conv["id"]], cited, model)
            kept += 1
        logger.info(f"Memory graph: {len(batch)} conversation(s) -> {kept} fact(s) kept, {dropped} dropped "
                    f"({time.perf_counter() - t0:.1f} s, {model})")
        return kept

    # --- writing ------------------------------------------------------------------------
    def _write_episodes(self, world_id: str, player: str, batch: list[dict]) -> dict[str, tuple[int, list[int]]]:
        """conversation id -> (episode id, entity ids of the people with a memory who were there)."""
        out = {}
        g = self.graph
        with g._lock:
            for c in batch:
                cur = g._conn.execute("INSERT OR IGNORE INTO episode(world_id, conversation_id, game_day_from, "
                                      "game_day_to, started_at, ended_at) VALUES (?,?,?,?,?,?)",
                                      (world_id, c["id"], c.get("day"), c.get("day"), c.get("started"), c.get("ended")))
                # lastrowid is not 0 when the row was ignored - it is whatever
                # this connection inserted last (an alias, an entity): only trusted on an insert
                eid = cur.lastrowid if cur.rowcount == 1 else g._conn.execute(
                    "SELECT id FROM episode WHERE conversation_id=?", (c["id"],)).fetchone()[0]
                witnesses = []
                for name in c["party"]:
                    pid = self._resolve(world_id, name, "person", party=set(c["party"]), create_role="named")
                    if pid is None:
                        continue
                    g._conn.execute("INSERT OR IGNORE INTO episode_party(episode_id, entity_id, role) VALUES (?,?,?)",
                                    (eid, pid, "npc"))
                    row = g._conn.execute("SELECT has_memory FROM entity WHERE id=?", (pid,)).fetchone()
                    if row and row[0]:
                        witnesses.append(pid)
                pl = self._player(world_id, player)
                g._conn.execute("INSERT OR IGNORE INTO episode_party(episode_id, entity_id, role) VALUES (?,?,?)",
                                (eid, pl, "player"))
                out[c["id"]] = (eid, witnesses)
            g._conn.commit()
        return out

    def _player(self, world_id: str, player: str) -> int:
        """The player of this playthrough in the graph. Under their own name they carry the player's ids, and
        anything filed under "the player" before the name was known is theirs."""
        if is_placeholder_player(player):
            return self.graph.add_entity("person", player, world_id=world_id, role="", has_memory=False,
                                         source="conversation", aliases={player})
        player_id = self.graph.add_entity("person", player, world_id=world_id, role="", has_memory=False,
                                          form_id=PLAYER_FORM_ID, ref_id=PLAYER_REF_ID, source="conversation",
                                          aliases={player})
        fold_placeholder_player(self.graph, world_id, player_id)
        return player_id

    def _resolve(self, world_id: str, name: str, kind: str, party: set[str], create_role: str = "",
                 description: str = "", aliases: set[str] | None = None) -> int | None:
        """The entity a name in a fact means. Exactly one match: that one. Several: one taking
        part in the conversation, else one whose full name it is, else the one with a memory.
        None: a new entity in this world. Called with the graph lock held."""
        if not name or not str(name).strip():
            return None
        name = str(name).strip()
        from src.remember.graph import norm
        m = self.graph._alias_map_unlocked()
        n = norm(name)
        ids = set(m.get(n, set()))
        cands = []
        for i in ids:
            row = self.graph._conn.execute("SELECT id, kind, name, norm, has_memory, world_id FROM entity WHERE id=?",
                                           (i,)).fetchone()
            if row and row[5] in ("*", world_id):
                cands.append(row)
        same_kind = [r for r in cands if r[1] == kind] or cands
        if len(same_kind) == 1:
            return same_kind[0][0]
        if len(same_kind) > 1:
            party_n = {norm(p) for p in party}
            for pick in ([r for r in same_kind if r[3] in party_n], [r for r in same_kind if r[3] == n],
                         [r for r in same_kind if r[4]]):
                if len(pick) == 1:
                    return pick[0][0]
            logger.debug(f"Memory graph: '{name}' could be {[r[2] for r in same_kind]} - took {same_kind[0][2]}")
            return sorted(same_kind)[0][0]
        eid = self.graph.add_entity(kind if kind in TYPES else "person", name, world_id=world_id,
                                    role=create_role if kind == "person" else "", has_memory=False,
                                    description=description[:200], source="conversation",
                                    aliases=(aliases or set()) | {name})
        self.graph._aliases = None
        return eid

    def _write_fact(self, world_id, player, f, entities, conv, episode, cited, model):
        g = self.graph
        ep_id, witnesses = episode
        types = {str(e.get("name", "")).lower(): e for e in entities}

        def entity_for(name):
            if not name:
                return None
            if str(name).lower() in (player.lower(), "player", "the player", "you"):
                return self._player(world_id, player)
            e = types.get(str(name).lower(), {})
            return self._resolve(world_id, name, str(e.get("type") or "person"), set(conv["party"]),
                                 create_role="named", description=str(e.get("description") or ""),
                                 aliases={str(a) for a in (e.get("aliases") or []) if isinstance(a, str)})

        with g._lock:
            subj = entity_for(f.get("subject"))
            obj = entity_for(f.get("object")) if f.get("object") else None
            if subj is None:
                return
            day = conv.get("day")
            # a retelling is not the event: "you got your revenge" said hundreds of days later
            # was filed as the killing happening on that later day
            before = str(f.get("when") or "now").lower() == "before"
            how = "told" if before else "witnessed"
            imp = f.get("importance") if isinstance(f.get("importance"), int) else 2
            feel = f.get("feeling") if isinstance(f.get("feeling"), int) else 0
            value = str(f.get("value"))[:300] if f.get("value") else None
            same = g._conn.execute(
                "SELECT id FROM fact WHERE world_id=? AND subject_id=? AND predicate=? AND object_id IS ? "
                "AND (object_id IS NOT NULL OR lower(value) IS lower(?)) AND closed_at IS NULL ORDER BY id LIMIT 1",
                (world_id, subj, f["predicate"], obj, value)).fetchone()
            if same:
                # known already: this conversation adds its lines and its listeners, no new fact
                fid = same[0]
                g._conn.execute("UPDATE fact SET importance=MAX(importance, ?) WHERE id=?", (max(1, min(5, imp)), fid))
                for mid in cited:
                    g._conn.execute("INSERT OR IGNORE INTO fact_source(fact_id, conversation_id, message_id) VALUES (?,?,?)",
                                    (fid, conv["id"], mid))
                for w in witnesses:
                    g._conn.execute("INSERT OR IGNORE INTO known_by(fact_id, entity_id, how, since_day) VALUES (?,?,?,?)",
                                    (fid, w, how, day))
                g._conn.commit()
                return
            fid = g._conn.execute(
                "INSERT INTO fact(world_id, subject_id, predicate, object_id, value, valid_from_day, recorded_at, "
                "importance, feeling, model) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (world_id, subj, f["predicate"], obj, value, None if before else day, time.time(),
                 max(1, min(5, imp)), max(-2, min(2, feel)), model)).lastrowid
            for mid in cited:
                g._conn.execute("INSERT OR IGNORE INTO fact_source(fact_id, conversation_id, message_id) VALUES (?,?,?)",
                                (fid, conv["id"], mid))
            for w in witnesses:
                g._conn.execute("INSERT OR IGNORE INTO known_by(fact_id, entity_id, how, since_day) VALUES (?,?,?,?)",
                                (fid, w, how, day))
            if f["predicate"] in SINGLE_ANSWER and obj is not None and not before:
                # "X is at <new place> now": the old place gets an end day, it is not deleted
                g._conn.execute(
                    "UPDATE fact SET valid_to_day=?, closed_at=?, closed_by=? WHERE world_id=? AND subject_id=? "
                    "AND predicate=? AND object_id IS NOT ? AND closed_at IS NULL AND id != ?",
                    (day, time.time(), fid, world_id, subj, f["predicate"], obj, fid))
            g._conn.commit()

