"""BDD-style conversation flow tests.

Tests the full conversation lifecycle through the GameStateManager public API,
validating the same sequences that broke in production (deadlocks, stale threads,
empty responses, stale conversation references).

These tests hit a real LLM (DeepSeek via OpenRouter) — no mocking of internals.
"""
import os
import wave
import struct
import pytest
import jsonschema
from src.game_manager import GameStateManager
from src.output_manager import ChatManager
from src.config.config_loader import ConfigLoader
from src.llm.llm_client import LLMClient
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions
from src.http import models
from src.http.communication_constants import communication_constants as comm_consts
from tests.test_game_manager import setup_conversation, advance_to_player_turn


# ---------------------------------------------------------------------------
# Stub TTS (no external process needed)
# ---------------------------------------------------------------------------

class StubTTS(TTSable):
    """Minimal TTS that writes a silent WAV file instead of calling an external service."""

    def __init__(self, config: ConfigLoader):
        super().__init__(config)

    def change_voice(self, voice, in_game_voice=None, csv_in_game_voice=None,
                     advanced_voice_model=None, voice_accent=None, voice_gender=None,
                     voice_race=None, voice_language=None):
        self._last_voice = voice

    def tts_synthesize(self, voiceline: str, final_voiceline_file: str, synth_options: SynthesizationOptions):
        # Write a minimal valid WAV (0.1s silence, 16kHz mono 16-bit)
        n_frames = 1600
        with wave.open(final_voiceline_file, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(struct.pack(f"<{n_frames}h", *([0] * n_frames)))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def test_config(default_config: ConfigLoader) -> ConfigLoader:
    """Override LLM to use DeepSeek (cheaper) and disable advanced actions."""
    default_config.llm = "deepseek/deepseek-chat"
    default_config.advanced_actions_enabled = False
    return default_config


@pytest.fixture
def stub_tts(test_config: ConfigLoader) -> StubTTS:
    return StubTTS(test_config)


@pytest.fixture
def test_chat_manager(test_config: ConfigLoader, stub_tts: StubTTS, llm_client: LLMClient) -> ChatManager:
    """ChatManager using StubTTS so no external TTS process is required."""
    return ChatManager(test_config, stub_tts, llm_client)


@pytest.fixture
def game_manager(skyrim, test_chat_manager, test_config, english_language_info, llm_client) -> GameStateManager:
    """GameStateManager wired to use DeepSeek + StubTTS.

    Torn down properly: none of these tests ended their conversation, so a
    generation thread could outlive the test and its event loop - the
    occasional full-suite-only "cannot schedule new futures after shutdown"
    failure in this file. The conversation is stopped and
    given a moment to wind down before the loop goes away.
    """
    gm = GameStateManager(skyrim, test_chat_manager, test_config, english_language_info, llm_client, "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
    yield gm
    talk = getattr(gm, "_GameStateManager__talk", None)
    if talk is not None:
        try:
            talk._Conversation__stop_generation()
        except Exception:
            pass
        import time as _time
        deadline = _time.time() + 2.0
        thread = getattr(talk, "_Conversation__generation_thread", None)
        while thread is not None and thread.is_alive() and _time.time() < deadline:
            _time.sleep(0.05)


@pytest.fixture
def another_npc_actor() -> models.Actor:
    """Lydia-like actor matching another_example_skyrim_npc_character in conftest."""
    return models.Actor(
        **{
            comm_consts.KEY_ACTOR_BASEID: 1,
            comm_consts.KEY_ACTOR_CUSTOMVALUES: None,
            comm_consts.KEY_ACTOR_GENDER: 1,
            comm_consts.KEY_ACTOR_ISENEMY: False,
            comm_consts.KEY_ACTOR_ISINCOMBAT: False,
            comm_consts.KEY_ACTOR_ISPLAYER: False,
            comm_consts.KEY_ACTOR_NAME: "Lydia",
            comm_consts.KEY_ACTOR_RACE: "Nord",
            comm_consts.KEY_ACTOR_REFID: 1,
            comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0,
            comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <FemaleEvenToned (00013AE3)>]",
            comm_consts.KEY_ACTOR_EQUIPMENT: {
                "body": "Iron Armor",
                "feet": "Iron Boots",
                "hands": "Iron Gauntlets",
                "head": "Iron Helmet",
                "righthand": "Iron Sword",
            },
        }
    )


@pytest.fixture
def multi_npc_start_request(
    example_player_actor: models.Actor,
    example_npc_actor: models.Actor,
    another_npc_actor: models.Actor,
) -> models.StartConversationRequest:
    """Start conversation request with 2 NPCs (Guard + Lydia)."""
    return models.StartConversationRequest(
        **{
            comm_consts.KEY_ACTORS: [
                example_player_actor,
                example_npc_actor,
                another_npc_actor,
            ],
            comm_consts.KEY_CONTEXT: {
                comm_consts.KEY_CONTEXT_INGAMEEVENTS: [],
                comm_consts.KEY_CONTEXT_LOCATION: "Skyrim",
                comm_consts.KEY_CONTEXT_TIME: 12,
            },
            comm_consts.KEY_INPUTTYPE: comm_consts.KEY_INPUTTYPE_TEXT,
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_STARTCONVERSATION,
            comm_consts.KEY_STARTCONVERSATION_WORLDID: "TestMulti",
        }
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dump(request) -> dict:
    """Serialize a Pydantic request model to a dict suitable for GameStateManager."""
    return request.model_dump(by_alias=True, exclude_none=True)


def _make_player_input(text: str) -> dict:
    """Build a player_input dict for the given text."""
    return _dump(models.PlayerInputRequest(
        **{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
            comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: text,
        }
    ))


def _make_end_request() -> dict:
    """Build an end_conversation dict."""
    return _dump(models.EndConversationRequest(
        **{comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_ENDCONVERSATION}
    ))


def _collect_npc_responses(game_manager: GameStateManager, continue_request: dict, max_sentences: int = 20) -> list[dict]:
    """Continue conversation and collect all NPC sentences until PLAYERTALK or end.

    Returns list of NPCTALK response dicts. Stops when PLAYERTALK or
    ENDCONVERSATION is received (those are not included in the returned list).
    """
    responses = []
    for _ in range(max_sentences):
        response = game_manager.continue_conversation(continue_request)
        rtype = response[comm_consts.KEY_REPLYTYPE]
        if rtype == comm_consts.KEY_REPLYTYPE_NPCTALK:
            responses.append(response)
        elif rtype in (comm_consts.KEY_REPLYTYPE_PLAYERTALK, comm_consts.KEY_REPLYTYPE_ENDCONVERSATION):
            break
        # ACTION replies — collect but keep going
        elif rtype == comm_consts.KEY_REPLYTYPE_NPCACTION:
            responses.append(response)
    return responses


def _find_end_action(responses: list[dict]) -> bool:
    """Check if any response in the list contains ACTION_ENDCONVERSATION."""
    for r in responses:
        npc_talk = r.get(comm_consts.KEY_REPLYTYPE_NPCTALK)
        if npc_talk and comm_consts.KEY_ACTOR_ACTIONS in npc_talk:
            for action in npc_talk[comm_consts.KEY_ACTOR_ACTIONS]:
                # Actions are flat strings since the F4SE_HTTP flattening fix;
                # accept the old dict form too.
                if isinstance(action, dict):
                    action = action.get("identifier")
                if action == comm_consts.ACTION_ENDCONVERSATION:
                    return True
    return False


# ===========================================================================
# Flow 1: Single NPC Conversation
# ===========================================================================

class TestSingleNpcConversation:
    def test_player_can_start_conversation_with_one_npc(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        # Start conversation
        response = game_manager.start_conversation(start_req)
        jsonschema.validate(response, models.StartConversationResponse.model_json_schema())

        # Advance to player turn — NPC must greet
        advance_to_player_turn(game_manager, cont_req)

    def test_player_can_talk_to_npc_and_get_response(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # Player speaks
        game_manager.player_input(_make_player_input("Hello, how are you today?"))

        # NPC response arrives via continue_conversation
        npc_responses = _collect_npc_responses(game_manager, cont_req)
        assert len(npc_responses) > 0, "Expected at least one NPC response"
        first = npc_responses[0]
        npc_talk = first.get(comm_consts.KEY_REPLYTYPE_NPCTALK)
        assert npc_talk is not None
        assert len(npc_talk[comm_consts.KEY_ACTOR_LINETOSPEAK]) > 0

    def test_player_can_have_multiple_exchanges_with_npc(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # First exchange
        game_manager.player_input(_make_player_input("What do you think about the weather?"))
        advance_to_player_turn(game_manager, cont_req)

        # Second exchange
        game_manager.player_input(_make_player_input("Tell me about this area."))
        npc_responses = _collect_npc_responses(game_manager, cont_req)
        assert len(npc_responses) > 0, "Expected at least one NPC response in second exchange"
        npc_talk = npc_responses[0].get(comm_consts.KEY_REPLYTYPE_NPCTALK)
        assert npc_talk is not None
        assert len(npc_talk[comm_consts.KEY_ACTOR_LINETOSPEAK]) > 0


# ===========================================================================
# Flow 2: Goodbye and End Conversation
# ===========================================================================

class TestGoodbyeAndEndConversation:
    def test_player_can_end_conversation_by_saying_goodbye(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # Say goodbye
        response = game_manager.player_input(_make_player_input("Goodbye."))
        assert response[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_NPCTALK

        # Collect remaining NPC responses — one of them should contain ACTION_ENDCONVERSATION
        all_responses = [response]
        all_responses.extend(_collect_npc_responses(game_manager, cont_req))

        assert _find_end_action(all_responses), (
            "Expected ACTION_ENDCONVERSATION in goodbye response but none found"
        )

    def test_goodbye_by_name_one_on_one_ends_it(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """"Goodbye Piper" to Piper alone: the conversation ends (it used to dismiss her and leave a
        conversation with nobody in it)."""
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)
        setup_conversation(game_manager, start_req, cont_req)
        talk = game_manager._GameStateManager__talk
        npc = next(c for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character)
        response = game_manager.player_input(_make_player_input(f"Goodbye {npc.name}."))
        all_responses = [response] + _collect_npc_responses(game_manager, cont_req)
        assert _find_end_action(all_responses), all_responses
        removed = [r for r in all_responses
                   if comm_consts.ACTION_REMOVECHARACTER in str(r.get(comm_consts.KEY_REPLYTYPE_NPCTALK, ""))]
        assert not removed, removed

    def test_the_end_told_to_the_game_closes_the_conversation_here_too(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """Told "ended" in a reply, the game only cleans up its side and sends no end of its own. When the goodbye
        line went to someone the game had already dropped, the line - and the end action riding on it - was never
        played: the server kept the conversation, and the open mic stayed shut until a stale clean-up a minute
        later. The reply that tells the game the conversation is over closes it here as well."""
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)
        setup_conversation(game_manager, start_req, cont_req)
        game_manager.player_input(_make_player_input("Goodbye."))
        end_reply = None
        for _ in range(20):
            reply = game_manager.continue_conversation(cont_req)
            if reply[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_ENDCONVERSATION:
                end_reply = reply
                break
        assert end_reply is not None, "the game was never told the conversation is over"
        # no end request from the game: the server closed it itself
        assert game_manager._GameStateManager__talk is None
        assert not game_manager.idle_mic._in_conversation()
        # and the game's own end, should it come after all, is harmless
        assert game_manager.end_conversation(_make_end_request())[comm_consts.KEY_REPLYTYPE] == \
            comm_consts.KEY_REPLYTYPE_ENDCONVERSATION

    def test_a_save_loaded_mid_conversation_closes_it_here_too(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """A save loaded (or the game restarted) while a conversation runs: the game comes back with none and sends
        no end. The server kept its own, so everything said went to a conversation nobody read and the open mic
        never listened again - a stale clean-up only comes with the next start, and with the open mic no start
        comes while the server holds one. The load check every load sends closes it here."""
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)
        setup_conversation(game_manager, start_req, cont_req)
        assert game_manager._GameStateManager__talk is not None
        game_manager.load_check({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_LOADCHECK,
                                 "mantella_game_days": 2.36})
        assert game_manager._GameStateManager__talk is None
        assert not game_manager.idle_mic._in_conversation()
        # the game's own end, should one still come, is harmless
        assert game_manager.end_conversation(_make_end_request())[comm_consts.KEY_REPLYTYPE] == \
            comm_consts.KEY_REPLYTYPE_ENDCONVERSATION

    def test_a_load_check_with_no_conversation_changes_nothing(self, game_manager: GameStateManager):
        """The first load after the server starts: nothing to close, and the check answers as before."""
        reply = game_manager.load_check({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_LOADCHECK,
                                         "mantella_game_days": 2.36})
        assert reply[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_LOADCHECK
        assert game_manager._GameStateManager__talk is None

    def test_conversation_is_properly_ended_after_goodbye(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # Goodbye flow
        response = game_manager.player_input(_make_player_input("Goodbye."))
        _collect_npc_responses(game_manager, cont_req)

        # End conversation
        end_response = game_manager.end_conversation(_make_end_request())
        assert end_response[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_ENDCONVERSATION

    def test_player_can_start_new_conversation_after_ending_previous(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """Regression test: starting a new conversation after ending the previous one
        must not deadlock or reuse stale conversation state."""
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        # First conversation
        setup_conversation(game_manager, start_req, cont_req)
        game_manager.player_input(_make_player_input("Goodbye."))
        _collect_npc_responses(game_manager, cont_req)
        game_manager.end_conversation(_make_end_request())

        # Second conversation — must work without stale state
        response = game_manager.start_conversation(start_req)
        jsonschema.validate(response, models.StartConversationResponse.model_json_schema())
        advance_to_player_turn(game_manager, cont_req)


# ===========================================================================
# Flow 3: Multi-NPC Conversation
# ===========================================================================

class TestMultiNpcConversation:
    def test_player_can_start_conversation_with_two_npcs(
        self,
        game_manager: GameStateManager,
        multi_npc_start_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(multi_npc_start_request)
        cont_req = _dump(example_continue_conversation_request)

        response = game_manager.start_conversation(start_req)
        jsonschema.validate(response, models.StartConversationResponse.model_json_schema())

        # NPCs should respond (may get multiple NPCTALK before PLAYERTALK)
        advance_to_player_turn(game_manager, cont_req)

    def test_player_can_talk_in_multi_npc_conversation(
        self,
        game_manager: GameStateManager,
        multi_npc_start_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(multi_npc_start_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        response = game_manager.player_input(_make_player_input("What do you both think about this place?"))
        assert response[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_NPCTALK

    def test_multi_npc_conversation_can_be_ended_and_restarted(
        self,
        game_manager: GameStateManager,
        multi_npc_start_request: models.StartConversationRequest,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """Regression test: ending a multi-NPC conversation and starting a new one
        must not deadlock or leave stale threads."""
        start_req = _dump(multi_npc_start_request)
        cont_req = _dump(example_continue_conversation_request)

        # Multi-NPC conversation
        setup_conversation(game_manager, start_req, cont_req)
        game_manager.player_input(_make_player_input("Goodbye."))
        _collect_npc_responses(game_manager, cont_req)
        game_manager.end_conversation(_make_end_request())

        # Start a new (single NPC) conversation — must work cleanly
        new_start_req = _dump(example_start_conversation_request)
        response = game_manager.start_conversation(new_start_req)
        jsonschema.validate(response, models.StartConversationResponse.model_json_schema())
        advance_to_player_turn(game_manager, cont_req)


# ===========================================================================
# Flow 4: Player Interrupts NPC
# ===========================================================================

class TestPlayerInterruptsNpc:
    def test_player_can_interrupt_npc_mid_response(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # First player input triggers NPC response
        game_manager.player_input(_make_player_input("Tell me a long story about dragons."))

        # Get first NPC sentence
        response = game_manager.continue_conversation(cont_req)
        assert response[comm_consts.KEY_REPLYTYPE] in (
            comm_consts.KEY_REPLYTYPE_NPCTALK,
            comm_consts.KEY_REPLYTYPE_PLAYERTALK,
        )

        # Interrupt immediately with new player input
        interrupt_response = game_manager.player_input(_make_player_input("Wait, hold on."))
        assert interrupt_response[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_NPCTALK

    def test_player_interruption_clears_remaining_npc_sentences(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        # Get NPC talking
        game_manager.player_input(_make_player_input("Tell me everything you know."))
        game_manager.continue_conversation(cont_req)

        # Interrupt — NPC should respond to the interruption, not the old topic
        game_manager.player_input(_make_player_input("Actually, never mind. What is your name?"))
        # Continue and get the new response
        advance_to_player_turn(game_manager, cont_req)


# ===========================================================================
# Flow 5: Response Validation
# ===========================================================================

class TestResponseValidation:
    def test_npc_response_contains_required_fields(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start_req = _dump(example_start_conversation_request)
        cont_req = _dump(example_continue_conversation_request)

        setup_conversation(game_manager, start_req, cont_req)

        response = game_manager.player_input(_make_player_input("Hello there."))
        # Validate full response against NpcTalkResponse schema
        jsonschema.validate(response, models.NpcTalkResponse.model_json_schema())

    def test_continue_conversation_without_start_returns_error(
        self,
        game_manager: GameStateManager,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        cont_req = _dump(example_continue_conversation_request)

        response = game_manager.continue_conversation(cont_req)
        assert response[comm_consts.KEY_REPLYTYPE] == "error"


from src.conversation.conversation import jittered_silence_timeout, GAME_REPLY_DEADLINE


class TestSilenceStaysInsideTheGameDeadline:
    """Mantella holds the game's HTTP request open while it waits for speech.

    Papyrus polls with its own deadline (HTTPTimeOutHolotapeValue * 1.6 polls at
    0.3s ≈ 115s by default) and gives up if no reply arrives. A silence wait longer
    than that means the line is generated for a game that stopped listening - which
    looked exactly like TTS silently failing.
    """

    def test_a_long_wait_is_clamped(self):
        for _ in range(50):
            assert jittered_silence_timeout(120.0, 0.5) <= GAME_REPLY_DEADLINE

    def test_short_waits_are_untouched_by_the_clamp(self):
        for _ in range(50):
            value = jittered_silence_timeout(20.0, 0.5)
            assert 10.0 <= value <= 30.0

    def test_no_timeout_still_means_no_timeout(self):
        assert jittered_silence_timeout(0, 0.5) == 0

    def test_a_fixed_wait_over_the_deadline_is_clamped_too(self):
        assert jittered_silence_timeout(300.0, 0) <= GAME_REPLY_DEADLINE


class TestEventsAfterThePlayerSpeaks:
    """The game clears its event array right after a player-input request. A new
    event worded like the first one of the previous array was dropped as 'already seen'."""

    def test_new_event_after_player_line_is_delivered(
        self,
        monkeypatch,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        delivered = []
        real = talk.update_context

        def capture(location, time, ingame_events, *args, **kwargs):
            delivered.append(list(ingame_events or []))
            return real(location, time, ingame_events, *args, **kwargs)

        talk.update_context = capture
        update = game_manager._GameStateManager__update_context
        # the same thing again past the 120 s repeat cooldown (src/event_cooldown.py)
        import src.event_cooldown
        monkeypatch.setattr(src.event_cooldown, "should_report", lambda *a, **k: True)
        event = "The player picked up a Nuka-Cola."
        ctx = lambda events: {comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_INGAMEEVENTS: events}}
        update({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT, **ctx([event])})
        # the game cleared its array; the same thing happens again, then something else
        update({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION,
                **ctx([event, "The player sat down."])})
        assert any(event in e for e in delivered[-1]), delivered[-1]

    def test_resent_events_between_player_lines_are_still_old_news(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        delivered = []
        real = talk.update_context

        def capture(location, time, ingame_events, *args, **kwargs):
            delivered.append(list(ingame_events or []))
            return real(location, time, ingame_events, *args, **kwargs)

        talk.update_context = capture
        update = game_manager._GameStateManager__update_context
        event = "The player picked up a Nuka-Cola."
        poll = {comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION,
                comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_INGAMEEVENTS: [event]}}
        update(poll)
        update(poll)
        assert not any(event in e for e in delivered[-1]), delivered[-1]


class TestACallForHelpKeepsTheCallerThere:
    """A companion calling about an attack on a settlement: "we're heading there" could make the model
    answer OnMyWay and the game walk the caller away from the settlement towards the player. On such a call
    the prompt says who comes to whom and the summon is not offered."""

    def test_the_prompt_says_so_and_withholds_the_summon(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        from src.incoming_calls import Offer
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        game_manager._GameStateManager__radio_call_active = True
        game_manager._GameStateManager__radio_dial_target = {"name": "Cait"}
        game_manager._GameStateManager__radio_ringing = None
        game_manager._GameStateManager__radio_operator = object()
        game_manager._GameStateManager__incoming_offer = Offer(
            "Cait", "", "attack", "Sanctuary is under attack right now by raiders.", 0.0)
        game_manager._GameStateManager__update_context({
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION,
            comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_TIME: 18,
                                      comm_consts.KEY_CONTEXT_LOCATION: "Spectacle Island",
                                      comm_consts.KEY_CONTEXT_CUSTOMVALUES: {
                                          comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True,
                                          comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE: 0},
                                      comm_consts.KEY_CONTEXT_INGAMEEVENTS: []}})
        assert "stay" in str(talk.context.get_custom_context_value("mantella_call_for_help"))

        class Summon:
            identifier, keyword, prompt_text = "mantella_npc_summon", "OnMyWay", "begin with '{key}:' to set off"

        class Wait:
            identifier, keyword, prompt_text = "mantella_npc_wait", "Wait", "begin with '{key}:' to wait"

        game_context = talk.context.get_game_context()
        assert "=== THE CALL FOR HELP ===" in game_context and "Sanctuary is under attack" in game_context
        sys_msg = talk.context.generate_system_message(talk.context.config.prompt, [Summon(), Wait()])
        assert "to set off" not in sys_msg and "to wait" in sys_msg


class TestWhatThePilotIsToldFromThePlayersLine:
    """A line the aircraft cannot take as an order must not let the pilot claim to act on it with nothing
    sent; the pilot is told what was and was not ordered. Through the real player-input path, with the
    pilot in the conversation."""

    def _with_the_pilot(self, game_manager, start_req, cont_req):
        setup_conversation(game_manager, start_req, cont_req)
        talk = game_manager._GameStateManager__talk
        npc = next(c for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character)
        npc.game_name = "My Pilot"
        events = []
        real = talk.context.add_ingame_event
        talk.context.add_ingame_event = lambda text: (events.append(text), real(text))
        return events

    def test_fly_home_and_unload_goes_at_once(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        """An order to the pilot is carried out as it is given - held for a read-back, "Control the area" was read
        back twice, the player never said "go" after it, and it expired."""
        from src import pending_actions
        events = self._with_the_pilot(game_manager, _dump(example_start_conversation_request),
                                      _dump(example_continue_conversation_request))
        pending_actions.take_pending_actions()
        pilot = next(c for c in game_manager._GameStateManager__talk.context.npcs_in_conversation.get_all_characters()
                     if not c.is_player_character)
        game_manager.player_input(_make_player_input(f"{pilot.name}, fly home and unload the cargo."))
        assert game_manager._GameStateManager__pending_flight is None
        queued = [a if isinstance(a, str) else a.get("identifier", "") for a in pending_actions.take_pending_actions()]
        assert "mantella_fpv_cmd:home_unload" in queued, queued
        assert any("unload the cargo" in e for e in events), events

    def test_a_place_is_held_for_the_read_back_not_flown(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        from src import pending_actions
        events = self._with_the_pilot(game_manager, _dump(example_start_conversation_request),
                                      _dump(example_continue_conversation_request))
        game_manager._GameStateManager__vb_settlements = ["Sanctuary Hills", "Spectacle Island"]
        pending_actions.take_pending_actions()
        game_manager.player_input(_make_player_input("Take us to Sanctuary Hills"))
        pending = game_manager._GameStateManager__pending_flight
        assert pending is not None and pending.destination.name == "Sanctuary Hills"
        assert not any("fly" in str(a.get("identifier", "")) for a in pending_actions.take_pending_actions())
        assert events, "the read-back request goes to the pilot"

    def test_manual_gets_the_plain_answer(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        events = self._with_the_pilot(game_manager, _dump(example_start_conversation_request),
                                      _dump(example_continue_conversation_request))
        game_manager.player_input(_make_player_input("Put it into Manual"))
        assert game_manager._GameStateManager__pending_flight is None
        assert any("not an order the aircraft takes" in e for e in events), events


class TestTheSpokenPowerArmourCommand:
    """A spoken "<companion>, get in the power armour": the order reaches the game from the
    player's words, through the real player-input path, whatever the model writes."""

    def test_the_order_is_filed_for_the_named_companion(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        from src import outfit_orders
        from src.inventory_context import KEY_ACTOR_FRAME_NEAR
        from src.radio_contacts import FULL_REF_ID_KEY
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        npc = next(c for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character)
        npc.set_custom_character_value(FULL_REF_ID_KEY, "00002F1F")
        npc.set_custom_character_value(KEY_ACTOR_FRAME_NEAR, 1)
        npc.set_custom_character_value(comm_consts.KEY_ACTOR_WORN, "body:Combat Armor Chest Piece")
        outfit_orders.reset_for_tests()
        outfit_orders.set_supported(True)
        outfit_orders.set_items_supported(True)
        events = []
        real = talk.context.add_ingame_event
        talk.context.add_ingame_event = lambda text: (events.append(text), real(text))
        try:
            first = game_manager.player_input(_make_player_input(f"{npc.prompt_name}, get in the power armour."))
            replies = [first] + _collect_npc_responses(game_manager, _dump(example_continue_conversation_request))
            # what reaches the game: the orders ride out on the replies (or are still waiting for one)
            sent = [(ref, a) for r in replies
                    for ref, a in zip(r.get(outfit_orders.KEY_REPLY_REFS, []), r.get(outfit_orders.KEY_REPLY_ACTIONS, []))]
            sent += outfit_orders.take_orders()
        finally:
            outfit_orders.reset_for_tests()
        assert (0x2F1F, comm_consts.ACTION_NPC_MOVE_PREFIX + "enter_power_armor") in sent, sent
        assert any("order has gone to the game" in e for e in events), events


class TestAPilotCallCarriesTheGauges:
    """On a handset call to the pilot every continue request once died with
    "'int' object has no attribute 'time'": the game clock is a local named `time` in the context
    update, and the on-call branch asked it for the wall clock. The call went silent mid-sentence."""

    def test_the_update_survives_and_the_aircraft_line_rides_along(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        seen = []
        real = talk.update_context

        def capture(location, time, ingame_events, weather, npcs_nearby, custom_context_values, *args, **kwargs):
            seen.append(dict(custom_context_values or {}))
            return real(location, time, ingame_events, weather, npcs_nearby, custom_context_values, *args, **kwargs)

        talk.update_context = capture
        game_manager._GameStateManager__radio_call_active = True
        game_manager._GameStateManager__radio_dial_target = {"is_pilot": True, "name": "Pilot Reyes"}
        game_manager._GameStateManager__radio_ringing = None
        game_manager._GameStateManager__radio_operator = object()      # the call is up, as in the game
        game_manager._GameStateManager__update_context({
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION,
            comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_TIME: 18,
                                      comm_consts.KEY_CONTEXT_LOCATION: "Sanctuary Hills",
                                      comm_consts.KEY_CONTEXT_CUSTOMVALUES: {
                                          comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True,
                                          comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE: 0},
                                      comm_consts.KEY_CONTEXT_INGAMEEVENTS: []}})
        assert seen and "mantella_call_aircraft" in seen[-1], seen
        assert "never give a number" in seen[-1]["mantella_call_aircraft"]


class TestSneakingReachesTheWhisper:
    """NPCs must whisper while the player sneaks. The game reports sneaking as the
    prose event "The player is sneaking" with each player line, and the server read a value the
    game never sends. The whisper never fired once."""

    def _send(self, game_manager, events, kind=comm_consts.KEY_REQUESTTYPE_PLAYERINPUT):
        game_manager._GameStateManager__update_context({
            comm_consts.KEY_REQUESTTYPE: kind,
            comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_INGAMEEVENTS: events}})

    def test_the_games_event_sets_the_whisper_and_a_standing_line_clears_it(
        self,
        game_manager: GameStateManager,
        test_chat_manager: ChatManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        self._send(game_manager, ["The player is in power armor & sneaking"])
        assert test_chat_manager._ChatManager__player_sneaking is True
        assert "Everyone here WHISPERS" in talk.context.get_game_context()
        # a poll between player lines carries no state event: nothing changes
        self._send(game_manager, ["Cait picked up Beer."], kind=comm_consts.KEY_REQUESTTYPE_CONTINUECONVERSATION)
        assert test_chat_manager._ChatManager__player_sneaking is True
        # the next player line with no state event: the player is standing
        self._send(game_manager, ["Cait picked up Beer."])
        assert test_chat_manager._ChatManager__player_sneaking is False
        assert "whisper" not in talk.context.get_game_context()

class TestEveryoneLeft:
    """The only NPC drops out of the actor list (a companion sent on an errand). The player's next
    line used to sit the whole sentence-queue timeout (30 s) with nobody to answer, turn after turn,
    until the player re-selected someone. The conversation must end instead, at once."""

    def test_a_line_to_nobody_ends_the_conversation_without_the_timeout(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
        example_player_actor: models.Actor,
    ):
        import time as _time
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        alone = _dump(models.PlayerInputRequest(**{
            comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
            comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: "Right.",
            comm_consts.KEY_ACTORS: [example_player_actor],
        }))
        started = _time.time()
        game_manager.player_input(alone)
        replies = []
        for _ in range(6):
            reply = game_manager.continue_conversation(_dump(example_continue_conversation_request))
            replies.append(reply[comm_consts.KEY_REPLYTYPE])
            if reply[comm_consts.KEY_REPLYTYPE] == comm_consts.KEY_REPLYTYPE_ENDCONVERSATION:
                break
        took = _time.time() - started
        assert comm_consts.KEY_REPLYTYPE_ENDCONVERSATION in replies, replies
        assert took < 15, f"{took:.1f} s: the player was held on an empty conversation ({replies})"


class TestNobodyToTalkTo:

    def test_the_conversation_row_is_closed(self, game_manager, example_start_conversation_request):
        """A conversation opened on a turret: nobody can talk, and its row in the DB is closed, not left
        for crash recovery to find."""
        start = _dump(example_start_conversation_request)
        npc = next(a for a in start[comm_consts.KEY_ACTORS] if not a.get(comm_consts.KEY_ACTOR_ISPLAYER))
        npc[comm_consts.KEY_ACTOR_NAME] = "Armor Rack"
        reply = game_manager.start_conversation(start)
        assert reply[comm_consts.KEY_REPLYTYPE] == "error", reply
        db = game_manager._GameStateManager__game.conversation_db
        open_rows = db.conn.execute("SELECT COUNT(*) FROM conversations WHERE ended_at IS NULL").fetchone()[0]
        assert open_rows == 0


class TestPickedAgainAfterAGoodbye:

    def test_a_fresh_conversation_starts(self, game_manager, example_start_conversation_request,
                                         example_continue_conversation_request):
        start = _dump(example_start_conversation_request)
        cont = _dump(example_continue_conversation_request)
        setup_conversation(game_manager, start, cont)
        game_manager.player_input(_make_player_input("Goodbye."))
        first = game_manager._GameStateManager__talk
        assert first.has_already_ended
        game_manager.start_conversation(start)              # picked again before the game's end request
        second = game_manager._GameStateManager__talk
        assert second is not first and not second.has_already_ended


class TestThePlayersWordsComeBackWithOnlyTheNewEvents:
    """After a long pause the game is handed the player's words to send back with what happened meanwhile.
    It rebuilt everyone in the conversation and the whole context for that - four to five seconds before the
    model was asked. It now sends the words and the new events alone; everything else stands as last sent."""

    def test_the_events_arrive_and_the_rest_stands(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        chat = game_manager._GameStateManager__chat_manager
        seen, airborne = [], []
        real = talk.update_context

        def capture(location, time, ingame_events, *args, **kwargs):
            seen.append((location, time, list(ingame_events or [])))
            return real(location, time, ingame_events, *args, **kwargs)

        talk.update_context = capture
        real_airborne = chat.set_vertibird_airborne
        chat.set_vertibird_airborne = lambda on: (airborne.append(bool(on)), real_airborne(on))[1]
        update = game_manager._GameStateManager__update_context
        full = _dump(example_continue_conversation_request)
        full[comm_consts.KEY_CONTEXT] = {
            comm_consts.KEY_CONTEXT_LOCATION: "The Third Rail", comm_consts.KEY_CONTEXT_TIME: 21,
            comm_consts.KEY_CONTEXT_CUSTOMVALUES: {comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE: True}}
        # everyone as the game sends them, each with an id of their own
        full[comm_consts.KEY_ACTORS] = [
            dict(actor, **{comm_consts.KEY_ACTOR_REFID: 100 + n, comm_consts.KEY_ACTOR_BASEID: 200 + n})
            for n, actor in enumerate(_dump(example_start_conversation_request)[comm_consts.KEY_ACTORS])]
        sent_as_cast = []
        real_cast = talk.add_or_update_character
        talk.add_or_update_character = lambda who: (sent_as_cast.append([c.name for c in who]), real_cast(who))[1]
        update(full)
        update({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
                comm_consts.KEY_REQUESTTYPE_PLAYERINPUT: "Where were we?",
                comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_EVENTS_ONLY: True,
                                          comm_consts.KEY_CONTEXT_INGAMEEVENTS: ["The player sat down."]}})
        location, hour, events = seen[-1]
        assert any("sat down" in e for e in events), events
        assert (location, hour) == ("The Third Rail", 21)
        assert airborne[-1] is True
        # the same people as in the full request, so nobody is taken to have left
        assert len(sent_as_cast) == 2 and sent_as_cast[1] == sent_as_cast[0] and len(sent_as_cast[0]) == 2

    def test_an_earlier_conversations_state_is_not_used(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        update = game_manager._GameStateManager__update_context
        full = _dump(example_continue_conversation_request)
        full[comm_consts.KEY_CONTEXT] = {comm_consts.KEY_CONTEXT_LOCATION: "The Third Rail"}
        update(full)
        game_manager.end_conversation(_make_end_request())
        setup_conversation(game_manager, _dump(example_start_conversation_request),
                           _dump(example_continue_conversation_request))
        talk = game_manager._GameStateManager__talk
        seen = []
        real = talk.update_context
        talk.update_context = lambda location, *a, **k: (seen.append(location), real(location, *a, **k))[1]
        update = game_manager._GameStateManager__update_context
        update({comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_PLAYERINPUT,
                comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_EVENTS_ONLY: True,
                                          comm_consts.KEY_CONTEXT_INGAMEEVENTS: ["The player sat down."]}})
        assert "The Third Rail" not in seen


class TestTheFirstTurnAfterTheStartCarriesTheEventsAlone:
    """The game's first turn after a start rebuilt every actor and the whole context the start had sent a moment
    before - 3 s more before the mic opened (scripts v173 send the events alone). The start's own actors and context
    are the last full request: the place and the people stand, the new events arrive."""

    def test_the_place_and_the_people_of_the_start_stand(
        self,
        game_manager: GameStateManager,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        start = _dump(example_start_conversation_request)
        start[comm_consts.KEY_CONTEXT] = dict(start.get(comm_consts.KEY_CONTEXT) or {},
                                              **{comm_consts.KEY_CONTEXT_LOCATION: "Sanctuary Hills",
                                                 comm_consts.KEY_CONTEXT_TIME: 14})
        game_manager.start_conversation(start)
        talk = game_manager._GameStateManager__talk
        seen, cast = [], []
        real = talk.update_context
        talk.update_context = lambda location, time, events, *a, **k: (
            seen.append((location, time, list(events or []))), real(location, time, events, *a, **k))[1]
        real_cast = talk.add_or_update_character
        talk.add_or_update_character = lambda who: (cast.append(sorted(c.name for c in who)), real_cast(who))[1]
        first_turn = _dump(example_continue_conversation_request)
        first_turn.pop(comm_consts.KEY_ACTORS, None)
        first_turn[comm_consts.KEY_CONTEXT] = {comm_consts.KEY_CONTEXT_EVENTS_ONLY: True,
                                               comm_consts.KEY_CONTEXT_INGAMEEVENTS: ["The player sat down."]}
        game_manager._GameStateManager__update_context(first_turn)
        location, hour, events = seen[-1]
        assert (location, hour) == ("Sanctuary Hills", 14)
        assert any("sat down" in e for e in events), events
        assert cast and len(cast[-1]) == len(start[comm_consts.KEY_ACTORS]), cast


class TestEachLineSaysWhetherMoreOfTheReplyIsComing:
    """After every NPC line the game rebuilt everyone in the conversation and the whole context - about 3 s - before
    asking for the next line. Between the lines of one reply nothing it sent was read until the reply was over, and
    a short line ended before the build did: the next line waited. Each line now says whether more of the same reply
    follows, so the game can send its events alone until the reply's last line."""

    def test_every_line_but_the_last_says_more_follows(
        self, skyrim, test_config, stub_tts, english_language_info, llm_client,
        example_start_conversation_request: models.StartConversationRequest,
        example_continue_conversation_request: models.ContinueConversationRequest,
    ):
        import time as _time
        from tests.test_reply_behaviour import ScriptedLLM
        chat = ChatManager(test_config, stub_tts, ScriptedLLM(
            ["Evening. The bar's quiet tonight. Want a drink while you wait?"]))
        gm = GameStateManager(skyrim, chat, test_config, english_language_info, llm_client,
                              "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")
        try:
            gm.start_conversation(_dump(example_start_conversation_request))
            talk = gm._GameStateManager__talk
            cont = _dump(example_continue_conversation_request)
            lines = []
            for _ in range(12):
                # the whole reply made before each line is asked for: what follows is decided by the queue alone
                thread = getattr(talk, "_Conversation__generation_thread", None)
                deadline = _time.time() + 10
                while thread is not None and thread.is_alive() and _time.time() < deadline:
                    _time.sleep(0.02)
                reply = gm.continue_conversation(cont)
                if reply[comm_consts.KEY_REPLYTYPE] != comm_consts.KEY_REPLYTYPE_NPCTALK:
                    break
                said = (reply.get(comm_consts.KEY_REPLYTYPE_NPCTALK) or {}).get(comm_consts.KEY_ACTOR_LINETOSPEAK, "")
                if not said.strip():
                    break
                lines.append(reply)
            # the wire name the game scripts read (MantellaConstants.KEY_REPLY_MORE_LINES)
            flags = [r.get("mantella_more_lines") for r in lines]
            # short sentences may be joined into one line: however the reply is split, only its last line ends it
            assert len(lines) >= 2, [r[comm_consts.KEY_REPLYTYPE_NPCTALK][comm_consts.KEY_ACTOR_LINETOSPEAK] for r in lines]
            assert flags == [True] * (len(lines) - 1) + [False], flags
        finally:
            talk = getattr(gm, "_GameStateManager__talk", None)
            if talk is not None:
                talk._Conversation__stop_generation()
