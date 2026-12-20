"""The ring is heard only for a call the game is showing.

It was played as the offer went out. The game then looked for the caller, found nobody (an id from a plugin that
had moved in the load order) and dropped the call: the player answered a ring with nobody behind it and got the
switchboard. Drives the real check and the game's follow-up request.
"""
from src.http.communication_constants import communication_constants as cc
from tests.test_incoming_call_path import _check, _manager

ATTACK = "attack|Sanctuary|Raider|5"


def _new_scripts_check(day, skk=""):
    check = _check(day, skk)
    check["mantella_ring_on_confirm"] = True
    return check


def _ringing(name):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_INCOMINGRINGING, cc.KEY_INCOMING_CALLER_NAME: name}


def test_the_offer_alone_is_silent(tmp_path):
    gm = _manager(tmp_path)
    reply = gm.incoming_check(_new_scripts_check(610, ATTACK))
    assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGCALL
    assert gm.rings == []


def test_it_rings_once_the_game_has_found_the_caller(tmp_path):
    gm = _manager(tmp_path)
    name = gm.incoming_check(_new_scripts_check(610, ATTACK))[cc.KEY_INCOMING_CALLER_NAME]
    assert gm.incoming_ringing(_ringing(name))[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_INCOMINGNONE
    assert len(gm.rings) == 1 and gm.rings[0].endswith("incoming_ring.wav")


def test_a_caller_the_game_could_not_find_never_rings(tmp_path):
    gm = _manager(tmp_path)
    name = gm.incoming_check(_new_scripts_check(610, ATTACK))[cc.KEY_INCOMING_CALLER_NAME]
    dropped = _new_scripts_check(610.2)
    dropped["mantella_unresolved_caller"] = name          # what the game sends with its next check
    gm.incoming_check(dropped)
    gm.incoming_ringing(_ringing(name))                   # a late or repeated confirmation changes nothing
    assert gm.rings == []


def test_no_ring_for_somebody_who_is_not_the_one_offered(tmp_path):
    gm = _manager(tmp_path)
    gm.incoming_check(_new_scripts_check(610, ATTACK))
    gm.incoming_ringing(_ringing("Somebody Else"))
    assert gm.rings == []


def test_scripts_from_before_this_still_get_their_ring(tmp_path):
    gm = _manager(tmp_path)
    gm.incoming_check(_check(610, ATTACK))
    assert len(gm.rings) == 1


def test_no_ring_over_a_conversation_that_has_begun(tmp_path):
    from tests.test_incoming_call_path import _Talk
    gm = _manager(tmp_path)
    name = gm.incoming_check(_new_scripts_check(610, ATTACK))[cc.KEY_INCOMING_CALLER_NAME]
    gm._GameStateManager__talk = _Talk()
    gm.incoming_ringing(_ringing(name))
    assert gm.rings == []
