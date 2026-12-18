"""Open mic, phase 6: what a morning's log says of the rules, set against who answered.

154 lines the player said inside a conversation were compared with who then spoke. The rule that stood out: a
name counted only for someone in earshot. The pilot, overhead and on the radio, was in the conversation all along,
and "Oakes, take off", "Oakes circle us", "Oakes leave combat" went to whoever stood beside the player ("last
spoken to", "looked at") in the rules' eyes. And "Oakes" came back from speech-to-text as "Oaks".
"""
import logging
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink
from src.open_mic_rules import called_by_name

NICK, PILOT, CURIE = "00002F25", "FF06EBC7", "00102249"
T0 = datetime(2026, 12, 3, 14, 0, 0)


def npc(ref, name, hears=True):
    return {"ref": ref, "name": name, "distance": 2.0 if hears else 2000.0, "degrees": 5.0, "in_cone": True,
            "hears": hears, "follower": False, "in_convo": True, "dead": False, "speaker": True}


def picture(*npcs, look=None, ids=(), names=None):
    convo = {"player_in": True, "ids": list(ids)}
    if names:
        convo["names"] = names
    return {"v": 12, "look": look, "menus": [], "open_mic_start": True, "convo": convo, "npcs": list(npcs)}


class World:
    def __init__(self):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)
        self.link.alias_for = lambda ref: "Pilot Oakes" if ref == PILOT else None

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=False)


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda text: next(r.getMessage() for r in caplog.records
                             if r.getMessage().startswith(f'LIVE open mic: "{text}"'))


def overhead():
    """Nick beside the player, the pilot in the conversation but nowhere near: overhead, on the radio."""
    return picture(npc(NICK, "Nick Valentine"), look=NICK, ids=[NICK, PILOT], names={PILOT: "My Pilot"})


class TestANameReachesOneInTheConversationThoughTheyAreFarOff:

    @pytest.mark.parametrize("text", ["Oakes, take off", "Oakes, circle us", "Hey Oakes, leave combat"])
    def test_the_pilot_overhead_is_called_by_name(self, lines, text):
        w = World()
        w.hold(overhead(), 2)
        w.say("So what do you make of it?")                 # to Nick, by look
        w.hold(overhead(), 2)
        w.say(text)
        assert '-> to My Pilot "Pilot Oakes" (named)' in lines(text), lines(text)

    def test_and_is_not_brought_in_again(self):
        w = World()
        w.hold(overhead(), 2)
        w.say("Oakes, take off")
        assert not w.link.join_wanted("Oakes, take off")

    def test_with_nobody_in_earshot_at_all(self, lines):
        w = World()
        alone = picture(ids=[PILOT], names={PILOT: "My Pilot"})
        w.hold(alone, 2)
        w.say("Oakes, pick us up")
        assert "(named)" in lines("Oakes, pick us up")

    def test_someone_far_off_who_is_not_in_it_is_not_reached_by_a_name(self, lines):
        w = World()
        w.hold(picture(npc(NICK, "Nick Valentine"), npc(CURIE, "Curie", hears=False), look=NICK, ids=[NICK]), 2)
        w.say("Curie, come here")
        assert "to Curie" not in lines("Curie, come here")

    def test_a_line_that_names_nobody_stays_with_the_one_beside_the_player(self, lines):
        w = World()
        w.hold(overhead(), 2)
        w.say("What do you make of it?")
        assert "-> to Nick Valentine (looked at)" in lines("What do you make of it?")


class TestANameAsItWasHeard:

    def test_a_name_ending_in_es_is_heard_without_the_e(self):
        assert called_by_name("Pilot Oakes", "Oaks, circle us")
        assert called_by_name("Pilot Oakes", "Hey Oaks")
        assert called_by_name("Pilot Oakes", "Oakes, circle us")

    def test_other_names_are_not_loosened(self):
        assert not called_by_name("Nick Valentine", "Nicks, over here")
        assert not called_by_name("Piper", "Pipe, over here")
