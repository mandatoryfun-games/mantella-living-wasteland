"""Command events arrived as malformed, duplicated noise.

The game sent, for one order:

    ["<companion> was aked to enter  at the player's request",
     "<companion> was aked to enter  at the player's request",
     "<companion> was aked to enter Power Armor at the player's request",
     "<companion> was aked to enter Power Armor at the player's request", ""]

Three faults in one line: a typo in the Papyrus source ("aked"), a blank
target leaving "enter  at", and every event duplicated because the
give-command and complete-command handlers both fire.
"""
from src.ingame_events import filter_ingame_events


class TestCommandNoise:

    def test_the_real_world_case(self):
        events = ["MacCready was aked to enter  at the player's request",
                  "MacCready was aked to enter  at the player's request",
                  "MacCready was aked to enter Power Armor at the player's request",
                  "MacCready was aked to enter Power Armor at the player's request",
                  ""]
        out = filter_ingame_events(events)
        assert out == ["MacCready was asked to enter Power Armor at the player's request"]

    def test_the_typo_is_repaired(self):
        out = filter_ingame_events(["Piper was aked to enter Power Armor at the player's request"])
        assert "asked" in out[0] and "aked" not in out[0]

    def test_events_with_no_target_are_dropped(self):
        assert filter_ingame_events(["Cait was asked to enter  at the player's request"]) == []

    def test_identical_events_collapse(self):
        events = ["Nick is following the player at his request."] * 4
        assert filter_ingame_events(events) == ["Nick is following the player at his request."]

    def test_different_events_all_survive(self):
        events = ["Cait is following the player at his request.",
                  "Nick was asked to stay in place by the player"]
        assert filter_ingame_events(events) == events
