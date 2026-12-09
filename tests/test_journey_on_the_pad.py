"""Seated on the pad is not "in the air".

Seated in the aircraft before takeoff, the crew were told "You are aboard
the vertibird in the air, flying from X to Y" - the only reliable aboard
signal is the seat, and the airborne flag from FPV's own globals never
reads true, so "aboard" stood in for "airborne". NPCs admired the view
while the wheels were still on the ground.

The engine knows: Actor.GetFlyingState() on the aircraft is 0 grounded,
1 taking off, 2 cruising, 3 hovering, 4 landing. The game now sends it as
mantella_vertibird_flying_state, and the journey line reads it. Absent
(an older script), the wording is unchanged - a server newer than the
script must not turn every flight into "on the ground".
"""
import inspect
import pathlib
import re

from src.flight_events import journey_line, events_while_airborne
from src.http.communication_constants import communication_constants as comm_consts

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CONSTS = (ROOT / "papyrus" / "MantellaConstants.psc").read_text(encoding="utf-8")


class TestTheLineFollowsTheEngine:

    def test_on_the_ground_it_says_so(self):
        line = journey_line("Sanctuary", "Dalton Farm", flying_state=0)
        low = line.lower()
        assert "on the ground" in low and "sanctuary" in low and "dalton farm" in low
        assert "in the air" not in low

    def test_taking_off(self):
        line = journey_line("Sanctuary", "Dalton Farm", flying_state=1).lower()
        assert "taking off" in line and "dalton farm" in line

    def test_cruising_and_hovering_are_in_the_air(self):
        for state in (2, 3):
            assert "in the air" in journey_line("Sanctuary", "Dalton Farm", flying_state=state).lower()

    def test_landing(self):
        line = journey_line("Sanctuary", "Dalton Farm", flying_state=4).lower()
        assert "land" in line and "dalton farm" in line

    def test_no_state_keeps_the_old_wording(self):
        assert journey_line("Sanctuary", "Dalton Farm") == journey_line("Sanctuary", "Dalton Farm", flying_state=None)
        assert "in the air" in journey_line("Sanctuary", "Dalton Farm").lower()

    def test_ground_with_no_destination_still_reads_well(self):
        line = journey_line("Sanctuary", "", flying_state=0).lower()
        assert "on the ground" in line and "sanctuary" in line
        assert "flying from" not in line

    def test_events_filter_passes_the_state_through(self):
        kept = events_while_airborne([], "Sanctuary", "Dalton Farm", flying_state=0)
        assert "on the ground" in kept[0].lower()


class TestTheKeyExistsOnBothSides:

    def test_python_constant(self):
        assert comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE == "mantella_vertibird_flying_state"

    def test_papyrus_constant(self):
        assert 'KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE = "mantella_vertibird_flying_state"' in CONSTS

    def test_the_game_reads_the_engine_not_fpv(self):
        m = re.search(r"int Function GetVertibirdFlyingState\(\).*?EndFunction", CONV, re.S)
        assert m, "GetVertibirdFlyingState missing"
        fn = m.group(0)
        assert "GetFlyingState()" in fn
        assert "return -1" in fn                     # no aircraft = unknown
        assert "CallFunction" not in fn

    def test_it_rides_with_the_other_custom_values(self):
        m = re.search(r"int Function BuildCustomContextValues\(\).*?EndFunction", CONV, re.S)
        # (v198) the aircraft's values are written by AddAircraftNow, which the full build calls
        assert "AddAircraftNow(handleCustomContextValues)" in m.group(0)
        aircraft = re.search(r"Function AddAircraftNow\(.*?EndFunction", CONV, re.S)
        # (v199) the state goes with AddAircraftStateNow, which a start by voice sends too
        assert "AddAircraftStateNow(handleCustomContextValues)" in aircraft.group(0)
        state = re.search(r"Function AddAircraftStateNow\(.*?EndFunction", CONV, re.S)
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE, GetVertibirdFlyingState()" in state.group(0)


class TestMantellaWiresItIn:

    def test_the_gate_block_reads_the_state_and_hands_it_to_the_line(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("events_while_airborne(")
        block = src[i - 4000:i + 400]
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE" in block
        assert "flying_state=" in block
