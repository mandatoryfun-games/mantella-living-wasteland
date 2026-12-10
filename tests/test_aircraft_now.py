"""Every request carries the aircraft as it is now, not as it was at the last full picture (scripts v198).

The pilot was called on the radio while she flew in; the full picture of that call said "in the air". She landed,
and the player spoke to her: that start went light (names and voices alone), the rest completed from the call's
picture, and she told the player, standing in front of him, that she was already in the air. Requests that go
without a full rebuild - a start by voice, someone called in, the player's words, a line of the reply - now carry
the aircraft's few values as they are, and the server lays them over what it remembers.
"""
import copy
import pathlib
import re

from src.http.communication_constants import communication_constants as cc
from src.light_start import KEY_LIGHT_AIRCRAFT, KEY_LIGHT_EVENTS, KEY_LIGHT_PEOPLE, LightStart
from tests.test_conversation_flows import _dump
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (fixture)
from tests.test_game_manager import setup_conversation

CHART, AIRBORNE, STATE = (cc.KEY_CONTEXT_CUSTOMVALUES_VB_CHART, cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE,
                          cc.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE)
IN_THE_AIR = {CHART: "state:flying to Finch Farm", AIRBORNE: True, STATE: 2, cc.KEY_CONTEXT_SETTLEMENT: "name:Finch Farm"}
LANDED = {CHART: "state:landed at Finch Farm", AIRBORNE: False, STATE: 0}


def _full(values):
    return {cc.KEY_ACTORS: [{cc.KEY_ACTOR_REFID: 7, cc.KEY_ACTOR_NAME: "My Pilot", cc.KEY_ACTOR_BASEID: 0x959}],
            cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: "Finch Farm", cc.KEY_CONTEXT_CUSTOMVALUES: dict(values)}}


def _light(aircraft=None):
    request = {KEY_LIGHT_PEOPLE: ["2393|7|1|0|HumanRace|FemaleEvenToned|My Pilot"], KEY_LIGHT_EVENTS: []}
    if aircraft is not None:
        request[KEY_LIGHT_AIRCRAFT] = dict(aircraft)
    return request


class TestAStartByVoice:

    def test_the_aircraft_sent_with_it_stands_over_the_one_remembered(self):
        light = LightStart()
        light.apply(_full(IN_THE_AIR))
        request = _light(LANDED)
        light.apply(request)
        values = request[cc.KEY_CONTEXT][cc.KEY_CONTEXT_CUSTOMVALUES]
        assert (values[CHART], values[AIRBORNE], values[STATE]) == (LANDED[CHART], False, 0)
        assert values[cc.KEY_CONTEXT_SETTLEMENT] == "name:Finch Farm"           # the rest as remembered

    def test_without_it_the_remembered_picture_stands_as_before(self):
        light = LightStart()
        light.apply(_full(IN_THE_AIR))
        request = _light()
        light.apply(request)
        values = request[cc.KEY_CONTEXT][cc.KEY_CONTEXT_CUSTOMVALUES]
        assert values[CHART] == IN_THE_AIR[CHART] and AIRBORNE not in values


class TestWithNothingToLayThemOver:
    """Aircraft values alone are no picture: standing as the whole set of custom values, a radio call in progress
    read as ended. With nothing remembered to lay them over, they are dropped, as before."""

    def test_a_start_by_voice_with_no_place_remembered(self):
        light = LightStart()
        request = _light(LANDED)
        light.apply(request)
        assert cc.KEY_CONTEXT_CUSTOMVALUES not in request[cc.KEY_CONTEXT]

    def test_the_events_alone_before_any_full_request(self, scripted_game_manager, example_start_conversation_request,
                                                      example_continue_conversation_request):
        gm = scripted_game_manager
        gm.start_conversation(_dump(example_start_conversation_request))
        gm._last_full_request = (None, None, None)
        seen = []
        real = gm._GameStateManager__talk.update_context
        gm._GameStateManager__talk.update_context = lambda *a, **k: (seen.append(a[5] if len(a) > 5 else k.get(
            "custom_context_values")), real(*a, **k))[1]
        bare = _dump(example_continue_conversation_request)
        bare[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_EVENTS_ONLY: True, cc.KEY_CONTEXT_INGAMEEVENTS: [],
                                cc.KEY_CONTEXT_CUSTOMVALUES: dict(LANDED)}
        bare.pop(cc.KEY_ACTORS, None)
        gm.continue_conversation(bare)
        assert seen and all(not v for v in seen), seen


class TestALineWithTheEventsAlone:

    def test_the_aircraft_sent_with_it_stands_over_the_one_remembered(self, scripted_game_manager,
                                                                      example_start_conversation_request,
                                                                      example_continue_conversation_request):
        gm = scripted_game_manager
        cont = _dump(example_continue_conversation_request)
        cont[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_LOCATION: "Finch Farm", cc.KEY_CONTEXT_TIME: 12,
                                cc.KEY_CONTEXT_CUSTOMVALUES: dict(IN_THE_AIR)}
        setup_conversation(gm, _dump(example_start_conversation_request), copy.deepcopy(cont))
        bare = copy.deepcopy(cont)
        bare[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_EVENTS_ONLY: True, cc.KEY_CONTEXT_INGAMEEVENTS: [],
                                cc.KEY_CONTEXT_CUSTOMVALUES: dict(LANDED)}
        bare.pop(cc.KEY_ACTORS, None)
        # the conversation set up above: the stub voice ends it, and the reply telling the game so closes it on
        # the server too - what this request brought is read from it all the same
        talk = gm._GameStateManager__talk
        gm.continue_conversation(bare)
        context = talk.context
        assert context.get_custom_context_value(CHART) == LANDED[CHART]
        assert context.get_custom_context_value(AIRBORNE) is False
        assert context.get_custom_context_value(cc.KEY_CONTEXT_SETTLEMENT) == "name:Finch Farm"


PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


class TestTheGameSendsIt:
    """The game's scripts are not run here: what they say is read."""

    def test_one_function_writes_the_aircraft_for_every_request(self):
        # (v199) the state in AddAircraftStateNow, which a start by voice sends too
        f = _body("AddAircraftNow") + _body("AddAircraftStateNow")
        assert "AddAircraftStateNow(handleCustomContextValues)" in _body("AddAircraftNow")
        for key in ("KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE", "KEY_CONTEXT_CUSTOMVALUES_VB_CHART",
                    "KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE"):
            assert key in f, key
        assert "AddAircraftNow(handleCustomContextValues)" in _body("BuildCustomContextValues")

    def test_a_start_by_voice_carries_the_state_and_no_chart(self):
        # sent before anyone is added: the pilot's chart asks the conversation for the pilot, came out blank, and
        # laid over the remembered one it blanked the landing sites a first "fly to" is read against. (v199) The
        # state goes (without it the opening words were "not aboard"); the chart comes with the request after it.
        assert "AddAircraftNow" not in _body("SendLightStartAhead")
        assert "AddAircraftStateNow(" in _body("SendLightStartAhead")
        assert "VB_CHART" not in _body("AddAircraftStateNow")
        assert "pilotAmongThem" not in CODE

    def test_a_chair_is_no_reason_to_ask_the_aircraft(self):
        # (v200) seated anywhere ran the whole check (destination, settlements, chart, distance, riders) with the
        # aircraft parked and nobody in it: over half of all requests in a session at home. Seated counts only
        # when the seat is the aircraft's.
        f = _body("AddAircraftNow")
        gate = re.search(r"(?im)^\s*if\s+vbAirborne\b(.*)$", f)
        assert gate, "the gate before the full check"
        assert "GetSitState()" not in gate.group(1), gate.group(0).strip()
        aboard = re.search(r"(?im)^\s*bool\s+(\w+)\s*=\s*playerRef\.GetSitState\(\)\s*!=\s*0\s*&&\s*PlayerRidesAircraft\(\)",
                           f)
        assert aboard and re.search(r"\b" + aboard.group(1) + r"\b", gate.group(1)), gate.group(0).strip()

    def test_the_requests_without_a_full_rebuild_carry_it(self):
        for name in ("RequestContinueConversation", "sendTranscriptWithEvents", "AddLightActorsAndContext"):
            f = _body(name)
            assert re.search(r"AddAircraftNow\(\w+\)", f), name
            assert re.search(r"setNestedDictionary\(handleContext,\s*mConsts\.KEY_CONTEXT_CUSTOMVALUES", f), name
        for name in ("sendTranscriptWithNewcomers",):
            f = _body(name)
            assert re.search(r'setNestedDictionary\(\w+,\s*"' + KEY_LIGHT_AIRCRAFT + '"', f), name
