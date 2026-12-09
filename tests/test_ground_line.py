"""The vertibird's state with the pilot in the conversation on the ground."""
from src.flight_events import ground_line, is_ground_line, GROUNDED, CRUISING


def test_parked_says_not_flying():
    line = ground_line(GROUNDED, "Sanctuary Hills")
    assert "at Sanctuary Hills" in line and "NOT" in line and is_ground_line(line)


def test_airborne_never_puts_the_pilot_at_the_controls():
    # with the bird circling on its own and the pilot standing beside the player, the pilot must not speak as if flying it
    line = ground_line(CRUISING, "Sanctuary Hills")
    assert "in the air nearby" in line and "pilot flying it" not in line and is_ground_line(line)
    assert "Nobody here is aboard it" in line and "not flying, patrolling, landing or touching down" in line
