"""Vertibird flight reported one static sentence and threw everything else away.

Three separate faults, all seen in a real flight:

1. Combat arrives one event PER HIT - "Super Mutant Warlord hit Personal
   Vertibird with Pipe." fifteen times in a single fight - and the existing
   cooldown cannot collapse it because "with Pipe" and "with Laser" are
   different strings that hash to different keys. Blanket-suppressing combat
   fixed the spam but meant a genuine fight went unmentioned.

2. The flight line never varied, so an NPC had nothing new to react to between
   takeoff and landing.

3. FPV builds its seats from power-armour furniture, so boarding reports
   "<companion> sat down on a Power Armor" - nonsense, and doubly so when the
   character is already wearing power armour.
"""
import pytest

from src.event_cooldown import reset_event_cooldowns
from src.flight_events import collapse_combat, flight_line, rewrite_seat_events


@pytest.fixture(autouse=True)
def _clean():
    reset_event_cooldowns()


class TestCombatCollapse:
    def test_a_burst_of_hits_becomes_one_report(self):
        events = ["Super Mutant Warlord hit Personal Vertibird with Pipe."] * 15
        out = collapse_combat(events)
        assert len(out) == 1, out

    def test_different_weapons_from_one_attacker_still_collapse(self):
        events = (["Super Mutant Warlord hit Personal Vertibird with Pipe."] * 10 +
                  ["Super Mutant Warlord hit Personal Vertibird with Laser."] * 5)
        out = collapse_combat(events)
        assert len(out) == 1, out

    def test_the_surviving_line_names_the_attacker(self):
        out = collapse_combat(["Super Mutant Warlord hit Personal Vertibird with Pipe."] * 4)
        assert "Super Mutant Warlord" in out[0], out

    def test_two_different_attackers_both_report(self):
        events = ["Raider hit Personal Vertibird with Pipe.",
                  "Super Mutant Warlord hit Personal Vertibird with Laser."]
        assert len(collapse_combat(events)) == 2

    def test_a_fight_on_the_ground_is_not_silenced(self):
        """Collapsing rather than suppressing - on the ground the fight is
        happening around you and is worth a word. In flight the events are
        dropped entirely by the caller: a vertibird is kilometres past the
        shooter by the time a reply is generated and spoken."""
        assert collapse_combat(["Raider hit MacCready with Pipe."]) != []

    def test_the_weapon_name_is_dropped(self):
        """"hit X with Pipe" made followers discuss plumbing - the LLM reads the
        weapon as a noun in its own right. The collapsed line names who is
        attacking whom and nothing else."""
        out = collapse_combat(["Super Mutant Warlord hit Personal Vertibird with Pipe."])
        assert "Pipe" not in out[0], out
        assert "with" not in out[0], out

    def test_laser_is_dropped_too(self):
        out = collapse_combat(["Raider hit MacCready with Laser."])
        assert "Laser" not in out[0], out

    def test_non_combat_events_pass_through_untouched(self):
        events = ["MacCready equipped a Duster", "The player entered Sanctuary"]
        assert collapse_combat(events) == events


class TestSeatWording:
    def test_power_armour_seat_is_rewritten_in_flight(self):
        out = rewrite_seat_events(["MacCready sat down on a Power Armor"], is_flying=True)
        assert "Power Armor" not in out[0], out
        assert "seat" in out[0].lower(), out

    def test_stopped_interacting_is_rewritten_too(self):
        out = rewrite_seat_events(["MacCready stopped interacting with Power Armor"],
                                  is_flying=True)
        assert "Power Armor" not in out[0], out

    def test_repeated_seat_events_collapse(self):
        """The game reports boarding seven times; the LLM needs it once."""
        out = rewrite_seat_events(["MacCready sat down on a Power Armor"] * 7,
                                  is_flying=True)
        assert len(out) == 1, out

    def test_two_people_boarding_both_report(self):
        out = rewrite_seat_events(["MacCready sat down on a Power Armor",
                                   "Curie sat down on a Power Armor"], is_flying=True)
        assert len(out) == 2, out

    def test_on_the_ground_real_power_armour_is_left_alone(self):
        events = ["MacCready sat down on a Power Armor"]
        assert rewrite_seat_events(events, is_flying=False) == events


class TestFlightLine:
    def test_it_varies_between_flights(self):
        seen = {flight_line(i) for i in range(6)}
        assert len(seen) > 1, "one static sentence gives NPCs nothing to react to"

    def test_it_is_stable_within_a_flight(self):
        assert flight_line(3) == flight_line(3)

    def test_every_variant_mentions_flying(self):
        for i in range(12):
            line = flight_line(i)
            assert any(w in line.lower() for w in ("vertibird", "rotor", "air", "ground", "fly")), line


class TestFlightPlace:
    """The flight line should name the big area - Commonwealth, Far Harbor -
    but never the settlement. Papyrus reports location at settlement level
    (Graygarden, Egret Tours Marina), which churns constantly while flying over
    them, so the worldspace is used instead. It changes only on a DLC boundary.
    """

    def test_the_place_appears_in_the_line(self):
        line = flight_line(0, place="Far Harbor")
        assert "Far Harbor" in line, line

    def test_every_variant_can_carry_the_place(self):
        for i in range(8):
            assert "Far Harbor" in flight_line(i, place="Far Harbor")

    def test_no_place_still_reads_naturally(self):
        """Worldspace is new; older Papyrus builds send nothing."""
        line = flight_line(0)
        assert "None" not in line and "  " not in line, line
        assert line.strip().endswith(".")

    def test_blank_place_is_treated_as_absent(self):
        assert flight_line(0, place="") == flight_line(0)


def test_nameless_attacker_events_get_an_anonymous_subject():
    # A missile blast with no actor name arrives as " damaged <name>." - the
    # HIT is still news (someone got hurt), only the attribution is missing,
    # so the event is rewritten with an anonymous subject, not dropped.
    from src.flight_events import drop_malformed_events
    events = [" damaged Cait.\n", "Super Mutant hit Cait with Hunting Rifle.",
              "  hit the player with Missile Launcher."]
    kept = drop_malformed_events(events)
    # A named WEAPON implies an attacker - "an unseen enemy" is accurate
    # there. Bare "damaged" could be fire, a trap or a fall, so it stays
    # "Something" rather than inventing an enemy.
    assert kept == ["Something damaged Cait.",
                    "Super Mutant hit Cait with Hunting Rifle.",
                    "An unseen enemy hit the player with Missile Launcher."]


def test_heal_spell_hits_are_not_attacks():
    # 'Automatron-726 hit the player with DLC01EnchBot_Cloak_HealSpell.' -
    # its HEALING cloak registers as a hit, and companions took a friendly
    # bot for an attacker.
    from src.flight_events import drop_malformed_events
    events = ["Automatron-726 hit the player with DLC01EnchBot_Cloak_HealSpell.",
              "Super Mutant hit the player with Board."]
    assert drop_malformed_events(events) == ["Super Mutant hit the player with Board."]
