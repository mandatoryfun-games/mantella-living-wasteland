"""Landing is announced when the flight framing ends.

Asked where the aircraft had landed, an NPC could only guess from the
destination. While airborne
the location-change notices are held (right: every place crossed was
being announced), but when the gate dropped nothing said where the
aircraft had set down - the location had not changed since landing, so
the ordinary notice never fired either.

Rule: the first ground poll after a flight adds one line naming where the
aircraft set down.
"""
import inspect

from src.flight_events import landing_line


class TestTheLine:

    def test_names_the_place(self):
        line = landing_line("Sanctuary")
        assert "set down at Sanctuary" in line and "on the ground" in line

    def test_no_place_is_still_a_landing(self):
        assert "set down" in landing_line("")


class TestWiring:

    def test_the_falling_edge_adds_it(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        # (v199) only after a flight, and only when the request carried the aircraft
        i = src.index("if framing_ends and self.__flight_origin and self.__flight_seen_airborne:")
        block = src[i:i + 2200]
        assert "landing_line(" in block
        assert 'self.__flight_origin = ""' in block
