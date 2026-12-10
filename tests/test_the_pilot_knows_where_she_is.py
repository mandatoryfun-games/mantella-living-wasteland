"""The pilot knows whether the aircraft is in the air, and where it is - from the aircraft as it is now.

A flight from one settlement to another, replayed with the player's own words: on the pad the pilot read the
place back ("Finch Farm. Say the word and we're gone."), the player said "Let's go." and was asked "Where to?".
Then, in the air, the pilot said "We haven't even left the ground" and "We're still sitting on the pad". What she
had been told, every turn of that flight:

- the pilot's own "Copy that. Heading to Finch Farm.", said as the aircraft took off, was held as a new request
  waiting for the player's go, and every turn after it said the aircraft "has not taken off";
- the chart, built once on the pad, said "parked on the ground", "home pad Bunker Hill" and "until a course-set
  event arrives she is on the ground, whatever was said" for the whole flight;
- the player was "not aboard": the game's note of the seat was wiped when the conversation started, so the flight
  was told the player "stays behind on the ground";
- a request carrying only the events kept the place of the last full picture: the landing would be at the place
  the aircraft took off from.

Every request now carries the aircraft as it is (the engine's flight state, whether the aircraft carries the
player, where the player is), and nothing the pilot is told about the flight comes from anything older.
"""
import copy
import json
import pathlib
import re

import pytest

from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc
from src.output_manager import ChatManager
from tests.test_conversation_flows import StubTTS, _dump, _make_player_input
from tests.test_game_manager import setup_conversation

AIRBORNE = cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE
STATE = cc.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE
CHART = cc.KEY_CONTEXT_CUSTOMVALUES_VB_CHART
ABOARD = cc.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB
FLYING = cc.KEY_CONTEXT_IS_FLYING
DEST = cc.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION
SETTLEMENTS = cc.KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS
REMAINING = "mantella_vertibird_remaining"
WHERE_NOW = "mantella_location_now"

# the chart as the game built it on the pad, before take-off (scripts v198 still send its state and home)
PAD_CHART = ("fuel:15|cores:5|gunammo:138|hull:99|state:0|home:Bunker Hill|dest:Abernathy Farm@Commonwealth@1541@NW;"
             "Bunker Hill@Commonwealth@36@S;County Crossing@Commonwealth@376@NE;Taffington Boathouse@Commonwealth@466@N;"
             "Boston Airport@Commonwealth@509@SE;Covenant@Commonwealth@556@NW;Finch Farm@Commonwealth@707@NE;"
             "Hangman's Alley@Commonwealth@732@SW;Greentop Nursery@Commonwealth@751@N;Sanctuary@Commonwealth@1737@NW")
PLACES = [p.split("@")[0] for p in PAD_CHART.split("dest:")[1].split(";")]


def _aircraft(state, aboard, where, dest="", left=-1, chart=PAD_CHART):
    """The aircraft's values as the game sends them with every request."""
    up = 1 <= state <= 4
    return {AIRBORNE: up, STATE: state, ABOARD: aboard, FLYING: up and aboard, DEST: dest, REMAINING: left,
            SETTLEMENTS: "|".join(PLACES) if aboard else "", CHART: chart, WHERE_NOW: where}


ON_THE_PAD = _aircraft(0, True, "Bunker Hill")
TAKING_OFF = _aircraft(1, True, "Bunker Hill", "Finch Farm", 700)
CRUISING = _aircraft(2, True, "Commonwealth", "Finch Farm", 420)
CROSSING = _aircraft(2, True, "County Crossing", "Finch Farm", 150)
COMING_IN = _aircraft(4, True, "Finch Farm", "Finch Farm", 20)
LANDED = _aircraft(0, True, "Finch Farm")
STOOD_UP = _aircraft(0, False, "Finch Farm")


class Model:
    """The model, scripted: the next line it says is set by the test, and what it is given each time is kept - the
    game's part of the prompt (Fallout 4's prompt carries it whole; the test config's prompt has no place for it) and
    the turn's own message with its events."""

    def __init__(self):
        self.line = "Evening."
        self.game_context = lambda: ""
        self.prompts: list[tuple[str, str]] = []           # (the game's part of the prompt, the turn's own message)

    async def streaming_call(self, *args, **kwargs):
        messages = kwargs.get("messages", args[0] if args else None)
        sent = messages.get_openai_messages() if messages is not None else []
        users = [m for m in sent if m.get("role") == "user"]
        self.prompts.append((self.game_context(), json.dumps(users[-1].get("content", "")) if users else ""))
        yield ("content", self.line)

    def request_call(self, *args, **kwargs):
        return "Right."


class Flight:
    """A conversation with the pilot on the pad, driven the way the game drives it: every request after the
    first carries only the events and the aircraft as it is."""

    def __init__(self, gm: GameStateManager, model: Model, start: dict, cont: dict, monkeypatch):
        self.gm, self.model = gm, model
        self.aircraft = dict(ON_THE_PAD)
        for actor in start[cc.KEY_ACTORS]:
            # as in the game: the player and the pilot each have their own reference
            actor[cc.KEY_ACTOR_REFID] = 0x14 if actor.get(cc.KEY_ACTOR_ISPLAYER) else 0x0A57DC
        full = copy.deepcopy(cont)                       # the game's first full picture: everyone, and the place
        full[cc.KEY_ACTORS] = copy.deepcopy(start[cc.KEY_ACTORS])
        full[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_LOCATION: "Bunker Hill", cc.KEY_CONTEXT_TIME: 19,
                                cc.KEY_CONTEXT_CUSTOMVALUES: dict(self.aircraft)}
        self.cont, self.start = cont, copy.deepcopy(start)
        setup_conversation(gm, start, full)
        self.talk = gm._GameStateManager__talk
        self.pilot = next(c for c in self.talk.context.npcs_in_conversation.get_all_characters()
                          if not c.is_player_character)
        self.pilot.game_name = "My Pilot"                  # FPV names every pilot so in game
        model.game_context = lambda: self.talk.context.get_game_context()
        self.orders: list[str] = []
        import src.game_manager as gm_module
        real_queue = gm_module.queue_action
        monkeypatch.setattr(gm_module, "queue_action", lambda a: (self.orders.append(a), real_queue(a)))

    def _now(self, events=()) -> dict:
        return {cc.KEY_CONTEXT_EVENTS_ONLY: True, cc.KEY_CONTEXT_INGAMEEVENTS: list(events),
                cc.KEY_CONTEXT_CUSTOMVALUES: dict(self.aircraft)}

    def say(self, text: str, reply: str, events=()) -> tuple[str, str]:
        """The player's line with the aircraft as it is; the pilot answers `reply`. What she was given."""
        self.model.line = reply
        before = len(self.model.prompts)
        request = _make_player_input(text)
        request[cc.KEY_CONTEXT] = self._now(events)
        self.gm.player_input(request)
        for _ in range(200):
            poll = copy.deepcopy(self.cont)
            poll[cc.KEY_CONTEXT] = self._now()
            if self.gm.continue_conversation(poll)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
                break
        else:
            raise AssertionError("the floor never came back to the player")
        assert len(self.model.prompts) > before, f"nobody was asked to answer '{text}'"
        return self.model.prompts[-1]

    @property
    def held(self):
        return self.gm._GameStateManager__pending_flight

    def flights(self) -> list[str]:
        return [o for o in self.orders if o.startswith("mantella_fpv")]


@pytest.fixture
def flight(skyrim, default_config, english_language_info, llm_client, monkeypatch,
           example_start_conversation_request, example_continue_conversation_request) -> Flight:
    default_config.advanced_actions_enabled = False
    model = Model()
    monkeypatch.setattr(llm_client, "streaming_call", model.streaming_call)
    monkeypatch.setattr(llm_client, "request_call", model.request_call)
    chat = ChatManager(default_config, StubTTS(default_config), llm_client)
    gm = GameStateManager(skyrim, chat, default_config, english_language_info, llm_client,
                          "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    yield Flight(gm, model, _dump(example_start_conversation_request),
                 _dump(example_continue_conversation_request), monkeypatch)
    talk = getattr(gm, "_GameStateManager__talk", None)
    if talk is not None:
        try:
            talk._Conversation__stop_generation()
        except Exception:
            pass


# what a pilot in the air must never be told
ON_THE_GROUND_WORDS = ("still waits", "has not taken off", "parked", "is on the ground", "standing by her",
                       "not flying", "stays behind", "on the pad", "home pad")


def _says(text: str, words: str) -> bool:
    """The words as words: "in the air" is not in "in the aircraft's hold"."""
    return re.search(r"\b" + re.escape(words) + r"\b", text.lower()) is not None


def _told_on_the_ground(prompt: tuple[str, str]) -> list[str]:
    text = (prompt[0] + "\n" + prompt[1]).lower()
    return [w for w in ON_THE_GROUND_WORDS if w in text]


class TestTheFlightReplayed:

    def _to_the_air(self, flight: Flight) -> None:
        flight.say("Nick's at Finch Farm, so let's go there, take off.", "Finch Farm. Say the word and we're gone.")
        flight.say("Let's go.", "Copy that. Heading to Finch Farm.")
        flight.aircraft = dict(TAKING_OFF)

    def test_the_place_she_read_back_flies_on_the_word(self, flight):
        flight.say("Nick's at Finch Farm, so let's go there, take off.", "Finch Farm. Say the word and we're gone.")
        assert flight.held is not None and flight.held.destination.name == "Finch Farm", flight.held
        flight.say("Let's go.", "Copy that. Heading to Finch Farm.")
        assert len(flight.flights()) == 1 and "Finch Farm" in flight.flights()[0], flight.flights()

    def test_her_own_heading_to_after_the_word_is_no_new_request(self, flight):
        self._to_the_air(flight)
        assert flight.held is None, f"'{flight.held.destination.name}' held again from the pilot's own line"

    def test_in_the_air_she_is_never_told_she_is_on_the_ground(self, flight):
        self._to_the_air(flight)
        for aircraft, line, reply, events in (
                (TAKING_OFF, "How's the ammunition now?", "I'll have to check the hold for you.", ()),
                (CRUISING, "I loaded it up earlier", "Then we're good to go.", ["Current location is now Commonwealth."]),
                (CRUISING, "Have you got enough now?", "Plenty.", []),
                (CROSSING, "We're almost there. When what?", "Nearly there.",
                 ["Current location is now County Crossing."])):
            flight.aircraft = dict(aircraft)
            prompt = flight.say(line, reply, events)
            assert not _told_on_the_ground(prompt), (line, _told_on_the_ground(prompt))
            assert _says(prompt[0] + prompt[1], "in the air") or _says(prompt[0] + prompt[1], "taking off"), line

    def test_she_carries_the_player(self, flight):
        self._to_the_air(flight)
        flight.aircraft = dict(CRUISING)
        prompt = flight.say("Have you got enough now?", "Plenty.")
        text = (prompt[0] + prompt[1]).lower()
        assert "you are aboard the vertibird in the air" in text
        assert "not aboard" not in text

    def test_a_false_aboard_reading_in_the_air_is_no_landing(self, flight):
        # a worldspace jump re-seats the player: one request may say "not aboard" with the aircraft up
        self._to_the_air(flight)
        flight.aircraft = dict(CRUISING)
        flight.say("Are we there yet?", "Nearly.")
        flight.aircraft = dict(CRUISING, **{ABOARD: False, FLYING: False})
        prompt = flight.say("How far now?", "Not far.")
        text = (prompt[0] + prompt[1]).lower()
        assert "=== in flight ===" in text
        assert not _says(text, "has set down") and not _says(text, "on the ground now")

    def test_after_landing_she_is_where_she_landed(self, flight):
        self._to_the_air(flight)
        for aircraft in (CRUISING, CROSSING, COMING_IN):
            flight.aircraft = dict(aircraft)
            flight.say("Are we there yet?", "Nearly.")
        flight.aircraft = dict(LANDED)
        prompt = flight.say("Here we are.", "Finch Farm.", ["Current location is now Finch Farm."])
        text = (prompt[0] + prompt[1]).lower()
        assert "finch farm" in text
        for wrong in ("set down at bunker hill", "landed at bunker hill", "on the ground at bunker hill",
                      "in the air"):
            assert not _says(text, wrong), wrong

    def test_stood_up_after_landing_is_off_the_aircraft_at_once(self, flight):
        self._to_the_air(flight)
        for aircraft in (CRUISING, COMING_IN, LANDED):
            flight.aircraft = dict(aircraft)
            flight.say("Are we there yet?", "Nearly.")
        flight.aircraft = dict(STOOD_UP)
        prompt = flight.say("Thanks for the ride.", "Any time.")
        text = (prompt[0] + prompt[1]).lower()
        assert "=== in flight ===" not in text and "still seated aboard" not in text


class TestTheLineAsItWasSaid:
    """The flight as the log has it: nothing held on the pad, the place said with the word."""

    def test_the_place_with_the_word_flies_and_her_heading_to_is_not_held(self, flight):
        flight.say("Let's go.", "Where to?")
        flight.say("Finch Farm Go", "Copy that. Heading to Finch Farm.")
        assert len(flight.flights()) == 1, flight.flights()
        assert flight.held is None, f"'{flight.held.destination.name}' held from the pilot's own line"


class TestARequestOvertakenByTheFlight:

    def test_a_request_held_when_the_aircraft_takes_off_is_dropped(self, flight):
        flight.say("Take us to Greentop Nursery", "Greentop Nursery. Say when.")
        assert flight.held is not None
        flight.aircraft = dict(CRUISING)                   # flown off another way (the aircraft's own menu)
        prompt = flight.say("What now?", "We're up.")
        assert flight.held is None
        assert not _told_on_the_ground(prompt), _told_on_the_ground(prompt)

    def test_a_request_made_in_the_air_still_flies_on_the_word(self, flight):
        flight.aircraft = dict(CRUISING)
        flight.say("Take us to Greentop Nursery", "Greentop Nursery. Say when.")
        flight.say("Go", "Turning now.")
        assert any("Greentop Nursery" in o for o in flight.flights()), flight.flights()


class TestTheChart:
    """The chart holds what does not change in a flight: fuel, hull, cargo, the places she can set down. Where
    she is and whether she flies come from the aircraft as it is."""

    def test_in_the_air_it_says_nothing_of_the_ground(self):
        from src.pilot_chart import describe_chart
        text = describe_chart(PAD_CHART, flying_state=2).lower()
        for wrong in ("parked", "on the ground", "home pad", "bunker hill, 50 m"):
            assert wrong not in text, wrong
        assert "finch farm" in text and "fuel 15%" in text

    def test_on_the_ground_it_says_so_from_the_aircraft_not_the_chart(self):
        from src.pilot_chart import describe_chart
        up_chart = PAD_CHART.replace("state:0", "state:2")
        assert "on the ground" in describe_chart(up_chart, flying_state=0).lower()

    def test_unknown_says_neither(self):
        from src.pilot_chart import describe_chart
        text = describe_chart(PAD_CHART).lower()
        assert "parked" not in text and "she is on the ground" not in text and not _says(text, "in the air")


class TestAStartByVoiceRemembersNoFlight:

    def test_the_aircraft_of_an_earlier_picture_is_not_carried_into_a_start(self):
        from src.light_start import KEY_LIGHT_EVENTS, KEY_LIGHT_PEOPLE, LightStart
        light = LightStart()
        light.apply({cc.KEY_ACTORS: [], cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: "Finch Farm",
                                                         cc.KEY_CONTEXT_CUSTOMVALUES: dict(CRUISING)}})
        request = {KEY_LIGHT_PEOPLE: ["2393|7|1|0|HumanRace|FemaleEvenToned|My Pilot"], KEY_LIGHT_EVENTS: []}
        light.apply(request)
        values = request[cc.KEY_CONTEXT].get(cc.KEY_CONTEXT_CUSTOMVALUES) or {}
        for key in (STATE, ABOARD, REMAINING, DEST, WHERE_NOW):
            assert key not in values, key
        assert values.get(CHART) == PAD_CHART                      # fuel, cargo and places still stand


PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


class TestTheGameAsksTheAircraft:
    """The game's scripts are not run here: what they say is read."""

    def test_aboard_is_whether_the_aircraft_carries_the_player(self):
        rides = _body("PlayerRidesAircraft")
        assert "IsBeingRiddenBy(playerRef)" in rides
        assert "PlayerRidesAircraft()" in _body("IsPlayerAboardVertibird")

    def test_no_note_of_the_seat_is_kept(self):
        # a script variable, wiped at every conversation start: seated before it, the player was "not aboard"
        assert "_playerSeatedInBird" not in CODE

    def test_the_chart_carries_no_state_and_no_home(self):
        chart = _body("BuildPilotChart")
        assert '"|state:"' not in chart and '"|home:"' not in chart

    def test_every_request_says_where_the_player_is(self):
        assert '"' + WHERE_NOW + '"' in _body("AddAircraftStateNow")
        assert "AddAircraftStateNow(handleCustomContextValues)" in _body("AddAircraftNow")
