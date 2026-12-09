"""A stretch of WRVR: which segments air in what order, and the words for each.

Running orders:
  - first airing: Rex's debut (once ever), his rescue story, songs, a chat, an advert;
  - regular: the news, songs, a chat, a look back, an advert;
  - quiet (no news in the window): a look back carries it, with the rescue story and a chat.
A segment with nothing to say is dropped (no adverts without singers, no look back without history).
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from typing import Callable

from src.radio_news import rex
from src.radio_news.facts import NewsFact
from src.radio_news.songs import Rotation, Song
from src.radio_news.writer import bard_offer, clean, system, with_earlier, write_bulletin

FIRST_AIRING, REGULAR, QUIET = "first airing", "regular", "quiet"
RESCUE_MOMENTS = 4
RUNNING_ORDER = {
    FIRST_AIRING: ["debut", "song", "rescue", "song", "chat", "song", "advert", "song"],
    REGULAR: ["news", "song", "song", "chat", "song", "history", "song", "advert", "song"],
    QUIET: ["history", "song", "chat", "song", "rescue", "song", "advert", "song"],
}

TASKS = {
    "debut": f"""This is the first time WRVR has ever been on the air with you behind the microphone. Open with
exactly: "{rex.OPENING}" Announce that WRVR is back, as you promised, thank your rescuer without naming them, and
tell listeners what they will hear: the news as it reaches you, records from every station's old collection, and
the Bard. 120 to 200 words. End by introducing the first record: {{song}}.""",
    "song": """Introduce the next record: {song}. One to three sentences, in character - react to the title, never
state facts about the artist or the song. Say the title and the artist (if given) once, at the end.""",
    "chat": """A short aside between records, 60 to 120 words, on this: {topic}. Your own musings and memories of
the stage are fine; never invent news, places, people or events in the Commonwealth. End by leading into the next
record: {song}.""",
    "history": """A look back, 60 to 120 words, at this: {fact} Told as history with its age in words, never a
date. End by leading into the next record: {song}.""",
    "rescue": """Tell your listeners a tale of your rescue from Trinity Tower - 100 to 160 words - built around
these moments of it (not all of it, and not as a list):
{facts}
It is a performance, not a report: embellish boldly as an actor would - more super mutants, more peril, more of
your own courage than the facts strictly allow - but never contradict them, and never name your rescuer. End by
leading into the next record: {song}.""",
    "advert": """Read this advert for a bar act, 30 to 60 words: {fact} The act plays every night; give no hour
and no day of the week. Say where only if a place is given. It is the station's own announcement: never say
who told you or where you heard it.""",
}

CHAT_TOPICS = [
    "what the theatre taught you about surviving the wasteland",
    "a line of Shakespeare that fits life in the Commonwealth, and why",
    "advice to anyone travelling the roads at night",
    "why a radio station matters when the world has ended",
    "the art of the dramatic pause, and how super mutants never appreciated it",
    "the joy of an audience that cannot throw anything at you",
    "Strong, and his search for the milk of human kindness",
    "what you would stage first if the Commonwealth had a theatre again",
]


def _plain(text: str) -> str:
    return re.sub(r"[^a-z]+", " ", (text or "").lower()).strip()


@dataclass
class Segment:
    kind: str
    text: str
    song: Song | None = None
    facts: list[NewsFact] = field(default_factory=list)     # the facts it aired


def running_order(kind: str, news: list[NewsFact], history: list[NewsFact],
                  adverts: list[NewsFact], rescue_allowed: bool = True) -> list[str]:
    order = list(RUNNING_ORDER[kind])
    if kind == REGULAR and not news:
        order = list(RUNNING_ORDER[QUIET])
    if not history:
        order = [k if k != "history" else "chat" for k in order]
    if not adverts:
        order = [k for k in order if k != "advert"]
    if not rescue_allowed:
        order = [k if k != "rescue" else "chat" for k in order]
    return order


def run(kind: str, news: list[NewsFact], history: list[NewsFact], adverts: list[NewsFact], rotation: Rotation,
        complete: Callable[[list[dict]], str], rng: random.Random | None = None,
        previous_bulletin: str = "", earlier: list[str] | None = None,
        rescue_allowed: bool = True, rested_quotes: list[str] | None = None) -> list[Segment]:
    """The segments of one stretch of airtime, in order, with their words. `earlier` is what the previous
    stretch said, so its jokes and phrases are not reused."""
    rng = rng or random.Random()
    order = running_order(kind, news, history, adverts, rescue_allowed)
    out: list[Segment] = []
    upcoming = rotation.next()
    topics = list(CHAT_TOPICS)
    rng.shuffle(topics)
    history, adverts = list(history), list(adverts)
    bard = [line for line in rex.BARD_LINES if line not in set(rested_quotes or [])] or list(rex.BARD_LINES)
    rng.shuffle(bard)

    def offer() -> list[str]:
        # the Bard about every other segment: a quote in every one wore thin
        return bard[:rex.BARD_CHOICES] if rng.random() < rex.BARD_SHARE else []

    def spend(text: str) -> str:
        """A line once said leaves the pool for the rest of this stretch."""
        said = _plain(text)
        bard[:] = [line for line in bard if _plain(line) not in said]
        return text

    def say(task: str, user: str) -> str:
        msgs = [{"role": "system", "content": system(task)},
                {"role": "user", "content": with_earlier(user + "\n\n" + bard_offer(offer()),
                                                         list(earlier or []) + [s.text for s in out])}]
        return spend(clean(complete(msgs)))

    for kind_ in order:
        song_words = upcoming.billing() if upcoming else "the next record"
        if kind_ == "news":
            out.append(Segment("news", spend(write_bulletin(news, complete, previous_bulletin, offer())),
                               facts=list(news)))
        elif kind_ == "song":
            text = say(TASKS["song"].format(song=song_words), "Introduce the record.")
            out.append(Segment("song", text, upcoming))
            upcoming = rotation.next()
        elif kind_ == "debut":
            out.append(Segment("debut", say(TASKS["debut"].format(song=song_words), "Go on air."), upcoming))
            upcoming = rotation.next()
        elif kind_ == "chat":
            topic = topics.pop() if topics else rng.choice(CHAT_TOPICS)
            out.append(Segment("chat", say(TASKS["chat"].format(topic=topic, song=song_words), "Talk."), upcoming))
            upcoming = rotation.next()
        elif kind_ == "history" and history:
            fact = history.pop(0)
            out.append(Segment("history", say(TASKS["history"].format(fact=fact.line(), song=song_words),
                                              "Look back."), upcoming, [fact]))
            upcoming = rotation.next()
        elif kind_ == "rescue":
            # a few moments of it each telling, so no two retellings are the same story
            moments = rng.sample(rex.RESCUE_FACTS, min(RESCUE_MOMENTS, len(rex.RESCUE_FACTS)))
            facts = "\n".join(f"- {f}" for f in sorted(moments, key=rex.RESCUE_FACTS.index))
            out.append(Segment("rescue", say(TASKS["rescue"].format(facts=facts, song=song_words),
                                             "Tell the story."), upcoming))
            upcoming = rotation.next()
        elif kind_ == "advert" and adverts:
            advert = adverts.pop(0)
            out.append(Segment("advert", say(TASKS["advert"].format(fact=advert.line()), "Read it."), None, [advert]))
    return out


def air(log, news: list[NewsFact], history: list[NewsFact], adverts: list[NewsFact], library: list[Song],
        complete: Callable[[list[dict]], str], rng: random.Random | None = None,
        previous_bulletin: str = "") -> list[Segment]:
    """The next stretch of WRVR, as the station would air it: the debut the first time ever, then the news
    when there is fresh news and a quiet stretch when there is not. Facts that aired recently are held back
    (see station_log), the rescue story is rationed, records do not repeat across stretches, and what aired
    is recorded in `log`."""
    rng = rng or random.Random()
    news, history, adverts = log.only_fresh(news), log.only_fresh(history), log.only_fresh(adverts)
    kind = FIRST_AIRING if not log.debuted else (REGULAR if news else QUIET)
    rotation = Rotation(library, recent=log.songs, rng=rng)
    segments = run(kind, news, history, adverts, rotation, complete, rng, previous_bulletin,
                   earlier=log.said, rescue_allowed=log.rescue_due() or kind == FIRST_AIRING,
                   rested_quotes=log.quotes)
    log.record(segments, [f for s in segments for f in s.facts], rotation.recent, quotes_in(segments))
    return segments


def quotes_in(segments: list[Segment]) -> list[str]:
    """The Bard lines these segments said."""
    said = _plain(" ".join(s.text for s in segments))
    return [line for line in rex.BARD_LINES if _plain(line) in said]
