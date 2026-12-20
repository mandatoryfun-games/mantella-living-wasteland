"""A player without the Creation Kit gets lip and fuz files from the tools the list ships (FaceFXWrapper,
xWMAEncode, fuz_extractor). That is the normal case for a player, not a fault: a fresh install warned
"Could not find LipFuzer\\LipFuzer.exe: please install or update the creation kit from Steam" on every line it
spoke (42 times in a two-hour test). It is said once, as a note, the way the missing LipGenerator already is."""
import logging
import subprocess
import types
import wave

import pytest

from src.config.definitions.game_definitions import GameEnum
from src.tts import ttsable


class _Voice(ttsable.TTSable):
    """Only what the voice-file step reads; the synthesis itself is not used here."""
    def __init__(self, folder):              # noqa: D401 - no TTSable setup: no config, no server
        self._lipgen_path = str(folder / "no_creation_kit")
        self._facefx_path = str(folder / "tools")
        self._voiceline_folder = str(folder / "lines")
        self._game = types.SimpleNamespace(base_game=GameEnum.FALLOUT4)
        self._TTSable__has_lipgen_warning_happened = False

    def tts_synthesize(self, *a, **k):
        raise NotImplementedError

    def change_voice(self, *a, **k):
        raise NotImplementedError


@pytest.fixture
def voice(tmp_path, monkeypatch):
    tools = tmp_path / "tools"
    tools.mkdir()
    (tmp_path / "lines").mkdir()
    for exe in ("Fuz_extractor.exe", "xWMAEncode.exe", "FaceFXWrapper.exe", "FonixData.cdf"):
        (tools / exe).write_bytes(b"")

    def run(args, cwd=None, **kw):
        """The shipped tools, as far as files go: fuz_extractor writes the fuz it is told to."""
        text = open(args, encoding="utf-8").read() if str(args).endswith(".bat") else str(args)
        if "-c" in text:
            fuz = text.split('"')[1]
            open(fuz, "wb").write(b"FUZE")
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(ttsable.subprocess, "run", run)
    return _Voice(tmp_path)


def _line(voice, name):
    wav = f"{voice._voiceline_folder}\\{name}.wav"
    with wave.open(wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        w.writeframes(b"\0\0" * 4410)
    return wav


def test_lines_spoken_without_the_creation_kit_get_fuz_files_and_one_note_at_most(voice, caplog):
    caplog.set_level(logging.INFO)
    for n in range(3):
        wav = _line(voice, f"line{n}")
        voice._generate_voiceline_files(wav, "Afternoon.", skip_lip_generation=True)
        assert open(wav.replace(".wav", ".fuz"), "rb").read() == b"FUZE"
    about_lipfuzer = [r for r in caplog.records if "LipFuzer" in r.getMessage()]
    assert len(about_lipfuzer) <= 1
    assert all(r.levelno < logging.WARNING for r in about_lipfuzer)
