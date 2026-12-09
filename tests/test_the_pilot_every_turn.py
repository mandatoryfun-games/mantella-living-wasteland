"""What the pilot is told, turn by turn, in the flights the first replay did not cover: a conversation started by
voice, a stand-up on the pad, a later conversation, a second leg, the turn the word is given, a new course in the
air, her own read-backs, who the aircraft carries, and the radio.

Each of these was found by reading the code after the first rework, and each told the pilot something false - most
of all a start by voice, which carried none of the aircraft: the player was "not aboard" and "stayed behind", and
the flight "had set down" where it took off. On the pad, sitting down and getting up again without flying told
everyone "The vertibird has set down at Bunker Hill" (it was in the log of the flight the user complained about).
"""
import copy
import pathlib
import re

import pytest

from src.http.communication_constants import communication_constants as cc
from src.light_start import KEY_LIGHT_AIRCRAFT, KEY_LIGHT_EVENTS, KEY_LIGHT_PEOPLE, LightStart
from tests.test_conversation_flows import _make_player_input
from tests.test_the_pilot_knows_where_she_is import (ABOARD, AIRBORNE, CRUISING, DEST, FLYING, LANDED, ON_THE_PAD,
                                                     STATE, STOOD_UP, TAKING_OFF, WHERE_NOW, Flight, _aircraft, _says,
                                                     flight)  # noqa: F401  (fixture)

RIDERS = "mantella_vb_riders"


def _text(prompt) -> str:
    return (prompt[0] + "\n" + prompt[1]).lower()


def _up(flight: Flight) -> None:
    flight.say("Take us to Finch Farm", "Finch Farm. Say the word.")
    flight.say("Go", "Copy that.")
    flight.aircraft = dict(TAKING_OFF)
    flight.say("Here we go.", "Up we go.")
    flight.aircraft = dict(CRUISING)
    flight.say("How long?", "A few minutes.")


def _start_by_voice(flight: Flight, aircraft: dict | None) -> None:
    """The conversation ends; the player speaks again and the game starts a new one by voice: names and voices
    alone, and (scripts v199) the aircraft's state."""
    gm = flight.gm
    gm.end_conversation({})
    lines = ["|".join(str(x) for x in (
        a[cc.KEY_ACTOR_BASEID], a[cc.KEY_ACTOR_REFID], a[cc.KEY_ACTOR_GENDER], 1 if a.get(cc.KEY_ACTOR_ISPLAYER) else 0,
        a[cc.KEY_ACTOR_RACE], a[cc.KEY_ACTOR_VOICETYPE], a[cc.KEY_ACTOR_NAME])) for a in flight.start[cc.KEY_ACTORS]]
    start = {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_STARTCONVERSATION, KEY_LIGHT_PEOPLE: lines, KEY_LIGHT_EVENTS: []}
    if aircraft is not None:
        start[KEY_LIGHT_AIRCRAFT] = dict(aircraft)
    flight.started_at = len(flight.model.prompts)
    gm.start_conversation(start)
    flight.talk = gm._GameStateManager__talk
    flight.pilot = next(c for c in flight.talk.context.npcs_in_conversation.get_all_characters()
                        if not c.is_player_character)
    flight.pilot.game_name = "My Pilot"


def _first_words(flight: Flight, text: str, reply: str):
    """The words that started it, answered from what the start carried: no context of their own. Everything the
    model was given since the start (a greeting first, when there is one), as one prompt."""
    flight.model.line = reply
    before = len(flight.model.prompts)
    flight.gm.player_input(_make_player_input(text))
    for _ in range(200):
        if flight.gm.continue_conversation(copy.deepcopy(flight.cont))[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
            break
    assert len(flight.model.prompts) > before
    since = flight.model.prompts[getattr(flight, "started_at", before):]
    return ("\n".join(p[0] for p in since), "\n".join(p[1] for p in since))


# the aircraft's state as a start by voice carries it (scripts v199): no chart, no places - nobody is added yet
STATE_UP = {AIRBORNE: True, STATE: 2, ABOARD: True, FLYING: True, WHERE_NOW: "Commonwealth"}
STATE_ON_THE_PAD = {AIRBORNE: False, STATE: 0, ABOARD: True, FLYING: False, WHERE_NOW: "Bunker Hill"}

WRONG_ON_A_FLIGHT = ("has set down", "on the ground now", "stays behind", "without them", "not aboard")


class TestAStartByVoice:

    def test_in_the_air_she_flies_and_carries_the_player(self, flight):
        _up(flight)
        _start_by_voice(flight, STATE_UP)
        text = _text(_first_words(flight, "Take us to Greentop Nursery instead", "Greentop Nursery. Say the word."))
        assert not [w for w in WRONG_ON_A_FLIGHT if _says(text, w)], [w for w in WRONG_ON_A_FLIGHT if _says(text, w)]
        assert _says(text, "in the air")

    def test_on_the_pad_the_player_is_aboard(self, flight):
        _start_by_voice(flight, STATE_ON_THE_PAD)
        text = _text(_first_words(flight, "Take us to Finch Farm", "Finch Farm. Say the word."))
        assert not [w for w in WRONG_ON_A_FLIGHT if _says(text, w)], [w for w in WRONG_ON_A_FLIGHT if _says(text, w)]

    def test_with_no_aircraft_in_it_nothing_lands(self, flight):
        # scripts before v199: the start carries none of the aircraft - unknown, not "got out"
        _up(flight)
        _start_by_voice(flight, None)
        text = _text(_first_words(flight, "How long now?", "Not long."))
        assert not _says(text, "has set down") and not _says(text, "on the ground now")

    def test_the_pilot_is_not_remembered_aboard_from_an_earlier_picture(self):
        light = LightStart()
        actor = {cc.KEY_ACTOR_REFID: 7, cc.KEY_ACTOR_NAME: "My Pilot", cc.KEY_ACTOR_BASEID: 0x959,
                 cc.KEY_ACTOR_CUSTOMVALUES: {"mantella_actor_aboard": True, "mantella_actor_job": "pilot"}}
        light.apply({cc.KEY_ACTORS: [actor], cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: "Finch Farm"}})
        request = {KEY_LIGHT_PEOPLE: ["2393|7|1|0|HumanRace|FemaleEvenToned|My Pilot"], KEY_LIGHT_EVENTS: []}
        light.apply(request)
        values = request[cc.KEY_ACTORS][0].get(cc.KEY_ACTOR_CUSTOMVALUES) or {}
        assert "mantella_actor_aboard" not in values and values.get("mantella_actor_job") == "pilot"


class TestNoLandingWithoutAFlight:

    def test_sitting_down_and_getting_up_on_the_pad(self, flight):
        flight.say("Comfortable seats.", "They are.")
        flight.aircraft = dict(STOOD_UP, **{WHERE_NOW: "Bunker Hill"})
        text = _text(flight.say("Never mind, I'll walk.", "Suit yourself."))
        assert not _says(text, "has set down"), text[-400:]

    def test_a_later_conversation_hears_nothing_of_an_earlier_flight(self, flight):
        _up(flight)
        flight.gm.end_conversation({})
        flight.gm.start_conversation(copy.deepcopy(flight.start))
        flight.talk = flight.gm._GameStateManager__talk
        flight.aircraft = _aircraft(0, False, "Diamond City")
        poll = copy.deepcopy(flight.cont)
        poll[cc.KEY_ACTORS] = copy.deepcopy(flight.start[cc.KEY_ACTORS])
        poll[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_LOCATION: "Diamond City", cc.KEY_CONTEXT_TIME: 20,
                                cc.KEY_CONTEXT_CUSTOMVALUES: dict(flight.aircraft)}
        for _ in range(200):
            if flight.gm.continue_conversation(copy.deepcopy(poll))[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                break
        text = _text(flight.say("Nice market.", "It is."))
        assert not _says(text, "has set down"), text[-400:]


class TestWhereTheFlightLeftFrom:

    def test_seated_on_the_pad_it_is_the_pad_not_the_last_place_talked_in(self, flight):
        flight.gm._GameStateManager__last_ground_location = "Sanctuary"     # an earlier conversation, elsewhere
        flight.aircraft = dict(ON_THE_PAD)
        text = _text(flight.say("Ready when you are.", "Where to?"))
        assert "bunker hill" in text and "sanctuary" not in text.split("=== the aircraft ===")[0]

    def test_a_second_leg_leaves_from_where_the_first_landed(self, flight):
        _up(flight)
        flight.aircraft = dict(LANDED)
        flight.say("Here we are.", "Finch Farm.")
        flight.say("Now take us to Greentop Nursery", "Greentop Nursery. Say the word.")
        flight.say("Go", "On our way.")
        flight.aircraft = _aircraft(2, True, "Commonwealth", "Greentop Nursery", 900)
        text = _text(flight.say("How far?", "A while."))
        assert "from finch farm" in text and "from bunker hill" not in text


class TestTheTurnTheWordIsGiven:

    def test_seated_on_the_pad(self, flight):
        flight.say("Take us to Finch Farm", "Finch Farm. Say the word.")
        text = _text(flight.say("Go", "Lifting off."))
        assert "takes off now" in text
        assert "waits for the player's word" not in text and "you are not taking off" not in text

    def test_an_order_on_the_ground_with_the_player_on_foot(self, flight):
        flight.aircraft = _aircraft(0, False, "Bunker Hill")
        flight.say("Hello.", "Hi.")
        text = _text(flight.say("Take off", "Going up."))
        assert flight.flights(), "no order went"
        assert "is not flying" not in text and "never say a course or destination is set" not in text


class TestANewCourseInTheAir:

    def test_the_request_does_not_talk_of_taking_off(self, flight):
        _up(flight)
        text = _text(flight.say("Take us to Greentop Nursery", "Greentop Nursery. Say the word."))
        events = text.split("<events>")[-1]
        assert "take off" not in events and "turn" in events

    def test_called_off_she_carries_on(self, flight):
        _up(flight)
        flight.say("Take us to Greentop Nursery", "Greentop Nursery. Say the word.")
        text = _text(flight.say("Cancel that", "Staying on course."))
        assert "stays put" not in text and "carries on" in text

    def test_her_read_back_of_another_place_is_held(self, flight):
        _up(flight)
        flight.say("What about Greentop Nursery?", "Greentop Nursery? Say the word.")
        assert flight.held is not None and flight.held.destination.name == "Greentop Nursery", flight.held
        flight.say("Go", "Turning now.")
        assert any("Greentop Nursery" in o for o in flight.flights()), flight.flights()

    def test_her_heading_to_where_she_is_going_is_not(self, flight):
        _up(flight)
        flight.say("Where are we going?", "Heading to Finch Farm.")
        assert flight.held is None


class TestHerReadBackOnTheGround:

    @pytest.mark.parametrize("line", [
        "Finch Farm's lovely this time of year - say the word if you ever want to go.",
        "Sanctuary or Finch Farm? Say the word.",
        "I'd say when we reach Finch Farm we can rest.",
        "Finch Farm is nice when you're ready to settle down.",
    ])
    def test_a_place_in_passing_is_not_held(self, flight, line):
        flight.say("What do you think?", line)
        assert flight.held is None, (line, flight.held)

    def test_her_read_back_with_a_curly_apostrophe(self, flight):
        flight.say("Finch Farm", "Finch Farm. Say the word and we’re gone.")
        assert flight.held is not None and flight.held.destination.name == "Finch Farm"


class TestAnOrderWithAPlace:

    def test_the_place_waits_through_the_take_off_of_the_order(self, flight):
        flight.say("Pilot, circle us, then take us to Greentop Nursery.", "Circling. Greentop Nursery after.")
        assert any("orbit" in o for o in flight.flights()), flight.flights()
        assert flight.held is not None and flight.held.destination.name == "Greentop Nursery", flight.held
        flight.aircraft = _aircraft(3, True, "Bunker Hill")
        flight.say("Nice view.", "It is.")
        assert flight.held is not None and flight.held.destination.name == "Greentop Nursery"


class TestWhoTheAircraftCarries:

    def test_flying_it_with_the_player_on_the_ground(self, flight):
        flight.aircraft = dict(_aircraft(2, False, "Bunker Hill"), **{RIDERS: "My Pilot"})
        text = _text(flight.say("Circle around.", "Circling."))
        assert "so is everyone in this conversation" not in text and "nobody here is aboard" not in text
        assert re.search(r"aboard it: [^.]*" + re.escape(flight.pilot.name.lower()), text), text[-600:]

    def test_on_the_ground_beside_the_player(self, flight):
        flight.aircraft = dict(_aircraft(2, False, "Bunker Hill"), **{RIDERS: ""})
        text = _text(flight.say("Circle around.", "It's circling."))
        assert re.search(r"not aboard, on the ground: [^.]*" + re.escape(flight.pilot.name.lower()), text), text[-600:]


class TestOnTheRadio:

    def test_she_is_told_her_aircraft_is_up(self, flight):
        gm = flight.gm
        gm._GameStateManager__radio_dial_target = {"is_pilot": True, "name": flight.pilot.name}
        gm._GameStateManager__radio_ringing = False
        line = gm._pilot_call_aircraft(dict(_aircraft(2, False, "Bunker Hill"), **{RIDERS: "My Pilot"}))
        assert "in the air" in line.lower()
        assert "on the ground" in gm._pilot_call_aircraft(_aircraft(0, False, "Bunker Hill")).lower()


PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


class TestTheGameSays:
    """The game's scripts are not run here: what they say is read."""

    def test_a_start_by_voice_carries_the_aircrafts_state_but_no_chart(self):
        light = _body("SendLightStartAhead")
        assert "AddAircraftStateNow(" in light and '"' + KEY_LIGHT_AIRCRAFT + '"' in light
        state = _body("AddAircraftStateNow")
        for key in ("KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE", "KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE",
                    "KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB", '"mantella_location_now"'):
            assert key in state, key
        assert "VB_CHART" not in state and "VB_SETTLEMENTS" not in state

    def test_aboard_is_the_aircrafts_word_alone(self):
        # seated beside a flying aircraft counted a player on a bench under a hovering one
        assert "GetDistance" not in _body("PlayerRidesAircraft")

    def test_where_the_player_is_goes_on_foot_too(self):
        assert _body("AddAircraftNow").count('"mantella_location_now"') + _body("AddAircraftStateNow").count(
            '"mantella_location_now"') >= 1
        assert "AddAircraftStateNow(handleCustomContextValues)" in _body("AddAircraftNow")

    def test_who_the_aircraft_carries_goes_with_every_request(self):
        assert '"' + RIDERS + '"' in _body("AddAircraftNow")
        assert "IsBeingRiddenBy(" in _body("RidersNow")

    def test_unloaded_the_aircrafts_own_operation_is_read(self):
        airborne = _body("IsVertibirdAirborne")
        assert "0x9D6" not in airborne and "AircraftOperation(bird)" in airborne
        assert '"VertibirdLand"' in _body("AircraftOperation")

    def test_circling_has_no_destination(self):
        assert "AircraftOperation(" in _body("GetVertibirdDestinationName")
        assert "AircraftOperation(" in _body("GetVertibirdRemainingMetres")
