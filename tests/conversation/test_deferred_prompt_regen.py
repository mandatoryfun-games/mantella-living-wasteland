"""Actor/context changes arriving while an NPC reply is in flight must not kill
the reply — a bystander wandering into range aborted generation and wiped the
sentence queue mid-speech. The regen is deferred to the next turn boundary."""
from unittest.mock import MagicMock, patch

import pytest

from src.conversation.conversation import Conversation
from src.conversation.context import Context


@pytest.fixture
def mock_conversation(default_context: Context, default_rememberer, llm_client) -> Conversation:
    """Conversation with a mocked chat manager so no TTS install is needed."""
    return Conversation(default_context, MagicMock(), default_rememberer, llm_client, None, False, False)


class TestDeferredPromptRegen:
    def _trigger_actor_change(self, conversation: Conversation):
        conversation.context.have_actors_changed = True
        conversation.update_context(None, 12, [], None, None, {}, None)

    def test_actor_change_mid_reply_defers_regen(self, mock_conversation: Conversation):
        with patch.object(mock_conversation, '_Conversation__is_reply_in_flight', return_value=True), \
             patch.object(mock_conversation, '_Conversation__update_conversation_type') as regen:
            self._trigger_actor_change(mock_conversation)
            regen.assert_not_called()
        assert getattr(mock_conversation, '_Conversation__pending_prompt_regen') is True

    def test_actor_change_while_idle_regenerates_immediately(self, mock_conversation: Conversation):
        with patch.object(mock_conversation, '_Conversation__is_reply_in_flight', return_value=False), \
             patch.object(mock_conversation, '_Conversation__update_conversation_type') as regen:
            self._trigger_actor_change(mock_conversation)
            regen.assert_called_once()
        assert getattr(mock_conversation, '_Conversation__pending_prompt_regen') is False

    def test_no_reply_in_flight_on_fresh_conversation(self, mock_conversation: Conversation):
        assert getattr(mock_conversation, '_Conversation__is_reply_in_flight')() is False
