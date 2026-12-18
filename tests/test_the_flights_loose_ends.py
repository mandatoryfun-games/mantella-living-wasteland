"""Four things a flight in game still got wrong after the rework.

- Flown across a worldspace border and put out on landing, the pilot heard only "The vertibird has landed and is back
  on the ground" - not where.
- At The Slog she heard that line and "has set down at The Slog" together: one landing, said twice.
- Landed and asked "are we still flying?", she said "No. We're still on the ground" - her standing line after the
  flight said nobody had given her a destination yet.
- "[neutral: Yeah, we're airborne" - a mood tag written wrong - was spoken as "neutral: Yeah, we're airborne".
"""
from src.face_mood import MOODS, extract_mood
from tests.test_the_pilot_every_turn import STATE_ON_THE_PAD, _start_by_voice, _text
from tests.test_the_pilot_knows_where_she_is import (ABOARD, COMING_IN, CRUISING, FLYING, TAKING_OFF, WHERE_NOW,
                                                     _aircraft, _says, flight)  # noqa: F401  (fixture)


def _fly_across_and_land(flight) -> str:
    """Started by voice on the pad, flown across a border, put out on landing: what she is given from the landing."""
    _start_by_voice(flight, STATE_ON_THE_PAD)
    flight.say("Take us to Finch Farm", "Finch Farm. Say the word.")
    flight.say("Go", "Lifting off.")
    for aircraft in (TAKING_OFF, CRUISING,
                     dict(CRUISING, **{ABOARD: False, FLYING: False, WHERE_NOW: "Far Harbor"}),   # the jump
                     _aircraft(2, True, "Far Harbor", "Finch Farm", 800), COMING_IN):
        flight.aircraft = dict(aircraft)
        flight.say("How far now?", "Not far.")
    flight.aircraft = _aircraft(0, False, "Finch Farm")              # landed, everyone put out
    return _text(flight.say("Here we are.", "Finch Farm."))


class TestTheLanding:

    def test_she_hears_where_it_set_down(self, flight):
        text = _fly_across_and_land(flight)
        assert "has set down at finch farm" in text, text[-700:]

    def test_once(self, flight):
        text = _fly_across_and_land(flight)
        events = text.split("<events>")[-1]
        assert events.count("has set down") + events.count("has landed") == 1, events


class TestALandingBeforeACompanionSpeaksUnasked:
    """In game the landing line was made, and the next turn was a companion carrying the talk on, unasked: such a turn
    hears only events worth speaking up for - "has set down" was not one, it was left out, and the events of that turn
    were then thrown away with it. The player's next line never heard of the landing either."""

    def test_a_landing_is_reason_enough_to_speak(self):
        from src.event_priority import worth_an_unprompted_line
        from src.flight_events import landing_line
        assert worth_an_unprompted_line(landing_line("Visitors Center"))

    def test_what_an_unasked_turn_leaves_out_reaches_the_next_one(self, default_conversation, default_config):
        from src.llm.messages import UserMessage
        conv = default_conversation
        routine = "The player gave Guard a Stimpak."
        conv._Conversation__unprompted_turn = True
        conv.context.add_ingame_event(routine)
        first = conv.update_game_events(UserMessage(default_config, "(A minute goes by.)", "Dragonborn", True))
        assert "gave Guard a Stimpak" not in first.get_ingame_events_text()
        second = conv.update_game_events(UserMessage(default_config, "What now?", "Dragonborn", False))
        assert "gave Guard a Stimpak" in second.get_ingame_events_text()


class TestAfterTheFlight:

    def test_she_is_not_told_nobody_gave_her_a_destination(self, flight):
        text = _fly_across_and_land(flight)
        assert "nobody has given you a destination" not in text
        assert _says(text, "flew") or _says(text, "landed"), text[-700:]


class TestAnOrderAfterAComma:
    """On the radio: "We just need to do a test, circle us" - "I didn't quite catch the order"; "Circle us" alone
    flew. A line was only split at full stops, and speech-to-text writes a comma where a stop was said."""

    import pytest

    @pytest.mark.parametrize("line", ["We just need to do a test, circle us", "Just a test, circle us please"])
    def test_the_order_at_the_end_is_taken(self, line):
        from src.flight_command import resolve_order
        found = resolve_order(line, named=True)
        assert found is not None and found.plugin == "orbit", (line, found)

    @pytest.mark.parametrize("line", ["If we see raiders, land", "When we get there, circle us",
                                      "We should circle back later, maybe"])
    def test_a_condition_or_a_mention_is_no_order(self, line):
        from src.flight_command import resolve_order
        assert resolve_order(line, named=True) is None, line


class TestAMoodWrittenWrong:

    def test_an_unclosed_tag_is_not_spoken(self):
        text, mood = extract_mood("[neutral: Yeah, we're airborne, cruising towards The Slog.")
        assert text == "Yeah, we're airborne, cruising towards The Slog." and mood == MOODS["neutral"]

    def test_the_word_alone_at_the_start(self):
        text, mood = extract_mood("amused: Just don't expect him to look as good in it.")
        assert text == "Just don't expect him to look as good in it." and mood == MOODS["amused"]

    def test_a_sentence_that_only_starts_with_a_mood_word_is_left(self):
        assert extract_mood("Tired of walking, are we?")[0] == "Tired of walking, are we?"
        assert extract_mood("Happy to help.")[0] == "Happy to help."

    def test_the_right_form_as_before(self):
        assert extract_mood("[mood: amused] Lead the way.") == ("Lead the way.", MOODS["amused"])
