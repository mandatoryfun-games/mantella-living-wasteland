"""set_custom_character_value assumed the dict already existed.

The getter guards against None but the setter did not, so setting a value on a
character built without custom values raised TypeError.

The tests run against a real Character, so no TTS install is needed.
"""
import pytest

from src.character_manager import Character
from src.games.equipment import Equipment


@pytest.fixture
def character() -> Character:
    return Character(
        base_id="0", ref_id="0", name="Guard", gender=0,
        race="[Race <HumanRace (00013746)>]", is_player_character=False,
        bio="", is_in_combat=False, is_enemy=False, relationship_rank=0,
        is_generic_npc=False, ingame_voice_model="", tts_voice_model="",
        csv_in_game_voice_model="", advanced_voice_model="",
        voice_accent="", voice_language="",
        equipment=Equipment({}), custom_character_values={})


class TestSetterHandlesMissingDict:

    def test_setting_on_a_character_with_no_custom_values(self, character):
        character._Character__custom_character_values = None
        character.set_custom_character_value("mantella_actor_worn", "body:Vault Suit")
        assert character.get_custom_character_value("mantella_actor_worn") == "body:Vault Suit"

    def test_normal_setting_still_works(self, character):
        character.set_custom_character_value("k", "v")
        assert character.get_custom_character_value("k") == "v"
