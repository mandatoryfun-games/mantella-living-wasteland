"""A hung lip-sync tool must not hang the whole conversation.

A line was synthesised (the TTS answered in under a second) and then
nothing - no lip file, no fuz, no error - and every later turn waited on
the same stuck generation thread for minutes ("Sentence queue timeout", "generation
thread still alive after 20s"). The only step after the synth that can
block silently is the lip generator: both LipGenerator.exe and
FaceFXWrapper.exe were run with no timeout.

Rule: the lip tools get a bounded wait; on expiry the line ships with the
placeholder lip file, as it already does when the tool is missing.
"""
import inspect
import re

from src.tts import ttsable


def _lipgen_source() -> str:
    return inspect.getsource(ttsable.TTSable._generate_voiceline_files)


class TestTheLipToolsAreBounded:

    def test_every_subprocess_run_has_a_timeout(self):
        src = _lipgen_source()
        runs = re.findall(r"subprocess\.run\((.*?)\)\n", src, re.S)
        assert len(runs) >= 2, "expected the LipGenerator and FaceFXWrapper runs"
        for call in runs:
            assert "timeout=" in call, call[:120]

    def test_the_bound_is_seconds_not_minutes(self):
        assert 5 <= ttsable.LIP_TOOL_TIMEOUT_SECONDS <= 60

    def test_expiry_falls_back_to_the_placeholder_lip(self):
        src = _lipgen_source()
        assert "subprocess.TimeoutExpired" in src
        # the placeholder path is the existing failure route
        assert src.index("subprocess.TimeoutExpired") < src.rindex("placeholder")


class TestAStuckRunIsCaughtSooner:
    """A rare stuck lip tool should not cost the full 30 s (a normal run takes ~0.3 s), and
    LipFuzer exiting 0 without a fuz must not pass silently."""

    def test_the_wait_fits_the_line(self, tmp_path):
        import wave
        f = tmp_path / "out.wav"
        with wave.open(str(f), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
            w.writeframes(b"\0\0" * 44100 * 6)              # 6 s
        assert ttsable.lip_tool_timeout(str(f)) == 5.0
        assert ttsable.lip_tool_timeout(str(tmp_path / "missing.wav")) == ttsable.LIP_TOOL_TIMEOUT_SECONDS
        assert "wav 1 ch, 44100 Hz, 16 bit, 6.0 s" in ttsable.describe_voice_files(str(f), str(tmp_path / "out.lip"))
        assert "lip missing" in ttsable.describe_voice_files(str(f), str(tmp_path / "out.lip"))

    def test_a_stuck_lip_tool_is_tried_once_more_then_the_placeholder(self):
        src = _lipgen_source()
        assert "budget = lip_tool_timeout(wav_file)" in src
        assert "for attempt in (1, 2):" in src and "trying once more" in src
        assert "timeout=budget" in src

    def test_lipfuzer_says_why_and_is_tried_once_more(self):
        src = _lipgen_source()
        assert "capture_output=True" in src and "LipFuzer made no fuz" in src
        assert "keep_failed_voice_files(wav_file, lip_file, said)" in src
