"""'Take us there' means the place just mentioned, and the pilot never
lifts off in words alone.

The player asked how far one place was, then named another, then said "set
a course", "let's go", "take us there". No line carried a trigger AND a place, so no flight
request formed - and the model, with nothing stopping it, narrated
"rotors spinning, lifting off now" while parked. Then it apologised for
the engines.

Rules:
- a place named in any line is remembered; "take us there", "set a
  course", "let's go there", "fly there" refer to it;
- the pilot's chart tells him the aircraft only moves on a confirmed
  request, which he sees as a 'Course set' event - until then he is on
  the ground and says what he needs.
"""
from src.flight_command import resolve_destination, PlaceMemory
from src.pilot_chart import describe_chart

SETTLEMENTS = ["Sanctuary", "Nuka-World Red Rocket"]


class TestThereRefersToThePlaceJustNamed:

    def test_a_bare_place_name_is_remembered(self):
        mem = PlaceMemory()
        assert mem.note("Fenstreet Sewers.", SETTLEMENTS) is not None
        assert mem.last.name == "Fens Street Sewer"

    def test_take_us_there_resolves_to_it(self):
        mem = PlaceMemory()
        mem.note("What about Fenstreet Sewers", SETTLEMENTS)
        d = resolve_destination("take us there.", SETTLEMENTS, memory=mem)
        assert d and d.name == "Fens Street Sewer"

    def test_set_a_course_with_no_place_uses_it_too(self):
        mem = PlaceMemory()
        mem.note("How far away is Sanctuary Hills from here", SETTLEMENTS)
        d = resolve_destination("Alright, set a course.", SETTLEMENTS, memory=mem)
        assert d and d.name == "Sanctuary"

    def test_a_named_place_still_beats_memory(self):
        mem = PlaceMemory()
        mem.note("Fenstreet Sewers", SETTLEMENTS)
        d = resolve_destination("take us to Sanctuary", SETTLEMENTS, memory=mem)
        assert d.name == "Sanctuary"

    def test_nothing_remembered_means_nothing(self):
        assert resolve_destination("take us there", SETTLEMENTS, memory=PlaceMemory()) is None

    def test_chatter_without_a_place_remembers_nothing(self):
        mem = PlaceMemory()
        assert mem.note("so we're still on the ground", SETTLEMENTS) is None
        assert mem.last is None


class TestNoPhantomTakeoff:

    def test_the_chart_says_how_a_flight_actually_starts(self):
        out = describe_chart("fuel:100|hull:100|state:0|home:X|dest:Sanctuary@Commonwealth@1000@N")
        low = out.lower()
        assert "course set" in low
        assert "does not take off" in low or "never takes off" in low or "cannot take off" in low
        assert "say when" in low or "ready" in low

    def test_other_regions_are_grouped_not_listed_as_far(self):
        raw = ("fuel:1|hull:1|state:0|home:Nuka-World Red Rocket|dest:"
               "Nuka-World Red Rocket@Nuka-World@44@S;Sanctuary@Commonwealth@99000@FAR;"
               "Bunker Hill@Commonwealth@99000@FAR;Longfellow's Cabin@The Island@99000@FAR")
        out = describe_chart(raw)
        assert "Nuka-World Red Rocket, 50 m south" in out
        assert "in another region" not in out
        assert "Commonwealth" in out and "Sanctuary" in out and "Bunker Hill" in out
        assert "The Island" in out and "Longfellow's Cabin" in out
