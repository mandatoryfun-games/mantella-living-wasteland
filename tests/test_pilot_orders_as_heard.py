"""Orders to the pilot as the microphone handed them over in one session, and as the player worded them.

Circling overhead took five tries: "circle us" came back from speech-to-text as "Circolas" and "Circulous",
"cover us" as "coverus", and "why don't you patrol our position while we move" was no order's wording. "Leave
combat" was none either. Sending the aircraft away failed twice: "go back to" a place is not "go to" it, and
"fly to Murkwater" came back as "Flight of Merkwater". Each time the pilot answered as if it were done, and
nothing happened.
"""
import pytest

from src import flight_command as fc
from src.conversation.conversation import mic_prompt

PLACES = ["Sanctuary", "Jamaica Plain", "Murkwater Construction Site", "The Castle", "Starlight Drive In"]


@pytest.fixture(autouse=True)
def the_pilot():
    fc.set_pilot_names(["Pilot Oakes"])
    yield
    fc.set_pilot_names([])


def order(text):
    found = fc.resolve_order(text)
    return found.plugin if found else None


def place(text):
    found = fc.resolve_destination(text, PLACES)
    return found.name if found else None


class TestCirclingOverheadAsItWasHeard:

    @pytest.mark.parametrize("text", [
        "Oakes, Circolas", "coverus oaks", "Oakes, I've loaded the ammo into the vertibird. Circulous Oakes",
        "Oakes, circulus", "Oakes circleus", "Oakes, cover us", "Oakes circle us",
    ])
    def test_it_is_the_order(self, text):
        assert order(text) == "orbit", text

    def test_covering_the_players_position_as_they_move(self):
        assert order("Hey Oakes, why don't you patrol our position while we move") == "orbit"
        assert order("Oakes, cover our position") == "orbit"
        assert order("Oakes, watch over us while we go in") == "orbit"

    def test_patrolling_a_spot_is_still_a_patrol(self):
        assert order("Oakes, patrol this area") == "patrol"

    def test_why_dont_you_is_asking_not_refusing(self):
        # the "don't" in it was read as a don't-go word for the whole line, and the order was dropped
        assert order("Oakes, why don't you patrol this area?") == "patrol"
        assert order("Land? No, don't land!") is None
        assert order("Oakes, don't circle us") is None

    @pytest.mark.parametrize("text", [
        "Oakes, that was a circus", "Oakes, the cover was blown", "It goes in circles, Oakes, all of it",
        "Oakes, we covered a lot of ground today",
    ])
    def test_talk_is_not_an_order(self, text):
        assert order(text) is None, text


class TestBreakingOffTheFight:

    @pytest.mark.parametrize("text", ["Oakes leave combat", "Oakes, stop combat", "Oakes, end combat",
                                      "Oakes, get out of combat"])
    def test_it_is_the_order(self, text):
        assert order(text) == "stop_combat", text

    def test_only_when_the_pilot_is_named_with_others_about(self):
        assert fc.resolve_order("Leave combat", named=False) is None


class TestSendingTheAircraftBackSomewhere:

    @pytest.mark.parametrize("text, where", [
        ("go back to Jamaica Plain", "Jamaica Plain"),
        ("and go back to Jamaica Plain  Oh, roger that", "Jamaica Plain"),
        ("Oakes, head back to The Castle", "The Castle"),
        ("Oakes, return to Sanctuary", "Sanctuary"),
        ("fly back to Starlight Drive In", "Starlight Drive In"),
    ])
    def test_back_to_a_place_is_a_flight_there(self, text, where):
        assert place(text) == where, text

    def test_fly_to_as_it_was_heard(self):
        assert place("Actually, Flight of Merkwater construction site") == "Murkwater Construction Site"

    @pytest.mark.parametrize("text", ["I want to go back to sleep", "Let's go back to what we were saying",
                                      "A flight of stairs, Oakes"])
    def test_talk_is_not_a_flight(self, text):
        assert place(text) is None, text


class TestTheMicrophoneIsToldThePilotsWords:
    """Speech-to-text is given the words it should expect; with a pilot in the conversation, the orders too -
    said in two short words, they were the ones it mangled."""

    def test_the_orders_come_right_after_the_names_and_the_place(self):
        prompt = mic_prompt(["Piper", "Pilot Oakes"], "Sanctuary", "", True, 400, orders=fc.STT_ORDER_WORDS)
        head = prompt.split("mirelurk")[0]
        for words in ("circle us", "cover us", "take off", "fly to"):
            assert words in head, (words, prompt)

    def test_without_a_pilot_nothing_is_added(self):
        assert "circle us" not in mic_prompt(["Piper"], "Sanctuary", "", True, 400)


# --- through the real player-input path, with the pilot in the conversation ----------------------------------------
from src.http.communication_constants import communication_constants as cc
from tests.test_flight_from_the_players_line import cockpit, scripted_game_manager  # noqa: F401  (fixtures)


class TestTakeOffWithNowhereSet:
    """"Take off" three times, the player on the ground beside the aircraft, wanting it up and overhead: nothing
    happened, and the pilot said he was lifting off. Decided with the player: it takes off and circles overhead."""

    def test_the_player_staying_on_the_ground_it_goes_up_and_circles(self, cockpit):
        cockpit.say("Take off")
        assert cockpit.flights() == ["mantella_fpv_cmd:orbit"], cockpit.flights()
        assert any("circling overhead" in e for e in cockpit.events), cockpit.events

    def test_said_with_the_pilots_name(self, cockpit):
        cockpit.say("Pilot, take off")
        assert cockpit.flights() == ["mantella_fpv_cmd:orbit"], cockpit.flights()

    def test_lift_off_is_the_same(self, cockpit):
        cockpit.say("Okay pilot, lift off now")
        assert cockpit.flights() == ["mantella_fpv_cmd:orbit"], cockpit.flights()

    def test_with_the_player_aboard_the_pilot_asks_where_to(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_IS_FLYING, True)
        cockpit.say("Take off")
        assert cockpit.flights() == []
        assert any("Ask where to" in e for e in cockpit.events), cockpit.events

    def test_a_flight_waiting_for_the_word_is_flown_not_replaced(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Take off")
        assert len(cockpit.flights()) == 1 and "Sanctuary Hills" in cockpit.flights()[0], cockpit.flights()

    def test_already_in_the_air_it_changes_nothing(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Take off")
        assert cockpit.flights() == []

    def test_take_off_your_armour_is_not_for_the_aircraft(self, cockpit):
        cockpit.say("Take off your armour")
        assert cockpit.flights() == []

    def test_only_the_words_themselves(self):
        assert fc.takeoff_order("Oakes, take off").plugin == "orbit"
        assert fc.takeoff_order("We should take off before dark") is None
        assert fc.takeoff_order("Take off? Not yet") is None


class TestThePilotSaysWhenHeDidNotCatchAnOrder:
    """Each order that matched nothing was answered as if it had been carried out - "Copy that, circling now!",
    "Diverting course now" - and the aircraft did nothing. Decided with the player: he says he did not catch
    it and asks again."""

    def _missed(self, cockpit) -> bool:
        return any("did not catch" in e for e in cockpit.events)

    def test_a_garbled_order_said_to_him_by_name(self, cockpit):
        cockpit.say("Pilot, Zirgolaz")
        assert cockpit.flights() == [] and self._missed(cockpit), cockpit.events

    def test_something_about_flying_that_is_no_order_he_knows(self, cockpit):
        cockpit.say("Pilot, do a barrel roll and fly sideways over the hills")
        assert cockpit.flights() == [] and self._missed(cockpit), cockpit.events

    def test_the_note_says_nothing_has_changed_and_to_ask_again(self):
        note = fc.no_order_event()
        assert "nothing new" in note and "say it again" in note and "Do not say you are doing it" in note

    def test_an_order_understood_brings_no_such_note(self, cockpit):
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Pilot, land.")
        assert cockpit.flights() == ["mantella_fpv_cmd:land"] and not self._missed(cockpit)

    def test_a_flight_request_brings_none(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        assert not self._missed(cockpit)

    def test_the_word_for_a_flight_held_brings_none(self, cockpit):
        cockpit.say("Take us to Sanctuary Hills")
        cockpit.say("Go")
        assert not self._missed(cockpit)

    @pytest.mark.parametrize("line", ["Pilot, how was your day at the settlement?", "Thanks, Pilot", "Pilot?",
                                      "Good work today", "What do you think of the new recruits?"])
    def test_plain_talk_brings_none(self, cockpit, line):
        cockpit.say(line)
        assert not self._missed(cockpit), (line, cockpit.events)

    def test_what_sounds_like_an_order(self):
        for text in ("fly sideways over the hills", "take off and do something", "leave the combat zone quickly",
                     "set a course for somewhere nice", "can you land on that roof over there"):
            assert fc.sounds_like_an_order(text), text
        for text in ("how was your day", "take care of yourself", "that was a good shot", "I like the cover of this book"):
            assert not fc.sounds_like_an_order(text), text


class TestTheStandingFactOnTheGround:

    def test_with_no_course_set_he_is_told_to_say_when_he_did_not_catch_an_order(self):
        line = fc.course_line(None)
        assert "No course is set" in line and "did not catch" in line
