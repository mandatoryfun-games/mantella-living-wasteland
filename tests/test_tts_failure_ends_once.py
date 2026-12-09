"""A voice that fails ends the conversation once: one end, one summary per NPC.

The failed line ends the conversation on the server, the error goes to the game, and the game then sends
its own end request. Both ended it, and every NPC was summarised twice.
"""
import time

import src.game_manager as gm_module
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc
from src.output_manager import ChatManager
from tests.test_conversation_flows import StubTTS, _dump, _make_end_request, _make_player_input
from tests.test_flight_from_the_players_line import ScriptedReplies


class _FailsOnCue(StubTTS):
    fail = False

    def tts_synthesize(self, voiceline, final_voiceline_file, synth_options):
        if self.fail:
            raise RuntimeError("voice server gone")
        return super().tts_synthesize(voiceline, final_voiceline_file, synth_options)


def test_one_summary_each(skyrim, default_config, english_language_info, llm_client, monkeypatch,
                          example_start_conversation_request, example_continue_conversation_request):
    default_config.advanced_actions_enabled = False
    scripted = ScriptedReplies("Fine by me.")
    monkeypatch.setattr(llm_client, "streaming_call", scripted.streaming_call)
    monkeypatch.setattr(llm_client, "request_call", scripted.request_call)
    monkeypatch.setattr("src.utils.play_error_sound", lambda *a, **k: None)
    tts = _FailsOnCue(default_config)
    gm = GameStateManager(skyrim, ChatManager(default_config, tts, llm_client), default_config,
                          english_language_info, llm_client, "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    saves = []
    rememberer = gm._GameStateManager__rememberer
    monkeypatch.setattr(rememberer, "save_conversation_state", lambda *a, **k: saves.append(a))
    cont = _dump(example_continue_conversation_request)
    gm.start_conversation(_dump(example_start_conversation_request))
    for _ in range(200):
        if gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_PLAYERTALK:
            break
    tts.fail = True
    gm.player_input(_make_player_input("Ready to go?"))
    replies = [gm.continue_conversation(cont)[cc.KEY_REPLYTYPE] for _ in range(20)]
    assert "error" in replies, replies
    gm.end_conversation(_make_end_request())                 # the game's own end, after the error
    time.sleep(0.5)                                          # the saves run in the background
    assert len(saves) == 1, saves
