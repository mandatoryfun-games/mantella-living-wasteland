"""Speaking to someone who stands near while a conversation runs with others.

The player, talking with their companions, turned to a settler who had been walking behind them and asked her
name. Nothing came of it: a look alone brought nobody into a running conversation, "Hey" with a sentence after it
was no hail, a hail in the second sentence of a line was not read, and the companions - told nothing of who stood
there - answered that nobody did. Told to stop following, she was not: with several in the conversation an order
without a name went to no one, and she had not been told she was following in the first place.

Decided with the player: a line said while looking at someone outside the conversation brings them in when a
model, asked, takes it as said to them - a look alone still does not.
"""
import copy
import logging
from datetime import timedelta

import pytest

from src import outfit_orders
from src.http.communication_constants import communication_constants as cc
from src.live_link import KEY_OPEN_MIC_JOIN as OPEN_MIC_JOIN
from src.open_mic_rules import hails
from src.power_armour_command import Companion, FOLLOW as FOLLOWS, STAY as STAYS, spoken_stay_follow
from src.radio_contacts import FULL_REF_ID_KEY
from src.said_to_them import question
from tests.test_mic_turns import _player_input
from tests.test_open_mic_join import (BOB, LYDIA, LYDIA_REF, NICK, PIPER, SETTLER, World, _names, called, live_lines,  # noqa: F401
                                      npc, picture, said_line, w)

STAY = cc.ACTION_NPC_MOVE_PREFIX + "stay"


class TestAHailAnywhereInTheLine:

    @pytest.mark.parametrize("text", ["I said Settler  Hey Settler, what's your name?", "No, not you. Hey you!",
                                      "Hold on a second. Excuse me, do you live here?"])
    def test_a_later_sentence_that_hails(self, text):
        assert hails(text), text

    @pytest.mark.parametrize("text", ["That was close. Let's hey ho and go", "I told him. He said hello to you",
                                      "Right. You there yet?"])
    def test_a_later_sentence_that_does_not(self, text):
        assert not hails(text), text

    def test_it_brings_the_one_looked_at_in(self, live_lines):
        world = World()
        world.link.alias_for = lambda ref: "Charles Vane" if ref == SETTLER else None
        world.talking_with_piper(npc(SETTLER, "Settler", degrees=5.0), look=SETTLER)
        world.t += timedelta(seconds=30)
        world.hold(picture(npc(PIPER, "Piper", in_convo=True), npc(SETTLER, "Settler", degrees=5.0), look=SETTLER,
                           ids=[PIPER], player_in=True))
        world.say("I said Settler  Hey Settler, what's your name?")
        assert world.link.take_join("I said Settler  Hey Settler, what's your name?")["ref"] == SETTLER


class Asked:
    """The model asked whether a line was meant for the one looked at: what it is asked, and its answer."""

    def __init__(self, answer: bool):
        self.answer = answer
        self.calls: list[tuple[str, str, tuple[str, ...]]] = []

    def __call__(self, said, name, talking_with=()):
        self.calls.append((said, name, tuple(talking_with)))
        return self.answer


class TestALookAndAModelsYes:

    def _looking_at_bob(self, world, check):
        world.link.addressed_check = check
        world.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        world.t += timedelta(seconds=30)                    # no longer just spoken with Piper
        world.hold(picture(npc(PIPER, "Piper", in_convo=True), npc(BOB, "Bob", degrees=5.0), look=BOB,
                           ids=[PIPER], player_in=True))

    def test_a_line_the_model_takes_as_said_to_them_brings_them_in(self, w, live_lines):
        check = Asked(True)
        self._looking_at_bob(w, check)
        w.say("What was your name again?")
        assert w.link.take_join("What was your name again?") == {"ref": BOB, "said": "What was your name again?"}
        assert check.calls == [("What was your name again?", "Bob", ("Piper",))]
        assert any("bringing Bob into the conversation (looked at" in l for l in live_lines())

    def test_one_it_takes_as_said_to_the_others_brings_nobody(self, w):
        check = Asked(False)
        self._looking_at_bob(w, check)
        w.say("I think we should head back soon")
        assert w.link.take_join("I think we should head back soon") is None
        assert len(check.calls) == 1

    def test_no_model_to_ask_and_a_look_alone_brings_nobody_as_before(self, w):
        self._looking_at_bob(w, None)
        w.say("What was your name again?")
        assert w.link.take_join("What was your name again?") is None

    def test_someone_already_in_it_is_not_asked_after(self, w):
        check = Asked(True)
        w.link.addressed_check = check
        w.talking_with_piper(npc(BOB, "Bob"))
        w.say("And then what happened?")
        assert check.calls == []

    def test_the_question_names_who_the_player_is_already_talking_with(self):
        asked = question("What was your name again?", "Bob", ["Piper", "Nick Valentine"])
        assert "Bob" in asked and "Piper" in asked and "Nick Valentine" in asked
        assert "not part of" in asked and "yes or no" in asked
        alone = question("Got any new stock", "Bob")
        assert "were not in a conversation with anyone" in alone


@pytest.mark.private_files
class TestTheRecordedAnswers:
    """The model's own answers to the question for a running conversation (tools/record_meant_for_them.py)."""

    def test_lines_put_to_the_bystander_are_taken_as_theirs(self):
        import json
        import pathlib
        from src.said_to_them import verdict
        from tools.record_meant_for_them import IN_A_TALK_MEANT, IN_A_TALK_NOT_MEANT, wording
        recorded = json.loads((pathlib.Path(__file__).parent / "fixtures" / "meant_for_them.json").read_text(encoding="utf-8"))
        assert recorded["question"] == wording(), "the question changed: run tools/record_meant_for_them.py"
        assert set(recorded["in_a_talk_meant"]) == set(IN_A_TALK_MEANT)
        assert set(recorded["in_a_talk_not_meant"]) == set(IN_A_TALK_NOT_MEANT)
        for line in IN_A_TALK_MEANT:
            answers = recorded["in_a_talk_meant"][line]
            assert len(answers) >= 3 and all(verdict(a) for a in answers), (line, answers)
        for line in IN_A_TALK_NOT_MEANT:
            answers = recorded["in_a_talk_not_meant"][line]
            assert len(answers) >= 3 and not any(verdict(a) for a in answers), (line, answers)


class TestAnOrderWithNoNameGoesToTheOneSpokenTo:

    PIPER_C = Companion("Piper", "00002F1E", False, False)
    SETTLER_C = Companion("Blanche Mead", "FF0903B7", False, False)
    NICK_C = Companion("Nick Valentine", "00002F25", False, False)

    def test_stop_following_with_several_here(self):
        people = [self.PIPER_C, self.SETTLER_C, self.NICK_C]
        assert spoken_stay_follow("Stop following me, settler. Tell me what your name is.", people) == []
        assert spoken_stay_follow("Stop following me, settler. Tell me what your name is.", people,
                                  said_to=self.SETTLER_C) == [(self.SETTLER_C, STAYS)]

    @pytest.mark.parametrize("line", ["Stop following me", "Okay, stop following us.", "Blanche, stop following me"])
    def test_stop_following_is_an_order_to_stay(self, line):
        # the cheat sheet lists it; only the model's own [stay] tag was taken for it
        assert spoken_stay_follow(line, [self.SETTLER_C]) == [(self.SETTLER_C, STAYS)], line

    def test_dont_stop_following_is_no_order(self):
        assert spoken_stay_follow("Don't stop following me", [self.SETTLER_C]) == []

    def test_a_name_said_still_decides(self):
        people = [self.PIPER_C, self.SETTLER_C, self.NICK_C]
        assert spoken_stay_follow("Nick, wait here", people, said_to=self.SETTLER_C) == [(self.NICK_C, STAYS)]

    def test_follow_me_to_the_one_spoken_to(self):
        people = [self.PIPER_C, self.SETTLER_C]
        assert spoken_stay_follow("Follow me", people, said_to=self.PIPER_C) == [(self.PIPER_C, FOLLOWS)]

    def test_the_live_link_says_who_a_line_was_said_to(self, w):
        w.talking_with_piper(npc(BOB, "Bob", degrees=5.0), look=BOB)
        w.say("Hey Bob, stop following me")
        assert w.link.addressee_of("Hey Bob, stop following me") == BOB
        assert w.link.addressee_of("Something nobody said") is None

    def test_through_the_server_the_order_goes_to_them(self, called, monkeypatch):
        gm, stt, link, asked, start, lydia = called
        outfit_orders.reset_for_tests()
        outfit_orders.set_supported(True)
        outfit_orders.set_items_supported(True)
        try:
            link.join = {"ref": LYDIA, "said": "Hey Lydia"}
            stt.say("Hey Lydia")
            reply = gm.player_input(_player_input())
            back = _player_input(reply[cc.KEY_TRANSCRIBE])
            back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]
            back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
            gm.player_input(back)
            assert _names(gm) == ["Guard", "Lydia"]
            talk = gm._GameStateManager__talk
            for c in talk.context.npcs_in_conversation.get_all_characters():
                if not c.is_player_character:
                    c.set_custom_character_value(FULL_REF_ID_KEY, LYDIA if c.name == "Lydia" else "0001A2B3")
            link.addressee_of = lambda text: LYDIA
            outfit_orders.take_orders()
            stt.say("Stop following me. Tell me what your name is.")
            reply = gm.player_input(_player_input())
            # the orders ride on the reply to the game, or wait for the next one
            sent = list(zip(reply.get(outfit_orders.KEY_REPLY_REFS, []), reply.get(outfit_orders.KEY_REPLY_ACTIONS, [])))
            sent += outfit_orders.take_orders()
            assert [action for _, action in sent] == [STAY], sent
            assert sent[0][0] == outfit_orders.signed_ref(LYDIA), sent
        finally:
            outfit_orders.reset_for_tests()


class TestOneWhoFollowsIsToldSo:

    def test_a_settler_who_follows_the_player_is_told_and_how_to_stop(self):
        from src.inventory_context import following_rule
        rule = following_rule(["Blanche Mead"])
        assert "Blanche Mead" in rule and "following the player" in rule and "[stay]" in rule

    def test_nobody_following_nothing_said(self):
        from src.inventory_context import following_rule
        assert following_rule([]) == ""


class TestTheOneSpokenToWhoDidNotComeIn:

    def test_those_in_the_conversation_are_told_who_the_line_was_for(self, called):
        gm, stt, link, asked, start, lydia = called
        before = len(asked)
        link.join = {"ref": LYDIA, "said": "What was your name again?"}
        link.name_of = lambda ref: "Lydia"
        stt.say("What was your name again?")
        reply = gm.player_input(_player_input())
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS])           # the game did not bring her in
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        gm.player_input(back)
        assert len(asked) == before + 1
        events = asked[-1].split("<events>", 1)[1]
        assert "Lydia" in events and "stands near" in events and "not part of this conversation" in events


class TestTheOneLookedAtInTheConversationAnswers:
    """In a group, a line said while looking at one of them is for them: the player asked Bernice, looking at her,
    whether she liked the radio, and Nick answered - the open mic knew whom it was for, the reply was never told."""

    def _with_lydia(self, called):
        gm, stt, link, asked, start, lydia = called
        link.join = {"ref": LYDIA, "said": "Hey Lydia"}
        stt.say("Hey Lydia")
        reply = gm.player_input(_player_input())
        back = _player_input(reply[cc.KEY_TRANSCRIBE])
        back[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS]) + [copy.deepcopy(lydia)]
        back[cc.KEY_CONTEXT] = copy.deepcopy(start[cc.KEY_CONTEXT])
        gm.player_input(back)
        assert _names(gm) == ["Guard", "Lydia"]
        for c in gm._GameStateManager__talk.context.npcs_in_conversation.get_all_characters():
            if not c.is_player_character:
                c.set_custom_character_value(FULL_REF_ID_KEY, LYDIA if c.name == "Lydia" else "0001A2B3")
        link.join = None
        return gm, stt, link, asked

    def _events_of_the_turn(self, called, reason):
        gm, stt, link, asked = self._with_lydia(called)
        link.addressed = lambda text: (LYDIA, reason) if text.strip() == "Do you like the radio?" else None
        stt.say("Do you like the radio?")
        gm.player_input(_player_input())
        return asked[-1].split("<events>", 1)[1] if "<events>" in asked[-1] else ""

    @pytest.mark.parametrize("reason", ["looked at", "named", "hailed"])
    def test_the_one_it_was_said_to_answers_first(self, called, reason):
        events = self._events_of_the_turn(called, reason)
        assert "Lydia" in events and "who answers" in events, events

    @pytest.mark.parametrize("reason", ["last spoken to", "nearest in the conversation", "only one in earshot"])
    def test_a_guess_of_the_rules_tells_nobody_to_answer(self, called, reason):
        assert "who answers" not in self._events_of_the_turn(called, reason)
