"""Tell companions WHAT the player is fighting.

A long fight can produce hundreds of "player used their weapon" events and
not a single event naming an enemy. Companions only ever learned "The player
is now in combat!", because enemies are named only when one hits the player
directly - and the hit spam-blocker stops that after two. A companion then
has nothing to go on and guesses from the player's speech (told "trappers",
it talks about a trap).

Papyrus already reads playerRef.GetCombatTarget() for death reporting, so
the name is free. The rules here keep it from becoming spam: report a
target once, report a NEW target when it changes, and repeat a long fight
only occasionally.
"""
from src.combat_context import COMBAT_TARGET_COOLDOWN, combat_event


class TestNamingTheEnemy:

    def test_the_first_sighting_is_reported(self):
        line = combat_event("Gulper", now=1000.0, key="t1")
        assert "Gulper" in line

    def test_it_reads_as_the_player_fighting_them(self):
        line = combat_event("Fog Crawler", now=1000.0, key="t2").lower()
        assert "fighting" in line or "attacked by" in line

    def test_the_same_enemy_is_not_repeated_immediately(self):
        combat_event("Gulper", now=2000.0, key="t3")
        assert combat_event("Gulper", now=2001.0, key="t3") == ""
        assert combat_event("Gulper", now=2005.0, key="t3") == ""

    def test_a_different_enemy_is_reported_at_once(self):
        combat_event("Gulper", now=3000.0, key="t4")
        assert "Trapper" in combat_event("Trapper", now=3001.0, key="t4")

    def test_a_long_fight_repeats_only_after_the_cooldown(self):
        combat_event("Mirelurk", now=4000.0, key="t5")
        assert combat_event("Mirelurk", now=4000.0 + COMBAT_TARGET_COOLDOWN - 1, key="t5") == ""
        assert "Mirelurk" in combat_event("Mirelurk", now=4000.0 + COMBAT_TARGET_COOLDOWN + 1, key="t5")

    def test_nothing_to_report_when_not_fighting(self):
        assert combat_event("", now=5000.0, key="t6") == ""
        assert combat_event(None, now=5000.0, key="t6") == ""

    def test_useless_names_are_ignored(self):
        # An unnamed or template actor tells the companion nothing.
        for junk in ("None", "  ", "Actor"):
            assert combat_event(junk, now=6000.0, key="t7") == ""
