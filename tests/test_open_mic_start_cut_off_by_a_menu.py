"""A start by voice that a menu cut off is ordered again once the menu has closed.

The player said "Hey, got some gear for ya" to a settler and opened her inventory at the same moment to hand it
over. The game took the order and started nothing - she was busy with the game's own trade greeting - and when the
inventory closed half a minute later nothing tried again: the words had gone nowhere, and the next "Yo" (said with
the head turned away) started nothing either. Now the order is given again when the menu closes, if she can still
hear the player, nothing else has started and the words are under a minute old. Once only.
"""
import logging
from datetime import timedelta

import pytest

from tests.test_open_mic_start import World, npc, picture

FERN, CODSWORTH = "FF002DC7", "0001CA7D"
WORDS = "Hey, got some gear for ya"


@pytest.fixture
def w():
    return World()


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records]


def ordered_then_trading(w, trade_seconds=30.0):
    """Looked at and spoken to; the plugin takes the order; then her inventory is open this long."""
    w.hold(picture(npc(FERN, "Settler"), look=FERN))
    w.say(WORDS)
    assert w.link.take_order() == {"ref": FERN, "said": WORDS}
    w.hold(picture(npc(FERN, "Settler"), look=None), seconds=1.0)
    w.hold(picture(npc(FERN, "Settler"), look=None, menus=["ContainerMenu"]), seconds=trade_seconds)


class TestOrderedAgain:

    def test_when_the_menu_closes(self, w, lines):
        ordered_then_trading(w)
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=0.5)
        assert w.link.take_order() == {"ref": FERN, "said": WORDS}
        assert any("ordered again" in l and "ContainerMenu" in l for l in lines())

    def test_her_answer_is_to_the_words_that_were_cut_off(self, w):
        ordered_then_trading(w)
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=0.5)
        w.link.take_order()
        assert w.link.opening_line_for([0xFF002DC7 - (1 << 32)]) == WORDS

    def test_once_only(self, w):
        ordered_then_trading(w)
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=0.5)
        w.link.take_order()
        w.hold(picture(npc(FERN, "Settler"), look=None, menus=["ContainerMenu"]), seconds=5.0)
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=0.5)
        assert w.link.take_order() is None


class TestNotOrderedAgain:

    def test_when_the_conversation_started(self, w):
        ordered_then_trading(w, trade_seconds=2.0)
        w.hold(picture(npc(FERN, "Settler", in_convo=True), look=None, ids=[FERN], player_in=True), seconds=1.0)
        w.hold(picture(npc(FERN, "Settler", in_convo=True), look=None, ids=[FERN], player_in=True,
                       menus=["PipboyMenu"]), seconds=2.0)
        w.hold(picture(npc(FERN, "Settler", in_convo=True), look=None, ids=[FERN], player_in=True), seconds=0.5)
        assert w.link.take_order() is None

    def test_when_no_menu_opened(self, w):
        w.hold(picture(npc(FERN, "Settler"), look=FERN))
        w.say(WORDS)
        w.link.take_order()
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=20.0)
        assert w.link.take_order() is None

    def test_when_the_words_are_over_a_minute_old(self, w):
        ordered_then_trading(w, trade_seconds=65.0)
        w.hold(picture(npc(FERN, "Settler"), look=None), seconds=0.5)
        assert w.link.take_order() is None

    def test_when_she_can_no_longer_hear_the_player(self, w):
        ordered_then_trading(w)
        w.hold(picture(npc(FERN, "Settler", hears=False), look=None), seconds=0.5)
        assert w.link.take_order() is None

    def test_when_another_conversation_is_running(self, w):
        ordered_then_trading(w)
        w.hold(picture(npc(FERN, "Settler"), npc(CODSWORTH, "Codsworth", in_convo=True), look=None,
                       ids=[CODSWORTH], player_in=True), seconds=0.5)
        assert w.link.take_order() is None
