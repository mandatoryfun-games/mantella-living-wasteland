"""A place said on its own is a request, and 'ready' with nothing pending
asks for a destination instead of lifting off.

The pilot asked "where to?", the player answered with a bare place name,
and nothing was held - a bare name only fed the memory. The pilot then
said "course set, ready when you are" on his own, and "let's go" /
"ready" confirmed nothing. "flight to <place>" was not a trigger, and "when" (he had said "say when") was not a ready phrase.

Rules:
- an utterance that IS a place name (nothing else) is a request; the
  read-back makes a false hit cheap;
- "flight to X" is a trigger; "when" / "now" are ready phrases;
- ready with nothing pending hands the pilot an event to ask where to.
"""
import inspect

from src.flight_command import (resolve_destination, is_ready, PlaceMemory,
                                no_course_event)

SETTLEMENTS = ["Sanctuary", "Spectacle Island"]


class TestBareName:

    def test_a_bare_marker_name_is_a_request(self):
        d = resolve_destination("Goodneighbor", SETTLEMENTS)
        assert d and d.name == "Goodneighbor"

    def test_a_bare_settlement_name_is_a_request(self):
        d = resolve_destination("Spectacle Island.", SETTLEMENTS)
        assert d and d.kind == "settlement"

    def test_with_a_little_wrapping(self):
        assert resolve_destination("Goodneighbor, please", SETTLEMENTS).name == "Goodneighbor"
        assert resolve_destination("Kessler, Goodneighbor", SETTLEMENTS).name == "Goodneighbor"

    def test_a_sentence_mentioning_a_place_is_not(self):
        assert resolve_destination("I think we left Cait's power armor at Goodneighbor", SETTLEMENTS) is None
        assert resolve_destination("Goodneighbor is a dump", SETTLEMENTS) is None

    def test_chatter_is_not(self):
        for t in ("Good", "Next stop", "Scrap that.", "Ready", "Let's go"):
            assert resolve_destination(t, SETTLEMENTS) is None, t


class TestPhrases:

    def test_flight_to_is_a_trigger(self):
        assert resolve_destination("Flight to Goodneighbor.", SETTLEMENTS).name == "Goodneighbor"

    def test_when_and_now_are_ready(self):
        assert is_ready("when") and is_ready("Now.") and is_ready("go now")


class TestReadyWithNothingPending:

    def test_the_event_asks_where_to(self):
        e = no_course_event()
        assert "no destination" in e.lower() and "ask" in e.lower()

    def test_game_manager_uses_it(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "no_course_event()" in src
        i = src.index("no_course_event()")
        # 3000: the branch grew remembered-place and companion-suggestion paths in front of the nudge.
        assert "is_ready(text)" in src[i - 3000:i]
