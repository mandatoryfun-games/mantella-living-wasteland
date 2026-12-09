"""Orders to the pilot as they are actually said: in one breath, in a longer line, twice over.

Speech does not come one tidy order a line, and speech-to-text writes much of it without a stop. A destination
and "go" said together were held for a read-back the player had just answered; the word glued to the next
sentence ("Go Hey ..., get out of the power armor") was no word at all, the pilot said he was lifting off, and the
request ran out; a second "go" a moment after the first found nothing held and the pilot asked where to; an order
after his name inside a longer line was not seen; and asking again for the place being flown to was read back
again. Through the real player-input path, with a scripted model.
"""
import pytest

from src.http.communication_constants import communication_constants as cc
from tests.test_flight_from_the_players_line import Cockpit, cockpit, scripted_game_manager  # noqa: F401  (fixtures)


def orders(cockpit) -> list[str]:
    return [o for o in cockpit.orders if o.startswith("mantella_fpv_cmd:")]


class TestThePlaceAndTheWordInOneBreath:

    @pytest.mark.parametrize("line", ["Fly to Finch Farm Go", "Fly to Finch Farm, go", "Take us to Finch Farm. Let's go.",
                                      "Fly us to Finch Farm, take off"])
    def test_it_is_flown_at_once(self, cockpit, line):
        cockpit.say(line)
        assert len(cockpit.flights()) == 1 and "Finch Farm" in cockpit.flights()[0], (line, cockpit.flights())
        assert cockpit.held is None

    def test_a_place_heard_only_roughly_is_still_read_back(self, cockpit):
        cockpit.say("Fly to Finch Fam, go")             # not the name as it stands on the chart: read back first
        assert cockpit.flights() == []

    @pytest.mark.parametrize("line", ["Fly to Finch Farm, but don't go yet", "Can we fly to Finch Farm? Go on, tell me.",
                                      "Fly to Finch Farm"])
    def test_without_the_word_it_is_read_back(self, cockpit, line):
        cockpit.say(line)
        assert cockpit.flights() == [], (line, cockpit.flights())


class TestTheWordSaidWithSomethingElse:

    @pytest.mark.parametrize("line", ["Go Hey Nick, get out of the power armor.", "Go. Nick, you're with me.",
                                      "Okay, everyone hold on to something. Take off.",
                                      "Ready  And somebody close that door"])
    def test_it_is_still_the_word(self, cockpit, line):
        cockpit.say("Fly to Finch Farm")
        cockpit.say(line)
        assert len(cockpit.flights()) == 1, (line, cockpit.flights(), cockpit.events)

    @pytest.mark.parametrize("line", ["I don't think we should go. Hey Nick, what do you say?",
                                      "Nick, are you ready? Hey, wait for me.", "Hey Nick, get out of the power armor."])
    def test_a_line_that_does_not_give_it_flies_nothing(self, cockpit, line):
        cockpit.say("Fly to Finch Farm")
        cockpit.say(line)
        assert cockpit.flights() == [], (line, cockpit.flights())


class TestWhileARequestWaitsForTheWord:

    def test_the_pilot_is_told_he_has_not_taken_off(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Hey Nick, get out of the power armor.")
        told = " ".join(cockpit.events)
        assert "Finch Farm" in told and "has not taken off" in told, cockpit.events

    def test_not_once_it_is_flown(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Go")
        cockpit.say("Nice view from up here")
        assert not any("has not taken off" in e for e in cockpit.events), cockpit.events


class TestTheWordSaidAgain:

    def test_a_second_go_just_after_the_first_asks_nothing(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Ready")
        cockpit.say("Go")
        assert len(cockpit.flights()) == 1
        assert not any("no destination has been set" in e for e in cockpit.events), cockpit.events
        assert any("already" in e and "Finch Farm" in e for e in cockpit.events), cockpit.events

    def test_much_later_a_bare_go_asks_where_to_as_before(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Ready")
        cockpit.gm._GameStateManager__flown = (cockpit.gm._GameStateManager__flown[0],
                                                cockpit.gm._GameStateManager__flown[1] - 3600)
        cockpit.say("Go")
        assert any("no destination has been set" in e for e in cockpit.events), cockpit.events

    def test_asking_again_for_the_place_being_flown_to_is_not_read_back_again(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Ready")
        cockpit.say("We're already going to Finch Farm. That's the destination.")
        assert cockpit.held is None, cockpit.held
        assert len(cockpit.flights()) == 1
        assert any("already" in e and "Finch Farm" in e for e in cockpit.events), cockpit.events

    def test_another_place_is_a_new_request(self, cockpit):
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Ready")
        cockpit.say("Fly to Diamond City")
        assert cockpit.held is not None and cockpit.held.destination.name == "Diamond City"


class TestAnOrderInsideALongerLine:

    def _named(self, cockpit, name="Oakes"):
        cockpit.pilot.name = f"Pilot {name}"
        return cockpit

    def test_after_his_name_with_no_stop_written(self, cockpit):
        self._named(cockpit)
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("He's firing a gun ass by the looks of it Hey Oakes Exit Combat Take the vertibird back to Finch Farm")
        assert orders(cockpit) == ["mantella_fpv_cmd:stop_combat"], (cockpit.orders, cockpit.events)

    def test_and_the_place_named_after_it_is_held(self, cockpit):
        self._named(cockpit)
        cockpit.set_value(cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, True)
        cockpit.say("Hey Oakes Exit Combat Take the vertibird back to Finch Farm")
        assert cockpit.held is not None and cockpit.held.destination.name == "Finch Farm", cockpit.events

    @pytest.mark.parametrize("line", ["Oakes take the birdie bird to Finch Farm", "Oakes, take it back to Finch Farm",
                                      "Take the bird back to Finch Farm"])
    def test_the_aircraft_by_other_names(self, cockpit, line):
        self._named(cockpit)
        cockpit.say(line)
        assert cockpit.held is not None and cockpit.held.destination.name == "Finch Farm", (line, cockpit.events)

    def test_talk_about_a_fight_is_no_order(self, cockpit):
        self._named(cockpit)
        cockpit.say("Oakes was in combat over there and I saw him leave the fight with his tail on fire")
        assert orders(cockpit) == []


class TestThePilotAnswersAnOrder:
    """In game "Lift off" flew the aircraft, and the companions answered it - the pilot said nothing. An order
    that has gone to the aircraft is his to answer: he is told so, by name."""

    def _named(self, cockpit):
        cockpit.pilot.name = "Pilot Oakes"
        return cockpit

    def test_a_flight_flown_on_the_word(self, cockpit):
        self._named(cockpit)
        cockpit.say("Fly to Finch Farm")
        cockpit.say("Lift off")
        assert any("Pilot Oakes" in e and "answers this" in e for e in cockpit.events), cockpit.events

    def test_an_order_sent_at_once(self, cockpit):
        self._named(cockpit)
        cockpit.say("Oakes, circle us")
        assert orders(cockpit) == ["mantella_fpv_cmd:orbit"]
        assert any("Pilot Oakes" in e and "answers this" in e for e in cockpit.events), cockpit.events

    def test_not_for_a_request_still_waiting_for_the_word(self, cockpit):
        self._named(cockpit)
        cockpit.say("Fly to Finch Farm")
        assert not any("answers this" in e for e in cockpit.events), cockpit.events
