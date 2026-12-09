"""Open mic, phase 5: those who stood near while the player spoke on the radio heard the player's side of it.

A call is one to one, and when it is hung up those in earshot have heard what the player said - only that; the
other end was in the player's ear. The rules have noted this in the log ("call ended - Bob heard your side")
since the live link came in. Now it reaches them: the next time the player talks with one of them, within ten
minutes, they are told what they overheard, as something overheard, once.
"""
import copy
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink, overheard_event

BOB, PIPER, RELAY = "000028F6", "00002F1E", "FF000A11"
T0 = datetime(2026, 12, 3, 13, 0, 0)


def npc(ref, name, hears=True):
    return {"ref": ref, "name": name, "distance": 2.0 if hears else 30.0, "degrees": 40.0, "in_cone": False,
            "hears": hears, "follower": False, "in_convo": False, "dead": False, "speaker": True}


def picture(*npcs, ids=(), player_in=False, names=None):
    convo = {"player_in": player_in, "ids": list(ids)}
    if names:
        convo["names"] = names
    return {"v": 12, "look": None, "menus": [], "open_mic_start": True, "convo": convo, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=False)

    def a_call_with_bob_near(self, *lines, others=()):
        on_call = picture(npc(BOB, "Bob"), *others, ids=[RELAY], player_in=True, names={RELAY: "Mantella Radio"})
        self.hold(on_call, 2)
        for line in lines:
            self.say(line)
            self.hold(on_call, 2)
        self.hold(picture(npc(BOB, "Bob"), *others), 2)             # hung up


@pytest.fixture
def w():
    return World()


class TestWhoHeardWhat:

    def test_the_one_standing_near_heard_the_players_side(self, w):
        w.a_call_with_bob_near("Heather, are you there?", "We are under attack at the checkpoint")
        assert w.link.overheard_for([0x28F6]) == [
            (0x28F6, "Heather, are you there? / We are under attack at the checkpoint")]

    def test_they_are_told_once(self, w):
        w.a_call_with_bob_near("Heather, are you there?")
        w.link.overheard_for([0x28F6])
        assert w.link.overheard_for([0x28F6]) == []

    def test_one_who_was_out_of_earshot_heard_nothing(self, w):
        w.a_call_with_bob_near("Heather, are you there?", others=[npc(PIPER, "Piper", hears=False)])
        assert w.link.overheard_for([0x2F1E]) == []

    def test_a_call_with_nothing_said_leaves_nothing(self, w):
        w.a_call_with_bob_near()
        assert w.link.overheard_for([0x28F6]) == []

    def test_after_ten_minutes_it_is_forgotten(self, w):
        w.a_call_with_bob_near("Heather, are you there?")
        w.t += timedelta(seconds=LiveLink.OVERHEARD_SECONDS + 1)
        assert w.link.overheard_for([0x28F6]) == []

    def test_others_asked_about_keep_theirs(self, w):
        w.a_call_with_bob_near("Heather, are you there?", others=[npc(PIPER, "Piper")])
        assert [ref for ref, _ in w.link.overheard_for([0x2F1E])] == [0x2F1E]
        assert [ref for ref, _ in w.link.overheard_for([0x28F6])] == [0x28F6]


class TestHowItIsPutToThem:

    def test_as_something_overheard_and_only_the_players_side(self):
        text = overheard_event("Bob", "Sebastian", "Heather, are you there? / We are under attack")
        assert "Bob" in text and "Sebastian" in text and "Heather, are you there?" in text
        assert "overheard" in text and "other end" in text


class FakeLink:
    def __init__(self, overheard):
        self._overheard = overheard

    def overheard_for(self, ref_ids):
        out = [(r, t) for r, t in self._overheard if r in list(ref_ids)]
        self._overheard = [x for x in self._overheard if x not in out]
        return out

    def opening_line_for(self, ref_ids):
        return None

    def __getattr__(self, name):
        return lambda *a, **k: None


from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: E402,F401  (a scripted model)


class TestTheConversationThatFollows:

    def test_the_one_who_overheard_is_told_as_it_starts(self, scripted_game_manager, monkeypatch,
                                                         example_start_conversation_request):
        import src.live_link as live_module
        from src.http.communication_constants import communication_constants as cc
        from tests.test_conversation_flows import _dump
        start = _dump(example_start_conversation_request)
        guard = next(a for a in start[cc.KEY_ACTORS] if not a.get(cc.KEY_ACTOR_ISPLAYER))
        guard[cc.KEY_ACTOR_REFID] = 0x0001A2B3
        monkeypatch.setattr(live_module, "live_link", FakeLink([(0x0001A2B3, "Heather, are you there?")]))
        gm = scripted_game_manager
        told = []
        import src.conversation.context as context_module
        real = context_module.Context.add_ingame_event
        monkeypatch.setattr(context_module.Context, "add_ingame_event",
                            lambda self, text: (told.append(text), real(self, text))[1])
        gm.start_conversation(copy.deepcopy(start))
        assert any("overheard" in t and "Heather, are you there?" in t and guard[cc.KEY_ACTOR_NAME] in t
                   for t in told), told

    def test_with_nothing_overheard_nothing_is_said_of_it(self, scripted_game_manager, monkeypatch,
                                                          example_start_conversation_request):
        import src.live_link as live_module
        from tests.test_conversation_flows import _dump
        monkeypatch.setattr(live_module, "live_link", FakeLink([]))
        told = []
        import src.conversation.context as context_module
        real = context_module.Context.add_ingame_event
        monkeypatch.setattr(context_module.Context, "add_ingame_event",
                            lambda self, text: (told.append(text), real(self, text))[1])
        scripted_game_manager.start_conversation(_dump(example_start_conversation_request))
        assert not any("overheard" in t for t in told), told
