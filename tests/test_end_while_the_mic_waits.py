"""The game ends a conversation while its microphone request is still open on the server.

The game's connection carries one request at a time, so its end request waited behind the open one: the mic
stayed open and the conversation alive until the player's silence ran out (24 s in the session that showed it).
The game now also says so on a second connection, with the conversation's number. And every reply carries that
number back, so a reply read after its conversation closed is not taken for the next one's.
"""
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.http.communication_constants import communication_constants as cc
from tests.test_mic_turns import _player_input, mic          # noqa: F401  (the fixture)


class TestTheGameEndsItFromTheOtherConnection:

    def _waiting_on_the_mic(self, gm, stt):
        replies = []
        waiting = threading.Thread(target=lambda: replies.append(gm.player_input(_player_input())), daemon=True)
        waiting.start()
        assert stt.waiting.wait(5), "the mic was never opened"
        return waiting, replies

    def test_the_open_request_comes_back_at_once_and_nothing_is_said(self, mic):
        gm, stt, model, cont = mic
        gm._conv_serial = 7
        asked = len(model.heard)
        waiting, replies = self._waiting_on_the_mic(gm, stt)
        began = time.time()
        assert gm.release_conversation({cc.KEY_CONV_SERIAL: 7}) is True
        waiting.join(5)
        assert not waiting.is_alive() and time.time() - began < 3
        assert gm._GameStateManager__talk is None and not stt.is_listening
        assert len(model.heard) == asked, "a reply was generated for a conversation that had ended"
        assert gm.end_conversation({})[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_ENDCONVERSATION

    def test_the_number_is_gone_with_the_conversation(self, mic):
        gm, stt, model, cont = mic
        gm._conv_serial = 7
        gm.end_conversation({})
        assert gm._conv_serial is None and gm.release_conversation({cc.KEY_CONV_SERIAL: 7}) is False

    def test_another_conversations_number_ends_nothing(self, mic):
        gm, stt, model, cont = mic
        gm._conv_serial = 7
        assert gm.release_conversation({cc.KEY_CONV_SERIAL: 6}) is False
        assert gm.release_conversation({}) is False
        assert gm._GameStateManager__talk is not None


class TestRepliesCarryTheirConversationsNumber:

    @pytest.fixture
    def client(self, default_mantella_route):
        app = FastAPI()
        default_mantella_route.add_route_to_server(app)
        return TestClient(app)

    def test_a_singer_message_is_not_taken_for_an_end(self, client):
        """Both spellings of the singer route are the singer route: the second-connection end was added
        between them and took one of them over."""
        body = {"event": "roster", "ref_id": 0, "ref_ids": []}
        assert client.post("/Singer", json=body).json() == client.post("/singer", json=body).json()

    def test_an_error_reply_carries_it_too(self, client):
        reply = client.post("/mantella", json={cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION,
                                               cc.KEY_CONV_SERIAL: 41}).json()
        assert reply[cc.KEY_CONV_SERIAL] == 41

    def test_a_request_without_one_gets_none(self, client):
        reply = client.post("/mantella", json={cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_CONTINUECONVERSATION}).json()
        assert cc.KEY_CONV_SERIAL not in reply
