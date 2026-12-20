"""An empty mic request that lands right after a transcript was handed
back must not swallow the transcript.

A player's question was transcribed and returned to the game as a TTS
reply. 100 ms later the game sent a player_input with EMPTY text (the mic
loop re-arming), and 4 s after that the same text back as a player_input.
The empty one had entered listening and held the in-progress guard, so the
text one was "already in progress, skipping" - and the question sat
unanswered for tens of seconds.

Rule: while a returned transcript is still owed back by the game (a few
seconds), an empty player_input is answered with a no-op instead of
opening the mic.
"""
import inspect
import time
from unittest.mock import MagicMock

from src.game_manager import GameStateManager, TRANSCRIPT_ECHO_WINDOW_SECONDS
from src.http.communication_constants import communication_constants as cc


def _arm(gm: GameStateManager, seconds_ago: float):
    gm._GameStateManager__talk = MagicMock()
    gm._GameStateManager__last_tts_text = "How far is Sanctuary Hills from here?"
    gm._GameStateManager__transcript_returned_at = time.time() - seconds_ago


class TestTheEmptyRequestIsIgnoredWhileTheTranscriptIsOwed:

    def test_empty_request_inside_the_window_is_a_no_op(self, default_game_manager: GameStateManager):
        _arm(default_game_manager, seconds_ago=0.1)
        reply = default_game_manager.player_input({cc.KEY_REQUESTTYPE_PLAYERINPUT: ""})
        assert reply[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_NPCTALK
        assert default_game_manager._player_input_in_progress is False
        default_game_manager._GameStateManager__talk.process_player_input.assert_not_called()

    def test_outside_the_window_the_mic_path_is_untouched(self, default_game_manager: GameStateManager):
        _arm(default_game_manager, seconds_ago=TRANSCRIPT_ECHO_WINDOW_SECONDS + 1)
        talk = default_game_manager._GameStateManager__talk
        talk.process_player_input.return_value = ("", False, None)
        default_game_manager.player_input({cc.KEY_REQUESTTYPE_PLAYERINPUT: ""})
        talk.process_player_input.assert_called()

    def test_the_window_is_short(self):
        assert 1.0 <= TRANSCRIPT_ECHO_WINDOW_SECONDS <= 6.0

    def test_the_stamp_is_set_where_the_transcript_is_returned(self):
        src = inspect.getsource(GameStateManager)
        i = src.index("KEY_TRANSCRIBE: updated_player_text")
        assert "__transcript_returned_at = time.time()" in src[i - 600:i]
