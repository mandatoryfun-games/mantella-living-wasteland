"""Chatter overheard long ago is not handed to the next conversation as if just heard.

What the game's NPCs say is captured all the time, conversation or not, and the next exchange is told it as
"background chatter you can hear". With nothing to limit it, the last twenty lines waited however long it took:
a conversation started an hour later, somewhere else, was told an old fight's barks as if they were happening.
Only what was said in the last few minutes is handed over; the rest is dropped (and said so in the log).
"""
from pathlib import Path

import pytest

from src.subtitle_feed import OVERHEARD_MAX_AGE_SECONDS, SubtitleCapture

PIPER = "0x00002F1E"


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def db(tmp_path: Path):
    from src.conversation.conversation_db import ConversationDB
    database = ConversationDB(str(tmp_path / "conversations.db"))
    yield database
    database.close()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def capture(db, clock):
    return SubtitleCapture(None, db, "world1", resolve_name=lambda ref: "Piper" if ref.endswith("2F1E") else None,
                           clock=clock)


def said(t: float, text: str) -> dict:
    return {"t": t, "type": "SUBTITLE", "speaker": PIPER, "text": text}


def test_chatter_just_heard_is_handed_over(capture, clock):
    capture.ingest([said(1000, "Gone. Just like that.")])
    clock.now = 30
    assert capture.take_events() == ['Piper said: "Gone. Just like that."']


def test_chatter_from_long_ago_is_not(capture, clock):
    capture.ingest([said(1000, "Gone. Just like that.")])
    clock.now = OVERHEARD_MAX_AGE_SECONDS + 60
    assert capture.take_events() == []


def test_only_the_old_lines_are_dropped(capture, clock):
    capture.ingest([said(1000, "Found ya.")])
    clock.now = 400
    capture.ingest([said(1400, "Nice day for it.")])
    clock.now = 410
    assert capture.take_events() == ['Piper said: "Nice day for it."']


def test_a_line_long_before_the_newest_is_old_even_when_both_arrive_together(capture, clock):
    """A backlog arriving at once still holds lines said minutes apart."""
    capture.ingest([said(1000, "Found ya."), said(1000 + OVERHEARD_MAX_AGE_SECONDS + 1, "Nice day for it.")])
    assert capture.take_events() == ['Piper said: "Nice day for it."']
