"""Calling everyone near: "Hey everyone", "Hey guys", "Listen up, all of you".

Decided with the player: a greeting to everyone brings everyone within five metres who can hear the player into
the conversation - not a radiant chat among themselves, the player's own. With nothing running it starts with the
one looked at (else the nearest) and brings the others in; in a running conversation it brings in whoever is not
in it yet. Anyone further off is still called by name or by a look. Before, "Hey guys" was a hail for the one
looked at alone.
"""
from datetime import timedelta

import pytest

from src.open_mic_rules import calls_everyone
from tests.test_open_mic_join import NICK, PIPER, World, npc, picture, w  # noqa: F401  (fixture)

A, B, C, FAR, CAT = "FF00A001", "FF00A002", "FF00A003", "FF00A009", "FF00A0CA"


def crowd(look=None):
    """Three settlers within five metres, one at nine metres, and a cat at one metre."""
    cat = npc(CAT, "Cat", distance=1.0)
    cat["speaker"] = False
    return [npc(A, "Settler", distance=2.0, degrees=40.0), npc(B, "Settler", distance=3.5, degrees=5.0),
            npc(C, "Settler", distance=4.8, degrees=60.0), npc(FAR, "Settler", distance=9.0), cat]


def joins(link, text):
    out = []
    while True:
        join = link.take_join(text)
        if not join:
            return out
        out.append(join["ref"])


class TestWhatCallsEveryone:

    @pytest.mark.parametrize("text", [
        "Hey everyone", "Hey everybody, listen up", "Hey all", "Hey guys", "Hi folks!", "Hello everyone.",
        "Evening all", "Morning, everyone", "Hey y'all", "Everyone, listen up", "Listen up, everyone",
        "Hey you guys, come here", "Okay. Hey everyone, gather round", "Alright everybody, listen",
    ])
    def test_called(self, text):
        assert calls_everyone(text), text

    @pytest.mark.parametrize("text", [
        "Everyone is here", "Is everyone okay?", "I told everybody already", "Hey Piper",
        "All of them were raiders", "Thanks guys for the help yesterday at the farm",
        "Hey, everything alright?", "Hey you", "That's all",
    ])
    def test_not_called(self, text):
        assert not calls_everyone(text), text


class TestWithNothingRunning:

    def test_it_starts_with_the_one_looked_at_and_brings_the_rest_in(self, w):
        w.hold(picture(*crowd(), look=B))
        w.say("Hey everyone", idle=True)
        assert w.link.take_order()["ref"] == B
        w.t += timedelta(seconds=3)
        assert joins(w.link, "Hey everyone") == [A, C]

    def test_with_nobody_looked_at_it_starts_with_the_nearest(self, w):
        w.hold(picture(*crowd(), look=None))
        w.say("Hey guys", idle=True)
        assert w.link.take_order()["ref"] == A
        w.t += timedelta(seconds=3)
        assert joins(w.link, "Hey guys") == [B, C]

    def test_nobody_within_five_metres_calls_nobody_of_the_crowd(self, w):
        w.hold(picture(npc(FAR, "Settler", distance=9.0), look=None))
        w.say("Hey everyone", idle=True)
        assert w.link.take_order() is None


class TestInARunningConversation:

    def test_everyone_near_who_is_not_in_it_is_brought_in(self, w):
        w.talking_with_piper(*crowd(), look=B)
        w.say("Hey everyone, gather round")
        assert sorted(joins(w.link, "Hey everyone, gather round")) == sorted([A, B, C])

    def test_who_is_in_it_already_is_not_brought_in_again(self, w):
        near = [npc(PIPER, "Piper", in_convo=True, degrees=5.0), npc(NICK, "Nick Valentine", distance=3.0, in_convo=True),
                npc(A, "Settler", distance=2.0)]
        w.hold(picture(*near, look=PIPER, ids=[PIPER, NICK], player_in=True))
        w.say("So what's the story today?")
        w.hold(picture(*near, look=PIPER, ids=[PIPER, NICK], player_in=True))
        w.say("Hey guys")
        assert joins(w.link, "Hey guys") == [A]

    def test_the_line_is_logged_as_said_to_everyone(self, w, caplog):
        import logging
        caplog.set_level(logging.INFO, logger="Mantella")
        w.talking_with_piper(*crowd(), look=B)
        w.say("Hey everyone")
        assert any('"Hey everyone"' in r.getMessage() and "(everyone)" in r.getMessage() for r in caplog.records)
