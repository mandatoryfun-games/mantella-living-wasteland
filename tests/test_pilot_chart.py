"""The pilot knows his aircraft and where it can set down.

The pilot had no more of the map than any settler: no fuel, no hull, no idea
which places have a landing site, so "can we fly to Nuka-World" got a
guess. FPV's rule is simple - it flies to a workshop the player owns - so
the game now sends the pilot's chart: fuel, hull, engine flight state,
home pad, and the owned settlements with distance and bearing from the
player. Sent only when the pilot is in the conversation or the player is
seated aboard, built once per conversation with him (the workshop loop is ~160
native calls), rebuilt after a landing. Absent, the prompt says nothing.
"""
import pathlib
import re

from src.pilot_chart import parse_chart, describe_chart, MAX_DESTINATIONS
from src.http.communication_constants import communication_constants as comm_consts

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONV = (ROOT / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CONSTS = (ROOT / "papyrus" / "MantellaConstants.psc").read_text(encoding="utf-8")

RAW = ("fuel:87|hull:100|state:0|home:Sanctuary Hills|"
       "dest:Sunshine Tidings Co-op@Commonwealth@6200@SW;Sanctuary Hills@Commonwealth@1800@NW;"
       "Dalton Farm@The Island@41000@NE")


class TestParsing:

    def test_fields_and_nearest_first(self):
        chart = parse_chart(RAW)
        assert (chart.fuel, chart.hull, chart.state, chart.home) == (87, 100, 0, "Sanctuary Hills")
        assert [d.name for d in chart.destinations] == ["Sanctuary Hills", "Sunshine Tidings Co-op", "Dalton Farm"]

    def test_spare_cores_in_the_chart(self):
        # (v113) the pilot in the conversation knows the hold as well as the core in use
        out = describe_chart("fuel:15|cores:4|hull:100|state:0|home:Sanctuary Hills|dest:")
        assert "fuel 15% on the core in use" in out and "4 spare fusion cores in the hold" in out
        assert parse_chart("fuel:15|cores:0|hull:1|state:0|home:X|dest:").cores == 0

    def test_empty_is_none(self):
        assert parse_chart("") is None and parse_chart(None) is None

    def test_a_malformed_entry_is_skipped_not_fatal(self):
        chart = parse_chart("fuel:x|dest:Bad@Entry;Sanctuary Hills@Commonwealth@100@N")
        assert chart.fuel is None
        assert [d.name for d in chart.destinations] == ["Sanctuary Hills"]


class TestTheProse:

    def test_status_and_places(self):
        # (v199) on the ground by the aircraft's state as the request carries it; the chart's own state and
        # home (the pad's, kept for a whole flight) are never read
        out = describe_chart(RAW, flying_state=0)
        assert "fuel 87%" in out and "hull 100%" in out and "parked on the ground" in out
        assert "home pad" not in out
        assert "Sanctuary Hills, 1.8 km north-west" in out
        assert "Dalton Farm, 41.0 km north-east" in out

    def test_the_answer_to_can_we_fly_there(self):
        out = describe_chart(RAW)
        assert "not on that list has no landing site" in out
        assert "Nuka-World" in out and "owns a settlement there" in out

    def test_another_worldspace_has_no_bearing_from_here(self):
        out = describe_chart("fuel:1|hull:1|state:0|home:X|dest:Dalton Farm@The Island@99000@FAR")
        assert "on The Island (Far Harbor), she can set down at: Dalton Farm" in out
        assert "99.0 km" not in out and " far (" not in out

    def test_no_settlements_says_so(self):
        out = describe_chart("fuel:50|hull:80|dest:", flying_state=2)
        assert "nowhere she can set down yet" in out
        assert "in the air, cruising" in out

    def test_only_the_nearest_carry_distance_and_bearing(self):
        # The cap used to DROP the rest, and the pilot refused a pad on the
        # game's own list. They are named now, without distances.
        dest = ";".join(f"Place {i}@Commonwealth@{1000 * (i + 1)}@N" for i in range(MAX_DESTINATIONS + 3))
        out = describe_chart("fuel:1|hull:1|state:0|home:X|dest:" + dest)
        near, _, far = out.partition("Also hers to land at in this region, further out: ")
        assert f"Place {MAX_DESTINATIONS - 1}," in near
        assert f"Place {MAX_DESTINATIONS}," not in near
        for i in range(MAX_DESTINATIONS, MAX_DESTINATIONS + 3):
            assert f"Place {i}" in far

    def test_nothing_without_a_chart(self):
        assert describe_chart("") == ""


class TestItReachesThePrompt:

    def test_the_section_appears_only_with_a_chart(self, default_context):
        assert "THE AIRCRAFT" not in default_context.get_game_context()
        default_context.update_context(location="Sanctuary", in_game_time=12, custom_ingame_events=None,
                                       weather=None, npcs_nearby=None,
                                       custom_context_values={comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART: RAW},
                                       config_settings=None)
        out = default_context.get_game_context()
        assert "=== THE AIRCRAFT ===" in out and "Sanctuary Hills, 1.8 km north-west" in out


class TestTheKeyExistsOnBothSides:

    def test_python_constant(self):
        assert comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART == "mantella_vertibird_chart"

    def test_papyrus_constant(self):
        assert 'KEY_CONTEXT_CUSTOMVALUES_VB_CHART = "mantella_vertibird_chart"' in CONSTS


class TestTheGameSide:

    def _fn(self, name):
        m = re.search(rf"Function {name}\(.*?\nEndFunction", CONV, re.S)
        assert m, f"{name} missing"
        return m.group(0)

    def test_sent_only_with_the_pilot_talking_to_the_player_or_aboard(self):
        # The pilot sandboxes around settlements and chats with settlers on
        # their own; a radiant conversation must not pay for the chart.
        fn = self._fn("GetPilotChart")
        assert "PilotInConversationNow() && IsPlayerInConversation()" in fn
        assert "IsPlayerAboardVertibird()" in fn
        assert 'return ""' in fn

    def test_the_pilot_is_whoever_is_linked_to_the_aircraft(self):
        fn = self._fn("IsPilotInConversation")
        assert "BirdPilotedBy(tmpActor)" in fn and "0x9E1" not in fn      # see BirdPilotedBy (v78)
        assert "Participants" in fn

    def test_it_is_built_once_not_on_a_timer(self):
        # the workshop loop is ~160 native calls; built on demand, rebuilt
        # after a landing, cleared at conversation end
        fn = self._fn("GetPilotChart")
        assert "GetCurrentRealTime()" not in fn
        assert "_lastChartFlyState" in fn

    def test_fuel_hull_state_and_owned_settlements(self):
        fn = self._fn("BuildPilotChart")
        assert '"FPV_GetFuelRemaining"' in fn
        assert "GetValuePercentage(" in fn
        assert "ConversationAircraft()" in fn      # his own bird (v95)
        assert '"|state:"' not in fn and '"|home:"' not in fn     # (v199) both went with every request instead
        assert "OwnedByPlayer" in fn
        assert "GetPositionX()" in fn and "GetPositionY()" in fn
        assert "GetWorldSpace()" in fn

    def test_bearing_is_eight_point_without_trig(self):
        fn = self._fn("CompassFrom")
        for p in ('"N"', '"NE"', '"E"', '"SE"', '"S"', '"SW"', '"W"', '"NW"'):
            assert p in fn

    def test_it_rides_with_the_other_custom_values(self):
        m = re.search(r"int Function BuildCustomContextValues\(\).*?EndFunction", CONV, re.S)
        # (v198) the aircraft's values are written by AddAircraftNow, which the full build calls
        assert "AddAircraftNow(handleCustomContextValues)" in m.group(0)
        aircraft = re.search(r"Function AddAircraftNow\(.*?EndFunction", CONV, re.S)
        assert "KEY_CONTEXT_CUSTOMVALUES_VB_CHART, GetPilotChart()" in aircraft.group(0)


class TestEveryPadIsNamed:
    """The chart listed only the nearest twelve and ended with "anywhere not
    on that list has no landing site", so the pilot refused a nearby pad
    that was on the game's own list."""

    def _chart(self, n):
        dests = ";".join(f"Pad{i:02d}@Commonwealth@{200*i}@NE" for i in range(1, n + 1))
        return f"fuel:100|hull:100|state:0|home:Sanctuary|dest:{dests};Finch Farm@Commonwealth@2386@NE"

    def test_the_far_ones_are_named_without_distances(self):
        out = describe_chart(self._chart(20))
        assert "Finch Farm" in out
        assert "Also hers to land at in this region" in out
        # The nearest keep distance and bearing; the rest are bare names.
        assert "Pad01" in out.split("Also hers")[0]
        assert "Finch Farm," not in out.split("Also hers")[1].split(".")[0].replace("Finch Farm, ", "", 0)

    def test_a_short_list_has_no_second_line(self):
        out = describe_chart(self._chart(3))
        assert "Finch Farm" in out
        assert "Also hers to land at" not in out


class TestFrontGunAmmo:
    """FPV will not orbit or patrol with empty front guns; the pilot must know."""

    def test_empty_guns_are_told(self):
        from src.pilot_chart import describe_chart
        text = describe_chart("fuel:58|gunammo:0|gunammotype:5mm Round|hull:100|state:0")
        assert "front guns are EMPTY" in text and "5mm Round" in text

    def test_loaded_or_unused_guns_say_nothing(self):
        from src.pilot_chart import describe_chart
        assert "EMPTY" not in describe_chart("fuel:58|gunammo:200|hull:100|state:0")
        assert "EMPTY" not in describe_chart("fuel:58|gunammo:-1|hull:100|state:0")
