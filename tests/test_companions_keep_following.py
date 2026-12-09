"""The game's companions never stop following because of anything said in a conversation.

Leaving Bunker Hill, the player said "See yous later" to the settlers there; Piper, Nick and the pilot each answered
with [stay], and the player flew on without knowing two companions had been left behind - one of them found again
only at another settlement. Decided with the player: a companion follows until dismissed from the game's own
companion menu. Their [stay] is not sent, a spoken "wait here" or "stop following" is not sent to them, and they are
told so. Settlers who follow the player are not companions: they stay when told, as before.
"""
import copy

import pytest

from src import outfit_orders
from src.http.communication_constants import communication_constants as cc
from src.inventory_context import companion_rule, following_rule, is_companion, send_item_action
from src.radio_contacts import FULL_REF_ID_KEY
from tests.test_mic_turns import _player_input
from tests.test_open_mic_join import LYDIA, _names, called  # noqa: F401  (fixture)

STAY = cc.ACTION_NPC_MOVE_PREFIX + "stay"
FOLLOW = cc.ACTION_NPC_MOVE_PREFIX + "follow"


class Person:
    def __init__(self, name, faction="", ref="FF000001"):
        self.name = self.prompt_name = name
        self._values = {cc.KEY_ACTOR_FACTION: faction, FULL_REF_ID_KEY: ref}
        self.is_teammate = True

    def get_custom_character_value(self, key):
        return self._values.get(key)


@pytest.fixture
def orders():
    outfit_orders.reset_for_tests()
    outfit_orders.set_supported(True)
    outfit_orders.set_items_supported(True)
    yield
    outfit_orders.reset_for_tests()


class TestWhoIsACompanion:

    @pytest.mark.parametrize("name", ["Piper", "Nick Valentine", "Preston Garvey", "Cait"])
    def test_the_games_companions(self, name):
        assert is_companion(Person(name))

    def test_one_the_game_has_as_its_companion(self):
        assert is_companion(Person("Ivy", faction="companion"))

    def test_a_settler_following_the_player_is_not_one(self):
        assert not is_companion(Person("Blanche Mead"))


class TestTheirStayIsNotSent:

    def test_a_companions_stay_goes_nowhere(self, orders):
        how = send_item_action({"identifier": STAY}, Person("Piper"))
        assert how.startswith("not sent")
        assert outfit_orders.take_orders() == []
        assert any("Piper" in n and "following" in n for n in outfit_orders.take_notes())

    def test_a_settlers_stay_is_sent_as_before(self, orders):
        assert send_item_action({"identifier": STAY}, Person("Blanche Mead")) == "ordered"
        assert [a for _, a in outfit_orders.take_orders()] == [STAY]

    def test_a_companions_follow_is_sent_as_before(self, orders):
        assert send_item_action({"identifier": FOLLOW}, Person("Piper")) == "ordered"


class TestTheyAreTold:

    def test_the_rule_names_them_and_the_menu(self):
        rule = companion_rule(["Piper", "Nick Valentine"])
        assert "Piper" in rule and "Nick Valentine" in rule
        assert "companion menu" in rule and "[stay]" in rule and "goodbye" in rule.lower()

    def test_no_companions_nothing_said(self):
        assert companion_rule([]) == ""

    def test_they_are_not_given_the_settlers_way_to_stop(self):
        assert following_rule([]) == ""


class TestASpokenStay:

    def test_wait_here_to_a_companion_is_not_sent(self, called, orders):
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
            if c.name == "Lydia":
                c.set_custom_character_value(FULL_REF_ID_KEY, LYDIA)
                c.set_custom_character_value(cc.KEY_ACTOR_FACTION, "companion")
        outfit_orders.take_orders()
        before = len(asked)
        stt.say("Lydia, wait here.")
        reply = gm.player_input(_player_input())
        sent = list(zip(reply.get(outfit_orders.KEY_REPLY_REFS, []), reply.get(outfit_orders.KEY_REPLY_ACTIONS, [])))
        sent += outfit_orders.take_orders()
        assert [a for _, a in sent if a == STAY] == [], sent
        assert len(asked) > before
        events = asked[-1].split("<events>", 1)[1] if "<events>" in asked[-1] else asked[-1]
        assert "Lydia" in events and "following" in events
