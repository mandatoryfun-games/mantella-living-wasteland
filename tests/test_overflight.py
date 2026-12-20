"""A remembered place below: once per flight, someone aboard who has been to a place the vertibird passes over
says one line about it, from their own past words (src/overflight.py). Driven through the game manager's real
context update with the polls the game sends in flight."""
import pytest

from src.http.communication_constants import communication_constants as cc
from tests.test_flight_from_the_players_line import Cockpit, scripted_game_manager  # noqa: F401  (fixture)
from tests.test_conversation_flows import _dump


@pytest.fixture
def cockpit(scripted_game_manager, example_start_conversation_request, example_continue_conversation_request,
            monkeypatch):
    c = Cockpit(scripted_game_manager, _dump(example_start_conversation_request),
                _dump(example_continue_conversation_request), monkeypatch)
    db = c.gm._GameStateManager__game.conversation_db
    world = c.talk.context.world_id
    old = db.start_conversation(world)
    db.end_conversation(old, game_days=700.0)
    db.save_message(old, world, c.pilot.name, "000ABC", "assistant",
                    "Abernathy Farm lost half its crop to the bloatflies last spring.", created_at=1000.0)
    return c


def poll(c, location, airborne=True, destination="Spectacle Island"):
    c.gm._GameStateManager__update_context({
        cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION,
        cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: location, cc.KEY_CONTEXT_CUSTOMVALUES: {
            cc.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB: True,
            cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: airborne,
            cc.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION: destination}}})


def wanted(c):
    turn = c.talk._Conversation__npc_turn_now
    c.talk._Conversation__npc_turn_now = None
    return turn[0] if turn else ""


def fly(c, *places):
    for place in places:
        for _ in range(4):                      # the aboard flag is debounced over a few polls
            poll(c, place)


class TestAPlaceBelowWithHistory:

    def test_the_pilot_remembers_it_once(self, cockpit):
        fly(cockpit, "Sanctuary Hills", "Abernathy Farm")
        line = wanted(cockpit)
        assert "passing over Abernathy Farm" in line and "bloatflies" in line, line

    def test_one_line_per_flight(self, cockpit):
        fly(cockpit, "Sanctuary Hills", "Abernathy Farm")
        wanted(cockpit)
        fly(cockpit, "Red Rocket", "Abernathy Farm")
        assert wanted(cockpit) == ""

    def test_a_new_flight_may_have_its_own(self, cockpit):
        fly(cockpit, "Sanctuary Hills", "Abernathy Farm")
        wanted(cockpit)
        for _ in range(4):
            poll(cockpit, "Spectacle Island", airborne=False)   # landed
        fly(cockpit, "Spectacle Island", "Abernathy Farm")
        assert "Abernathy Farm" in wanted(cockpit)

    def test_nothing_where_nobody_has_been(self, cockpit):
        fly(cockpit, "Sanctuary Hills", "Starlight Drive In")
        assert wanted(cockpit) == ""

    def test_not_the_take_off_place_or_the_destination(self, cockpit):
        fly(cockpit, "Abernathy Farm")                          # took off there
        assert wanted(cockpit) == ""
        for _ in range(4):
            poll(cockpit, "Abernathy Farm", airborne=False)
        fly(cockpit, "Sanctuary Hills")
        for _ in range(4):
            poll(cockpit, "Abernathy Farm", destination="Abernathy Farm")   # arriving: the landing says so
        assert wanted(cockpit) == ""

    def test_a_line_talked_over_leaves_the_next_place_its_turn(self, cockpit):
        # the pilot's line was written, the player spoke 0.04 s later, the reply was dropped unheard - and the
        # flight's one line was spent
        db = cockpit.gm._GameStateManager__game.conversation_db
        world = cockpit.talk.context.world_id
        old = db.start_conversation(world)
        db.end_conversation(old, game_days=705.0)
        db.save_message(old, world, cockpit.pilot.name, "000ABC", "assistant",
                        "Finch Farm still owes us for the water pump.", created_at=2000.0)
        fly(cockpit, "Sanctuary Hills", "Abernathy Farm")
        first = wanted(cockpit)
        cockpit.talk._Conversation__turn_now_outcome[first] = "lost"
        fly(cockpit, "Finch Farm")
        assert "passing over Finch Farm" in wanted(cockpit)

    def test_a_line_heard_is_the_flights_one(self, cockpit):
        db = cockpit.gm._GameStateManager__game.conversation_db
        world = cockpit.talk.context.world_id
        old = db.start_conversation(world)
        db.end_conversation(old, game_days=705.0)
        db.save_message(old, world, cockpit.pilot.name, "000ABC", "assistant",
                        "Finch Farm still owes us for the water pump.", created_at=2000.0)
        fly(cockpit, "Sanctuary Hills", "Abernathy Farm")
        first = wanted(cockpit)
        cockpit.talk._Conversation__turn_now_outcome[first] = "heard"
        fly(cockpit, "Finch Farm")
        assert wanted(cockpit) == ""
