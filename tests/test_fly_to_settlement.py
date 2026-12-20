"""Aboard the vertibird, "take us to <settlement>" flies there.

FPV's "Fly to settlement" menu item is a UI wrapper around two public
functions on the aircraft's script:
Get_LandingRef(Location) turns a workshop location into the landing
reference, and FPV_DoCommand(1, ref) flies to it. So the spoken command
needs: the owned settlement names (sent only while the player is seated
aboard), a match of the player's transcript against them, and an action
carrying the chosen name back to Papyrus - which, as with the scene
picks, rides in the identifier because FO4 actions have no parameters.

Nothing is narrated. The pilot gets the player's words as normal.
"""
import inspect
import pathlib
import re

from src.flight_command import fly_to_request, SETTLEMENT_SEPARATOR, ACTION_PREFIX
from src.http.communication_constants import communication_constants as comm_consts

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CONSTS = (ROOT / "papyrus" / "MantellaConstants.psc").read_text(encoding="utf-8")

SETTLEMENTS = ["Sanctuary Hills", "Sunshine Tidings Co-op", "Starlight Drive-In",
               "Nakano Residence", "Red Rocket Truck Stop", "The Castle"]


class TestTheRequestIsRecognised:

    def test_take_us_to_an_exact_name(self):
        assert fly_to_request("Take us to Sanctuary Hills.", SETTLEMENTS) == "Sanctuary Hills"

    def test_a_short_form_of_the_name_still_matches(self):
        assert fly_to_request("fly us to sunshine tidings", SETTLEMENTS) == "Sunshine Tidings Co-op"
        assert fly_to_request("let's go to the red rocket", SETTLEMENTS) == "Red Rocket Truck Stop"

    def test_stt_spelling_wobble_is_tolerated(self):
        assert fly_to_request("take us to nakano residents", SETTLEMENTS) == "Nakano Residence"
        assert fly_to_request("head for star light drive in", SETTLEMENTS) == "Starlight Drive-In"

    def test_the_pilot_can_be_addressed_first(self):
        assert fly_to_request("Kessler, take us to the Castle please", SETTLEMENTS) == "The Castle"

    def test_trailing_chatter_does_not_break_it(self):
        assert fly_to_request("set course for Sanctuary Hills, we need supplies", SETTLEMENTS) == "Sanctuary Hills"


class TestNothingFiresByAccident:

    def test_no_trigger_phrase_means_no_flight(self):
        assert fly_to_request("Sanctuary Hills is looking good these days", SETTLEMENTS) is None

    def test_an_unknown_place_is_ignored(self):
        assert fly_to_request("take us to Diamond City", SETTLEMENTS) is None

    def test_an_empty_list_never_matches(self):
        assert fly_to_request("take us to Sanctuary Hills", []) is None

    def test_go_to_with_no_place_is_ignored(self):
        assert fly_to_request("I want to go to sleep", SETTLEMENTS) is None


class TestTheKeyExistsOnBothSides:

    def test_python_constant(self):
        assert comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS == "mantella_vertibird_settlements"

    def test_papyrus_constant_matches(self):
        assert 'KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS = "mantella_vertibird_settlements"' in CONSTS

    def test_separator_and_prefix_are_shared_with_papyrus(self):
        assert SETTLEMENT_SEPARATOR == "|"
        assert ACTION_PREFIX == "mantella_fpv_fly_to_"
        assert len(ACTION_PREFIX) == 20          # the StringErase count in Papyrus
        assert 'StringErase(actionIdentifier, 0, 20)' in CONV


class TestTheGameSide:

    def _fn(self, name):
        m = re.search(rf"Function {name}\(.*?EndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_the_names_are_sent_only_when_seated_aboard(self):
        fn = self._fn("GetOwnedSettlementNames")
        assert "IsPlayerAboardVertibird()" in fn
        assert 'return ""' in fn
        # (v68) the list is kept 5 minutes; OwnedSettlementNamesNow builds it
        assert "OwnedSettlementNamesNow()" in fn
        built = self._fn("OwnedSettlementNamesNow")
        assert "OwnedByPlayer" in built
        assert '"|"' in built

    def test_they_ride_with_the_other_custom_values(self):
        m = re.search(r"int Function BuildCustomContextValues\(\).*?EndFunction", CONV, re.S)
        # (v198) the aircraft's values are written by AddAircraftNow, which the full build calls
        assert "AddAircraftNow(handleCustomContextValues)" in m.group(0)
        aircraft = re.search(r"Function AddAircraftNow\(.*?EndFunction", CONV, re.S)
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS, GetOwnedSettlementNames()" in aircraft.group(0)

    def test_the_action_reaches_the_flight_function(self):
        assert 'StringContains(actionIdentifier, "mantella_fpv_fly_to_")' in CONV
        assert "FlyVertibirdTo(" in CONV

    def test_the_flight_uses_fpvs_own_functions(self):
        fn = self._fn("FlyVertibirdTo")
        assert 'CastAs("fpvertibird:fpvertibirdscript")' in fn
        assert '"Get_LandingRef"' in fn
        assert "FlyVertibirdToRef(" in fn          # the shared flight tail issues FPV_DoCommand
        assert '"FPV_DoCommand"' in self._fn("FlyVertibirdToRef")
        assert "ConversationAircraft()" in fn      # (v92) the pilot's own bird, not the nearest

    def test_it_waits_out_the_boarding_state(self):
        fn = self._fn("FlyVertibirdTo")
        assert '"Boarding"' in fn
        assert "Utility.Wait(" in fn


class TestMantellaWiresItIn:

    def test_the_list_is_remembered_from_the_context_poll(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS" in src
        assert "parse_settlements(" in src

    # "the player line is held for the pilot's read-back" is now driven through the real
    # player-input path: test_conversation_flows.TestWhatThePilotIsToldFromThePlayersLine
