"""Worn data arrives as a top-level actor key, not inside custom values.

Papyrus sends mantella_actor_worn alongside mantella_actor_name, but the context
reads it via get_custom_character_value, which only sees the contents of
mantella_actor_custom_values. The data was arriving on every request and being
discarded - so NPCs, told nothing, invented their outfits."""
from unittest.mock import MagicMock
from src.character_manager import Character
from src.http.communication_constants import communication_constants as comm_consts


def _gm():
    from src.game_manager import GameStateManager
    gm = object.__new__(GameStateManager)
    gm._GameStateManager__game = MagicMock()
    gm._GameStateManager__config = MagicMock()
    gm._GameStateManager__config.voice_player_input = False
    ext = MagicMock()
    ext.bio = "A test NPC."; ext.wiki = ""; ext.tts_voice_model = "FemaleEvenToned"
    ext.csv_in_game_voice_model = "FemaleEvenToned"; ext.advanced_voice_model = ""
    ext.voice_accent = ""; ext.voice_language = None; ext.is_generic_npc = False
    ext.name = "Agnes Whit"; ext.prompt_name = None
    ext.ingame_voice_model = "FemaleEvenToned"
    gm._GameStateManager__game.load_external_character_info = MagicMock(return_value=ext)
    talk = MagicMock(); talk.contains_character.return_value = False
    gm._GameStateManager__talk = talk
    return gm


def _json(**extra):
    base = {
        comm_consts.KEY_ACTOR_BASEID: "100", comm_consts.KEY_ACTOR_REFID: "200",
        comm_consts.KEY_ACTOR_NAME: "Agnes Whit", comm_consts.KEY_ACTOR_GENDER: 1,
        comm_consts.KEY_ACTOR_RACE: "[Race <HumanRace (00013746)>]",
        comm_consts.KEY_ACTOR_VOICETYPE: "[VTYP <FemaleEvenToned (00013ADD)>]",
        comm_consts.KEY_ACTOR_ISINCOMBAT: False, comm_consts.KEY_ACTOR_ISENEMY: False,
        comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0, comm_consts.KEY_ACTOR_ISPLAYER: False,
    }
    base.update(extra)
    return base


class TestTopLevelWornKeyIsStored:

    def test_worn_key_becomes_a_custom_character_value(self):
        worn = "body:Greaser Jacket and Jeans|head:Chef's Hat|weapon:.44"
        c = _gm().load_character(_json(**{comm_consts.KEY_ACTOR_WORN: worn}))
        assert isinstance(c, Character)
        assert c.get_custom_character_value(comm_consts.KEY_ACTOR_WORN) == worn

    def test_absent_worn_key_is_harmless(self):
        c = _gm().load_character(_json())
        assert isinstance(c, Character)
        assert c.get_custom_character_value(comm_consts.KEY_ACTOR_WORN) is None

    def test_existing_custom_values_are_preserved(self):
        c = _gm().load_character(_json(**{
            comm_consts.KEY_ACTOR_WORN: "body:Vault Suit",
            comm_consts.KEY_ACTOR_CUSTOMVALUES: {"mantella_actor_job": "Bartender"},
        }))
        assert c.get_custom_character_value("mantella_actor_job") == "Bartender"
        assert c.get_custom_character_value(comm_consts.KEY_ACTOR_WORN) == "body:Vault Suit"
