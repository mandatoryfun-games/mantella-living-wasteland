"""Announce the moment of takeoff and landing, not just the state.

A companion who is told "you are in the air" every turn never registers the
change. He kept talking as though still on the ground after takeoff, and as
though still airborne after landing.
"""
from src.flight_events import FlightTransition


def test_first_observation_never_announces():
    # A conversation that starts mid-flight must not report a takeoff that
    # happened before anyone was listening.
    assert FlightTransition().observe(True) == ""
    assert FlightTransition().observe(False) == ""


def test_takeoff_is_announced_once():
    t = FlightTransition()
    t.observe(False)
    assert "taken off" in t.observe(True).lower()
    assert t.observe(True) == ""


def test_landing_is_announced_once():
    t = FlightTransition()
    t.observe(False)
    t.observe(True)
    assert "landed" in t.observe(False).lower()
    assert t.observe(False) == ""


def test_a_full_round_trip_announces_both_ends():
    t = FlightTransition()
    t.observe(False)
    said = [t.observe(True), t.observe(True), t.observe(False)]
    assert [s for s in said if s] == [t.TAKEOFF, t.LANDED]


class TestUnmannedFlightTransitions:
    """FPV flies missions WITHOUT the player - follow, orbit, 'go to
    settlement'. The airborne flag transitions regardless, so the LLM (and
    the pilot over sky-radio) learns 'the vertibird has taken off' and
    'the vertibird has landed at its destination' even from the ground."""

    def test_custom_lines_are_used(self):
        t = FlightTransition(
            takeoff="The vertibird has taken off on its mission.",
            landed="The vertibird has landed at its destination.")
        t.observe(False)
        assert t.observe(True) == "The vertibird has taken off on its mission."
        assert t.observe(False) == "The vertibird has landed at its destination."

    def test_default_lines_unchanged(self):
        t = FlightTransition()
        t.observe(False)
        assert t.observe(True) == FlightTransition.TAKEOFF


class TestContextlessBatches:

    def test_observe_none_keeps_state_and_says_nothing(self):
        # A batch without context values says nothing about flight. Reading
        # it as "on the ground" minted a phantom landing; this pin is the
        # only thing standing between that regression and the prompt.
        from src.flight_events import FlightTransition
        t = FlightTransition()
        t.observe(True)
        assert t.observe(None) == ""
        assert t.observe(True) == ""          # state survived the gap
        assert t.observe(False) == t.LANDED


class TestManualLandingSuppression:

    def test_manual_landing_emits_one_line_not_two(self):
        # Both flags derive from the same FPV global, so on a manual landing
        # is_flying and vertibird_airborne drop in the SAME batch. The
        # unmanned line must be gated on the manned tracker's PREVIOUS
        # state - gating on the current batch stopped suppressing exactly
        # on the landing batch and two contradictory lines went out.
        from src.flight_events import FlightTransition
        manned = FlightTransition()
        unmanned = FlightTransition(takeoff="mission takeoff",
                                    landed="mission landed")
        for is_flying, airborne in ((True, True), (True, True), (False, False)):
            was_manned_flying = manned.was_flying
            manned_line = manned.observe(is_flying)
            unmanned_line = unmanned.observe(airborne)
            emitted = "" if (is_flying or was_manned_flying) else unmanned_line
        assert manned_line == FlightTransition.LANDED
        assert emitted == ""

    def test_unmanned_landing_still_reports(self):
        from src.flight_events import FlightTransition
        manned = FlightTransition()
        unmanned = FlightTransition(takeoff="mission takeoff",
                                    landed="mission landed")
        for is_flying, airborne in ((False, True), (False, True), (False, False)):
            was_manned_flying = manned.was_flying
            manned.observe(is_flying)
            unmanned_line = unmanned.observe(airborne)
            emitted = "" if (is_flying or was_manned_flying) else unmanned_line
        assert emitted == "mission landed"


class TestTheBirdCalledToThePlayer:
    """A vertibird called with a smoke grenade must not be reported as "The
    vertibird has taken off on its mission" and then "landed at its
    destination" - which made companions say "looks like we've arrived".
    The bird was called, it came, it landed. That is it."""

    def _tracker(self):
        return FlightTransition(takeoff="The vertibird has taken off on its mission.",
                                landed="The vertibird has landed at its destination.")

    def test_the_whole_pickup_as_the_polls_came(self):
        from src.flight_events import PickupWatch, summons_wording, SUMMONS_TAKEOFF, SUMMONS_LANDED
        t, w = self._tracker(), PickupWatch()
        t.observe(False); w.observe(False, "", "Goodneighbor")
        # takeoff poll: destination already the player's own location
        line = t.observe(True); pickup = w.observe(True, "Goodneighbor", "Goodneighbor")
        assert summons_wording(line, t, pickup) == SUMMONS_TAKEOFF
        assert w.observe(True, "Goodneighbor", "Goodneighbor") is True
        # landing poll: FPV has cleared the destination by now
        line = t.observe(False); pickup = w.observe(False, "", "Goodneighbor")
        assert summons_wording(line, t, pickup) == SUMMONS_LANDED
        # and it is forgotten
        assert w.observe(False, "", "Goodneighbor") is False

    def test_a_flight_elsewhere_keeps_the_mission_wording(self):
        from src.flight_events import PickupWatch, summons_wording
        t, w = self._tracker(), PickupWatch()
        t.observe(False); w.observe(False, "", "Goodneighbor")
        line = t.observe(True)
        assert summons_wording(line, t, w.observe(True, "Sanctuary Hills", "Goodneighbor")) == t.TAKEOFF
        line = t.observe(False)
        assert summons_wording(line, t, w.observe(False, "", "Goodneighbor")) == t.LANDED

    def test_no_destination_is_no_pickup(self):
        from src.flight_events import PickupWatch
        w = PickupWatch()
        assert w.observe(True, "", "Goodneighbor") is False
        assert w.observe(True, "Goodneighbor", None) is False
