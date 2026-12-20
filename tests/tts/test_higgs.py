"""Higgs TTS backend - payload, fallback-on-missing, tag handling.

Server: sglang-omni in the HiggsTTS WSL distro on this machine, port 8010.
Unlike OmniVoice, a missing reference FAILS LOUDLY (HTTP 500 naming the file),
so the backend can retry with a gendered rand_* voice instead of the line
silently coming out as someone else.
"""
from unittest.mock import MagicMock, patch

from src.tts.higgs import Higgs


def _bare():
    c = object.__new__(Higgs)
    c._Higgs__base_url = "http://localhost:8010"
    c._last_voice = "npcfpiper"
    c._last_gender = 1
    c._loglevel = 10
    return c


class TestPayload:

    def test_payload_shape(self):
        c = _bare()
        p = c._payload("Hello there.", "npcfpiper")
        assert p["input"] == "Hello there."
        assert p["references"][0]["audio_path"] == "/opt/higgs/refs/npcfpiper.wav"
        assert p["response_format"] == "wav"
        assert p.get("stream") is not True   # FUZ needs the whole wav

    def test_reference_transcript_included_when_known(self):
        c = _bare()
        with patch.object(Higgs, "_transcripts", return_value={"npcfpiper": "spoken words"}):
            p = c._payload("x", "npcfpiper")
        assert p["references"][0]["text"] == "spoken words"


class TestMissingReferenceFallback:

    def test_500_missing_file_retries_with_gendered_rand(self):
        c = _bare()
        missing = MagicMock(status_code=500,
                            text='{"error":{"message":"[Errno 2] No such file"}}')
        ok = MagicMock(status_code=200, content=b"RIFF" + b"\x00" * 100)
        with patch("src.tts.higgs.requests.post", side_effect=[missing, ok]) as post, \
             patch.object(Higgs, "_convert_to_16bit"):
            c.tts_synthesize("Hello.", "out.wav", None)
        second = post.call_args_list[1].kwargs["json"]
        assert "rand_f" in second["references"][0]["audio_path"]

    def test_other_500s_do_not_retry(self):
        c = _bare()
        err = MagicMock(status_code=500, text='{"error":{"message":"CUDA OOM"}}')
        with patch("src.tts.higgs.requests.post", return_value=err) as post:
            c.tts_synthesize("Hello.", "out.wav", None)
        assert post.call_count == 1


class TestTags:

    def test_tags_translate_like_omnivoice(self):
        # Same written-sound table the OmniVoice audition validated.
        c = _bare()
        out = c._clean_text("Good one. [laugh] Anyway. [sniff] Fine.")
        assert "Ha ha ha" in out and "[" not in out and "sniff" not in out.lower()
