"""The contact book lives with the save, like every other per-world store.

Three defects at one site:

(a) DEFAULT_PATH was relative to the process CWD - launch Mantella from
    anywhere else and the book was silently empty, every call falling
    through to the fallback operator.
(b) It sat outside save_folder, unlike generic_npc_registry.json and
    conversations.db - so a NEW playthrough could dial a companion on day one
    with the previous save's bio and ref_id, filing call memories under a
    character from another world.
(c) The corruption backup renamed to one fixed .corrupt name, which on
    Windows raises FileExistsError on the SECOND corruption, swallowed by
    a bare except - generic_npc_registry solved exactly this with a
    timestamp.

The one-time migration keeps an existing install's contacts: if the book
exists at the old CWD-relative path and not yet at the save folder, it is
copied across.
"""
import json
import pathlib

import pytest

from src.radio_contacts import RadioContacts, contacts_path_for


class TestThePathFollowsTheSave:

    def test_it_lives_under_the_save_folder(self, tmp_path):
        p = contacts_path_for(str(tmp_path))
        assert pathlib.Path(p).parent == tmp_path
        assert pathlib.Path(p).name == "radio_contacts.json"

    def test_two_saves_get_two_books(self, tmp_path):
        a = contacts_path_for(str(tmp_path / "save_a"))
        b = contacts_path_for(str(tmp_path / "save_b"))
        assert a != b


class TestMigration:

    def test_an_existing_book_is_carried_across_once(self, tmp_path):
        legacy = tmp_path / "legacy" / "radio_contacts.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text(json.dumps({"Cait": {"is_pilot": False}}), encoding="utf-8")
        save = tmp_path / "save"
        save.mkdir()
        book = RadioContacts(path=contacts_path_for(str(save), legacy_path=legacy))
        assert "Cait" in book.names()

    def test_a_book_already_at_the_save_wins_over_the_legacy_one(self, tmp_path):
        legacy = tmp_path / "legacy" / "radio_contacts.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text(json.dumps({"Old": {"is_pilot": False}}), encoding="utf-8")
        save = tmp_path / "save"
        save.mkdir()
        (save / "radio_contacts.json").write_text(
            json.dumps({"New": {"is_pilot": False}}), encoding="utf-8")
        book = RadioContacts(path=contacts_path_for(str(save), legacy_path=legacy))
        assert book.names() == ["New"]

    def test_no_legacy_book_is_fine(self, tmp_path):
        save = tmp_path / "save"
        save.mkdir()
        book = RadioContacts(path=contacts_path_for(
            str(save), legacy_path=tmp_path / "nowhere.json"))
        assert book.names() == []


class TestCorruptionBackup:

    def test_two_corruptions_keep_two_backups(self, tmp_path):
        p = tmp_path / "radio_contacts.json"
        for n in range(2):
            p.write_text("{not json", encoding="utf-8")
            RadioContacts(path=p)
        backups = list(tmp_path.glob("*.corrupt*"))
        assert len(backups) == 2, [b.name for b in backups]
