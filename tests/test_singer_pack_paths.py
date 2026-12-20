"""A build's tool paths are not one machine's: a flag, else the last build's
setting, else config.ini's mod folder - never a fixed install path."""
import json

import src.singer_packs as sp


def test_tools_come_from_the_mod_folder_in_config(tmp_path):
    mod = tmp_path / "mods" / "MantellaMod"
    (mod / "Sound" / "Voice" / "Processing").mkdir(parents=True)
    ini = tmp_path / "config.ini"
    ini.write_text(f"; fallout4vr_mod_folder\nfallout4vr_mod_folder = {mod}\nfallout4_mod_folder = C:\\nowhere\n")
    assert sp.mod_tools_folder(ini) == mod / "Sound" / "Voice" / "Processing"
    assert sp.mod_tools_folder(tmp_path / "missing.ini") is None


def test_flags_are_remembered_and_win_over_saved(tmp_path, monkeypatch):
    root = tmp_path / "singers"
    monkeypatch.setattr(sp, "DEFAULT_TOOLS", str(tmp_path / "no"))
    monkeypatch.setattr(sp, "DEFAULT_VOICES", str(tmp_path / "no"))
    monkeypatch.setattr(sp, "DEFAULT_DEMUCS_PYTHON", str(tmp_path / "no.exe"))
    first = sp.resolve_build_paths(root, voices="X:/voices", demucs_python="X:/venv/python.exe",
                                   config_ini=tmp_path / "missing.ini")
    assert first == {"tools": "", "voices": "X:/voices", "demucs_python": "X:/venv/python.exe"}
    sp.save_settings(root, first)
    again = sp.resolve_build_paths(root, config_ini=tmp_path / "missing.ini")
    assert again["voices"] == "X:/voices" and again["demucs_python"] == "X:/venv/python.exe"
    newer = sp.resolve_build_paths(root, voices="Y:/voices", config_ini=tmp_path / "missing.ini")
    assert newer["voices"] == "Y:/voices"
    assert json.loads((root / sp.SETTINGS_FILE).read_text())["voices"] == "X:/voices"


def test_missing_tools_name_the_flag(tmp_path, monkeypatch):
    problems = sp.missing_tools({"tools": "", "voices": "", "demucs_python": ""})
    text = "\n".join(problems)
    assert "--demucs-python" in text and "--voices" in text and "--tools" in text


def test_a_build_needs_no_ffmpeg_and_does_not_start_without_the_vocal_separator(tmp_path, monkeypatch):
    """ffmpeg was something a player had to install: sound is converted in the server's own process. The
    vocal separator stays a must - the singer sings the vocal and the speakers play the band."""
    import sys
    monkeypatch.setattr(sp.shutil, "which", lambda name: None)           # no ffmpeg anywhere
    tools, voices = tmp_path / "tools", tmp_path / "voices"
    tools.mkdir()
    voices.mkdir()
    for exe in ("FaceFXWrapper.exe", "xWMAEncode.exe", "fuz_extractor.exe"):
        (tools / exe).write_bytes(b"")
    assert sp.missing_tools({"tools": str(tools), "voices": str(voices), "demucs_python": sys.executable}) == []
    for absent in ("", str(tmp_path / "no.exe")):
        gone = sp.missing_tools({"tools": str(tools), "voices": str(voices), "demucs_python": absent})
        assert len(gone) == 1 and "vocal separator is not installed" in gone[0] and "Bar Singers page" in gone[0]
