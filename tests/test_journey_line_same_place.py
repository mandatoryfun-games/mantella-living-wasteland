"""At takeoff the destination is still the place you are leaving.

At liftoff the framing line read "flying from X to X" and the NPCs asked
what the point of flying back to where they were was. The destination is only the CURRENT
location, and for the first seconds of a flight that is the origin.

Rule: origin and destination the same means the destination is not known
yet - say "having left <origin>", never "from X to X".
"""
from src.flight_events import journey_line


class TestSamePlace:

    def test_from_x_to_x_becomes_having_left_x(self):
        line = journey_line("Nakano Residence", "Nakano Residence")
        assert "having left Nakano Residence" in line
        assert "to Nakano Residence" not in line

    def test_case_and_whitespace_do_not_defeat_it(self):
        line = journey_line("Nakano Residence ", "nakano residence")
        assert "to " not in line.lower().split("having left")[-1]


class TestDifferentPlacesUnchanged:

    def test_a_real_destination_still_reads_from_to(self):
        assert journey_line("Nakano Residence", "Sanctuary") == \
            "You are aboard the vertibird in the air, flying from Nakano Residence to Sanctuary."

    def test_origin_only_and_destination_only_still_work(self):
        assert "having left Sanctuary" in journey_line("Sanctuary", "")
        assert "heading for Sanctuary" in journey_line("", "Sanctuary")
