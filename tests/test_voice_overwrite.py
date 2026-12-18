"""Spoken lines go to Mod Organizer's overwrite folder, never into a mod's own folder.

The server writes each line into a voice slot the game plays. Written into the Mantella mod's folder, the lines
landed in a list's shipped files (a compile carried the player's recordings) and a second install of the list
needed the shared setting switched by hand. Under Mod Organizer they now go to its overwrite folder, which the game
sees above every mod and a Wabbajack compile never packs; a server started from a list's own mods folder uses that
list's Mantella mod whatever the setting says.
"""
import os
from types import SimpleNamespace

import pytest

from src import voice_folders
from src.games.fallout4 import Fallout4
from src.llm.sentence import Sentence
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum

SLOT1, SLOT2 = Fallout4.DIALOGUELINE1_FILENAME + ".fuz", Fallout4.DIALOGUELINE2_FILENAME + ".fuz"


@pytest.fixture
def fallout4(tmp_path, default_config):
    default_config.mod_path_base = str(tmp_path)
    default_config.save_folder = str(tmp_path)
    return Fallout4(default_config)


@pytest.fixture
def fallout4_test_config(tmp_path, default_config):
    default_config.mod_path_base = str(tmp_path)
    default_config.save_folder = str(tmp_path)
    return default_config


def _mo2(root, ini_extra=""):
    """A Mod Organizer instance with a Mantella mod that ships its two slot files."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "ModOrganizer.ini").write_text("[General]\ngameName=Fallout 4 VR\n[Settings]\n" + ini_extra,
                                           encoding="utf-8")
    voice = root / "mods" / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00"
    voice.mkdir(parents=True)
    (voice / SLOT1).write_bytes(b"shipped line 1")
    (voice / SLOT2).write_bytes(b"shipped line 2")
    (root / "overwrite").mkdir()
    return root / "mods" / "MantellaMod"


class TestWhereLinesAreWritten:
    def test_under_mod_organizer_they_go_to_overwrite(self, tmp_path):
        mod = _mo2(tmp_path / "list")
        assert voice_folders.voice_write_folder(str(mod)) == str(
            tmp_path / "list" / "overwrite" / "Sound" / "Voice" / "Mantella.esp")

    def test_an_overwrite_folder_moved_in_mod_organizer_is_followed(self, tmp_path):
        moved = tmp_path / "elsewhere"
        mod = _mo2(tmp_path / "list", "overwrite_directory=" + str(moved).replace("\\", "/") + "\n")
        assert voice_folders.voice_write_folder(str(mod)) == str(moved / "Sound" / "Voice" / "Mantella.esp")

    def test_a_moved_overwrite_under_the_base_directory_is_followed(self, tmp_path):
        mod = _mo2(tmp_path / "list", "overwrite_directory=%BASE_DIR%/ow\n")
        assert voice_folders.voice_write_folder(str(mod)) == str(
            tmp_path / "list" / "ow" / "Sound" / "Voice" / "Mantella.esp")

    def test_without_mod_organizer_the_mod_folder_is_used_as_before(self, tmp_path):
        mod = tmp_path / "Data"
        mod.mkdir()
        assert voice_folders.voice_write_folder(str(mod)) == str(mod / "Sound" / "Voice" / "Mantella.esp")


class TestTheSlotsExistBeforeTheGameStarts:
    """Mod Organizer shows the game only the files there when it starts: a slot made later is not heard."""

    def test_the_shipped_slots_are_copied_to_overwrite(self, tmp_path):
        mod = _mo2(tmp_path / "list")
        write = voice_folders.voice_write_folder(str(mod))
        made = voice_folders.prepare_slots(str(mod / "Sound" / "Voice" / "Mantella.esp"), write)
        assert made == 2
        assert (tmp_path / "list" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
                ).read_bytes() == b"shipped line 1"

    def test_a_slot_already_there_is_left_alone(self, tmp_path):
        mod = _mo2(tmp_path / "list")
        write = voice_folders.voice_write_folder(str(mod))
        slot = tmp_path / "list" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
        slot.parent.mkdir(parents=True)
        slot.write_bytes(b"last line spoken")
        assert voice_folders.prepare_slots(str(mod / "Sound" / "Voice" / "Mantella.esp"), write) == 1
        assert slot.read_bytes() == b"last line spoken"

    def test_nothing_is_copied_when_lines_go_to_the_mod_itself(self, tmp_path):
        mod = tmp_path / "Data"
        (mod / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00").mkdir(parents=True)
        voice = str(mod / "Sound" / "Voice" / "Mantella.esp")
        assert voice_folders.prepare_slots(voice, voice_folders.voice_write_folder(str(mod))) == 0


class TestAServerInsideAList:
    def test_it_uses_its_own_lists_mantella_mod(self, tmp_path):
        mod = _mo2(tmp_path / "list")
        server = tmp_path / "list" / "mods" / "MantellaServer"
        server.mkdir()
        assert voice_folders.list_mantella_mod(str(server)) == str(mod)

    def test_a_server_elsewhere_keeps_the_setting(self, tmp_path):
        _mo2(tmp_path / "list")
        code = tmp_path / "code"
        code.mkdir()
        assert voice_folders.list_mantella_mod(str(code)) is None


@pytest.fixture
def line(tmp_path, example_skyrim_npc_character):
    def make(voiced=True):
        wav = tmp_path / "save" / "v Hello.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        if voiced:
            wav.write_bytes(b"RIFF")
            (tmp_path / "save" / "v Hello.fuz").write_bytes(b"new line")
        content = SentenceContent(example_skyrim_npc_character, "Hello.", SentenceTypeEnum.SPEECH, False)
        return Sentence(content, str(wav) if voiced else "", 1.0)
    return make


class TestASpokenLine:
    def _config(self, cfg, mod):
        cfg.mod_path_base = str(mod)
        cfg.mod_path = str(mod / "Sound" / "Voice" / "Mantella.esp")
        cfg.save_audio_data_to_character_folder = False
        voice_folders.prepare_slots(cfg.mod_path, voice_folders.write_folder_for(cfg.mod_path))
        return cfg

    def test_lands_in_overwrite_and_the_mod_keeps_its_own_file(self, fallout4, fallout4_test_config, tmp_path,
                                                              default_context, line):
        mod = _mo2(tmp_path / "list")
        cfg = self._config(fallout4_test_config, mod)
        fallout4.prepare_sentence_for_game(line(), default_context, cfg, 1, False)
        assert (tmp_path / "list" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
                ).read_bytes() == b"new line"
        assert (mod / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1).read_bytes() == b"shipped line 1"

    def test_a_line_with_no_audio_leaves_a_silent_slot_not_the_shipped_line(self, fallout4, fallout4_test_config,
                                                                          tmp_path, default_context, line,
                                                                          monkeypatch):
        """Deleting the slot in overwrite would leave the game the mod's own slot file below it: a real spoken
        line. The slot holds a silent line instead."""
        mod = _mo2(tmp_path / "list")
        cfg = self._config(fallout4_test_config, mod)
        cfg.save_folder = str(tmp_path / "save")
        silent = tmp_path / "silent.fuz"
        silent.write_bytes(b"hush")
        monkeypatch.setattr(voice_folders, "silent_slot", lambda config: str(silent))
        fallout4.prepare_sentence_for_game(line(voiced=False), default_context, cfg, 1, False)
        slot = tmp_path / "list" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
        assert slot.read_bytes() == b"hush"

    def test_without_mod_organizer_an_empty_line_still_clears_the_slot(self, fallout4, fallout4_test_config,
                                                                       tmp_path, default_context, line):
        mod = tmp_path / "Data"
        (mod / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00").mkdir(parents=True)
        cfg = self._config(fallout4_test_config, mod)
        stale = mod / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
        stale.write_bytes(b"old line")
        fallout4.prepare_sentence_for_game(line(voiced=False), default_context, cfg, 1, False)
        assert not stale.exists()


def test_a_mod_folder_changed_after_start_is_followed(fallout4, fallout4_test_config, tmp_path, default_context,
                                                      line):
    """The write folder is worked out from the mod folder at each line, so a change on the Setup page holds."""
    first = _mo2(tmp_path / "first")
    second = _mo2(tmp_path / "second")
    fallout4_test_config.save_audio_data_to_character_folder = False
    for mod in (first, second):
        fallout4_test_config.mod_path = str(mod / "Sound" / "Voice" / "Mantella.esp")
        voice_folders.prepare_slots(fallout4_test_config.mod_path,
                                    voice_folders.write_folder_for(fallout4_test_config.mod_path))
    fallout4.prepare_sentence_for_game(line(), default_context, fallout4_test_config, 1, False)
    assert (tmp_path / "second" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
            ).read_bytes() == b"new line"
    assert (tmp_path / "first" / "overwrite" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00" / SLOT1
            ).read_bytes() == b"shipped line 1"
