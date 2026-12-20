"""Overheard game dialogue obeys the flight gate like every other event.

During a landing no in-game events reached the prompt (the airborne gate
held), but the subtitle capture handed over the pilot's combat barks while
the door gun worked as overheard lines, appended AFTER the gate, and a
companion called out incoming fire that was not there.

Rule: while the player is flying or aboard, overheard lines are dropped,
exactly as ground events are. The people aboard are in the conversation
already; what the capture hears up there is the aircraft's own barks.
"""
import inspect

from src.flight_events import overheard_while_airborne


class TestTheHelper:

    def test_airborne_drops_everything(self):
        assert overheard_while_airborne(["Pilot Kessler said: \"Find 'em!\""], airborne=True) == []

    def test_on_the_ground_nothing_changes(self):
        lines = ["Cait said: \"This is goin' to be a piece of cake.\""]
        assert overheard_while_airborne(lines, airborne=False) == lines

    def test_empty_input_is_safe(self):
        assert overheard_while_airborne([], airborne=True) == []
        assert overheard_while_airborne(None, airborne=False) == []


class TestTheGameManagerUsesIt:

    def test_overheard_passes_through_the_gate_before_the_prompt(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("Overheard since last exchange")
        block = src[i:i + 4000]
        assert "overheard_while_airborne(" in block
        assert block.index("overheard_while_airborne(") < block.index("talk.add_overheard(overheard)")
