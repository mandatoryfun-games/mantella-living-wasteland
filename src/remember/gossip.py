"""Gossip from the memory graph: the player's real deeds travel by word of mouth.

Two ways gossip travels:
  1. Word has reached them - a settler or named NPC the player talks to (not a companion:
     companions have their own memories) may have heard ONE recent deed of the player's.
     At most once per NPC per game day, never the same deed twice to the same NPC.
  2. Talk around here - a radiant conversation between settlers (the player not in it)
     now and then gets one of the player's deeds as something people have been talking
     about, so the player may overhear their own reputation.
Only facts the graph checked (src/remember/graph_writer.py), only deeds whose subject is
the player, only kinds that travel as news (NEWS_PREDICATES - never feelings or the
model's free-form "other"), from the last WINDOW_DAYS game days. Hearsay is framed as
hearsay: they were not there.

Who heard what is kept in gossip_state.json beside conversations.db, NOT as known_by rows:
generic settlers get no memory in the graph.
"""
from __future__ import annotations

import json
import os
import random
import threading

import src.utils as utils
from src.remember.graph_reader import ago, render

logger = utils.get_logger()

FILE_NAME = "gossip_state.json"
NEWS_PREDICATES = ("killed", "saved", "helped", "finished_mission", "found", "fought", "leads",
                   "member_of", "hired")
WINDOW_DAYS = 21.0
MIN_IMPORTANCE_HEARD = 4          # what a stranger has heard about: the big things
MIN_IMPORTANCE_TALK = 3           # what settlers chew over among themselves
RADIANT_CHANCE = 0.35             # a radiant chat gets a topic about this often
RADIANT_PER_PLACE_DAY = 3


def _deeds(graph, world_id: str, player_name: str, day: float, min_importance: int) -> list[tuple]:
    """(fact id, text, valid_from_day, importance, how many know it) for the player's recent news."""
    from src.remember.graph import norm
    people = [e for e in graph.entities_for(player_name) if e.get("kind") == "person"]
    exact = [e for e in people if norm(e["name"]) == norm(player_name)]
    if not exact:
        return []
    # every entity of that name: the same player name in two playthroughs is two entities, and taking the
    # first one only ever found news in the save that made it (the facts are filtered by world below)
    pids = [e["id"] for e in exact]
    who = ",".join("?" * len(pids))
    marks = ",".join("?" * len(NEWS_PREDICATES))
    sql = ("SELECT f.id, s.name, f.predicate, o.name, f.value, f.valid_from_day, f.importance, f.feeling, "
           "(SELECT COUNT(*) FROM known_by k WHERE k.fact_id=f.id) FROM fact f JOIN entity s ON s.id=f.subject_id "
           "LEFT JOIN entity o ON o.id=f.object_id "
           f"WHERE f.world_id=? AND f.subject_id IN ({who}) AND f.predicate IN ({marks}) AND f.importance>=? "
           "AND f.valid_from_day IS NOT NULL AND f.valid_from_day<=? AND f.valid_from_day>=?")
    with graph._lock:
        rows = graph._conn.execute(sql, [world_id, *pids, *NEWS_PREDICATES, min_importance,
                                         day + 0.25, day - WINDOW_DAYS]).fetchall()
    out = []
    for fid, s, p, o, v, d, imp, feel, known in rows:
        text = render(s, p, o, v, feel or 0)
        if text:                      # an empty "other" fact is no news
            out.append((fid, text, d, imp, known))
    return out


class Gossip:
    def __init__(self, folder: str, rng: random.Random | None = None) -> None:
        self._path = os.path.join(folder, FILE_NAME)
        self._lock = threading.Lock()
        self._rng = rng or random.Random()
        self._conversation = None
        try:
            with open(self._path, encoding="utf-8") as f:
                self._state = json.load(f)
        except (OSError, ValueError):
            self._state = {}

    def _save(self) -> None:
        tmp = self._path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=1)
            os.replace(tmp, self._path)
        except OSError as e:
            logger.warning(f"Gossip: could not save {self._path}: {e}")

    def observe(self, conversation, graph, world_id: str, player_name: str, day, listeners: list[tuple[str, str]],
                player_present: bool, place: str = "") -> str:
        """One line for this conversation, once, or "". listeners: (key, display name) of the NPCs
        who may have heard - non-companion NPCs when the player talks to them, the settlers of a
        radiant chat otherwise."""
        if conversation is self._conversation:
            return ""
        if graph is None or not listeners or not player_name:
            return ""
        try:
            day = float(day)
        except (TypeError, ValueError):
            return ""
        if day <= 1:
            return ""
        self._conversation = conversation       # one try per conversation, whatever comes of it
        with self._lock:
            w = self._state.setdefault(world_id or "default", {"heard": {}, "talk": {}})
            if player_present:
                line = self._heard(w, graph, world_id, player_name, day, listeners)
            else:
                line = self._talk(w, graph, world_id, player_name, day, listeners, place)
            if line:
                self._save()
            return line

    def _heard(self, w, graph, world_id, player_name, day, listeners) -> str:
        for key, name in listeners:
            mine = w["heard"].setdefault(key, {"day": -1, "facts": []})
            if mine["day"] == int(day):
                continue
            news = [d for d in _deeds(graph, world_id, player_name, day, MIN_IMPORTANCE_HEARD)
                    if d[0] not in mine["facts"]]
            if not news:
                continue
            # the biggest and most talked-about first, then the most recent
            news.sort(key=lambda d: (d[3], d[4], d[2]), reverse=True)
            fid, text, d, _, _ = news[0]
            mine["day"] = int(day)
            mine["facts"] = (mine["facts"] + [fid])[-50:]
            logger.log(23, f"Gossip: {name} has heard: {text}")
            return (f"Word has reached {name}: {text}, {ago(d, day)}. It is hearsay - {name} was not there "
                    f"and knows it only from talk. {name} may bring it up once, briefly, if it fits; never press it.")
        return ""

    def _talk(self, w, graph, world_id, player_name, day, listeners, place) -> str:
        if self._rng.random() > RADIANT_CHANCE:
            return ""
        spot = w["talk"].setdefault(place or "-", {"day": -1, "facts": []})
        if spot["day"] != int(day):
            spot["day"], spot["facts"] = int(day), []
        if len(spot["facts"]) >= RADIANT_PER_PLACE_DAY:
            return ""
        news = [d for d in _deeds(graph, world_id, player_name, day, MIN_IMPORTANCE_TALK)
                if d[0] not in spot["facts"]]
        if not news:
            return ""
        fid, text, d, _, _ = self._rng.choice(news)
        spot["facts"].append(fid)
        names = " and ".join(n for _, n in listeners[:2])
        logger.log(23, f"Gossip: settlers at {place or 'here'} talk about: {text}")
        return (f"Talk around here lately: {text}, {ago(d, day)}. {names} may chew it over between "
                f"themselves - as hearsay, each with their own opinion of {player_name}. They were not there.")
