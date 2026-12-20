"""A "look at this" in the voice flow goes out blind, because the game's
input request is answered with the first NPC line and the capture request
can only ride on the next reply (the NPC asks what it is, the capture lands
seconds later, and the description would only come after the player asked
again). The pieces that let the NPC take the look
on its own once the capture lands."""
import os
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np


def _manager(tmp_path: Path, use_game: bool):
    from src.image.image_manager import ImageManager
    m = object.__new__(ImageManager)
    m._ImageManager__use_game_screenshots = use_game
    m._ImageManager__game_image_file_path = str(tmp_path / "Mantella_Vision.png")
    return m


def test_the_capture_is_ready_only_when_the_file_is_there(tmp_path):
    m = _manager(tmp_path, use_game=True)
    assert m.has_game_capture() is False
    (tmp_path / "Mantella_Vision.png").write_bytes(b"png")
    assert m.has_game_capture() is True


def test_window_capture_never_reports_a_pending_file(tmp_path):
    m = _manager(tmp_path, use_game=False)
    (tmp_path / "Mantella_Vision.png").write_bytes(b"png")
    assert m.has_game_capture() is False


def test_the_client_reports_a_look_only_while_it_can_be_taken():
    from src.llm.client_base import ClientBase
    c = object.__new__(ClientBase)
    c._enable_vision_next_call = True
    c._suppress_vision = False
    c._image_client = MagicMock()
    c._image_client.capture_ready.return_value = True
    assert c.vision_wanted and c.vision_capture_ready()
    c._suppress_vision = True                    # on a radio call
    assert not c.vision_wanted
    c._suppress_vision = False
    c._image_client.capture_ready.return_value = False
    assert c.vision_wanted and not c.vision_capture_ready()
    c._image_client = None
    assert not c.vision_capture_ready()


def test_the_image_client_passes_readiness_through():
    from src.llm.image_client import ImageClient
    ic = object.__new__(ImageClient)
    manager = MagicMock()
    manager.has_game_capture.return_value = True
    ic._ImageClient__image_manager = manager
    assert ic.capture_ready() is True
    manager.has_game_capture.return_value = False
    assert ic.capture_ready() is False


def test_the_follow_up_nudge_is_a_user_turn_that_does_not_narrate():
    from src.conversation.conversation import Conversation
    text = Conversation.VISION_FOLLOWUP_TEXT
    assert text.startswith("[") and text.endswith("]")
    assert "attached now" in text and "Do not narrate" in text


def test_player_input_replies_carry_the_capture_request():
    """The reply to the game's input request is the earliest the capture
    request can travel; the wrapper flags it there too."""
    from src.game_manager import GameStateManager
    gm = object.__new__(GameStateManager)
    gm._player_input_inner = lambda input_json: {"mantella_reply_type": "mantella_npc_talk"}
    calls = []
    gm._flag_vision_capture = lambda reply: calls.append(reply)
    reply = gm.player_input({})
    assert reply["mantella_reply_type"] == "mantella_npc_talk"
    assert calls == [reply]



class TestTheCaptureRequestSurvivesTheLoop:
    """When the player's turn is taken inside continue_conversation, its TTS
    branch discards the reply player_input built - and with it the capture
    request. The look must not pend and be dropped with no request ever
    reaching the game."""

    def test_the_discarded_reply_hands_its_flag_back(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager.continue_conversation)
        i = src.index("reply = self.player_input(")
        block = src[i:i + 2400]
        assert "reply.get(comm_consts.KEY_VISION_CAPTURE)" in block
        assert "self._vision_capture_requested = False" in block
        assert "continue" in block


class TestTheLookIsForTheNpc:

    def test_first_person_looking_is_not_a_request(self):
        from src.conversation.conversation import is_vision_request
        for text in ("Let me have a look", "I'll take a look", "Lemme have a look around",
                     "I'm going to check it out", "I want to look at this"):
            assert not is_vision_request(text), text

    def test_asking_the_npc_still_is(self):
        from src.conversation.conversation import is_vision_request
        for text in ("Have a look at this", "Take a look", "Cait, check it out", "What do you see?"):
            assert is_vision_request(text), text



class TestPhrasesSaidInGame:

    def test_the_missed_ones_now_count(self):
        # phrasings that once got a model-initiated look instead of a
        # server-flagged one, or nothing at all
        from src.conversation.conversation import is_vision_request
        for text in ("Look at these.", "look at those two", "What are you seeing?"):
            assert is_vision_request(text), text

    def test_past_tense_and_idiom_still_do_not(self):
        from src.conversation.conversation import is_vision_request
        for text in ("Did you see?", "We'll see about that", "Let's see what he had", "I see. He landed on the roof."):
            assert not is_vision_request(text), text


def _conversation_waiting_for(client, wait=0.6):
    from types import SimpleNamespace
    from src.conversation.conversation import Conversation
    c = object.__new__(Conversation)
    c._Conversation__llm_client = client
    c._Conversation__context = SimpleNamespace(config=SimpleNamespace(vision_enabled=True))
    c.VISION_CAPTURE_WAIT_SECONDS = wait
    return c


def test_a_capture_that_lands_late_still_gets_its_look():
    """Short replies can finish before the game's capture lands: the floor waits for it."""
    import threading, time
    client = MagicMock()
    client.vision_wanted = True
    landed = threading.Event()
    client.vision_capture_ready.side_effect = lambda: landed.is_set()
    c = _conversation_waiting_for(client, wait=3.0)
    threading.Timer(0.3, landed.set).start()
    t0 = time.monotonic()
    assert c._Conversation__wait_for_pending_capture() is True
    assert time.monotonic() - t0 < 2.0


def test_a_capture_that_never_lands_hands_the_floor_back():
    import time
    client = MagicMock()
    client.vision_wanted = True
    client.vision_capture_ready.return_value = False
    c = _conversation_waiting_for(client, wait=0.6)
    t0 = time.monotonic()
    assert c._Conversation__wait_for_pending_capture() is False
    assert 0.5 <= time.monotonic() - t0 < 2.0


def test_no_look_asked_for_means_no_wait():
    import time
    client = MagicMock()
    client.vision_wanted = False
    c = _conversation_waiting_for(client, wait=5.0)
    t0 = time.monotonic()
    assert c._Conversation__wait_for_pending_capture() is False
    assert time.monotonic() - t0 < 0.2
