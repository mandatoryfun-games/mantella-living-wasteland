"""Chatterbox TTS backend - voice resolution, tag handling, payload shape.

Everything here runs offline: the server is mocked. The live contract was
established by scratch/ab_test_tts.py against devnen/Chatterbox-TTS-Server.
"""
from unittest.mock import MagicMock, patch

from src.tts.chatterbox import Chatterbox


def _bare(refs):
    """A Chatterbox instance without running __init__ (no server, no config)."""
    c = object.__new__(Chatterbox)
    c._Chatterbox__available_refs = set(refs)
    c._Chatterbox__base_url = "http://test:8004"
    from src.tts.chatterbox import KNOWN_TAGS
    c._Chatterbox__tags = set(KNOWN_TAGS)
    c._last_voice = ""
    return c


REFS = {"rand_f03", "rand_f11", "rand_m09", "rand_m15",
        "npcfpiper", "npcmnickvalentine", "maleeventoned"}


class TestVoiceResolution:

    def test_exact_voice_wins(self):
        c = _bare(REFS)
        assert c._resolve_reference("rand_f03", None, None, None) == "rand_f03"

    def test_falls_through_to_in_game_voice(self):
        # Registry voice missing on the server, but the game's voice type has
        # a reference - use it, like XTTS's candidate chain.
        c = _bare(REFS)
        got = c._resolve_reference("rand_f99", "MaleEvenToned (00013AD2)",
                                   "MaleEvenToned", None)
        assert got == "maleeventoned"

    def test_gendered_fallback_when_nothing_matches(self):
        c = _bare(REFS)
        got = c._resolve_reference("nothing", None, None, None, gender=1)
        assert got in {"rand_f03", "rand_f11"}

    def test_male_fallback(self):
        c = _bare(REFS)
        got = c._resolve_reference("nothing", None, None, None, gender=0)
        assert got in {"rand_m09", "rand_m15"}


class TestTagHandling:

    def test_known_tags_survive_cleaning(self):
        c = _bare(REFS)
        out = c._clean_text("Well [laugh] that's one way to do it.")
        assert "[laugh]" in out

    def test_unknown_bracket_content_is_removed(self):
        # An unrecognised [Whatever] would be READ ALOUD as words by the model.
        c = _bare(REFS)
        out = c._clean_text("Sure thing [nods enthusiastically] boss.")
        assert "[" not in out
        assert "nods" not in out
        assert "Sure thing" in out and "boss." in out

    def test_asterisk_emotes_still_stripped(self):
        c = _bare(REFS)
        out = c._clean_text("*sighs heavily* Fine, I'll do it.")
        assert "*" not in out
        assert "Fine, I'll do it." in out

    def test_unicode_ellipsis_normalised(self):
        c = _bare(REFS)
        assert "…" not in c._clean_text("But the tarberries… strong this season.")


class TestSynthesis:

    def test_payload_shape(self):
        c = _bare(REFS)
        c._last_voice = "rand_f03"
        with patch("src.tts.chatterbox.requests.post") as post, \
             patch.object(Chatterbox, "_convert_to_16bit") as conv:
            post.return_value = MagicMock(status_code=200, content=b"RIFFwav")
            c.tts_synthesize("Hello there.", "out.wav", MagicMock())
        payload = post.call_args.kwargs["json"]
        assert payload["voice_mode"] == "clone"
        assert payload["reference_audio_filename"] == "rand_f03.wav"
        assert payload["output_format"] == "wav"
        assert payload["text"] == "Hello there."
        # explicit, so the server's generation_defaults can never leak in
        assert payload["exaggeration"] == 0.5
        assert payload["temperature"] == 0.8
        assert conv.called


class TestOutputGain:

    def _roundtrip(self, tmp_path, samples):
        import io, numpy as np, soundfile as sf
        c = _bare(REFS)
        buf = io.BytesIO()
        sf.write(buf, np.asarray(samples, dtype=np.float32), 24000,
                 format="WAV", subtype="FLOAT")
        buf.seek(0)
        out = tmp_path / "g.wav"
        c._convert_to_16bit(buf, str(out))
        data, _ = sf.read(out)
        return data

    def test_quiet_line_is_normalised_to_target(self, tmp_path):
        # Typical chatterbox line: RMS ~0.05. Must come out near TARGET_RMS.
        import numpy as np
        t = np.linspace(0, 1, 24000)
        quiet = 0.07 * np.sin(2 * np.pi * 220 * t)     # RMS ~0.05
        data = self._roundtrip(tmp_path, quiet)
        rms = float(np.sqrt(np.mean(np.square(data))))
        assert abs(rms - 0.112) < 0.02

    def test_peaky_line_is_limited_not_clipped(self, tmp_path):
        # A line with peaks near full scale gets whatever boost fits under the
        # ceiling - and never wraps or clips.
        import numpy as np
        t = np.linspace(0, 1, 24000)
        peaky = 0.78 * np.sin(2 * np.pi * 220 * t)
        data = self._roundtrip(tmp_path, peaky)
        assert float(np.abs(data).max()) <= 0.98

    def test_already_loud_line_is_never_attenuated(self, tmp_path):
        import numpy as np
        t = np.linspace(0, 1, 24000)
        loud = 0.5 * np.sin(2 * np.pi * 220 * t)       # RMS ~0.35 > target
        data = self._roundtrip(tmp_path, loud)
        rms = float(np.sqrt(np.mean(np.square(data))))
        assert rms > 0.3                                # untouched, not squashed
