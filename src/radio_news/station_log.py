"""What WRVR has already aired, kept between stretches and between sessions (in the radio's own database).

A fact that came back in the next stretch was read out again word for word: the model, shown its own earlier
wording, copied it. So a fact rests after it airs - news and rumours for good, a look back and an advert for a
while - and only the previous stretch's words are kept, as the "do not repeat" reference. The debut airs once
per playthrough; the rescue story is rationed; the record rotation's no-repeat window carries over.
"""
from __future__ import annotations

import re
from pathlib import Path

from src.radio_news import store
from src.radio_news.facts import NewsFact

NEVER_AGAIN = 10 ** 9
# Stretches a fact rests after airing, by kind.
COOLDOWN = {"event": NEVER_AGAIN, "rumour": NEVER_AGAIN, "on this day": 30, "from the archives": 30, "advert": 3}
RESCUE_EVERY = 6
KEEP_SONGS = 200
KEEP_QUOTES = 24      # Bard lines rest this long across stretches


def fact_key(fact: NewsFact) -> str:
    return re.sub(r"[^a-z0-9]+", " ", f"{fact.kind}|{fact.text}|{fact.place}".lower()).strip()


class StationLog:
    """The station's memory for one playthrough. Without a path it lives in memory only (tests, dry runs)."""

    def __init__(self, path: Path | None = None, world_id: str = "default"):
        self._path = Path(path) if path else None
        self.world = world_id
        self.stretch, self.debuted, self.last_rescue = 0, False, -RESCUE_EVERY
        self.aired: dict[str, int] = {}
        self.said: list[str] = []
        self.songs: list[str] = []
        self.quotes: list[str] = []
        if self._path:
            con = store.connect(self._path)
            try:
                row = con.execute("select stretch, debuted, last_rescue, said, songs, quotes from station "
                                  "where world = ?", (self.world,)).fetchone()
                if row:
                    self.stretch, self.debuted = int(row[0]), bool(row[1])
                    self.last_rescue = int(row[2]) if row[2] is not None else -RESCUE_EVERY
                    self.said, self.songs, self.quotes = (store.loads(row[3], []), store.loads(row[4], []),
                                                          store.loads(row[5], []))
                self.aired = dict(con.execute("select key, stretch from aired where world = ?", (self.world,)))
            finally:
                con.close()

    def fresh(self, fact: NewsFact) -> bool:
        """Not aired, or rested long enough."""
        last = self.aired.get(fact_key(fact))
        return last is None or self.stretch - last >= COOLDOWN.get(fact.kind, NEVER_AGAIN)

    def only_fresh(self, facts: list[NewsFact]) -> list[NewsFact]:
        return [f for f in facts if self.fresh(f)]

    def rescue_due(self) -> bool:
        return self.stretch - self.last_rescue >= RESCUE_EVERY

    def record(self, segments, facts_aired: list[NewsFact], song_keys: list[str],
               quotes: list[str] = ()) -> None:
        """One stretch has aired: remember its facts, its words and its records, then save."""
        aired_now = {fact_key(f): self.stretch for f in facts_aired}
        self.aired.update(aired_now)
        kinds = [s.kind for s in segments]
        if "debut" in kinds:
            self.debuted = True
        if "rescue" in kinds:
            self.last_rescue = self.stretch
        self.said = [s.text for s in segments if s.text]
        self.songs = list(song_keys)[-KEEP_SONGS:]
        self.quotes = (self.quotes + [q for q in quotes if q not in self.quotes])[-KEEP_QUOTES:]
        self.stretch += 1
        self._save(aired_now)

    def _save(self, aired_now: dict[str, int]) -> None:
        if not self._path:
            return
        con = store.connect(self._path)
        try:
            with con:
                con.executemany("insert or replace into aired (world, key, stretch) values (?,?,?)",
                                [(self.world, k, v) for k, v in aired_now.items()])
                con.execute("insert or replace into station (world, stretch, debuted, last_rescue, said, songs, "
                            "quotes) values (?,?,?,?,?,?,?)",
                            (self.world, self.stretch, int(self.debuted), self.last_rescue, store.dumps(self.said),
                             store.dumps(self.songs), store.dumps(self.quotes)))
        finally:
            con.close()
