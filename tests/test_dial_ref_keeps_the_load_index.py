"""Dialling an add-on character needs the reference the GAME can resolve.

Mantella strips the load index off every reference id, because it moves when
the load order changes and memories and the registry are keyed on it. That is
harmless for base-game characters, whose index is 00, and fatal for anyone
from an add-on: dialling a DLC character sent 00A5B1 for a reference that is
really 0600A5B1, Papyrus logged "no actor for callee id 42417", and every
summons was ignored.

So the contact book keeps BOTH: ref_id as before, and dial_ref_id with the
index intact for the game to look up.
"""
import inspect
import types

from src.radio_contacts import (FULL_REF_ID_KEY, RadioContacts, dial_persona,
                                observe_character)


def _actor(name, ref_id, full_ref, teammate=True):
    return types.SimpleNamespace(
        name=name, ref_id=ref_id, bio="", gender=0, tts_voice_model="Gage",
        in_game_voice_model="DLC04NPCMGage", csv_in_game_voice_model="DLC04NPCMGage",
        advanced_voice_model="", is_player_character=False, is_teammate=teammate,
        is_enemy=False, game_name=name,
        get_custom_character_value=lambda k, _f=full_ref: _f if k == FULL_REF_ID_KEY else None)


class TestTheBookKeepsBoth:

    def test_an_add_on_contact_stores_the_full_reference(self, tmp_path):
        book = RadioContacts(path=tmp_path / "contacts.json")
        observe_character(book, _actor("Porter Gage", "00A5B1", "0600A5B1"), faction="companion")
        entry = book.get("Porter Gage")
        assert entry["ref_id"] == "00A5B1"          # memories stay keyed on this
        assert entry["dial_ref_id"] == "0600A5B1"   # the game is told this

    def test_a_base_game_contact_is_unchanged_in_substance(self, tmp_path):
        book = RadioContacts(path=tmp_path / "contacts.json")
        observe_character(book, _actor("Piper", "002F1F", "00002F1F"), faction="companion")
        entry = book.get("Piper")
        assert entry["ref_id"] == "002F1F"
        assert int(entry["dial_ref_id"], 16) == int(entry["ref_id"], 16)


class TestWhatIsDialled:

    def test_the_persona_carries_the_full_reference(self, tmp_path):
        book = RadioContacts(path=tmp_path / "contacts.json")
        observe_character(book, _actor("Porter Gage", "00A5B1", "0600A5B1"), faction="companion")
        persona = dial_persona(book, "call Porter Gage")
        assert persona["dial_ref_id"] == "0600A5B1"
        # What the game is actually asked to resolve, instead of the 42417
        # that produced "no actor for callee id 42417".
        assert int(persona["dial_ref_id"], 16) == 0x0600A5B1
        assert int(persona["ref_id"], 16) == 42417

    def test_a_contact_captured_before_this_falls_back(self, tmp_path):
        # An existing book has no dial_ref_id at all; dialling must still work
        # exactly as it did, rather than sending nothing.
        book = RadioContacts(path=tmp_path / "contacts.json")
        book._RadioContacts__contacts["Cait"] = {
            "name": "Cait", "is_pilot": False, "is_companion": True,
            "voice_model": "Cait", "gender": 1, "ref_id": "079305", "bio": "",
            "in_game_voice": "NPCFCait", "csv_voice": "NPCFCait", "advanced_voice": "",
        }
        persona = dial_persona(book, "Cait")
        assert persona["dial_ref_id"] == "079305"


class TestTheWiring:

    def test_the_game_manager_records_the_full_reference(self):
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager.load_character)
        assert "full_ref_id: str = ref_id" in src
        assert f"custom_values[FULL_REF_ID_KEY] = full_ref_id" in src
        # ...and records it BEFORE the index is stripped off ref_id.
        assert src.index("full_ref_id: str = ref_id") < src.index("ref_id = ref_id[-6:]")

    def test_the_dial_prefers_it(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("ACTION_RADIO_CALLEE_PREFIX")
        block = src[max(0, i - 900):i + 200]
        assert 'persona.get("dial_ref_id")' in block
