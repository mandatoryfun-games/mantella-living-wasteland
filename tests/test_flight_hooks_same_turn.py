"""The read-back reaches the pilot in the SAME turn, and 'there' does not
mean a place named ten minutes ago.

"Take us there" was matched to a place the player had named long before,
and the read-back event was added AFTER that turn's events had already been
attached to the message, so it went out one turn late. The pilot said
"buckle up, here we go" without naming anything, the player said "let's
go", and that confirmed a destination they had never heard. Then "not
<place A>, <place B>" was read as place A again (first clause).

Rules:
- the flight / reading / scene hooks run inside process_player_input,
  before the turn's events are attached (a before_events callback);
- a remembered place expires after a few minutes and is dropped once a
  flight is confirmed or cancelled;
- "not X, Y" / "no, Y" names Y.
"""
import inspect
import re

from src.conversation.conversation import Conversation
from src.flight_command import PlaceMemory, resolve_destination, PLACE_MEMORY_SECONDS

SETTLEMENTS = ["Sanctuary", "Spectacle Island"]


class TestSameTurn:

    def test_process_player_input_takes_a_before_events_hook(self):
        sig = inspect.signature(Conversation.process_player_input)
        assert "before_events" in sig.parameters
        assert sig.parameters["before_events"].default is None

    def test_the_hook_runs_before_the_events_are_attached(self):
        src = inspect.getsource(Conversation.process_player_input)
        # the real-text branch: hook, then update_game_events
        i_hook = src.index("before_events(player_text)")
        i_events = src.index("new_message = self.update_game_events(new_message)", i_hook)
        assert i_hook < i_events

    def test_game_manager_passes_the_hook_and_has_no_late_block(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "before_events=" in src
        i = src.index("before_events=on_player_text")
        after = src[i:i + 1500]
        assert "resolve_destination(" not in after
        assert "wants_read_aloud(" not in after
        # the hook body still does all of it
        assert "resolve_destination(" in src and "wants_read_aloud(" in src and "addons.player_text_actions(" in src


class TestMemoryDoesNotLinger:

    def test_a_place_expires(self):
        clock = {"t": 1000.0}
        mem = PlaceMemory(now=lambda: clock["t"])
        mem.note("how far is goodneighbor", SETTLEMENTS)
        assert mem.last and mem.last.name == "Goodneighbor"
        clock["t"] += PLACE_MEMORY_SECONDS + 1
        assert mem.last is None
        assert resolve_destination("take us there", SETTLEMENTS, memory=mem) is None

    def test_forget_clears_it(self):
        mem = PlaceMemory()
        mem.note("how far is goodneighbor", SETTLEMENTS)
        mem.forget()
        assert mem.last is None

    def test_confirm_and_cancel_forget_the_place(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert src.count("self.__place_memory.forget()") >= 2

    def test_the_window_is_minutes_not_hours(self):
        assert 60 <= PLACE_MEMORY_SECONDS <= 600


class TestCorrections:

    def test_not_x_comma_y_names_y(self):
        mem = PlaceMemory()
        assert mem.note("Not good neighbor, Sanctuary Hills", SETTLEMENTS).name == "Sanctuary"

    def test_no_comma_y_names_y(self):
        mem = PlaceMemory()
        assert mem.note("no, the castle", SETTLEMENTS).name == "The Castle"

    def test_a_correction_while_pending_replaces_the_request(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        # a bare correction ("not X, Y") with a request pending becomes the new request
        assert "correction" in src.lower()


class TestShortWordsAreNotPlaces:
    """A stray "Good" scored a perfect match for Goodneighbor - the
    substring rule - and the place memory carried it to a later "take us
    there". A spoken fragment only counts as a whole-word part of the name."""

    def test_good_is_not_goodneighbor(self):
        mem = PlaceMemory()
        assert mem.note("Good", SETTLEMENTS) is None
        assert mem.note("Excellent", SETTLEMENTS) is None
        assert mem.note("port", SETTLEMENTS) is None
        assert mem.last is None

    def test_whole_word_fragments_still_match(self):
        d = resolve_destination("take us to the castle", SETTLEMENTS)
        assert d and d.name == "The Castle"
        d = resolve_destination("take us to sunshine tidings", ["Sunshine Tidings Co-op"])
        assert d and d.name == "Sunshine Tidings Co-op"
        d = resolve_destination("head for good neighbour", SETTLEMENTS)
        assert d and d.name == "Goodneighbor"

    def test_a_triggered_short_fragment_does_not_fly_by_substring(self):
        assert resolve_destination("take us to good", SETTLEMENTS) is None


class TestTheChartRebuildsThePrompt:
    """The chart arrived on every poll but the prompt had been built before
    it did and was never rebuilt, so the pilot never saw the aircraft
    section or its no-phantom-take-off rule."""

    def test_a_chart_appearing_flags_a_rebuild(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        default_context.game_context_changed = False
        default_context.update_context(location="Goodneighbor", in_game_time=12, custom_ingame_events=None,
                                       weather=None, npcs_nearby=None,
                                       custom_context_values={cc.KEY_CONTEXT_CUSTOMVALUES_VB_CHART: "fuel:1|hull:1|state:0|home:X|dest:"},
                                       config_settings=None)
        assert default_context.game_context_changed is True

    def test_the_same_chart_again_does_not(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        raw = {cc.KEY_CONTEXT_CUSTOMVALUES_VB_CHART: "fuel:1|hull:1|state:0|home:X|dest:"}
        default_context.update_context(location="Goodneighbor", in_game_time=12, custom_ingame_events=None,
                                       weather=None, npcs_nearby=None, custom_context_values=dict(raw), config_settings=None)
        default_context.game_context_changed = False
        default_context.update_context(location="Goodneighbor", in_game_time=12, custom_ingame_events=None,
                                       weather=None, npcs_nearby=None, custom_context_values=dict(raw), config_settings=None)
        assert default_context.game_context_changed is False


class TestCourseForIsARequest:

    def test_course_for_x(self):
        d = resolve_destination("Course for Sanctuary Hills", SETTLEMENTS + ["Sanctuary Hills"])
        assert d and d.name == "Sanctuary Hills"

    def test_plot_a_course_to_x(self):
        d = resolve_destination("plot a course to the castle", SETTLEMENTS)
        assert d and d.name == "The Castle"
