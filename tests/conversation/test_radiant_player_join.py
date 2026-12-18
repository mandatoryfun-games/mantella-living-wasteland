"""Tests for player joining a radiant conversation mid-stream."""
import pytest
from unittest.mock import MagicMock
from src.conversation.context import Context
from src.conversation.conversation import Conversation
from src.conversation.conversation_type import radiant, pc_to_npc, multi_npc
from src.character_manager import Character
from src.characters_manager import Characters
from src.config.config_loader import ConfigLoader
from src.llm.message_thread import message_thread
from src.llm.messages import UserMessage
from src.output_manager import ChatManager
from src.http.communication_constants import communication_constants as comm_consts


@pytest.fixture
def mock_chat_manager(default_config, llm_client) -> ChatManager:
    """ChatManager backed by a mock TTS so no TTS backend needs to be installed."""
    mock_tts = MagicMock()
    mock_tts.tts_lock = MagicMock()
    mock_tts.tts_running = False
    return ChatManager(default_config, mock_tts, llm_client)


# ---------------------------------------------------------------------------
# Context: cached_player_character
# ---------------------------------------------------------------------------

class TestCachedPlayerCharacter:

    def test_returns_none_before_any_player_added(
        self, default_config, llm_client, default_rememberer, english_language_info
    ):
        ctx = Context('world1', default_config, llm_client, default_rememberer, english_language_info)
        assert ctx.cached_player_character is None

    def test_caches_player_when_added(
        self,
        default_context: Context,
        example_skyrim_player_character: Character,
    ):
        default_context.add_or_update_characters([example_skyrim_player_character])
        assert default_context.cached_player_character is example_skyrim_player_character

    def test_cache_persists_after_player_removed(
        self,
        default_context: Context,
        example_skyrim_player_character: Character,
    ):
        default_context.add_or_update_characters([example_skyrim_player_character])
        default_context.remove_character(example_skyrim_player_character)
        # Player left the conversation but cached reference should still be available
        assert default_context.cached_player_character is example_skyrim_player_character

    def test_cache_updated_when_player_rejoins_with_new_data(
        self,
        default_context: Context,
        example_skyrim_player_character: Character,
    ):
        default_context.add_or_update_characters([example_skyrim_player_character])
        updated_player = Character(
            base_id=example_skyrim_player_character.base_id,
            ref_id=example_skyrim_player_character.ref_id,
            name='Dragonborn_Updated',
            gender=example_skyrim_player_character.gender,
            race=example_skyrim_player_character.race,
            is_player_character=True,
            bio='',
            is_in_combat=False,
            is_enemy=False,
            relationship_rank=0,
            is_generic_npc=False,
            ingame_voice_model='MaleEvenToned',
            tts_voice_model='MaleEvenToned',
            csv_in_game_voice_model='MaleEvenToned',
            advanced_voice_model='MaleEvenToned',
            voice_accent='en',
            voice_language=None,
            equipment=example_skyrim_player_character.equipment,
            custom_character_values=None,
        )
        default_context.add_or_update_characters([updated_player])
        assert default_context.cached_player_character.name == 'Dragonborn_Updated'


# ---------------------------------------------------------------------------
# Conversation: handle_radiant_player_speech
# ---------------------------------------------------------------------------

class TestSpeakingOutsideAVoiceline:
    """Speech only counted while an NPC was mid-line.

    The watch loop that noticed the player runs for the duration of a voiceline.
    Speak while the LLM is still generating, or in the gap between lines, and
    nothing was looking — the speech was detected and transcribed, then dropped.
    continue_conversation does check at the top, but took the interrupt path
    that suits a normal conversation: stop generating and hand the turn over.
    In a radiant conversation there is no turn to hand over, so it has to join
    the player in instead.
    """

    def _spoken(self):
        stt = MagicMock()
        stt.has_player_spoken = True
        stt.is_listening = False
        stt.get_latest_transcription.return_value = "What are you two on about?"
        return stt

    def test_radiant_joins_the_player_rather_than_interrupting(
        self, radiant_context: Context, mock_chat_manager, default_rememberer, llm_client,
    ):
        stt = self._spoken()
        conv = Conversation(radiant_context, mock_chat_manager, default_rememberer,
                            llm_client, stt, True, False)
        conv._Conversation__conversation_type = radiant(radiant_context.config)

        conv.continue_conversation()

        assert radiant_context.npcs_in_conversation.contains_player_character()

    def test_normal_conversation_still_interrupts(
        self, default_context: Context, mock_chat_manager, default_rememberer, llm_client,
        example_skyrim_player_character: Character, example_skyrim_npc_character: Character,
    ):
        """The existing behaviour for a conversation the player is already in."""
        default_context.add_or_update_characters(
            [example_skyrim_player_character, example_skyrim_npc_character])
        stt = self._spoken()
        conv = Conversation(default_context, mock_chat_manager, default_rememberer,
                            llm_client, stt, True, False)

        reply_type, _ = conv.continue_conversation()

        assert reply_type == comm_consts.KEY_REQUESTTYPE_TTS


class TestPlayerIsNotDroppedByTheNextActorUpdate:
    """A joined player was removed again seconds later.

    Characters absent from the game's actor list are removed from the
    conversation. The game does not know the player joined a radiant
    conversation — the join happens entirely on this side — so it carries on
    sending only the NPCs, and the very next context update dropped the player
    and the conversation reverted to radiant. Observed in game: joined, got one
    reply, dropped, NPCs resumed talking among themselves.
    """

    def test_player_survives_an_actor_list_that_omits_them(
        self, radiant_context: Context,
        example_skyrim_player_character: Character,
        example_skyrim_npc_character: Character,
        another_example_skyrim_npc_character: Character,
    ):
        radiant_context.add_or_update_characters([example_skyrim_player_character])
        assert radiant_context.npcs_in_conversation.contains_player_character()

        # What the game sends for a radiant conversation: NPCs only.
        radiant_context.add_or_update_characters(
            [example_skyrim_npc_character, another_example_skyrim_npc_character])

        assert radiant_context.npcs_in_conversation.contains_player_character()

    def test_npcs_are_still_removed_when_they_leave(
        self, radiant_context: Context,
        example_skyrim_npc_character: Character,
        another_example_skyrim_npc_character: Character,
    ):
        """Only the player is exempt — everyone else still comes and goes."""
        radiant_context.add_or_update_characters(
            [example_skyrim_npc_character, another_example_skyrim_npc_character])

        removed = radiant_context.add_or_update_characters([example_skyrim_npc_character])

        assert another_example_skyrim_npc_character in removed


class TestPlayerSurvivesANewConversation:
    """The cache has to outlive the Context, or radiant join can never fire.

    A Context is built fresh for every start_conversation, and the player is
    only cached when a character flagged as the player is added. A radiant
    conversation's actor list is the two NPCs and nothing else, so a fresh
    Context never caches a player and handle_radiant_player_speech returned at
    its first line every time. The fixtures below prime the player into the
    same Context by hand, which the game never does.
    """

    def test_player_can_be_seeded_into_a_fresh_context(
        self, default_config, llm_client, default_rememberer, english_language_info,
        example_skyrim_player_character: Character,
    ):
        ctx = Context('world1', default_config, llm_client, default_rememberer,
                      english_language_info)
        assert ctx.cached_player_character is None

        ctx.seed_cached_player_character(example_skyrim_player_character)

        assert ctx.cached_player_character is example_skyrim_player_character

    def test_seeding_never_overwrites_a_player_already_seen(
        self, default_context: Context, example_skyrim_player_character: Character,
    ):
        """What the game just sent beats anything remembered from before."""
        default_context.add_or_update_characters([example_skyrim_player_character])

        stale = MagicMock(spec=Character)
        stale.is_player_character = True
        default_context.seed_cached_player_character(stale)

        assert default_context.cached_player_character is example_skyrim_player_character

    def test_seeding_none_is_harmless(
        self, default_config, llm_client, default_rememberer, english_language_info,
    ):
        ctx = Context('world1', default_config, llm_client, default_rememberer,
                      english_language_info)
        ctx.seed_cached_player_character(None)
        assert ctx.cached_player_character is None


@pytest.fixture
def radiant_context(
    default_config: ConfigLoader,
    llm_client,
    default_rememberer,
    english_language_info,
    example_skyrim_player_character: Character,
    example_skyrim_npc_character: Character,
    another_example_skyrim_npc_character: Character,
):
    """Context with two NPCs (radiant) but cached player from a prior session."""
    ctx = Context('world1', default_config, llm_client, default_rememberer, english_language_info)
    # Simulate: player was seen before (normal convo), now only NPCs are active
    ctx.add_or_update_characters([example_skyrim_player_character])
    ctx.remove_character(example_skyrim_player_character)
    ctx.add_or_update_characters([example_skyrim_npc_character, another_example_skyrim_npc_character])
    return ctx


@pytest.fixture
def radiant_conversation(radiant_context: Context, mock_chat_manager, default_rememberer, llm_client):
    return Conversation(radiant_context, mock_chat_manager, default_rememberer, llm_client, None, False, False)


class TestHandleRadiantPlayerSpeech:

    def test_no_op_when_no_cached_player(
        self,
        default_context: Context,
        mock_chat_manager,
        default_rememberer,
        llm_client,
        example_skyrim_npc_character: Character,
        another_example_skyrim_npc_character: Character,
    ):
        """If there's no cached player Character, injecting speech should be a safe no-op."""
        ctx = Context('world1', default_context.config, llm_client, default_rememberer, {'alpha2': 'en', 'language': 'English', 'hello': 'Hello'})
        ctx.add_or_update_characters([example_skyrim_npc_character, another_example_skyrim_npc_character])
        conv = Conversation(ctx, mock_chat_manager, default_rememberer, llm_client, None, False, False)

        assert ctx.cached_player_character is None
        # Should not raise and should not add player to active conversation
        conv.handle_radiant_player_speech("Hello there.")
        assert not ctx.npcs_in_conversation.contains_player_character()

    def test_generation_in_flight_is_stopped_so_the_reply_can_include_the_player(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        """Otherwise the NPCs answer each other and ignore what was just said.

        __start_generating_npc_sentences does nothing while a generation thread is
        already alive. Joining mid-generation therefore added the player and their
        line to the thread, then failed to produce any reply that had seen either —
        the in-flight generation finishes against the prompt from before they
        joined. The running generation has to be stopped first.
        """
        stopped = MagicMock()
        radiant_conversation._Conversation__output_manager.stop_generation = stopped

        alive_thread = MagicMock()
        alive_thread.is_alive.return_value = False   # already finished stopping
        radiant_conversation._Conversation__generation_thread = alive_thread

        radiant_conversation.handle_radiant_player_speech("Hello there.")

        assert stopped.called

    def test_adds_player_to_conversation(self, radiant_conversation: Conversation, radiant_context: Context):
        assert not radiant_context.npcs_in_conversation.contains_player_character()
        radiant_conversation.handle_radiant_player_speech("Hello there.")
        assert radiant_context.npcs_in_conversation.contains_player_character()

    def test_conversation_type_switches_from_radiant(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        # Prime the conversation type to radiant
        radiant_conversation._Conversation__conversation_type = radiant(radiant_context.config)
        radiant_conversation.handle_radiant_player_speech("Hello there.")
        assert not isinstance(radiant_conversation._Conversation__conversation_type, radiant)

    def test_player_text_appears_in_message_thread(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        # Give the conversation a message thread to inject into
        sys_msg = radiant_context.generate_system_message(radiant_context.config.radiant_prompt, [])
        radiant_conversation._Conversation__messages = message_thread(radiant_context.config, sys_msg)

        radiant_conversation.handle_radiant_player_speech("What are you two talking about?")

        messages = radiant_conversation._Conversation__messages
        user_messages = [m for m in messages.get_talk_only(include_system_generated_messages=False) if isinstance(m, UserMessage)]
        assert any("What are you two talking about?" in m.text for m in user_messages)

    def test_player_name_prefixed_in_message(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        sys_msg = radiant_context.generate_system_message(radiant_context.config.radiant_prompt, [])
        radiant_conversation._Conversation__messages = message_thread(radiant_context.config, sys_msg)

        radiant_conversation.handle_radiant_player_speech("What are you two talking about?")

        messages = radiant_conversation._Conversation__messages
        user_messages = [m for m in messages.get_talk_only(include_system_generated_messages=False) if isinstance(m, UserMessage)]
        player_name = radiant_context.cached_player_character.name
        assert any(player_name in m.get_formatted_content() for m in user_messages)

    def test_system_prompt_regenerated_with_player_context(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        """After joining, the system message should reference the player."""
        sys_msg_before = radiant_context.generate_system_message(radiant_context.config.radiant_prompt, [])
        radiant_conversation._Conversation__messages = message_thread(radiant_context.config, sys_msg_before)

        radiant_conversation.handle_radiant_player_speech("Hey.")

        thread = radiant_conversation._Conversation__messages
        new_system_content = thread.get_openai_messages()[0]['content']
        player_name = radiant_context.cached_player_character.name
        assert player_name in new_system_content


class TestJoiningKeepsTheNpcs:
    """Two NPCs were talking to each other, the player joined with a line, and
    the join handed a ONE-entry roster - just the player - to add_or_update_characters,
    which treats its list as the whole roster and removed both NPCs. The
    rebuilt prompt was pc_to_npc for a nameless NPC ("You are , ..."), no
    reply could be generated, the game waited 30 s for a sentence, and only
    the next poll re-added the NPCs. The player's line was lost and the reply
    to the NEXT line arrived 40 s after the first."""

    def test_the_npcs_are_still_in_the_conversation_after_the_join(
        self, radiant_conversation: Conversation, radiant_context: Context,
        example_skyrim_npc_character: Character, another_example_skyrim_npc_character: Character,
    ):
        radiant_conversation.handle_radiant_player_speech("We have plenty of supplies")
        roster = radiant_context.npcs_in_conversation
        assert roster.contains_character(example_skyrim_npc_character)
        assert roster.contains_character(another_example_skyrim_npc_character)
        assert roster.contains_player_character()

    def test_two_npcs_plus_the_player_is_a_multi_npc_conversation(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        radiant_conversation._Conversation__conversation_type = radiant(radiant_context.config)
        radiant_conversation.handle_radiant_player_speech("We have plenty of supplies")
        assert isinstance(radiant_conversation._Conversation__conversation_type, multi_npc)

    def test_nobody_is_reported_as_leaving(
        self, radiant_conversation: Conversation, radiant_context: Context
    ):
        radiant_context.clear_context_ingame_events()
        radiant_conversation.handle_radiant_player_speech("We have plenty of supplies")
        events = radiant_context.get_context_ingame_events()
        assert not [e for e in events if "has left the conversation" in e]
