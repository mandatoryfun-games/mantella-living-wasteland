"""A server inside a list uses that list's folders, whatever the shared settings name.

Two installs on one PC (an everyday one and a modlist) share Mantella's settings. A server started from a list's
mods\\MantellaServer now takes the list's own Mantella mod and its Stock Game: the checks, the Setup page and the
voices built from the game use them, and the settings stay as the other install needs them.
"""
import pytest

from src import setup_checks, voice_folders
from src.config.config_loader import ConfigLoader
from src.config.definitions.game_definitions import GameEnum


def make_list(root):
    """A modlist install: its Stock Game, its Mantella mod and the server beside it."""
    (root / "Stock Game").mkdir(parents=True)
    (root / "Stock Game" / "Fallout4VR.exe").write_bytes(b"MZ")
    (root / "mods" / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
    (root / "mods" / "MantellaServer").mkdir()
    (root / "ModOrganizer.ini").write_text("[General]\n", encoding="utf-8")
    return root


def make_everyday(root):
    (root / "Fallout 4 VR").mkdir(parents=True)
    (root / "Fallout 4 VR" / "Fallout4VR.exe").write_bytes(b"MZ")
    (root / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
    return root / "Fallout 4 VR", root / "MantellaMod"


@pytest.fixture
def config(tmp_path):
    cfg = ConfigLoader(str(tmp_path / "Mantella"), game_override=GameEnum.FALLOUT4_VR)
    game, mod = make_everyday(tmp_path / "everyday")
    assert setup_checks.set_folder(cfg, setup_checks.GAME_FOLDER, str(game)) == ""
    assert setup_checks.set_folder(cfg, setup_checks.MOD_FOLDER, str(mod)) == ""
    return cfg


def _checks(cfg):
    return {c.key: c for c in setup_checks.run(cfg, network=False, scripts=lambda folder, out: True,
                                                 microphones=lambda: 1)}


class TestInsideAList:
    @pytest.fixture(autouse=True)
    def inside(self, tmp_path, monkeypatch):
        self.root = make_list(tmp_path / "list")
        monkeypatch.setattr(voice_folders, "server_folder", lambda: str(self.root / "mods" / "MantellaServer"))

    def test_the_folders_in_use_are_the_lists(self, config):
        assert setup_checks.folder_in_use(config, setup_checks.MOD_FOLDER) == (
            str(self.root / "mods" / "MantellaMod"), True)
        assert setup_checks.folder_in_use(config, setup_checks.GAME_FOLDER) == (str(self.root / "Stock Game"), True)

    def test_the_checks_name_the_lists_folders(self, config):
        checks = _checks(config)
        assert str(self.root / "Stock Game") in checks["game"].detail
        assert str(self.root / "mods" / "MantellaMod") in checks["mod"].detail
        assert checks["game"].state == checks["mod"].state == setup_checks.OK

    def test_the_settings_are_left_for_the_other_install(self, config, tmp_path):
        _checks(config)
        assert setup_checks.value_of(config, setup_checks.MOD_FOLDER) == str(tmp_path / "everyday" / "MantellaMod")

    def test_the_voices_are_built_from_the_lists_folders(self, config, monkeypatch):
        from src import game_voices
        asked = []
        monkeypatch.setattr(game_voices, "start", lambda game, mod, jobs=None: asked.append((game, mod)) or "stop")
        setup_checks.start_voices(config)
        assert asked == [(str(self.root / "Stock Game"), str(self.root / "mods" / "MantellaMod"))]

    def test_a_list_without_its_own_game_copy_keeps_the_game_setting(self, config, tmp_path):
        (self.root / "Stock Game" / "Fallout4VR.exe").unlink()
        assert setup_checks.folder_in_use(config, setup_checks.GAME_FOLDER) == (
            str(tmp_path / "everyday" / "Fallout 4 VR"), False)


class TestOutsideAList:
    def test_the_settings_are_the_folders_in_use(self, config, tmp_path, monkeypatch):
        monkeypatch.setattr(voice_folders, "server_folder", lambda: str(tmp_path / "code"))
        assert setup_checks.folder_in_use(config, setup_checks.MOD_FOLDER) == (
            str(tmp_path / "everyday" / "MantellaMod"), False)
        assert setup_checks.folder_in_use(config, setup_checks.GAME_FOLDER) == (
            str(tmp_path / "everyday" / "Fallout 4 VR"), False)
