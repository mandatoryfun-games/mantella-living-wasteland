"""The Vision keyword has to actually ask for the screenshot.

Vision reaches Mantella two ways. A tool call is handled in the streaming loop and
works. The keyword path - the model writing 'Vision:' at the head of its reply -
recorded the identifier on the sentence and stopped there, so no image was ever
requested and the model, having announced it was looking, described a scene it had
never been shown.
"""
from unittest.mock import MagicMock

import pytest

from src.character_manager import Character
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
from src.output_manager import ChatManager


@pytest.fixture
def client():
    return MagicMock()


@pytest.fixture
def chat_manager(client):
    return ChatManager(MagicMock(), MagicMock(), client)


def _sentence(*identifiers: str) -> SentenceContent:
    speaker = MagicMock(spec=Character)
    return SentenceContent(speaker, "", SentenceTypeEnum.SPEECH, False,
                           [{'identifier': i} for i in identifiers])


class TestVisionKeyword:
    def test_a_screenshot_is_requested(self, chat_manager, client):
        chat_manager._ChatManager__apply_internal_sentence_actions(_sentence('mantella_npc_vision'))
        client.enable_vision_for_next_call.assert_called_once()

    def test_the_action_is_not_forwarded_to_the_game(self, chat_manager):
        """Papyrus has no handler for it; the tool-calling path drops it for the same reason."""
        sentence = _sentence('mantella_npc_vision')
        chat_manager._ChatManager__apply_internal_sentence_actions(sentence)
        assert sentence.actions == []


class TestOtherActions:
    def test_game_actions_are_left_alone(self, chat_manager, client):
        sentence = _sentence('mantella_npc_follow')
        chat_manager._ChatManager__apply_internal_sentence_actions(sentence)
        assert sentence.actions == [{'identifier': 'mantella_npc_follow'}]
        client.enable_vision_for_next_call.assert_not_called()

    def test_a_game_action_survives_alongside_vision(self, chat_manager):
        sentence = _sentence('mantella_npc_vision', 'mantella_npc_follow')
        chat_manager._ChatManager__apply_internal_sentence_actions(sentence)
        assert sentence.actions == [{'identifier': 'mantella_npc_follow'}]
