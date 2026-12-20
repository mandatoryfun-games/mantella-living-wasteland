"""The microphone cue has to be audible enough to act on.

A short, quiet beep is easy to miss. Lengthening it from 0.14s to 0.35s
addressed the wrong axis. The real fault was level and timbre:

    AMPLITUDE      = 0.22   # the DIAL TONE, whose own comment calls it
                            # "quiet: it plays under nothing and must not
                            # startle"
    BEEP_AMPLITUDE = 0.18   # the cue - QUIETER than that

A bare sine is also the thinnest waveform there is. A cue the player is
meant to act on should be louder than background furniture, and two tones
read unmistakably as "your turn" where one flat tone reads as a glitch.
"""
import math
import pathlib
import struct
import tempfile
import wave

import pytest

from src.dial_tone import (AMPLITUDE, BEEP_AMPLITUDE, BEEP_SECONDS,
                           ensure_beep)


@pytest.fixture
def beep(tmp_path):
    return ensure_beep(tmp_path / "beep.wav")


def samples(path):
    with wave.open(str(path)) as w:
        raw = w.readframes(w.getnframes())
        return [s / 32768.0 for (s,) in struct.iter_unpack("<h", raw)], w.getframerate()


class TestItIsLoudEnoughToNotice:

    def test_the_cue_is_louder_than_the_dial_tone(self, beep):
        # The dial tone is deliberately quiet background. The cue is not.
        assert BEEP_AMPLITUDE > AMPLITUDE

    def test_it_is_meaningfully_louder(self, beep):
        # 1.8x was a guess; 0.55 was too loud and 0.18 inaudible. The invariant worth keeping is
        # only that the cue clears the deliberately-quiet dial tone.
        assert BEEP_AMPLITUDE >= AMPLITUDE * 1.2

    def test_but_it_never_clips(self, beep):
        data, _ = samples(beep)
        assert max(abs(s) for s in data) < 0.95

    def test_the_peak_reaches_the_intended_level(self, beep):
        data, _ = samples(beep)
        assert max(abs(s) for s in data) > BEEP_AMPLITUDE * 0.8


class TestItSoundsLikeACue:

    def test_it_is_two_tones_not_one(self, beep):
        """A flat sine reads as a glitch; a pair reads as "your turn"."""
        from src.dial_tone import BEEP_HZ
        assert isinstance(BEEP_HZ, tuple), "expected a pair of tones"
        assert len(BEEP_HZ) == 2
        assert BEEP_HZ[0] != BEEP_HZ[1]

    def test_the_two_halves_differ(self, beep):
        # Zero crossings differ between halves when the pitch changes.
        data, _ = samples(beep)
        half = len(data) // 2
        def crossings(seq):
            return sum(1 for a, b in zip(seq, seq[1:]) if (a < 0) != (b < 0))
        first, second = crossings(data[:half]), crossings(data[half:])
        assert abs(first - second) > 5, (first, second)


class TestItIsLongEnoughButNotIntrusive:

    def test_long_enough_to_register(self, beep):
        assert BEEP_SECONDS >= 0.35

    def test_short_enough_not_to_delay_the_reply(self, beep):
        assert BEEP_SECONDS <= 0.9

    def test_the_file_matches_the_constant(self, beep):
        data, rate = samples(beep)
        assert abs(len(data) / rate - BEEP_SECONDS) < 0.02


class TestItStaysSafe:

    def test_it_does_not_start_or_end_with_a_click(self, beep):
        data, _ = samples(beep)
        assert abs(data[0]) < 0.05
        assert abs(data[-1]) < 0.05

    def test_it_is_generated_once_and_reused(self, tmp_path):
        p = tmp_path / "b.wav"
        first = ensure_beep(p)
        stamp = pathlib.Path(first).stat().st_mtime_ns
        again = ensure_beep(p)
        assert pathlib.Path(again).stat().st_mtime_ns == stamp

    def test_a_stale_cached_file_is_regenerated(self, tmp_path):
        """The cache must not outlive the constants that made it.

        A loudness fix silently did not reach any install
        that had already generated the old quiet beep - the early return
        kept the 0.14s/0.18 tone forever, and the file had to be deleted
        by hand. A file that does not match the current constants is not
        the current cue.
        """
        import struct as _struct, wave as _wave
        p = tmp_path / "b.wav"
        with _wave.open(str(p), "wb") as w:      # an old, short, quiet beep
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
            w.writeframes(_struct.pack("<h", 0) * int(24000 * 0.14))
        out = ensure_beep(p)
        data, rate = samples(out)
        assert abs(len(data) / rate - BEEP_SECONDS) < 0.02,             "the stale cached beep was served as-is"

    def test_a_loudness_only_retune_also_regenerates(self, tmp_path):
        # Duration matched, amplitude did not: a 0.55 -> 0.32 retune must
        # not keep serving the loud file.
        import math as _math, struct as _struct, wave as _wave
        from src.dial_tone import SAMPLERATE
        p = tmp_path / "b.wav"
        total = int(SAMPLERATE * BEEP_SECONDS)
        wrong = 0.9
        with _wave.open(str(p), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SAMPLERATE)
            frames = b"".join(
                _struct.pack("<h", int(_math.sin(2 * _math.pi * 1000 * n / SAMPLERATE)
                                       * wrong * 32767))
                for n in range(total))
            w.writeframes(frames)
        out = ensure_beep(p)
        data, _ = samples(out)
        assert max(abs(v) for v in data) < 0.5, "the too-loud cache survived"

    def test_an_unwritable_path_never_raises(self):
        ensure_beep(pathlib.Path(tempfile.gettempdir()) / "no" / "such" / "dir" / "b.wav")
