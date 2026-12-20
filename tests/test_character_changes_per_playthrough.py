"""A change to a named character belongs to the playthrough it was made in: another playthrough has its own."""
import json
import pathlib

import pytest

from src import character_store, worlds
from src.config import settings_store

GAME = "Fallout4"
OLD, NEW = "aaaa1111", "bbbb2222"
REPORTER = {"name": "Piper", "bio": "A reporter with a grudge."}


def _playthroughs(folder, *used):
    """The register, the one played last first."""
    pathlib.Path(folder, worlds.FILE_NAME).write_text(json.dumps({"worlds": {
        world: {"created": 1000.0 + i, "last_used": 9000.0 - i, "player": f"Player {i}"}
        for i, world in enumerate(used)}}), encoding="utf-8")


def _changed_before_playthroughs_had_their_own(folder, *entries):
    settings_store.write_document(folder, "characters:fallout4", json.dumps(list(entries)))


class TestTheStore:
    def test_a_change_is_in_its_own_playthrough_only(self, tmp_path):
        _playthroughs(tmp_path, NEW, OLD)
        character_store.upsert(tmp_path, GAME, REPORTER, world=OLD)
        assert character_store.load(tmp_path, GAME, OLD) == [REPORTER]
        assert character_store.load(tmp_path, GAME, NEW) == []

    def test_undone_in_one_it_stays_in_the_other(self, tmp_path):
        _playthroughs(tmp_path, NEW, OLD)
        for world in (OLD, NEW):
            character_store.upsert(tmp_path, GAME, REPORTER, world=world)
        assert character_store.remove(tmp_path, GAME, "Piper", world=NEW) is True
        assert character_store.load(tmp_path, GAME, NEW) == [] and character_store.load(tmp_path, GAME, OLD) == [REPORTER]

    def test_with_none_named_it_is_the_one_played_last(self, tmp_path):
        _playthroughs(tmp_path, NEW, OLD)
        character_store.upsert(tmp_path, GAME, REPORTER)
        assert character_store.load(tmp_path, GAME, NEW) == [REPORTER] and character_store.load(tmp_path, GAME, OLD) == []

    def test_changes_all_playthroughs_shared_stay_in_every_one_there_was(self, tmp_path):
        _playthroughs(tmp_path, OLD, "default")
        _changed_before_playthroughs_had_their_own(tmp_path, REPORTER)
        assert character_store.load(tmp_path, GAME, OLD) == [REPORTER]
        worlds.resolve(tmp_path, NEW)                       # a new game started after that
        assert character_store.load(tmp_path, GAME, "default") == [REPORTER]
        assert character_store.load(tmp_path, GAME, NEW) == []

    def test_a_change_made_before_anything_was_played_goes_to_the_first_playthrough(self, tmp_path):
        character_store.upsert(tmp_path, GAME, REPORTER, world="default")     # the pages' name for "none yet"
        assert character_store.load(tmp_path, GAME) == [REPORTER]
        worlds.resolve(tmp_path, OLD)
        assert character_store.load(tmp_path, GAME, OLD) == [REPORTER]
        worlds.resolve(tmp_path, NEW)
        assert character_store.load(tmp_path, GAME, NEW) == []

    def test_files_written_by_hand_go_to_every_playthrough_there_is(self, tmp_path):
        _playthroughs(tmp_path, NEW, OLD)
        character_store.upsert(tmp_path, GAME, {"name": "Cait", "bio": "A fighter."}, world=OLD)
        folder = tmp_path / "character_overrides"
        folder.mkdir()
        (folder / "piper.json").write_text(json.dumps(REPORTER), encoding="utf-8")
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 1
        assert character_store.load(tmp_path, GAME, NEW) == [REPORTER]
        assert [e["name"] for e in character_store.load(tmp_path, GAME, OLD)] == ["Cait", "Piper"]

    def test_a_game_that_names_no_playthrough_keeps_one_list(self, tmp_path):
        _playthroughs(tmp_path, NEW, OLD)                   # the other game's, in the same folder
        character_store.upsert(tmp_path, "Skyrim", {"name": "Lydia", "bio": "Sworn to carry."}, world=OLD)
        assert character_store.load(tmp_path, "Skyrim", NEW) == [{"name": "Lydia", "bio": "Sworn to carry."}]


@pytest.fixture
def game_of(tmp_path, default_config):
    def make():
        from src.games.fallout4 import Fallout4
        default_config.mod_path_base = str(tmp_path)
        default_config.save_folder = str(tmp_path)
        return Fallout4(default_config)
    return make


class TestTheGame:
    def test_the_loaded_playthrough_decides_who_they_are(self, tmp_path, game_of):
        _playthroughs(tmp_path, OLD, NEW)
        character_store.upsert(tmp_path, GAME, REPORTER, world=OLD)
        game = game_of()
        assert game.get_character_bio("Piper") == REPORTER["bio"]          # the one played last, until told
        game.set_world(NEW)
        shipped = game.get_character_bio("Piper")
        assert shipped and shipped != REPORTER["bio"]
        game.set_world(OLD)
        assert game.get_character_bio("Piper") == REPORTER["bio"]

    def test_somebody_added_in_one_playthrough_is_not_in_the_other(self, tmp_path, game_of):
        _playthroughs(tmp_path, OLD, NEW)
        character_store.upsert(tmp_path, GAME, {"name": "Somebody Of Mine", "bio": "Made up."}, world=OLD)
        game = game_of()
        assert "Somebody Of Mine" in game.character_names()
        game.set_world(NEW)
        assert "Somebody Of Mine" not in game.character_names()

    def test_a_change_saved_or_undone_while_the_game_runs_is_used_at_once(self, tmp_path, game_of):
        _playthroughs(tmp_path, NEW, OLD)
        game = game_of()
        game.set_world(NEW)
        shipped = game.get_character_bio("Piper")
        character_store.upsert(tmp_path, GAME, REPORTER, world=NEW)
        game.character_changes_stored(NEW)
        assert game.get_character_bio("Piper") == REPORTER["bio"]
        character_store.remove(tmp_path, GAME, "Piper", world=NEW)
        game.character_changes_stored(NEW)
        assert game.get_character_bio("Piper") == shipped

    def test_a_change_to_another_playthrough_leaves_the_running_one_alone(self, tmp_path, game_of):
        _playthroughs(tmp_path, NEW, OLD)
        game = game_of()
        game.set_world(NEW)
        shipped = game.get_character_bio("Piper")
        character_store.upsert(tmp_path, GAME, REPORTER, world=OLD)
        game.character_changes_stored(OLD)
        assert game.get_character_bio("Piper") == shipped

    def test_a_stored_background_goes_before_the_text_a_mod_gave_them(self, tmp_path, game_of):
        _playthroughs(tmp_path, OLD)
        mods = tmp_path / "F4SE" / "Plugins" / "MantellaSoftware" / "data" / GAME / "character_overrides"
        mods.mkdir(parents=True)
        (mods / "piper.json").write_text(json.dumps({"name": "Piper", "wiki": "From a mod."}), encoding="utf-8")
        assert game_of().get_character_bio("Piper") == "From a mod."
        character_store.upsert(tmp_path, GAME, REPORTER, world=OLD)
        assert game_of().get_character_bio("Piper") == REPORTER["bio"]

    def test_a_change_made_before_the_first_game_is_in_it(self, tmp_path, game_of):
        character_store.upsert(tmp_path, GAME, REPORTER)
        game = game_of()
        worlds.resolve(tmp_path, OLD)
        game.set_world(OLD)
        assert game.get_character_bio("Piper") == REPORTER["bio"]


class TestTheServer:
    def test_a_playthrough_is_in_the_register_before_the_game_is_told(self, tmp_path):
        """Told first, the game looked for the changes of a playthrough the register did not have yet."""
        from types import SimpleNamespace
        from src.game_manager import GameStateManager
        seen = []
        manager = GameStateManager.__new__(GameStateManager)
        manager._GameStateManager__config = SimpleNamespace(save_folder=str(tmp_path))
        manager._GameStateManager__game = SimpleNamespace(
            set_world=lambda world: seen.append(world in dict(worlds.played(tmp_path))))
        manager._set_game_world(OLD)
        assert seen == [True]


class TestThePages:
    @pytest.fixture
    def client(self, tmp_path, default_config, monkeypatch):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.config.definitions.game_definitions import GameEnum
        from src.ui import character_sheet, viewed_world
        from src.ui.start_ui import StartUI
        monkeypatch.setattr(character_sheet, "_load", lambda path: {"piper": ("Piper", "As they ship.")})
        default_config.save_folder = str(tmp_path)
        default_config.game = GameEnum.FALLOUT4_VR
        viewed_world._chosen.clear()
        _playthroughs(tmp_path, NEW, OLD)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        yield TestClient(app)
        viewed_world._chosen.clear()

    def test_the_page_changes_the_playthrough_picked_in_the_bar(self, client, tmp_path):
        client.post("/characters/save", data={"name": "Piper", "bio": "Of the new game."})
        client.get(f"/world/{OLD}")
        assert "As they ship." in client.get("/characters", params={"name": "Piper"}).text
        client.post("/characters/save", data={"name": "Piper", "bio": "Of the old game."})
        assert character_store.load(tmp_path, GAME, NEW) == [{"name": "Piper", "bio": "Of the new game."}]
        assert character_store.load(tmp_path, GAME, OLD) == [{"name": "Piper", "bio": "Of the old game."}]
        client.post("/characters/remove", data={"name": "Piper"})
        assert character_store.load(tmp_path, GAME, OLD) == [] and character_store.load(tmp_path, GAME, NEW) != []

    def test_a_form_saves_to_the_playthrough_it_was_opened_for(self, client, tmp_path):
        """Another save loaded in the game between opening the form and pressing Save."""
        page = client.get("/characters", params={"name": "Piper"}).text
        assert f"<input type='hidden' name='world' value='{NEW}'>" in page
        worlds.resolve(tmp_path, OLD)
        client.post("/characters/save", data={"name": "Piper", "bio": "Of the new game.", "world": NEW})
        assert character_store.load(tmp_path, GAME, NEW) == [{"name": "Piper", "bio": "Of the new game."}]
        assert character_store.load(tmp_path, GAME, OLD) == []
        client.post("/characters/remove", data={"name": "Piper", "world": NEW})
        assert character_store.load(tmp_path, GAME, NEW) == []

    def test_the_settlement_board_keeps_a_background_in_the_playthrough_shown(self, tmp_path, default_config, client, monkeypatch):
        from src.games import gameable
        from src.ui import settlement_board
        monkeypatch.setattr(gameable, "_active_game", None)
        assert settlement_board._save_background(default_config, "Piper", "Of the old game.", OLD).startswith("Saved.")
        assert character_store.load(tmp_path, GAME, NEW) == []
        assert settlement_board._resolve_background(default_config, "Piper", OLD)[0] == "Of the old game."
        assert settlement_board._resolve_background(default_config, "Piper", NEW)[0] not in ("", "Of the old game.")
