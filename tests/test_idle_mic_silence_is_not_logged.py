"""The open mic waits for speech in rounds of a couple of seconds between conversations. A round with nothing said
is the normal state of an open mic, so it is not reported in the log: a session left it one line every two seconds
("Silence timeout of 2.0 seconds reached without speech"), hundreds an hour, burying what the log is read for. A
conversation's own wait is different: the player was asked something and said nothing, and that is still logged."""
import logging
import threading

import pytest

from src.idle_mic import IdleMic
from tests.test_stt_capture import mic  # noqa: F401  (the real transcriber, driven without hardware)

SILENCE_LINE = "reached without speech"


@pytest.fixture
def visible(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records if r.levelno >= logging.INFO]


def listening(t):
    t._processing_thread = threading.current_thread()   # alive: the open mic finds the microphone already open
    return t


def test_a_quiet_round_of_the_open_mic_leaves_no_line(mic, visible):  # noqa: F811
    idle = IdleMic(get_stt=lambda: listening(mic), in_conversation=lambda: False, link_fresh=lambda: True)
    idle.WAIT_SECONDS = 0.1
    for _ in range(3):
        assert idle.step() is None
    assert not [l for l in visible() if SILENCE_LINE in l]


def test_a_conversations_wait_with_nothing_said_is_still_logged(mic, visible):  # noqa: F811
    assert mic.get_latest_transcription(silence_timeout=0.1) is None
    assert [l for l in visible() if SILENCE_LINE in l]
