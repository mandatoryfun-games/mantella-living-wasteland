"""When events must be dropped, drop the boring ones.

Only the last N events reach the prompt (5 by default). In a fight that
means a kill - the single most remark-worthy thing that happens - loses its
place to whatever arrived afterwards, however dull: kill events were
received, waited for the player to speak, and were crowded out by routine
events, so no companion ever remarked on a kill.

Order is preserved on the way out: the NPC should hear events in the order
they happened, not in order of importance.
"""
from src.event_priority import select_events


class TestNotableEventsWin:

    def test_a_kill_survives_a_flood_of_routine_events(self):
        events = (["The player is overencumbered"] * 4
                  + ["The player killed Glowing Gulper."]
                  + ["The player is overencumbered"] * 4)
        kept = select_events(events, limit=3)
        assert "The player killed Glowing Gulper." in kept

    def test_several_kills_all_survive_within_the_budget(self):
        events = ["The player killed Glowing Gulper.",
                  "The player is overencumbered",
                  "The player killed Gulper Devourer.",
                  "The player is overencumbered"]
        kept = select_events(events, limit=3)
        assert "The player killed Glowing Gulper." in kept
        assert "The player killed Gulper Devourer." in kept

    def test_chronological_order_is_preserved(self):
        events = ["A is dead.", "routine one", "B is dead.", "routine two"]
        kept = select_events(events, limit=4)
        assert kept == events

    def test_the_newest_notable_wins_when_over_budget(self):
        events = [f"The player killed Enemy{i}." for i in range(6)]
        kept = select_events(events, limit=2)
        assert kept == ["The player killed Enemy4.", "The player killed Enemy5."]


class TestOtherwiseUnchanged:

    def test_under_the_limit_everything_survives(self):
        events = ["one", "two"]
        assert select_events(events, limit=5) == events

    def test_routine_events_still_trim_to_the_newest(self):
        events = ["one", "two", "three", "four"]
        assert select_events(events, limit=2) == ["three", "four"]

    def test_empty_and_none_are_safe(self):
        assert select_events([], limit=5) == []
        assert select_events(None, limit=5) == []

    def test_a_zero_limit_keeps_nothing(self):
        assert select_events(["The player killed X."], limit=0) == []


class TestRankedByImportance:
    """Not just "notable or not" - events are ranked, and the dullest are
    dumped first.
    """

    def test_a_death_beats_combat_which_beats_chores(self):
        events = ["The player is overencumbered",
                  "The player is now in combat!",
                  "The player killed a Gulper."]
        assert select_events(events, limit=1) == ["The player killed a Gulper."]
        kept = select_events(events, limit=2)
        assert kept == ["The player is now in combat!", "The player killed a Gulper."]

    def test_chores_are_dropped_before_arrivals(self):
        events = ["The player is overencumbered",
                  "Piper has joined the conversation.",
                  "The player is overencumbered"]
        assert select_events(events, limit=1) == ["Piper has joined the conversation."]

    def test_the_dullest_go_first_even_when_newest(self):
        events = ["The player killed a Mirelurk.",
                  "The player is overencumbered",
                  "The player rested on / used a(n) Chair."]
        assert select_events(events, limit=1) == ["The player killed a Mirelurk."]

    def test_ties_are_broken_by_recency(self):
        events = ["The player is overencumbered", "The player used their Laser weapon."]
        assert select_events(events, limit=1) == ["The player used their Laser weapon."]
