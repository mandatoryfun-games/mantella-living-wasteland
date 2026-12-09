"""A sentence left unread when the mic closes belongs to nobody.

It was reported as waiting on a stopped mic, where nothing would ever read it, and a transcription that
outlasted the stop was read as the first thing said in the next conversation.
"""
import threading
from unittest.mock import MagicMock, patch

from src.stt import Transcriber


def _transcriber():
    t = object.__new__(Transcriber)          # no model, no audio device
    t._running = True
    t.prompt = ""
    t._name_corrections = {}
    t._audio_queue = MagicMock()
    t._reset_state = MagicMock()
    t._build_name_corrections = MagicMock(return_value={})
    t._create_input_callback = MagicMock(return_value=lambda *a: None)
    t._process_audio = MagicMock()
    t.loglevel = 20
    t._transcription_ready = threading.Event()
    t._current_transcription = ""
    t._unread_before = ""
    return t


def _hear(t, text):
    t._current_transcription = text
    t._transcription_ready.set()


def test_a_sentence_waits_to_be_read_while_listening():
    t = _transcriber()
    _hear(t, "Hello?")
    assert t.has_pending_transcription


def test_nothing_waits_on_a_closed_mic():
    t = _transcriber()
    _hear(t, "Hello?")
    t._running = False
    assert not t.has_pending_transcription


def test_what_was_heard_before_is_not_the_next_listeners():
    t = _transcriber()
    t._running = False
    _hear(t, "Hello?")                       # a transcription that finished after the stop
    with patch("src.stt.InputStream", return_value=MagicMock()):
        t.start_listening()
    assert t._running and not t.has_pending_transcription
    assert t._current_transcription == ""
