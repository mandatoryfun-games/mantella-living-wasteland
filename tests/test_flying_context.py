"""While flying from A to B, all anyone needs to know is A and B.

The combat-dropping branch in game_manager has always been right - "by the
time anyone remarks on being shot at the shooter is kilometres behind" - but
it was gated on `is_flying`, which is FPVFlyingStatus, which is MANUAL flight
only. On a passenger flight (the pilot flying, the player riding) it was
false, so the branch never ran and companions commented on mirelurks a
kilometre below. Mid-flight, both is_flying and vertibird_airborne can read
false.

What survives while airborne is now only the journey itself: where you left
from and where you are going. Not the string of worldspaces passed over, not
the fights happening underneath.
"""
import pytest

from src.flight_events import journey_line


class TestTheJourneyLine:

    def test_it_names_both_ends(self):
        line = journey_line("Sanctuary Hills", "Red Rocket Truck Stop")
        assert "Sanctuary Hills" in line and "Red Rocket Truck Stop" in line

    def test_it_reads_as_being_in_the_air(self):
        line = journey_line("Sanctuary Hills", "Red Rocket Truck Stop")
        assert "vertibird" in line.lower() or "air" in line.lower()

    def test_only_an_origin_still_reads(self):
        line = journey_line("Sanctuary Hills", "")
        assert "Sanctuary Hills" in line
        assert "None" not in line

    def test_only_a_destination_still_reads(self):
        line = journey_line("", "Red Rocket Truck Stop")
        assert "Red Rocket Truck Stop" in line

    def test_neither_still_gives_a_sentence(self):
        line = journey_line("", "")
        assert line.strip()
        assert "None" not in line

    def test_it_does_not_invite_commentary_on_the_ground_below(self):
        line = journey_line("Sanctuary Hills", "Red Rocket Truck Stop").lower()
        assert "below" not in line


class TestNothingElseSurvivesTheFlight:

    def test_combat_and_places_passed_over_are_dropped(self):
        from src.flight_events import events_while_airborne
        events = [
            "Piper has entered combat with Mirelurk Hunter",
            "My Pilot has entered combat with Mirelurk Hunter",
            "Current location is now Dark Hollow Pond.",
            "Current location is now Old Gullet Sinkhole.",
            "Piper is searching for Rabid Mole Rat",
        ]
        kept = events_while_airborne(events, "Sanctuary Hills", "Red Rocket")
        assert len(kept) == 1
        assert "Sanctuary Hills" in kept[0]

    def test_boarding_and_leaving_the_aircraft_survive(self):
        from src.flight_events import events_while_airborne
        events = ["The player stood up from a(n) Personal Vertibird.",
                  "Piper has entered combat with Mirelurk Hunter"]
        kept = events_while_airborne(events, "Sanctuary Hills", "")
        assert any("Vertibird" in e for e in kept)
        assert not any("Mirelurk" in e for e in kept)

    def test_nothing_in_gives_just_the_journey(self):
        from src.flight_events import events_while_airborne
        kept = events_while_airborne([], "Sanctuary Hills", "Red Rocket")
        assert len(kept) == 1

    def test_none_is_safe(self):
        from src.flight_events import events_while_airborne
        assert events_while_airborne(None, "", "")
