"""A vanished microphone must not error the conversation.

The Quest's mic is the default input device and disappears whenever the headset
sleeps or the Link drops. PortAudio then reports device -1, InputStream raises,
and the exception surfaced as an HTTP error on continue_conversation - killing
the exchange over something that only affects the player's ability to speak.
"""
from unittest.mock import MagicMock, patch

from src.stt import Transcriber


def _bare_transcriber():
    t = object.__new__(Transcriber)          # skip heavy __init__
    t._running = False
    t.prompt = ""
    t._name_corrections = {}
    t._audio_queue = MagicMock()
    t._reset_state = MagicMock()
    t._transcription_ready = MagicMock()
    t._build_name_corrections = MagicMock(return_value={})
    t._create_input_callback = MagicMock(return_value=lambda *a: None)
    t._process_audio = MagicMock()
    t.loglevel = 20
    return t


class TestMicLoss:

    def test_missing_device_leaves_stt_idle_instead_of_raising(self):
        t = _bare_transcriber()
        import sounddevice
        with patch("src.stt.InputStream",
                   side_effect=sounddevice.PortAudioError("Error querying device -1")):
            t.start_listening("prompt")      # must not raise
        assert t._running is False
        assert getattr(t, "_stream", None) is None

    def test_recovery_reinitialises_portaudio_once(self):
        t = _bare_transcriber()
        import sounddevice
        good = MagicMock()
        with patch("src.stt.InputStream",
                   side_effect=[sounddevice.PortAudioError("Error querying device -1"),
                                good]) as mk, \
             patch("sounddevice._terminate") as term, \
             patch("sounddevice._initialize") as init:
            t.start_listening("prompt")
        assert term.called and init.called
        assert mk.call_count == 2
        assert t._stream is good
        assert t._running is True

    def test_working_device_is_unchanged(self):
        t = _bare_transcriber()
        good = MagicMock()
        with patch("src.stt.InputStream", return_value=good):
            t.start_listening("prompt")
        assert t._stream is good
        assert t._running is True
