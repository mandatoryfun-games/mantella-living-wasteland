"""The Characters page: a player's own changes to named characters, stored with the settings."""
import json

import pytest

from src import character_store
from src.ui.characters_page import build_characters_html, entry_from_form, is_a_change
from tests.picker_markup import choices, read_picker

GAME = "Fallout4"


class TestTheStore:
    def test_a_change_is_kept(self, tmp_path):
        character_store.upsert(tmp_path, GAME, {"name": "A Companion", "bio": "A mercenary.", "voice_model": ""})
        assert character_store.load(tmp_path, GAME) == [{"name": "A Companion", "bio": "A mercenary."}]
        assert character_store.load(tmp_path, "Skyrim") == []

    def test_a_second_change_adds_to_the_first(self, tmp_path):
        character_store.upsert(tmp_path, GAME, {"name": "A Companion", "bio": "A mercenary."})
        character_store.upsert(tmp_path, GAME, {"name": "a companion", "voice_model": "voice_a"})
        assert character_store.load(tmp_path, GAME) == [{"name": "a companion", "bio": "A mercenary.", "voice_model": "voice_a"}]

    def test_a_replacement_drops_what_it_leaves_out(self, tmp_path):
        character_store.upsert(tmp_path, GAME, {"name": "A Companion", "bio": "A mercenary.", "voice_model": "voice_a"})
        character_store.upsert(tmp_path, GAME, {"name": "A Companion", "voice_model": "voice_b"}, replace=True)
        assert character_store.load(tmp_path, GAME) == [{"name": "A Companion", "voice_model": "voice_b"}]

    def test_two_of_one_name_are_told_apart_by_base_id(self, tmp_path):
        character_store.upsert(tmp_path, GAME, {"name": "Guard", "base_id": "0001", "bio": "First."})
        character_store.upsert(tmp_path, GAME, {"name": "Guard", "base_id": "0002", "bio": "Second."})
        assert len(character_store.load(tmp_path, GAME)) == 2
        assert character_store.remove(tmp_path, GAME, "Guard", "0001") is True
        assert character_store.load(tmp_path, GAME) == [{"name": "Guard", "base_id": "0002", "bio": "Second."}]
        assert character_store.remove(tmp_path, GAME, "Nobody") is False

    def test_a_change_needs_a_name(self, tmp_path):
        with pytest.raises(ValueError):
            character_store.upsert(tmp_path, GAME, {"bio": "Whose?"})


class TestFilesFromBefore:
    def _folder(self, tmp_path):
        folder = tmp_path / "data" / GAME / "character_overrides"
        folder.mkdir(parents=True)
        (folder / "A Companion.json").write_text(json.dumps({"name": "A Companion", "voice_model": "voice_a", "bio": ""}),
                                                 encoding="utf-8")
        (folder / "A Companion_bio.yaml").write_text("name: A Companion\nbio: |-\n  A mercenary.\n  Two lines.\n",
                                                     encoding="utf-8")
        (folder / "others.csv").write_text("name,base_id,voice_model,bio\nGuard,0001,voice_g,\nTrader,,,Sells things.\n",
                                           encoding="utf-8")
        (folder / "notes.txt").write_text("not a character file", encoding="utf-8")
        return folder

    def test_they_are_read_in_once_and_the_folder_set_aside(self, tmp_path):
        folder = self._folder(tmp_path)
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 4
        stored = {e["name"]: e for e in character_store.load(tmp_path, GAME)}
        assert stored["A Companion"] == {"name": "A Companion", "voice_model": "voice_a", "bio": "A mercenary.\nTwo lines."}
        assert stored["Guard"] == {"name": "Guard", "base_id": "0001", "voice_model": "voice_g"}
        assert stored["Trader"] == {"name": "Trader", "bio": "Sells things."}
        assert not folder.exists()
        kept = folder.with_name("character_overrides.imported")
        assert sorted(p.name for p in kept.iterdir()) == ["A Companion.json", "A Companion_bio.yaml", "notes.txt", "others.csv"]
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 0

    def test_a_field_the_game_has_no_place_for_is_not_stored(self, tmp_path):
        """Such a field in a file was never applied to the character: stored, it would look like a setting."""
        folder = self._folder(tmp_path)
        (folder / "Guard.json").write_text(json.dumps({"name": "Guard", "base_id": "0001", "a_field_of_no_column": 5,
                                                       "bio": "Stands watch."}), encoding="utf-8")
        character_store.read_in_folder(tmp_path, GAME, folder, known_fields={"name", "base_id", "bio", "voice_model"})
        stored = {e["name"]: e for e in character_store.load(tmp_path, GAME)}
        assert stored["Guard"] == {"name": "Guard", "base_id": "0001", "bio": "Stands watch.", "voice_model": "voice_g"}

    def test_a_file_that_cannot_be_read_does_not_stop_the_rest(self, tmp_path):
        folder = self._folder(tmp_path)
        (folder / "broken.json").write_text("{not json", encoding="utf-8")
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 4
        assert (folder.with_name("character_overrides.imported") / "broken.json").is_file()

    def test_an_empty_or_missing_folder_is_left_alone(self, tmp_path):
        folder = tmp_path / "data" / GAME / "character_overrides"
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 0
        folder.mkdir(parents=True)
        assert character_store.read_in_folder(tmp_path, GAME, folder) == 0 and folder.is_dir()


class TestTheForm:
    def test_only_what_differs_from_how_they_ship_is_stored(self):
        entry = entry_from_form({"name": "  A   Companion ", "bio": "A mercenary.\r\nTwo lines.", "advanced_voice_model": " "},
                                shipped_bio="A mercenary. Two   lines.")
        assert entry == {"name": "A Companion"} and not is_a_change(entry)

    def test_a_rewritten_background_and_a_picked_voice_are_stored(self):
        entry = entry_from_form({"name": "A Companion", "bio": "A retired mercenary.", "advanced_voice_model": "own_bob"},
                                shipped_bio="A mercenary.")
        assert entry == {"name": "A Companion", "bio": "A retired mercenary.", "advanced_voice_model": "own_bob"}
        assert is_a_change(entry)

    def test_an_emptied_background_is_the_shipped_one_again(self):
        entry = entry_from_form({"name": "A Companion", "bio": "  ", "advanced_voice_model": "own_bob"},
                                existing={"name": "A Companion", "bio": "Old."}, shipped_bio="A mercenary.")
        assert entry == {"name": "A Companion", "advanced_voice_model": "own_bob"}

    def test_a_field_the_page_does_not_show_is_kept(self):
        entry = entry_from_form({"name": "A Companion", "bio": "New."},
                                existing={"name": "A Companion", "bio": "Old.", "voice_accent": "en-gb",
                                          "advanced_voice_model": "v"})
        assert entry == {"name": "A Companion", "bio": "New.", "voice_accent": "en-gb"}


class TestThePage:
    VOICES = [("Voices you made", [("own_bob", "Bob")]), ("Settler voices", [("femaleboston", "femaleboston")]),
              ("Other characters' voices", [("npcfpiper", "npcfpiper")])]
    CHOSEN = {"name": "A Companion", "voice": "own_bob", "bio": "A mercenary.", "changed": True}

    def test_with_nobody_chosen_it_asks_only_who(self):
        """The form asked for an id, a gender, a race and a species: nothing a player can answer."""
        page = build_characters_html([], names=["A Companion", "Guard"], voices=self.VOICES)
        form = page.split("id='edit'")[1].split("</section>")[0]
        who = read_picker(page, "name")
        # the one box: every name is a choice, what is typed is what is sent, and picking a name opens them
        assert who["name"] == "name" and choices(who) == [("A Companion", "A Companion"), ("Guard", "Guard")]
        assert who["flags"] == {"free", "submit"} and "<label for='name'>Character</label>" in form
        assert "<form method='get' action='/characters'>" in form
        assert form.count("<input type='text'") == 1 and "<textarea" not in form
        # drawn by the page, not by the system: no <select>, no <datalist>
        assert "<select" not in page and "<datalist" not in page
        for junk in ("Base id", "Gender", "Race", "Species"):
            assert junk not in page, junk

    def test_a_chosen_character_shows_their_voice_and_background_to_change(self):
        page = build_characters_html([], chosen=self.CHOSEN, voices=self.VOICES)
        form = page.split("id='edit'")[1].split("</section>")[0]
        assert "<h2>A Companion</h2>" in page
        assert "<label for='bio'>Background</label>" in form
        assert "<textarea id='bio' name='bio' aria-describedby='bio-hint'>A mercenary.</textarea>" in form
        voice = read_picker(page, "voice-box")
        assert voice["value"] == "own_bob" and voice["shown"] == "Bob" and "id='hear'" in form
        assert "<input type='hidden' name='name' value='A Companion'>" in form and "Undo changes" in form
        for junk in ("Base id", "Gender", "Race", "Species"):
            assert junk not in page, junk

    def test_someone_unchanged_has_nothing_to_undo(self):
        page = build_characters_html([], chosen=dict(self.CHOSEN, changed=False, voice=""), voices=self.VOICES)
        form = page.split("id='edit'")[1].split("</section>")[0]
        assert "Undo changes" not in form
        voice = read_picker(page, "voice-box")
        assert voice["value"] == "" and voice["shown"] == "Their own voice"

    def test_the_voice_is_picked_from_the_voices_there_are(self):
        """A voice's name typed into a box was a letter away from a silent wrong voice."""
        page = build_characters_html([], chosen=self.CHOSEN, voices=self.VOICES)
        picker = read_picker(page, "voice-box")
        # sent under the field's own name, as a <select> of that name would
        assert picker["name"] == "advanced_voice_model" and picker["value"] == "own_bob" and picker["flags"] == set()
        assert picker["groups"] == [["", [["", "Their own voice"]]], ["Voices you made", [["own_bob", "Bob"]]],
                                    ["Settler voices", [["femaleboston", "femaleboston"]]],
                                    ["Other characters' voices", [["npcfpiper", "npcfpiper"]]]]
        assert "<label for='voice-box'>Voice</label>" in page and "<select" not in page

    def test_their_own_voice_is_named_and_is_what_play_plays_when_nothing_else_is_picked(self):
        """Play did nothing with the first choice picked - the one voice a player most wants to compare with."""
        page = build_characters_html([], chosen=dict(self.CHOSEN, voice="", own_voice="npcfpiper"), voices=self.VOICES)
        picker = read_picker(page, "voice-box")
        assert choices(picker)[0] == ("", "Their own voice (npcfpiper)") and picker["shown"] == "Their own voice (npcfpiper)"
        # Play reads the input that carries the pick, and the voice they come with while the first choice is picked
        assert "<input type='hidden' name='advanced_voice_model' value='' id='advanced_voice_model' data-own='npcfpiper'>" in page
        assert "pick = document.getElementById('advanced_voice_model')" in page
        assert "pick.value || pick.getAttribute('data-own')" in page

    def test_a_voice_named_in_an_old_file_is_kept_and_said_to_be_unknown(self):
        page = build_characters_html([], chosen=dict(self.CHOSEN, voice="a_typo"), voices=self.VOICES)
        picker = read_picker(page, "voice-box")
        assert picker["value"] == "a_typo" and picker["shown"] == "a_typo (not in the list of voices)"
        assert choices(picker)[:2] == [("", "Their own voice"), ("a_typo", "a_typo (not in the list of voices)")]

    def test_a_voice_from_the_voices_page_waits_for_its_character(self):
        page = build_characters_html([], names=["Guard"], voices=self.VOICES, voice="own_bob")
        assert "Who gets the voice Bob?" in page and "<input type='hidden' name='voice' value='own_bob'>" in page

    def test_the_changed_characters_are_listed_by_what_was_changed(self):
        page = build_characters_html([{"name": "A Companion", "advanced_voice_model": "own_bob"},
                                      {"name": "Guard", "bio": "Stands watch."}], voices=self.VOICES)
        companion = page.split("<li data-name='A Companion'")[1].split("</li>")[0]
        guard = page.split("<li data-name='Guard'")[1].split("</li>")[0]
        assert "Voice: Bob." in companion and "Background: not changed." in companion
        assert "Background: Stands watch." in guard and "Voice: their own." in guard
        # each has its two buttons, said by name for whoever cannot see which row they are in
        assert "aria-label='Change Guard'" in guard and "aria-label='Undo changes to Guard'" in guard
        assert "action='/characters/remove'" in guard and "<input type='hidden' name='name' value='Guard'>" in guard

    def test_nobody_changed_says_so(self):
        assert "Nobody yet." in build_characters_html([])

    def test_text_is_shown_as_text(self):
        page = build_characters_html([{"name": "<b>x</b>", "bio": "it's \"quoted\" </textarea><script>"}],
                                     chosen={"name": "<b>x</b>", "bio": "</textarea><script>"})
        assert "</textarea><script>" not in page and "<b>x</b>" not in page


class TestTheGame:
    def test_a_stored_change_is_in_the_characters_the_game_loads(self, tmp_path, default_config):
        """What the page stores is what a conversation is given, from the next start."""
        from src.games.fallout4 import Fallout4
        default_config.mod_path_base = str(tmp_path)
        default_config.save_folder = str(tmp_path)
        character_store.upsert(default_config.save_folder, "fallout4", {"name": "Piper", "voice_model": "a_voice_of_my_own"})
        game = Fallout4(default_config)
        rows = game.character_df[game.character_df["name"] == "Piper"]
        assert not rows.empty and set(rows["voice_model"]) == {"a_voice_of_my_own"}

    def test_the_voice_picked_on_the_page_is_the_one_the_voice_engine_takes_first(self, tmp_path, default_config):
        """The field the page sets wins over the character's own game voice, whichever voice it names."""
        from src.games.fallout4 import Fallout4
        from src.tts.omnivoice import Omnivoice
        default_config.mod_path_base = str(tmp_path)
        default_config.save_folder = str(tmp_path)
        character_store.upsert(default_config.save_folder, "fallout4", {"name": "Piper", character_store.VOICE: "femaleboston"})
        game = Fallout4(default_config)
        info = game.load_external_character_info("", "Piper", "Human", 1, "NPCFPiper")
        tts = Omnivoice.__new__(Omnivoice)
        tts._manifest = {"npcfpiper", "femaleboston"}
        heard = Omnivoice._resolve_reference(tts, info.tts_voice_model, "NPCFPiper", info.csv_in_game_voice_model,
                                             info.advanced_voice_model, gender=1)
        assert heard == "femaleboston"

    def test_a_change_saved_while_the_game_runs_is_used_at_once(self, tmp_path, default_config):
        from src.games.fallout4 import Fallout4
        default_config.mod_path_base = str(tmp_path)
        default_config.save_folder = str(tmp_path)
        game = Fallout4(default_config)
        game.apply_character_change({"name": "Piper", "bio": "A reporter with a grudge.", "voice_model": "another_voice"})
        rows = game.character_df[game.character_df["name"] == "Piper"]
        assert set(rows["voice_model"]) == {"another_voice"} and set(rows["bio"]) == {"A reporter with a grudge."}
        assert "Piper" in game.character_names()


class TestTheRoutes:
    @pytest.fixture
    def client(self, default_config, monkeypatch):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.ui import character_sheet
        from src.ui.start_ui import StartUI
        people = {"a companion": ("A Companion", "A mercenary."), "guard": ("Guard", "Stands watch.")}
        monkeypatch.setattr(character_sheet, "_load", lambda path: people)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        return TestClient(app)

    def _stored(self, default_config):
        game = "Fallout4" if "fallout" in str(default_config.game).lower() else "Skyrim"
        return character_store.load(default_config.save_folder, game)

    def test_opening_a_character_shows_them_as_they_are_now(self, client):
        page = client.get("/characters", params={"name": "a  companion"})
        assert page.status_code == 200 and "<h2>A Companion</h2>" in page.text
        assert "<textarea id='bio' name='bio' aria-describedby='bio-hint'>A mercenary.</textarea>" in page.text

    def test_a_name_nobody_has_is_refused(self, client):
        page = client.get("/characters", params={"name": "Nobody At All"})
        assert page.status_code == 404 and "There is no character called Nobody At All" in page.text

    def test_a_voice_and_a_background_are_saved_shown_and_undone(self, client, default_config):
        reply = client.post("/characters/save", data={"name": "A Companion", "advanced_voice_model": "femaleboston",
                                                      "bio": "A retired mercenary."})
        assert reply.status_code == 200 and "A Companion saved." in reply.text and "data-name='A Companion'" in reply.text
        assert self._stored(default_config) == [
            {"name": "A Companion", "bio": "A retired mercenary.", "advanced_voice_model": "femaleboston"}]
        again = client.get("/characters", params={"name": "A Companion"})
        assert read_picker(again.text, "voice-box")["value"] == "femaleboston" and "A retired mercenary." in again.text
        gone = client.post("/characters/remove", data={"name": "A Companion"})
        assert "Nobody yet." in gone.text and self._stored(default_config) == []

    def test_saving_someone_as_they_ship_keeps_nothing_for_them(self, client, default_config):
        client.post("/characters/save", data={"name": "A Companion", "advanced_voice_model": "femaleboston", "bio": "A mercenary."})
        assert self._stored(default_config) == [{"name": "A Companion", "advanced_voice_model": "femaleboston"}]
        reply = client.post("/characters/save", data={"name": "A Companion", "advanced_voice_model": "", "bio": "A mercenary."})
        assert "A Companion is as they ship again" in reply.text and self._stored(default_config) == []

    def test_from_the_voices_page_the_voice_is_carried_to_the_character(self, client):
        asking = client.get("/characters", params={"voice": "maleboston"})
        assert "Who gets the voice maleboston?" in asking.text
        chosen = client.get("/characters", params={"voice": "maleboston", "name": "Guard"})
        assert "<h2>Guard</h2>" in chosen.text and read_picker(chosen.text, "voice-box")["value"] == "maleboston"

    def test_a_save_for_nobody_is_refused(self, client, default_config):
        reply = client.post("/characters/save", data={"name": "", "bio": "Somebody."})
        assert reply.status_code == 400 and "Pick a character first." in reply.text
        assert self._stored(default_config) == []


class TestTheShippedCharacters:
    def test_names_and_backgrounds_come_from_the_table_that_ships(self, tmp_path):
        from src.ui import character_sheet
        table = tmp_path / "characters.csv"
        table.write_text('name,bio,voice_model\n"A  Companion","A mercenary.\nTwo lines.",v\nGuard,Stands watch.,v\nGuard,Another.,v\n,'
                         'no name,v\n', encoding="utf-8")
        assert character_sheet.names("Fallout4", table) == ["A Companion", "Guard"]
        assert character_sheet.find("Fallout4", " a companion ", table) == ("A Companion", "A mercenary.\nTwo lines.")
        assert character_sheet.find("Fallout4", "Guard", table) == ("Guard", "Stands watch.")
        assert character_sheet.find("Fallout4", "Nobody", table) is None

    def test_the_voice_a_character_ships_with_is_the_first_one_the_server_holds(self, tmp_path):
        from src.ui import character_sheet
        table = tmp_path / "characters.csv"
        table.write_text("name,bio,voice_model,fallout4_voice_folder\n"
                         "A Companion,x,Some Model,NPCFCompanion (0001928A)\nGuard,x,MaleBoston,NoSuchFolder\n"
                         "Stranger,x,,\n", encoding="utf-8")
        known = {"npcfcompanion", "maleboston"}
        assert character_sheet.own_voice("Fallout4", "a companion", known, table) == "npcfcompanion"
        assert character_sheet.own_voice("Fallout4", "Guard", known, table) == "maleboston"
        assert character_sheet.own_voice("Fallout4", "Stranger", known, table) == ""
        assert character_sheet.own_voice("Fallout4", "Nobody", known, table) == ""

    def test_the_real_table_has_people_in_it(self):
        from src.ui import character_sheet
        assert len(character_sheet.names("Fallout4")) > 100 and character_sheet.find("Fallout4", "piper") is not None
