"""In-ear playback (PA radio / radio calls) must never fail silently.

The failure: after ~200 in-ear lines the audio simply
stopped, with "PA radio: in-ear playback for X" still logged every time and
nothing in the log to say why. play_audio_async spawned a bare thread per
line - no error handling, and sd.play() drives a GLOBAL PortAudio stream
that is not thread-safe, so overlapping calls eventually wedge it. A fresh
process played the same files fine, which is the signature of in-process
stream state going bad rather than a device or file problem.

So: one line at a time, errors logged, and a recovery attempt when the
audio backend faults.
"""
from unittest.mock import MagicMock, patch

from src.games.gameable import Gameable


class TestPlaybackRobustness:

    def test_unreadable_file_is_logged_not_raised(self, caplog):
        with patch("src.games.gameable.sf.read", side_effect=OSError("no such file")):
            Gameable.play_audio_blocking("missing.wav", volume=0.6)
        assert any("in-ear playback failed" in r.message.lower() for r in caplog.records)

    def test_device_fault_triggers_backend_recovery(self, caplog):
        calls = []

        def fake_play(data, sr):
            calls.append(sr)
            if len(calls) == 1:
                raise RuntimeError("PortAudio stream is stopped")

        with patch("src.games.gameable.sf.read", return_value=([0.0] * 10, 24000)), \
             patch("src.games.gameable.sd.play", side_effect=fake_play), \
             patch("src.games.gameable.sd.wait"), \
             patch("src.games.gameable.sd._terminate") as term, \
             patch("src.games.gameable.sd._initialize") as init:
            Gameable.play_audio_blocking("line.wav", volume=0.6)
        # Faulted once, restarted the backend, then played again.
        assert term.called and init.called
        assert len(calls) == 2

    def test_successful_playback_waits_for_the_line_to_finish(self):
        # sd.play is non-blocking; without wait() the next line's play()
        # cuts this one off mid-word.
        with patch("src.games.gameable.sf.read", return_value=([0.0] * 10, 24000)), \
             patch("src.games.gameable.sd.play") as play, \
             patch("src.games.gameable.sd.wait") as wait:
            Gameable.play_audio_blocking("line.wav", volume=0.6)
        assert play.called and wait.called

    def test_async_wrapper_does_not_raise(self):
        # The delivery path calls this; an exception here must never reach
        # the game's request thread.
        with patch("src.games.gameable.sf.read", side_effect=OSError("boom")):
            Gameable.play_audio_async("missing.wav", volume=0.6)
