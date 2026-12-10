"""Regression tests for the code-review findings on the flight/parser commit."""
import re
from unittest.mock import MagicMock

from src.flight_events import rewrite_seat_events, FlightTransition
from src.llm.output.actions_parser import actions_parser
from src.llm.output.output_parser import sentence_generation_settings
from src.llm.sentence_content import SentenceContent


# --- finding 2: one-word dialogue swallowed as an action ---------------------

def _action(key, identifier):
    a = MagicMock()
    a.keyword = key
    a.identifier = identifier
    a.name = key
    a.suppress_response = False
    a.is_interrupting = False
    return a


def _run_parser(actions, text):
    p = actions_parser(actions)
    settings = MagicMock(spec=sentence_generation_settings)
    settings.current_speaker = MagicMock()
    settings.sentence_type = MagicMock()
    content = MagicMock(spec=SentenceContent)
    content.text = text
    content.actions = []
    return p.modify_sentence_content(content, None, settings)[0]


ACTIONS = [_action("EndConversation", "mantella_end_conversation"),
           _action("Listen", "mantella_listen"),
           _action("Vision", "mantella_vision")]


class TestBareKeywordIsRestricted:

    def test_listen_as_dialogue_is_not_an_action(self):
        # "Listen." is an ordinary NPC line and must be spoken, not dispatched.
        out = _run_parser(ACTIONS, "Listen.")
        assert out.actions == []
        assert out.text == "Listen."

    def test_endconversation_bare_still_fires(self):
        out = _run_parser(ACTIONS, "EndConversation.")
        assert out.actions == [{'identifier': 'mantella_end_conversation'}]
        assert out.text == ""

    def test_colon_form_still_fires_for_all(self):
        out = _run_parser(ACTIONS, "Listen: ")
        assert out.actions == [{'identifier': 'mantella_listen'}]


# --- finding 6: the player's own boarding never matched ----------------------

class TestPlayerSeatEvent:

    def test_player_resting_on_vertibird_is_rewritten(self):
        out = rewrite_seat_events(
            ["The player rested on / used a(n) Personal Vertibird."],
            is_flying=True)
        assert out == ["The player took their seat in the vertibird."]

    def test_player_resting_on_power_armor_seat_is_rewritten(self):
        out = rewrite_seat_events(
            ["The player rested on / used a(n) Power Armor."], is_flying=True)
        assert out == ["The player took their seat in the vertibird."]

    def test_player_using_ordinary_furniture_is_untouched(self):
        out = rewrite_seat_events(
            ["The player rested on / used a(n) Dirty Mattress."], is_flying=True)
        assert out == ["The player rested on / used a(n) Dirty Mattress."]

    def test_none_events_are_tolerated(self):
        # finding 4: a request without the events key reaches this as None.
        assert rewrite_seat_events(None, is_flying=True) == []


# --- finding 5: unknown context must not fabricate a landing -----------------

class TestUnknownObservation:

    def test_observe_none_is_ignored(self):
        t = FlightTransition()
        t.observe(False)
        t.observe(True)                      # airborne
        assert t.observe(None) == ""         # batch without context values
        assert t.observe(True) == ""         # still airborne - no fake relanding
        assert "landed" in t.observe(False).lower()
