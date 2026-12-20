"""A character with no name and no form id is never loaded.

Flying fast, the game can send an actor with name '', base id 000000, race
None and voice None as the conversation's real members unload. It was loaded
as a generic settler with a default male voice and joined in. The server
drops such a character and logs a warning.
"""
import logging

from src.http.communication_constants import communication_constants as comm_consts
from tests.test_worn_key_ingestion import _gm, _json


def test_the_ghost_of_10_55_is_dropped_with_a_warning(caplog):
    ghost = _json(**{comm_consts.KEY_ACTOR_BASEID: 0, comm_consts.KEY_ACTOR_REFID: 0,
                     comm_consts.KEY_ACTOR_NAME: "", comm_consts.KEY_ACTOR_RACE: "None",
                     comm_consts.KEY_ACTOR_VOICETYPE: "None", comm_consts.KEY_ACTOR_GENDER: 0})
    gm = _gm()
    with caplog.at_level(logging.WARNING):
        assert gm.load_character(ghost) is None
    assert "no name and no form id" in caplog.text
    gm._GameStateManager__game.load_external_character_info.assert_not_called()


def test_a_name_of_none_counts_as_no_name():
    ghost = _json(**{comm_consts.KEY_ACTOR_BASEID: 0, comm_consts.KEY_ACTOR_REFID: 0,
                     comm_consts.KEY_ACTOR_NAME: "None"})
    assert _gm().load_character(ghost) is None


def test_a_real_character_still_loads():
    assert _gm().load_character(_json()) is not None


def test_a_name_alone_or_an_id_alone_is_still_a_character():
    # only the two missing together mark the empty report
    assert _gm().load_character(_json(**{comm_consts.KEY_ACTOR_BASEID: 0, comm_consts.KEY_ACTOR_REFID: 0})) is not None
    assert _gm().load_character(_json(**{comm_consts.KEY_ACTOR_NAME: ""})) is not None


def test_the_player_is_never_dropped():
    player = _json(**{comm_consts.KEY_ACTOR_BASEID: 0, comm_consts.KEY_ACTOR_REFID: 0,
                      comm_consts.KEY_ACTOR_NAME: "", comm_consts.KEY_ACTOR_ISPLAYER: True})
    assert _gm().load_character(player) is not None
