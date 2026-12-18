"""How likely an NPC is to bring up a radio, by distance and by medium.

The original specification:

    distance | standing next to you    | on a call
    0.5 m    | may comment             | may comment
    1.0 m    | may comment             | may comment
    3   m    | may mention 20%         | may mention 10%
    5   m    | may mention 15%         | nothing
    10  m    | may mention 10%         | nothing
    13  m    | nothing                 | nothing
    20  m    | nothing                 | nothing

In person the chance tapers with distance and, when it does not fire, the
NPC still KNOWS what is playing and can answer if asked. On a call there is
no such middle ground: either the microphone picked it up or it did not.
"""
import pytest

from src.radio_context import mention_chance

UNITS_PER_METRE = 78.74


def units(metres: float) -> float:
    return metres * UNITS_PER_METRE


class TestInPerson:

    @pytest.mark.parametrize("metres, expected", [
        (0.5, 100), (1.0, 100), (2.0, 100), (3.0, 60), (5.0, 60), (10.0, 15),
        (13.0, 0), (20.0, 0),
    ])
    def test_matches_the_specified_table(self, metres, expected):
        # Volunteer it - certain within 2 m, usual within earshot.
        assert mention_chance(units(metres), radio_call=False) == expected


class TestOnACall:

    @pytest.mark.parametrize("metres, expected", [
        (0.5, 100), (1.0, 100), (3.0, 25), (5.0, 0), (10.0, 0),
        (13.0, 0), (20.0, 0),
    ])
    def test_matches_the_specified_table(self, metres, expected):
        assert mention_chance(units(metres), radio_call=True) == expected

    def test_a_handset_is_always_less_than_being_in_the_room(self):
        # A close-talking mic rejects ambient sound; standing next to the
        # radio must never be equalled by hearing it down a phone.
        for m in (2.0, 3.0, 4.0, 5.0, 10.0):
            assert (mention_chance(units(m), radio_call=True)
                    <= mention_chance(units(m), radio_call=False))


class TestBandEdges:

    def test_the_chance_never_rises_with_distance(self):
        for call in (False, True):
            chances = [mention_chance(units(m), radio_call=call)
                       for m in (0.5, 1, 2, 3, 4, 5, 7, 10, 11, 15, 20)]
            assert chances == sorted(chances, reverse=True), chances

    def test_unknown_distance_keeps_the_conservative_default(self):
        # Older Papyrus builds send no distance. They still hear the radio,
        # but must not start bringing it up - that was the behaviour before
        # distance existed.
        assert mention_chance(None, radio_call=False) == 0


class TestHostileDistances:
    """Papyrus sends this as text; anything can arrive."""

    @pytest.mark.parametrize("bad", [-1.0, -500.0, float("-inf")])
    def test_a_negative_distance_is_not_arms_reach(self, bad):
        # It used to fall through every band and read as 100%.
        assert mention_chance(bad) == 0

    def test_nan_is_not_arms_reach(self):
        assert mention_chance(float("nan")) == 0

    def test_there_is_no_gap_at_the_edge_of_earshot(self):
        # Anything reported as within earshot must produce a section AND a
        # non-zero chance of remarking on it. Earshot ends at five metres,
        # which is the last mention band, so at the very edge
        # they know it is on and will occasionally say so.
        from src.radio_context import AUDIBLE_RADIO_DISTANCE, describe_radio
        assert describe_radio(
            f"station:diamondcity|song:26|dist:{AUDIBLE_RADIO_DISTANCE}")
        assert mention_chance(AUDIBLE_RADIO_DISTANCE) == 60   # volunteer it within earshot


class TestTheFarBandStillHears:
    """Earshot once ran to the twenty-metre Papyrus sweep so a radio at
    fifteen metres was "heard, never raised". The cost: the set sat in
    every prompt across the settlement and every walk over the sweep edge
    became a switch-on/off remark. Knowledge was cut to two metres, then
    widened to five when nobody mentioned the radio at all.
    Beyond that they do not know it is playing, so cannot be asked about it.
    """

    @pytest.mark.parametrize("metres", [5.5, 11.0, 13.0, 15.0, 19.9])
    def test_beyond_five_metres_they_do_not_know_it(self, metres):
        from src.radio_context import describe_radio
        assert describe_radio(f"station:diamondcity|song:26|dist:{units(metres):.2f}") == ""

    def test_beyond_the_sweep_there_is_nothing(self):
        from src.radio_context import describe_radio
        assert describe_radio(f"station:diamondcity|song:26|dist:{units(25):.0f}") == ""

    def test_none_of_this_reaches_someone_on_a_call(self):
        from src.radio_context import describe_radio
        for metres in (11.0, 15.0, 20.0):
            assert describe_radio(
                f"station:diamondcity|song:26|dist:{units(metres):.0f}",
                radio_call=True) == ""
