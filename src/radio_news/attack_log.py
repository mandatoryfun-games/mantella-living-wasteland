"""Settlement attacks, kept for the news (SKK Settlement Attack System, via the distress beacon's game value).

The distress beacon tells whoever is in a conversation and forgets; the news needs the attack days later. This
keeps one record per attack: the settlement, the attackers' names, the most seen alive at once and the game day
it began - opened at SKK's "attack" step, closed at the all-clear. It is fed from every request that carries the
value: a conversation's and the idle game's call check, so an attack with nobody talking is kept too. It is
written once per attack, at the all-clear, as one row of the radio's own database (src/radio_news/store.py); an
attack still going lives in memory, so a server restart mid-attack loses that one attack.

The game value holds one SKK state at a time: an attack reported somewhere else means the one before can no
longer be seen, so it ends there. The world a record belongs to is the save's, known once a request has carried
its id (the idle call check sends it, so from the first check of a session); until then a finished attack waits
in memory and is written when the world is known. An attack from another save (the world changed under it) is
dropped rather than filed under the wrong one.

The data says nothing about who fought it off or what was lost, so the news never claims either; the
all-clear is claimed only when it was seen (an attack ended by another one elsewhere was not).
"""
from __future__ import annotations

import threading
from pathlib import Path

from src.distress_beacon import parse, who
from src.radio_news import store
from src.radio_news.facts import NewsFact

FILE_NAME = store.DB_FILE
MAX_NAMES = 12
# no conversation yet this session, so the save's world is not known; not "default", which is a real world's id
UNKNOWN_WORLD = ""


class AttackLog:

    def __init__(self, path: Path | str):
        self._path = Path(path)
        self._lock = threading.Lock()
        self._open: dict | None = None        # the attack still going, and the world it was seen in
        self._waiting: list[dict] = []         # finished before the world was known

    def observe(self, raw, game_day, world_id: str = "") -> None:
        """One reading of SKK's state. None (an older game script) changes nothing."""
        state = parse(raw)
        if state is None:
            return
        step, place, names, alive = state
        try:
            day = float(game_day or 0)
        except (TypeError, ValueError):
            day = 0.0
        world = world_id or UNKNOWN_WORLD
        with self._lock:
            if self._open and self._open["world"] not in (UNKNOWN_WORLD, world) and world != UNKNOWN_WORLD:
                self._open = None                          # seen in another save
            if world != UNKNOWN_WORLD and self._waiting:
                self._write(world, self._waiting)
                self._waiting = []
            if step == "attack" and place and day > 0:
                if self._open and self._open["settlement"] != place:
                    # the value moved on to another attack: this one's all-clear was never seen
                    self._finish(world, day, cleared=False)
                if self._open is None:
                    self._open = {"settlement": place, "started_day": day, "names": [], "peak": 0,
                                  "world": world}
                rec = self._open
                for name in names:
                    if name not in rec["names"] and len(rec["names"]) < MAX_NAMES:
                        rec["names"].append(name)
                rec["peak"] = max(rec["peak"], alive)
                if world != UNKNOWN_WORLD:
                    rec["world"] = world
            elif step == "" and self._open:
                self._finish(world, day, cleared=True)

    def forget_after(self, world_id: str, day: float) -> int:
        """A rollback (src/remember/rollback.py): an attack begun after `day`, still open here or waiting for its
        world, is of the dead stretch and must not be written when the next reading comes. Returns how many went."""
        gone = 0
        with self._lock:
            if self._open and self._open.get("world") in (world_id, UNKNOWN_WORLD) and self._open["started_day"] > day:
                self._open = None
                gone += 1
            keep = [r for r in self._waiting if not (r["started_day"] > day)]
            gone += len(self._waiting) - len(keep)
            self._waiting = keep
        return gone

    def _finish(self, world: str, day: float, cleared: bool) -> None:
        rec, self._open = self._open, None
        rec["ended_day"] = max(day, rec["started_day"])
        rec["cleared"] = 1 if cleared else 0
        if world == UNKNOWN_WORLD:
            self._waiting.append(rec)
        else:
            self._write(world, [rec])

    def _write(self, world: str, finished: list[dict]) -> None:
        con = store.connect(self._path)
        try:
            with con:
                con.executemany(
                    "insert into attacks (world, settlement, names, peak, started_day, ended_day, cleared) "
                    "values (?,?,?,?,?,?,?)",
                    [(world, r["settlement"], store.dumps(r["names"]), r["peak"], r["started_day"],
                      r["ended_day"], r.get("cleared")) for r in finished])
        finally:
            con.close()


REPEAT_DAYS = 7.0                     # an earlier attack on the same place this recent makes this one a repeat
_ORDINALS = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
_NUMBERS = {1: "a day", 2: "two days", 3: "three days", 4: "four days", 5: "five days", 6: "six days", 7: "a week"}


def _how_long(days: float) -> str:
    hours = days * 24
    if hours < 1:
        return "within the hour"
    if hours < 3:
        return "after a couple of hours"
    if hours < 20:
        return f"after about {round(hours)} hours"
    return "only the next day"


def _since(days: float) -> str:
    return _NUMBERS.get(max(1, round(days)), f"{round(days)} days")


def attack_facts(path: Path | str, world_id: str, day_from: float, day_to: float,
                 describe=None) -> list[NewsFact]:
    """Finished attacks that began in [day_from, day_to), as news - each with what the record holds that makes it
    this attack and no other: the settlement by name (and its description, from `describe`, when there is
    one), who attacked and how many at once, how long until the all-clear when it was seen, and whether it was
    a repeat. Never what the data lacks: who fought it off, what was lost, the hour."""
    con = store.read_only(path)
    if con is None:
        return []
    try:
        cols = {row[1] for row in con.execute("pragma table_info(attacks)")}
        cleared_col = "cleared" if "cleared" in cols else "null"
        rows = con.execute(f"select settlement, names, peak, started_day, ended_day, {cleared_col} from attacks "
                           "where world = ? and started_day >= ? and started_day < ? order by started_day",
                           (world_id, day_from, day_to)).fetchall()
        earlier = {}
        for settlement, *_rest in rows:
            if settlement not in earlier:
                earlier[settlement] = [d for (d,) in con.execute(
                    "select started_day from attacks where world = ? and settlement = ? order by started_day",
                    (world_id, settlement)).fetchall()]
    except Exception:
        return []
    finally:
        con.close()
    out = []
    for settlement, names, peak, day, ended, cleared in rows:
        settlement = settlement or ""
        parts = [f"{who(store.loads(names, []))} attacked {settlement or 'a settlement'}"]
        if peak > 1:
            parts.append(f"about {peak} of them at once")
        if cleared == 1:
            parts.append(f"the all-clear came {_how_long(max(0.0, (ended or day) - day))}")
        before = [d for d in earlier.get(settlement, []) if day - REPEAT_DAYS <= d < day]
        if before and len(before) + 1 in _ORDINALS:
            parts.append(f"the {_ORDINALS[len(before) + 1]} attack there in {_since(day - before[0])}")
        place = settlement
        if describe is not None and settlement:
            try:
                desc = (describe(settlement) or "").strip()
            except Exception:
                desc = ""
            if desc and desc.lower() != settlement.lower():
                place = f"{settlement}, {desc}"
        out.append(NewsFact("event", "; ".join(parts), day, place))
    return out
