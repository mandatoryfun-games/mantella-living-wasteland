"""The person called answers: they speak first, the moment the ring ends.

The operator said "Connecting." and the line went silent until the player spoke - on every call. The ring was only
looked at when a request came from the game, and after "Connecting." the game hands the turn to the player and asks
for nothing more until they say something: the ring's few seconds ran out unseen, and the person called picked up
on the player's "Hello?". The request after "Connecting." now waits for the ring to end and is answered by them.
"""
import time

import pytest

from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc
from tests.test_conversation_flows import _dump, game_manager, stub_tts, test_chat_manager, test_config  # noqa: F401,E501
from tests.test_game_manager import setup_conversation


@pytest.fixture
def ringing(game_manager: GameStateManager, example_start_conversation_request, example_continue_conversation_request,
            llm_client, monkeypatch):
    # the model scripted: a test that waited on the real one failed whenever it was slow to answer
    async def streaming_call(*args, **kwargs):
        yield ("content", "Yeah, I'm here.")
    monkeypatch.setattr(llm_client, "streaming_call", streaming_call)
    monkeypatch.setattr(llm_client, "request_call", lambda *a, **k: "Yeah, I'm here.")
    setup_conversation(game_manager, _dump(example_start_conversation_request),
                       _dump(example_continue_conversation_request))
    gm = game_manager
    gm._GameStateManager__radio_call_active = True
    gm._GameStateManager__radio_operator = object()
    gm._GameStateManager__radio_greeted = True             # the switchboard has answered and been given a name
    gm._GameStateManager__radio_ringing = {"name": "Cait", "voice": "cait"}
    applied = []
    monkeypatch.setattr(gm, "_apply_dial", lambda persona, queue_callee=True: applied.append(persona["name"]),
                        raising=False)
    monkeypatch.setattr(gm, "_relocate", lambda persona, state: persona, raising=False)
    monkeypatch.setattr(gm, "_radio_channel_opens", lambda: None, raising=False)
    connected = []
    talk = gm._GameStateManager__talk
    real_connect = talk.connect_dialled_contact
    monkeypatch.setattr(talk, "connect_dialled_contact", lambda: (connected.append(time.time()), real_connect())[1])
    return gm, applied, connected


def _after_connecting() -> dict:
    """The game's request once "Connecting." has played: no report on the person called (a request without a full
    rebuild carries none)."""
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION,
            cc.KEY_CONTINUECONVERSATION_TOPICINFOFILE: 1}


class TestThePilotAnswersFromTheAir:
    """Called while she patrolled, her first answer was "I'm at The Slog, just hanging around": the call's prompt had
    her where the game placed her and nothing of her aircraft - that came only with a request after the connection."""

    def test_her_first_answer_knows_she_flies(self, ringing):
        gm, applied, connected = ringing
        up = {cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True, cc.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: True,
              cc.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE: 2, cc.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB: False,
              cc.KEY_CONTEXT_IS_FLYING: False, cc.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION: "",
              cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:Pilot Hayes|at:The Slog|ws:Commonwealth|km:0.4"}
        gm._GameStateManager__update_context({
            cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION,
            cc.KEY_CONTEXT: {cc.KEY_CONTEXT_LOCATION: "The Slog", cc.KEY_CONTEXT_TIME: 21,
                             cc.KEY_CONTEXT_CUSTOMVALUES: dict(up), cc.KEY_CONTEXT_INGAMEEVENTS: []}})
        gm._GameStateManager__radio_ringing = {"name": "Pilot Hayes", "voice": "rand_f18", "is_pilot": True}
        gm._GameStateManager__radio_dial_target = {"name": "Pilot Hayes", "voice": "rand_f18", "is_pilot": True}
        gm._GameStateManager__radio_ring_started = time.time() - gm.RING_TIMEOUT_SECONDS
        prompts = []
        talk = gm._GameStateManager__talk
        monkey_connect = talk.connect_dialled_contact
        talk.connect_dialled_contact = lambda: (prompts.append(talk.context.get_game_context()), monkey_connect())[1]
        gm.continue_conversation(_after_connecting())
        assert prompts, "the ring was never answered"
        first = prompts[0].lower()
        assert "in the air" in first, first[:900]
        assert "you are at the slog." not in first


class TestTheRingEndsOnItsOwn:

    def test_the_request_after_connecting_is_answered_by_them(self, ringing):
        gm, applied, connected = ringing
        gm._GameStateManager__radio_ring_started = time.time() - (gm.RING_TIMEOUT_SECONDS - 1.0)
        began = time.time()
        reply = gm.continue_conversation(_after_connecting())
        assert applied == ["Cait"] and connected, "the ring was never answered"
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_NPCTALK, reply[cc.KEY_REPLYTYPE]
        assert connected[0] - began < 3.0                     # at the end of the ring, not later

    def test_the_games_report_ends_it_at_once(self, ringing):
        gm, applied, connected = ringing
        gm._GameStateManager__radio_ring_started = time.time()
        request = _after_connecting()
        request[cc.KEY_CONTEXT] = {cc.KEY_CONTEXT_CUSTOMVALUES: {
            cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True,
            cc.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE: "name:Cait|at:Sanctuary|ws:Commonwealth|km:3.1"}}
        began = time.time()
        gm.continue_conversation(request)
        assert applied == ["Cait"] and connected[0] - began < 1.0

    def test_no_ring_no_wait(self, ringing):
        gm, applied, connected = ringing
        gm._GameStateManager__radio_ringing = None
        began = time.time()
        gm.continue_conversation(_after_connecting())
        assert time.time() - began < 2.0 and not applied
