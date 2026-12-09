"""A player's own wordings for the spoken commands: added on a page, stored, and heard by the commands."""
import pytest

from src import reading, spoken_phrases
from src.flight_command import (CANCEL_PHRASES, READY_PHRASES, TRIGGERS, is_cancel, is_ready, resolve_destination,
                                resolve_order)

SETTLEMENTS = ["Sanctuary", "Spectacle Island"]


@pytest.fixture
def own(tmp_path):
    spoken_phrases.use_folder(tmp_path)
    yield tmp_path
    spoken_phrases.reset_for_tests()


class TestTheStore:
    def test_a_wording_is_kept_for_the_next_start(self, own):
        assert spoken_phrases.add("flight_go", "  Wing it OVER to! ") == ""
        assert spoken_phrases.added("flight_go") == ("wing it over to",)
        spoken_phrases.use_folder(own)                      # the next start
        assert spoken_phrases.added("flight_go") == ("wing it over to",)

    def test_one_already_in_the_list_is_refused(self, own):
        assert "already" in spoken_phrases.add("flight_ready", "Punch it", READY_PHRASES)
        spoken_phrases.add("flight_ready", "gun it", READY_PHRASES)
        assert "already" in spoken_phrases.add("flight_ready", "gun it", READY_PHRASES)

    def test_nothing_a_whole_speech_and_an_unknown_command_are_refused(self, own):
        assert spoken_phrases.add("flight_go", " ?! ") != ""
        assert spoken_phrases.add("flight_go", "one two three four five six seven eight nine") != ""
        assert spoken_phrases.add("no_such_command", "hello there") == "No such command."
        assert spoken_phrases.added("flight_go") == ()

    def test_only_the_players_own_can_be_taken_out(self, own):
        spoken_phrases.add("flight_cancel", "abort abort")
        assert spoken_phrases.remove("flight_cancel", "Abort, abort!") is True
        assert spoken_phrases.added("flight_cancel") == ()
        assert spoken_phrases.remove("flight_cancel", CANCEL_PHRASES[0]) is False

    def test_without_a_folder_there_are_none_and_none_can_be_added(self):
        spoken_phrases.reset_for_tests()
        assert spoken_phrases.added("flight_go") == () and spoken_phrases.add("flight_go", "wing it to") != ""
        assert spoken_phrases.with_added("flight_go", TRIGGERS) == TRIGGERS

    def test_the_longest_of_the_players_own_comes_first(self, own):
        spoken_phrases.add("flight_go", "wing to")
        spoken_phrases.add("flight_go", "wing it over to")
        assert spoken_phrases.with_added("flight_go", ("fly to",)) == ("wing it over to", "wing to", "fly to")


class TestTheCommandsHearThem:
    def test_a_flight_request_in_the_players_own_words(self, own):
        assert resolve_destination("Wing it over to Sanctuary", SETTLEMENTS) is None
        spoken_phrases.add("flight_go", "wing it over to")
        found = resolve_destination("Wing it over to Sanctuary", SETTLEMENTS)
        assert found and found.name == "Sanctuary"
        spoken_phrases.remove("flight_go", "wing it over to")
        assert resolve_destination("Wing it over to Sanctuary", SETTLEMENTS) is None

    def test_yes_and_no_in_the_players_own_words(self, own):
        assert not is_ready("Giddy up") and not is_cancel("Abort abort")
        spoken_phrases.add("flight_ready", "giddy up", READY_PHRASES)
        spoken_phrases.add("flight_cancel", "abort abort", CANCEL_PHRASES)
        assert is_ready("Giddy up!") and is_cancel("Abort, abort.")
        assert is_ready("Ready") and is_cancel("Cancel that")          # the lists in the code still work

    def test_an_order_to_the_pilot_in_the_players_own_words(self, own):
        assert resolve_order("Scoop me up") is None
        spoken_phrases.add(spoken_phrases.ORDER_PREFIX + "pickup", "scoop me up")
        order = resolve_order("Scoop me up")
        assert order is not None and order.plugin == "pickup"

    def test_reading_aloud_in_the_players_own_words(self, own):
        assert not reading.wants_read_aloud("Give me the gist")
        spoken_phrases.add("read_aloud", "give me the gist")
        spoken_phrases.add("read_stop", "zip it")
        assert reading.wants_read_aloud("Give me the gist") and reading.wants_stop_reading("Zip it")
        assert reading.wants_read_aloud("Read this out")
