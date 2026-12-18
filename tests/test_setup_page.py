"""The Setup page: a new install is set up in the browser, with nothing typed into a file by hand."""
from pathlib import Path

import pytest

from src import setup_checks
from src.setup_checks import OK, TODO, WARN
from src.ui.setup_page import build_setup_html

KEY = "sk-test-0123456789abcdef"


def _game(tmp_path) -> Path:
    game = tmp_path / "Fallout 4 VR"
    game.mkdir()
    (game / "Fallout4VR.exe").write_bytes(b"MZ")
    return game


def _mod(tmp_path) -> Path:
    mod = tmp_path / "mods" / "Mantella"
    (mod / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
    return mod


def _down(*a, **kw):
    raise ConnectionError("nothing there")


def _run(config, tmp_path, **kw):
    manifest = tmp_path / "manifest.txt"
    manifest.write_text("voice_a\nvoice_b\n", encoding="utf-8")
    settings = dict(get=lambda *a, **k: object(), scripts=lambda mod, out: True, microphones=lambda: 1,
                    key_folder=tmp_path, manifest=manifest, table_check=lambda: [])
    settings.update(kw)
    return setup_checks.run(config, **settings)


def _state(checks, key):
    return next(c.state for c in checks if c.key == key)


@pytest.fixture
def set_up(default_config, tmp_path):
    """A config whose folders, key and voice server are all in place."""
    assert setup_checks.set_folder(default_config, setup_checks.GAME_FOLDER, str(_game(tmp_path))) == ""
    assert setup_checks.set_folder(default_config, setup_checks.MOD_FOLDER, str(_mod(tmp_path))) == ""
    assert setup_checks.save_key(KEY, folder=tmp_path) == ""
    return default_config


class TestFolders:
    def test_a_folder_without_the_game_is_refused_and_not_stored(self, default_config, tmp_path):
        before = setup_checks.value_of(default_config, setup_checks.GAME_FOLDER)
        empty = tmp_path / "empty"
        empty.mkdir()
        assert "Fallout4VR.exe" in setup_checks.set_folder(default_config, setup_checks.GAME_FOLDER, str(empty))
        assert setup_checks.value_of(default_config, setup_checks.GAME_FOLDER) == before

    def test_the_game_folder_is_stored_and_kept(self, default_config, tmp_path):
        game = _game(tmp_path)
        assert setup_checks.set_folder(default_config, setup_checks.GAME_FOLDER, f'"{game}\\"') == ""
        assert setup_checks.value_of(default_config, setup_checks.GAME_FOLDER) == str(game)
        from src.config import settings_store
        assert settings_store.read_all(default_config.save_folder)[setup_checks.GAME_FOLDER] == str(game)

    def test_a_folder_that_is_not_the_mod_is_refused(self, default_config, tmp_path):
        assert "not the Mantella mod" in setup_checks.set_folder(default_config, setup_checks.MOD_FOLDER, str(tmp_path))

    def test_a_folder_under_program_files_is_refused(self, tmp_path):
        game = tmp_path / "Program Files" / "Fallout 4 VR"
        game.mkdir(parents=True)
        (game / "Fallout4VR.exe").write_bytes(b"MZ")
        assert "Program Files" in setup_checks.folder_fault(setup_checks.GAME_FOLDER, str(game))

    def test_a_voice_address_must_be_an_address(self, default_config):
        assert setup_checks.set_voice_address(default_config, "my pc") != ""
        assert setup_checks.set_voice_address(default_config, "http://192.168.1.20:7860/") == ""
        assert setup_checks.value_of(default_config, setup_checks.VOICE_ADDRESS) == "http://192.168.1.20:7860"


class TestTheKey:
    def test_a_saved_key_is_found(self, tmp_path):
        assert setup_checks.key_present(tmp_path) is False
        assert setup_checks.save_key(f"  {KEY}\n", folder=tmp_path) == ""
        assert setup_checks.key_present(tmp_path) is True
        assert (tmp_path / setup_checks.KEY_FILE).read_text(encoding="utf-8").strip() == KEY

    def test_an_empty_box_saves_nothing(self, tmp_path):
        assert setup_checks.save_key("   ", folder=tmp_path) != ""
        assert not (tmp_path / setup_checks.KEY_FILE).exists()

    def test_an_empty_key_file_is_no_key(self, tmp_path):
        (tmp_path / setup_checks.KEY_FILE).write_text("", encoding="utf-8")
        assert setup_checks.key_present(tmp_path) is False


class TestChecks:
    def test_a_finished_install_is_ready(self, set_up, tmp_path):
        checks = _run(set_up, tmp_path)
        assert {c.state for c in checks} == {OK}
        assert setup_checks.ready(checks)

    def test_a_new_install_says_what_is_missing(self, default_config, tmp_path):
        other = tmp_path / "nokey"
        other.mkdir()
        checks = _run(default_config, tmp_path, key_folder=other)
        assert _state(checks, "game") == TODO and _state(checks, "mod") == TODO and _state(checks, "key") == TODO
        assert not setup_checks.ready(checks)

    def test_a_voice_server_that_does_not_answer(self, set_up, tmp_path):
        checks = _run(set_up, tmp_path, get=_down)
        assert _state(checks, "voice") == TODO and not setup_checks.ready(checks)

    def test_the_start_does_not_wait_on_the_voice_server(self, set_up, tmp_path):
        checks = _run(set_up, tmp_path, get=_down, network=False)
        assert all(c.key != "voice" for c in checks) and setup_checks.ready(checks)

    def test_scripts_that_do_not_match(self, set_up, tmp_path):
        assert _state(_run(set_up, tmp_path, scripts=lambda mod, out: False), "scripts") == TODO

    def test_scripts_that_could_not_be_checked_are_a_warning_only(self, set_up, tmp_path):
        def skipped(mod, out):
            out("installed-script check skipped: not inside an MO2 instance")
            return True
        checks = _run(set_up, tmp_path, scripts=skipped)
        assert _state(checks, "scripts") == WARN and setup_checks.ready(checks)

    def test_a_model_table_fault_is_named(self, set_up, tmp_path):
        checks = _run(set_up, tmp_path, table_check=lambda: ["dialogue: model is missing"])
        assert _state(checks, "models") == TODO
        assert "dialogue: model is missing" in next(c.detail for c in checks if c.key == "models")

    def test_no_microphone(self, set_up, tmp_path):
        assert _state(_run(set_up, tmp_path, microphones=lambda: 0), "mic") == TODO

    def test_a_microphone_listed_under_every_sound_interface_counts_once(self):
        devices = [{"name": "Headset Mic", "max_input_channels": 1, "hostapi": api} for api in range(4)]
        devices += [{"name": "Webcam Mic", "max_input_channels": 2, "hostapi": 0},
                    {"name": "Speakers", "max_input_channels": 0, "hostapi": 0}]
        assert setup_checks.count_microphones(devices, default_api=0) == 2

    def test_what_stopped_the_start_is_on_the_list(self, set_up, tmp_path):
        checks = setup_checks.run(set_up, start_problems=["The scripts do not match."], network=False,
                                  scripts=lambda mod, out: True, microphones=lambda: 1, key_folder=tmp_path,
                                  table_check=lambda: [])
        assert any(c.key == "start" and c.state == TODO and "scripts do not match" in c.detail for c in checks)


class TestThePage:
    def test_it_counts_what_is_left(self, default_config, tmp_path):
        other = tmp_path / "nokey"
        other.mkdir()
        page = build_setup_html(_run(default_config, tmp_path, key_folder=other))
        assert "3 things to do" in page and "class='banner ready'" not in page

    def test_a_finished_install_says_ready(self, set_up, tmp_path):
        page = build_setup_html(_run(set_up, tmp_path), game_folder="D:\\Games\\Fallout 4 VR")
        assert "class='banner ready'" in page
        assert "value='D:\\Games\\Fallout 4 VR'" in page

    def test_the_key_box_is_always_empty(self, set_up, tmp_path):
        page = build_setup_html(_run(set_up, tmp_path))
        assert KEY not in page
        assert "type='password' id='setup-key' name='key' value=''" in page

    def test_a_fault_is_shown_as_text_not_markup(self, set_up, tmp_path):
        page = build_setup_html(_run(set_up, tmp_path), fault="There is no folder <b>x</b>.")
        assert "&lt;b&gt;x&lt;/b&gt;" in page and "<b>x</b>" not in page


class TestTheRoutes:
    @pytest.fixture
    def client(self, default_config, monkeypatch):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui.start_ui import StartUI
        import requests
        monkeypatch.setattr(requests, "get", _down)
        monkeypatch.setattr(setup_checks, "_microphones", lambda: 1)
        app = FastAPI()
        StartUI(default_config, ["The scripts do not match."]).add_route_to_server(app)
        return TestClient(app)

    def test_the_page_opens_with_the_checklist_and_the_bar(self, client):
        page = client.get("/setup")
        assert page.status_code == 200
        assert "Checklist" in page.text and 'href="/setup"' in page.text
        assert "The scripts do not match." in page.text

    def test_a_wrong_folder_comes_back_with_the_reason(self, client, default_config, tmp_path):
        before = setup_checks.value_of(default_config, setup_checks.GAME_FOLDER)
        reply = client.post("/setup/game", data={"folder": str(tmp_path / "missing")})
        assert reply.status_code == 200 and "There is no folder" in reply.text
        assert setup_checks.value_of(default_config, setup_checks.GAME_FOLDER) == before

    def test_a_right_folder_is_saved(self, client, default_config, tmp_path):
        game = _game(tmp_path)
        reply = client.post("/setup/game", data={"folder": str(game)})
        assert "Game folder saved." in reply.text
        assert setup_checks.value_of(default_config, setup_checks.GAME_FOLDER) == str(game)

    def test_a_new_voice_address_is_used_at_once(self, client, default_config, monkeypatch):
        """Saved on Setup, the address reached the running server only with the game's next request: until
        then every voice preview went to the old address and failed."""
        from src import voice_preview
        asked = []
        monkeypatch.setattr(voice_preview, "speak", lambda url, stem, text, sample=None: (asked.append(url), (b"RIFF", ""))[1])
        reply = client.post("/setup/voice", data={"address": "http://192.168.1.20:7861/"})
        assert "Voice server address saved." in reply.text
        assert client.get("/voices/say", params={"voice": "maleeventoned", "text": "Hello."}).status_code == 200
        assert asked == ["http://192.168.1.20:7861"]
        # the game's side still rebuilds its voice with the new address on its next request
        assert default_config.has_any_config_value_changed

    def test_the_key_goes_to_its_file_and_nowhere_else(self, client, tmp_path, monkeypatch, caplog):
        monkeypatch.chdir(tmp_path)
        reply = client.post("/setup/key", data={"key": KEY}, follow_redirects=False)
        assert reply.status_code == 303
        assert KEY not in reply.headers["location"] and KEY not in caplog.text
        assert (tmp_path / setup_checks.KEY_FILE).read_text(encoding="utf-8").strip() == KEY


class TestLinkedMemory:
    """Linked Memory is on for a new install and costs money: the Setup page says so, what it costs and where it is
    switched off, before the first conversation runs up a bill nobody was told about."""

    def test_on_it_names_the_model_the_cost_and_where_to_switch_it_off(self, default_config, tmp_path):
        default_config.memory_graph = "Write and use"
        line = next(c for c in _run(default_config, tmp_path, memory_model="anthropic/claude-sonnet-5.5")
                    if c.key == "memory")
        assert line.state == setup_checks.OK
        assert "anthropic/claude-sonnet-5.5" in line.detail and "$5" in line.detail
        assert "Settings" in line.detail and "Prompts" in line.detail

    def test_off_it_says_so_and_costs_nothing(self, default_config, tmp_path):
        default_config.memory_graph = "Off"
        line = next(c for c in _run(default_config, tmp_path, memory_model="x") if c.key == "memory")
        assert line.detail.startswith("Off") and "$" not in line.detail


class TestTheListsOwnFolders:
    """A new player's Setup page offered the Steam folder as its example, and the game folder was set to the
    Steam copy instead of the list's own Stock Game. The list's layout says where both folders are."""

    @pytest.fixture
    def install(self, tmp_path):
        root = tmp_path / "LivingWasteland"
        (root / "mods" / "MantellaServer").mkdir(parents=True)
        (root / "mods" / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
        (root / "Stock Game").mkdir()
        (root / "Stock Game" / "Fallout4VR.exe").write_bytes(b"MZ")
        return root

    @pytest.fixture
    def config(self, tmp_path):
        from src.config.config_loader import ConfigLoader
        from src.config.definitions.game_definitions import GameEnum
        save = tmp_path / "My Games"
        save.mkdir()
        return ConfigLoader(str(save), game_override=GameEnum.FALLOUT4_VR)

    def test_a_new_install_starts_with_both_folders_set(self, config, install):
        assert setup_checks.fill_in_folders(config, install / "mods" / "MantellaServer") == [
            setup_checks.GAME_FOLDER, setup_checks.MOD_FOLDER]
        config.update_config_loader_with_changed_config_values()
        assert setup_checks.value_of(config, setup_checks.GAME_FOLDER) == str(install / "Stock Game")
        assert setup_checks.value_of(config, setup_checks.MOD_FOLDER) == str(install / "mods" / "MantellaMod")
        assert not set(config.config_problems) & {setup_checks.GAME_FOLDER, setup_checks.MOD_FOLDER}

    def test_a_folder_the_player_chose_that_works_is_kept(self, config, install, tmp_path):
        own = _game(tmp_path)
        assert setup_checks.set_folder(config, setup_checks.GAME_FOLDER, str(own)) == ""
        assert setup_checks.fill_in_folders(config, install / "mods" / "MantellaServer") == [setup_checks.MOD_FOLDER]
        assert setup_checks.value_of(config, setup_checks.GAME_FOLDER) == str(own)

    def test_a_server_outside_a_list_fills_in_nothing(self, config, tmp_path):
        server = tmp_path / "Mantella"
        server.mkdir()
        before = setup_checks.value_of(config, setup_checks.GAME_FOLDER)
        assert setup_checks.fill_in_folders(config, server) == []
        assert setup_checks.value_of(config, setup_checks.GAME_FOLDER) == before


class TestAVoiceServerOnThisPC:
    """Windows tries "localhost" over IPv6 first, and the voice server listens on IPv4 only: every request waited two
    seconds before it connected, and a line takes several. The name is turned into the number it stands for."""

    @pytest.mark.parametrize("given, used", [
        ("http://localhost:7860", "http://127.0.0.1:7860"),
        ("http://LocalHost:7860/", "http://127.0.0.1:7860"),
        ("http://localhost", "http://127.0.0.1"),
        ("http://192.168.1.20:7860", "http://192.168.1.20:7860"),
        ("http://localhost.example:7860", "http://localhost.example:7860"),
    ])
    def test_saving_the_address(self, default_config, given, used):
        assert setup_checks.set_voice_address(default_config, given) == ""
        assert setup_checks.value_of(default_config, setup_checks.VOICE_ADDRESS) == used
        assert default_config.omnivoice_url == used
