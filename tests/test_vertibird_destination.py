"""The flight is framed with FPV's real destination, not the ground below.

If the framing line's "destination" is only the location currently
underneath, it reads "from X to X" at takeoff and then changes with every
place the bird crosses - and the passengers comment on each one.
FPV knows where it is going: the aircraft's linked reference under its
FPVRecallTo keyword (0x830) is the destination marker, and that marker's
location has a name.

Rule: the game sends mantella_vertibird_destination; while airborne the
journey line uses it when present and falls back to the old behaviour
when it is empty.
"""
import inspect
import pathlib
import re

from src.http.communication_constants import communication_constants as comm_consts

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CONSTS = (ROOT / "papyrus" / "MantellaConstants.psc").read_text(encoding="utf-8")


class TestTheKeyExistsOnBothSides:

    def test_python_constant(self):
        assert comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION == "mantella_vertibird_destination"

    def test_papyrus_constant_matches(self):
        assert 'KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION = "mantella_vertibird_destination"' in CONSTS


class TestTheGameSideReadsFpv:

    def _fn(self, name):
        m = re.search(rf"String Function {name}\(.*?EndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_the_destination_is_the_birds_recall_to_link(self):
        fn = self._fn("GetVertibirdDestinationName")
        assert "GetPersonalVertibird()" in fn
        assert "0x830" in fn                     # FPVRecallTo
        assert "GetLinkedRef(" in fn
        assert "GetCurrentLocation()" in fn

    def test_it_is_sent_with_the_other_custom_values(self):
        m = re.search(r"int Function BuildCustomContextValues\(\).*?EndFunction", CONV, re.S)
        assert m
        # (v198) the aircraft's values are written by AddAircraftNow, which the full build calls
        assert "AddAircraftNow(handleCustomContextValues)" in m.group(0)
        aircraft = re.search(r"Function AddAircraftNow\(.*?EndFunction", CONV, re.S)
        assert "String destination = GetVertibirdDestinationName()" in aircraft.group(0)
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION, destination)" in aircraft.group(0)

    def test_no_bird_or_no_link_gives_empty_never_a_crash(self):
        fn = self._fn("GetVertibirdDestinationName")
        assert 'return ""' in fn


class TestMantellaUsesIt:

    def test_the_airborne_line_prefers_the_real_destination(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("events_while_airborne(")
        block = src[i - 4500:i + 300]
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION" in block
        assert "flight_destination or (None if in_air else location_now)" in block   # never the place below
