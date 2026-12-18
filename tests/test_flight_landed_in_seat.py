"""A flight from one place to another, seen from the seat.

Many turns in the air with no flight sentence in any prompt (the journey
line was deduplicated as an already-delivered game event) let the pilot
announce touchdown halfway; then, parked at the destination and still in
the seat, the prompt said "on the ground at <origin>, bound for
<destination>. It has not taken off" beside "The vertibird you called has
landed here" - and the pilot insisted they had never left.
"""
from src.flight_events import (FlightTransition, PickupWatch, aboard_wording,
                               events_while_airborne, journey_line)
from src.http.communication_constants import communication_constants as cc


class TestGroundedAfterTheFlight:

    def test_landed_in_the_seat_names_the_destination(self):
        line = journey_line("Spectacle Island", "Sanctuary", flying_state=0, landed=True)
        low = line.lower()
        assert "landed at sanctuary" in low and "from spectacle island" in low
        assert "not taken off" not in low and "bound for" not in low
        assert "seated" in low

    def test_before_takeoff_is_unchanged(self):
        line = journey_line("Spectacle Island", "Sanctuary", flying_state=0)
        assert "not taken off" in line.lower() and "bound for Sanctuary" in line

    def test_destination_cleared_on_landing_still_reads(self):
        # FPV clears its destination on the landing poll: the ground
        # location stands in and equals the origin only on a round trip.
        line = journey_line("Spectacle Island", "", flying_state=0, landed=True).lower()
        assert "landed at spectacle island" in line and "after the flight" not in line

    def test_landed_only_matters_on_the_ground(self):
        assert journey_line("A", "B", flying_state=2, landed=True) == journey_line("A", "B", flying_state=2)

    def test_events_filter_carries_the_flag(self):
        journey, *rest = events_while_airborne(["Cait took their seat in the vertibird."],
                                               "Spectacle Island", "Sanctuary",
                                               flying_state=0, landed=True)
        assert "landed at Sanctuary" in journey and rest == ["Cait took their seat in the vertibird."]


class TestNotAPickupWhenAboard:

    def test_arrival_is_not_the_bird_you_called(self):
        w = PickupWatch()
        # airborne, destination Sanctuary, player over the Commonwealth
        assert w.observe(True, "Sanctuary", "Commonwealth", aboard=True) is False
        # arriving: the player's location IS the destination now
        assert w.observe(True, "Sanctuary", "Sanctuary", aboard=True) is False
        assert w.observe(False, "", "Sanctuary", aboard=True) is False

    def test_a_real_pickup_still_reads_as_one(self):
        w = PickupWatch()
        assert w.observe(True, "Goodneighbor", "Goodneighbor") is True
        assert w.observe(False, "", "Goodneighbor") is True      # the landing poll
        assert w.observe(False, "", "Goodneighbor") is False


class TestAboardWording:

    def test_mission_lines_become_plain_takeoff_and_landing(self):
        t = FlightTransition(takeoff="The vertibird has taken off on its mission.",
                             landed="The vertibird has landed at its destination.")
        assert aboard_wording(t.TAKEOFF, t) == FlightTransition.TAKEOFF
        assert aboard_wording(t.LANDED, t) == FlightTransition.LANDED
        assert "mission" not in aboard_wording(t.TAKEOFF, t)

    def test_other_lines_pass(self):
        t = FlightTransition()
        assert aboard_wording("The sky is overcast.", t) == "The sky is overcast."


class TestTheFlightLineIsAPromptSection:

    def test_it_is_in_the_game_context(self, default_context):
        default_context.update_context(
            "Commonwealth", None, [], None, None,
            {cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE:
             "You are aboard the vertibird in the air, flying from Spectacle Island to Sanctuary."},
            None, None, airborne=True)
        text = default_context.get_game_context()
        assert "=== IN FLIGHT ===" in text and "flying from Spectacle Island to Sanctuary" in text

    def test_gone_once_on_the_ground(self, default_context):
        default_context.update_context(
            "Sanctuary", None, [], None, None,
            {cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE: "The vertibird has landed at Sanctuary."},
            None, None, airborne=True)
        default_context.update_context("Sanctuary", None, [], None, None, {}, None, None)
        assert "=== IN FLIGHT ===" not in default_context.get_game_context()

    def test_not_for_the_far_end_of_a_radio_call(self, default_context):
        default_context.update_context(
            "Commonwealth", None, [], None, None,
            {cc.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE: "You are aboard the vertibird in the air.",
             cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True},
            None, None)
        assert "=== IN FLIGHT ===" not in default_context.get_game_context()
