"""The handset's dialling tone.

Using the item is followed by a short wait while the request reaches
Mantella and the operator's line is synthesized - measured at ~2.5s in
game. Silence there reads as "nothing happened", so the handset plays a
ring tone the instant the call flag arrives: the wait becomes part of the
fiction rather than a fault, and it ends naturally as the operator speaks.

Generated rather than shipped as an asset - it is two sine tones and a
cadence, and generating it keeps the mod free of another sound file.
"""
import wave

from src.dial_tone import DIAL_TONE_SECONDS, ensure_dial_tone


class TestGeneratedTone:

    def test_writes_a_playable_wav(self, tmp_path):
        path = ensure_dial_tone(tmp_path / "dial.wav")
        with wave.open(str(path), "rb") as w:
            assert w.getnchannels() == 1
            assert w.getsampwidth() == 2
            duration = w.getnframes() / w.getframerate()
        assert abs(duration - DIAL_TONE_SECONDS) < 0.2

    def test_is_not_silence(self, tmp_path):
        path = ensure_dial_tone(tmp_path / "dial.wav")
        with wave.open(str(path), "rb") as w:
            frames = w.readframes(w.getnframes())
        assert max(frames) > 0

    def test_rings_rather_than_drones(self, tmp_path):
        # A continuous tone sounds like a fault; a ring cadence sounds like
        # a call being placed. Check there is at least one silent gap.
        import audioop
        path = ensure_dial_tone(tmp_path / "dial.wav")
        with wave.open(str(path), "rb") as w:
            rate = w.getframerate()
            frames = w.readframes(w.getnframes())
        chunk = rate // 20            # 50ms windows
        levels = [audioop.rms(frames[i:i + chunk * 2], 2)
                  for i in range(0, len(frames) - chunk * 2, chunk * 2)]
        assert any(l < 50 for l in levels), "no gap - it drones"
        assert any(l > 500 for l in levels), "never actually rings"

    def test_reuses_the_file_once_generated(self, tmp_path):
        path = ensure_dial_tone(tmp_path / "dial.wav")
        first = path.stat().st_mtime_ns
        again = ensure_dial_tone(tmp_path / "dial.wav")
        assert again.stat().st_mtime_ns == first
