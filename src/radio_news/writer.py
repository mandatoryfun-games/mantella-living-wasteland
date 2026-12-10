"""The DJ's words: the station's rules every segment is written under, and the news bulletin.

The model only turns finished facts into speech. It gets the persona, the task, the rules and what was said
just before (so jokes and phrases are not reused) - nothing else.
"""
from __future__ import annotations

import re
from typing import Callable

from src.radio_news import rex
from src.radio_news.facts import NewsFact, PLAYER_STAND_IN

RULES = f"""Rules for everything said on air:
- Use ONLY the facts given. Spin, hearsay and the DJ's own feelings are fine; new events, names, numbers,
  outcomes or places in the Commonwealth are not.
- A fact's place is the one given with it. A fact with no place is told without one - never guess where, not
  even "over in the city" or "out east".
- Leave out anything a news desk would never hear of: private deals, what people feel, anyone's private life.
- Everything is old news that reached the station days later. Never say "live", "right now", "just happened"
  or "today", and never give a date or a day number.
- Numbers sound like hearsay, rounded: "forty, maybe fifty", never an exact count.
- "{PLAYER_STAND_IN}" is someone the DJ never names. Say it at most twice; otherwise "a stranger", "somebody",
  "the same crew" - or tell the story without them.
- Never state facts about a song's artist or its history; react to the title instead.
- Plain spoken text only: no stage directions, sound effects, headings, lists or quotation of these rules."""

NEWS_OPENING = f"{rex.OPENING} The news, such as it is."
NEWS_TASK = f"""Read the news. Open with exactly: "{NEWS_OPENING}"
Its length follows the news: up to two minutes (about 300 words) when there is plenty, shorter when there is
little - never pad it out. Most important story first, two to four sentences each, one dry joke per story at
most and one Bard line in the whole bulletin at most. Rumours are told as rumours. An "on this day" or "from the archives" item is a look back, told as
history with its age in words. A place may come with a description ("part of the Glowing Sea"): use it to say
where. End by handing over to the music, without naming a song."""


def system(task: str) -> str:
    return f"{rex.PERSONA}\n\n{task}\n\n{RULES}"


def with_earlier(user: str, earlier: list[str]) -> str:
    earlier = [e.strip() for e in earlier if e and e.strip()]
    if not earlier:
        return user
    return (user + "\n\nSaid on air just before, for reference only - do not repeat its jokes, quotes, stories or "
            "turns of phrase:\n" + "\n---\n".join(earlier))


def bard_offer(lines: list[str]) -> str:
    """The Shakespeare this segment may use: these lines, word for word, or none."""
    if not lines:
        return "Quote no Shakespeare this time."
    return ("If you quote Shakespeare, quote only one of these lines, word for word, and never name the play:\n"
            + "\n".join(f"- {line}" for line in lines) + "\nQuote nothing else of his.")


def clean(text: str) -> str:
    """Spoken text: no markdown emphasis or headings for the voice to read out."""
    return re.sub(r"[*_#]+", "", text or "").strip()


def messages(facts: list[NewsFact], previous_bulletin: str = "", bard_lines: list[str] | None = None) -> list[dict]:
    user = "News for this bulletin:\n" + "\n".join(f.line() for f in facts) + "\n\n" + bard_offer(bard_lines or [])
    return [{"role": "system", "content": system(NEWS_TASK)},
            {"role": "user", "content": with_earlier(user, [previous_bulletin])}]


def write_bulletin(facts: list[NewsFact], complete: Callable[[list[dict]], str],
                   previous_bulletin: str = "", bard_lines: list[str] | None = None) -> str:
    """The bulletin text, or "" when there is nothing to report."""
    if not facts:
        return ""
    return clean(complete(messages(facts, previous_bulletin, bard_lines)))
