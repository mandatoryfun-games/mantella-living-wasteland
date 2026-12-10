"""A line can lose out.wav between synthesis and the lip/fuz step; with no fuz the game would replay
the previous line from that slot, so lines repeat."""
import os

import numpy as np
import soundfile as sf

from src.tts.synthesization_options import SynthesizationOptions
from src.tts.ttsable import TTSable


class Saw(TTSable):
    def change_voice(self, *a, **k):
        pass

    def tts_synthesize(self, voiceline, final_voiceline_file, synth_options):
        t = np.arange(12000) / 24000
        sf.write(final_voiceline_file, (2 * ((t * 180) % 1.0) - 1.0) * 0.4, 24000, subtype="PCM_16")


def _tts(default_config, tmp_path, monkeypatch):
    tts = Saw(default_config)
    tts._voiceline_folder = str(tmp_path)
    tts._lip_generation_enabled = "enabled"
    (tmp_path / "save").mkdir()
    monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 0.5)
    return tts


class TestTheWavThatVanished:

    def test_written_back_once_and_the_line_gets_its_fuz(self, default_config, tmp_path, monkeypatch, caplog):
        tts = _tts(default_config, tmp_path, monkeypatch)
        calls = []

        def files(wav_file, voiceline, skip_lip_generation=False, mute_fuz_audio=False):
            calls.append(os.path.exists(wav_file))
            if len(calls) == 1:
                os.remove(wav_file)                      # the outside sweeper
                return
            open(wav_file.replace(".wav", ".lip"), "wb").write(b"lip")
            open(wav_file.replace(".wav", ".fuz"), "wb").write(b"fuz")

        monkeypatch.setattr(tts, "_generate_voiceline_files", files)
        out = tts.synthesize("v", "Hello there.", "v", "v", "en",
                             SynthesizationOptions(aggro=False, is_first_line_of_response=True))
        assert calls == [True, True]
        assert out.endswith(".wav") and "save" in out and os.path.exists(out)
        assert os.path.exists(out.replace(".wav", ".fuz"))
        assert "VOICE FILE VANISHED" in caplog.text

    def test_no_retry_when_the_files_were_made(self, default_config, tmp_path, monkeypatch):
        tts = _tts(default_config, tmp_path, monkeypatch)
        calls = []

        def files(wav_file, voiceline, skip_lip_generation=False, mute_fuz_audio=False):
            calls.append(1)
            open(wav_file.replace(".wav", ".lip"), "wb").write(b"lip")
            open(wav_file.replace(".wav", ".fuz"), "wb").write(b"fuz")

        monkeypatch.setattr(tts, "_generate_voiceline_files", files)
        tts.synthesize("v", "Hello there.", "v", "v", "en", SynthesizationOptions(aggro=False, is_first_line_of_response=True))
        assert calls == [1]
