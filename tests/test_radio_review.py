"""Defects from a review of the two radio features.

Settlement radios: the prompt was rebuilt on every step near a playing set
(148 of 168 context-only rebuilds that day followed a distance change);
walking out of the 20 m sweep read as switching the set off; the first
ground reading after a flight read as switching one on.

The end phrase during the operator phase reached the LLM's goodbye generator as the 
operator; silence in the operator phase piled nudge messages into the thread; the
radio latch outlived the call.
"""
import pytest

from src.conversation.context import Context
from src.http.communication_constants import communication_constants as comm_consts
from src.pa_radio import RadioLatch
from src.radio_context import RadioSwitchWatch, prompt_reading, METRE
from src.radio_isolation import events_for_radio_call
from src.radio_operator import RadioOperator

NEAR = f"station:diamondcity|song:11|dist:{int(1.0 * METRE)}"
NEAR_STEP = f"station:diamondcity|song:11|dist:{int(1.4 * METRE)}"
FAR = f"station:diamondcity|song:11|dist:{int(14 * METRE)}"
OFF_BESIDE = f"off:{int(1.2 * METRE)}"
OFF_FAR = f"off:{int(12 * METRE)}"


class TestNoRebuildOnEveryStep:

    def test_a_distance_tick_is_not_a_prompt_change(self):
        assert prompt_reading(NEAR) == prompt_reading(NEAR_STEP)

    def test_out_of_earshot_is_nothing(self):
        assert prompt_reading(FAR) == ""
        assert prompt_reading("none") == ""
        assert prompt_reading(OFF_BESIDE) == ""
        assert prompt_reading("") == ""

    def test_a_track_change_beside_you_is(self):
        assert prompt_reading(NEAR) != prompt_reading(NEAR.replace("song:11", "song:12"))

    def _poll(self, ctx, raw):
        ctx.update_context(location="Sanctuary", in_game_time=12, custom_ingame_events=None,
                           weather=None, npcs_nearby=None,
                           custom_context_values={comm_consts.KEY_CONTEXT_NEARBY_RADIO: raw},
                           config_settings=None)

    def test_context_does_not_flag_a_change_for_a_step(self, default_context: Context):
        self._poll(default_context, NEAR)
        default_context.game_context_changed = False
        self._poll(default_context, NEAR_STEP)
        assert not default_context.game_context_changed
        self._poll(default_context, FAR)
        assert default_context.game_context_changed   # it left the prompt


class TestWalkingAwayIsNotSwitchingOff:

    def test_new_script_none_after_beside_is_a_walk(self):
        w = RadioSwitchWatch()
        assert w.observe(NEAR, "none", now=0) is None

    def test_new_script_silent_set_beside_is_an_off(self):
        w = RadioSwitchWatch()
        ev = w.observe(NEAR, OFF_BESIDE, now=0)
        assert ev and "switched off" in ev

    def test_a_silent_set_far_away_is_not(self):
        w = RadioSwitchWatch()
        assert w.observe(NEAR, OFF_FAR, now=0) is None

    def test_old_script_blank_still_counts(self):
        w = RadioSwitchWatch()
        assert "switched off" in w.observe(NEAR, "", now=0)

    def test_switching_on_beside_a_silent_set(self):
        w = RadioSwitchWatch()
        assert "switched on" in w.observe(OFF_BESIDE, NEAR, now=0)


class TestLandingIsABaseline:

    def test_reset_swallows_the_next_reading(self):
        w = RadioSwitchWatch()
        w.reset()
        assert w.observe("", NEAR, now=0) is None
        assert "switched off" in w.observe(NEAR, OFF_BESIDE, now=1)


class TestCalleeEventsGetThrough:

    def test_the_travel_line_reaches_the_callee(self):
        events = ["[Radio] Cait is traveling from Sanctuary Hills, currently near Concord, ETA 14 in-game minutes.",
                  "Current location is now Diamond City."]
        out = events_for_radio_call(events, radio_call=True)
        assert out == [events[0]]


class TestOperatorPhaseHangUp:

    def test_the_conversation_uses_the_fixed_line(self):
        import inspect
        from src.conversation.conversation import Conversation
        src = inspect.getsource(Conversation)
        assert "RadioOperator.CLEARING" in src
        assert "radio_hang_up_hook" in src

    def test_hang_up_marks_the_operator(self):
        op = RadioOperator()
        op.hang_up()
        assert op.is_hung_up

        class Book:
            def names(self): return ["Cait"]
            def match(self, spoken): return {"name": "Cait"}
        assert op.hail("Cait", Book()) is None   # nobody gets connected on a dead line


class TestOperatorSilence:

    def test_three_quiet_moments_clear_the_channel(self):
        op = RadioOperator()

        class Book:
            def names(self): return ["Cait"]
            def match(self, spoken): return None
        assert op.hail("", Book()).hang_up is False
        assert op.hail("", Book()).hang_up is False
        last = op.hail("", Book())
        assert last.hang_up and "Clearing" in last.line
        assert op.is_hung_up

    def test_the_conversation_does_not_persist_a_nudge_in_the_operator_phase(self):
        import inspect
        from src.conversation.conversation import Conversation
        src = inspect.getsource(Conversation)
        assert "is_silence_timeout and self.radio_cue_wanted and self.radio_cue_wanted()" in src


class TestTheLatchEndsWithTheCall:

    def test_clear(self):
        latch = RadioLatch(hold_seconds=10.0)
        assert latch.hold("Cait", True, now=100.0)
        assert latch.hold("Cait", False, now=101.0)      # held through a blip
        latch.clear()
        assert not latch.hold("Cait", False, now=102.0)  # nothing to hold after hanging up

    def test_output_manager_clears_on_hang_up(self):
        import inspect
        from src.output_manager import ChatManager
        assert "__radio_latch.clear()" in inspect.getsource(ChatManager.set_radio_call)


class TestSummonActionIsOffered:

    def test_summon_json_is_always_offered_on_fallout4(self):
        import json, pathlib
        data = json.loads(pathlib.Path("data/actions/summon.json").read_text(encoding="utf-8"))
        assert data["identifier"] == comm_consts.ACTION_NPC_SUMMON
        assert data["always_offer"] is True
        assert "fallout4" in data["allowed_games"]
        assert "{key}:" in data["prompt"]
