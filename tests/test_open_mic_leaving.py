"""Open mic, phase 3: walking away really thins out and ends a conversation.

The rules have said "drops out (out of earshot 20 s)" and "END (walked away)" in the log since the live link
came in, and nothing acted on them: a conversation held on to everyone until the player was fifty metres off.
Now someone in a conversation of several who has been out of earshot for twenty seconds, while another in it
still hears the player, leaves it; and when nobody in it has heard the player for thirty seconds and nothing was
said, it ends, with a parting word from the one last speaking.

Never by distance: the pilot (far off by design, on the radio), anyone following the player (they are catching
up, or aboard the aircraft), a radio call, a conversation the player is not in. Someone who has just spoken, or
been spoken to, is not out of it.
"""
import logging
import pathlib
import re
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (a scripted model: no test reaches the model service)

PIPER, BOB, PILOT, RELAY = "00002F1E", "000028F6", "FF06EBC7", "FF000A11"
T0 = datetime(2026, 12, 3, 12, 0, 0)


def npc(ref, name, hears=True, follower=False, distance=None):
    return {"ref": ref, "name": name, "distance": distance if distance is not None else (2.0 if hears else 25.0),
            "degrees": 20.0, "in_cone": False, "hears": hears, "follower": follower, "in_convo": True,
            "dead": False, "speaker": True}


def picture(*npcs, ids=(), player_in=True, starts=True, names=None):
    convo = {"player_in": player_in, "ids": list(ids)}
    if names:
        convo["names"] = names
    return {"v": 12, "look": None, "menus": [], "open_mic_start": starts, "convo": convo, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)
        self.left: list[str] = []
        self.ended = 0
        self.link.on_left = self.left.append
        self.link.on_walked_away = self._end

    def _end(self):
        self.ended += 1

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)


@pytest.fixture
def w():
    return World()


def both_near():
    return picture(npc(PIPER, "Piper"), npc(BOB, "Bob"), ids=[PIPER, BOB])


def bob_gone():
    return picture(npc(PIPER, "Piper"), npc(BOB, "Bob", hears=False), ids=[PIPER, BOB])


class TestOneOfSeveralDropsOut:

    def test_out_of_earshot_twenty_seconds_while_another_still_hears(self, w):
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 19)
        assert w.left == []
        w.hold(bob_gone(), 3)
        assert w.left == [BOB]

    def test_once(self, w):
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 40)
        assert w.left == [BOB]

    def test_it_is_said_in_the_log(self, w, caplog):
        caplog.set_level(logging.INFO, logger="Mantella")
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 22)
        assert any("Bob leaves the conversation" in r.getMessage() for r in caplog.records)

    def test_back_in_earshot_in_time_he_stays(self, w):
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 15)
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 15)
        assert w.left == []

    def test_one_who_has_just_spoken_is_not_out_of_it(self, w):
        w.hold(both_near(), 2)
        w.hold(bob_gone(), 15)
        w.link.replied("0028F6", seconds=4.0)               # his line, as Mantella knows him
        w.hold(bob_gone(), 15)
        assert w.left == []
        w.hold(bob_gone(), 12)
        assert w.left == [BOB]

    def test_the_only_one_in_it_does_not_drop_out(self, w):
        only = picture(npc(BOB, "Bob", hears=False), ids=[BOB])
        w.hold(picture(npc(BOB, "Bob"), ids=[BOB]), 2)
        w.hold(only, 25)
        assert w.left == []

    def test_nobody_drops_while_nobody_hears(self, w):
        w.hold(both_near(), 2)
        w.hold(picture(npc(PIPER, "Piper", hears=False), npc(BOB, "Bob", hears=False), ids=[PIPER, BOB]), 25)
        assert w.left == []

    def test_the_pilot_is_never_dropped_for_being_far(self, w):
        far = picture(npc(PIPER, "Piper"), npc(PILOT, "My Pilot", hears=False, distance=2000.0), ids=[PIPER, PILOT])
        w.hold(far, 60)
        assert w.left == []

    def test_the_pilot_out_of_sight_altogether_is_never_dropped(self, w):
        w.hold(picture(npc(PIPER, "Piper"), npc(PILOT, "My Pilot"), ids=[PIPER, PILOT]), 2)
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER, PILOT], names={PILOT: "My Pilot"}), 60)
        assert w.left == []

    def test_one_following_the_player_is_never_dropped(self, w):
        w.hold(picture(npc(PIPER, "Piper", follower=True), npc(BOB, "Bob"), ids=[PIPER, BOB]), 2)
        w.hold(picture(npc(PIPER, "Piper", hears=False, follower=True), npc(BOB, "Bob"), ids=[PIPER, BOB]), 60)
        assert w.left == []

    def test_not_on_a_radio_call(self, w):
        w.hold(picture(npc(BOB, "Bob", hears=False), ids=[RELAY, BOB], names={RELAY: "Mantella Radio"}), 60)
        assert w.left == [] and w.ended == 0

    def test_not_from_a_conversation_the_player_is_not_in(self, w):
        w.hold(picture(npc(PIPER, "Piper"), npc(BOB, "Bob", hears=False), ids=[PIPER, BOB], player_in=False), 60)
        assert w.left == [] and w.ended == 0

    def test_not_when_the_plugin_says_the_open_mic_does_not_act(self, w):
        w.hold(picture(npc(PIPER, "Piper"), npc(BOB, "Bob", hears=False), ids=[PIPER, BOB], starts=False), 60)
        assert w.left == [] and w.ended == 0


class TestWalkingAwayEndsIt:

    def gone(self):
        return picture(npc(PIPER, "Piper", hears=False), ids=[PIPER])

    def test_nobody_in_it_has_heard_the_player_for_thirty_seconds(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 29)
        assert w.ended == 0
        w.hold(self.gone(), 3)
        assert w.ended == 1

    def test_once(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 90)
        assert w.ended == 1

    def test_not_while_the_player_is_still_talking_to_them(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 25)
        w.link.said("Can you still hear me?", start=w.t - timedelta(seconds=1), end=w.t, idle=False)
        w.hold(self.gone(), 25)
        assert w.ended == 0
        w.hold(self.gone(), 8)
        assert w.ended == 1

    def test_not_while_one_of_them_is_still_speaking(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 25)
        w.link.replied("002F1E", seconds=6.0)
        w.hold(self.gone(), 25)
        assert w.ended == 0

    def test_a_conversation_with_the_pilot_far_off_never_ends_this_way(self, w):
        w.hold(picture(npc(PILOT, "My Pilot", hears=False, distance=2000.0), ids=[PILOT]), 120)
        assert w.ended == 0

    def test_a_follower_in_it_never_ends_it(self, w):
        w.hold(picture(npc(PIPER, "Piper", hears=False, follower=True), ids=[PIPER]), 120)
        assert w.ended == 0

    def test_the_next_conversation_can_end_the_same_way(self, w):
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 35)
        w.hold(picture(npc(PIPER, "Piper", hears=False), ids=[], player_in=False), 5)
        w.hold(picture(npc(PIPER, "Piper"), ids=[PIPER]), 2)
        w.hold(self.gone(), 35)
        assert w.ended == 2


class TestTheServerActsOnIt:

    def test_the_one_who_left_is_ordered_out_of_the_games_conversation(self, default_game_manager, monkeypatch):
        import src.live_link as live_module
        from src import outfit_orders
        gm = default_game_manager
        assert live_module.live_link.on_left is not None and live_module.live_link.on_walked_away is not None
        outfit_orders.reset_for_tests()
        try:
            outfit_orders.set_supported(True)
            gm._open_mic_left(BOB)
            reply = outfit_orders.attach({})
            assert reply[outfit_orders.KEY_REPLY_REFS] == [0x28F6]
            assert reply[outfit_orders.KEY_REPLY_ACTIONS] == ["mantella_open_mic_leave"]
        finally:
            outfit_orders.reset_for_tests()         # a failure above must not leave an order for later tests

    def test_walking_away_ends_the_running_conversation(self, scripted_game_manager,
                                                        example_start_conversation_request):
        # quietly: nobody in it can hear a parting word (tests/test_open_mic_review_fixes.py)
        from tests.test_conversation_flows import _dump
        gm = scripted_game_manager
        gm.start_conversation(_dump(example_start_conversation_request))
        talk = gm._GameStateManager__talk
        assert not talk.has_already_ended
        gm._open_mic_walked_away(wait=True)
        assert talk.has_already_ended

    def test_with_nothing_running_walking_away_does_nothing(self, default_game_manager):
        default_game_manager._open_mic_walked_away(wait=True)       # no exception


# --- the game's side (scripts v192): read, not run ---------------------------------------------------------------
_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _fn(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*(?:[\w\[\]]+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", code, re.S)
    assert m, name
    return m.group(0)


class TestTheGameTakesThemOut:

    CONV = _code("MantellaConversation.psc")

    def test_the_order_rides_on_any_reply_like_the_others_addressed_to_one_actor(self):
        f = _fn(self.CONV, "ApplyOutfitOrders")
        assert re.search(r'elseif\s+order\s*==\s*"mantella_open_mic_leave"\s+OpenMicLeave\(who\)', f)

    def test_only_one_of_several_and_never_the_player_or_on_a_call(self):
        f = _fn(self.CONV, "OpenMicLeave")
        for check in ("who == playerRef", "_isRadioCall", "Participants.Find(who) < 0", "Participants.GetSize() <= 2"):
            assert check in f, check
        assert "RemoveActorsFromConversation(" in f

    def test_one_following_the_player_stays_whatever_the_server_says(self):
        f = _fn(self.CONV, "OpenMicLeave")
        assert "who.IsPlayerTeammate()" in f and "IsFpvPilot(who)" in f
