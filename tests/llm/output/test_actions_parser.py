"""An action keyword that stands for a command must not leave dialogue behind.

Vision asks Mantella for a screenshot. The model, having written 'Vision:', would
then keep writing - and because the parser only removed the keyword, every
sentence after it was synthesised and spoken as the NPC's own words. Listen is
the opposite case: its keyword prefixes a line the NPC really does say.
"""
import pytest
from unittest.mock import MagicMock

from src.character_manager import Character
from src.conversation.action import Action
from src.llm.output.actions_parser import actions_parser
from src.llm.output.output_parser import sentence_generation_settings
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum


def _action(name: str, suppress_response: bool) -> Action:
    return Action(f"mantella_npc_{name.lower()}", name, name, "", "", False, False,
                  True, True, False, suppress_response)


@pytest.fixture
def speaker():
    char = MagicMock(spec=Character)
    char.name = "TestNPC"
    return char


@pytest.fixture
def settings(speaker):
    return sentence_generation_settings(speaker)


@pytest.fixture
def parser():
    return actions_parser([_action("Vision", True), _action("Listen", False)])


def _feed(parser, text: str, speaker, settings) -> SentenceContent:
    content = SentenceContent(speaker, text, SentenceTypeEnum.SPEECH)
    modified, _ = parser.modify_sentence_content(content, None, settings)
    return modified


class TestSuppressingAction:
    def test_the_keyword_still_triggers_the_action(self, parser, speaker, settings):
        modified = _feed(parser, "Vision:", speaker, settings)
        assert {'identifier': 'mantella_npc_vision'} in modified.actions

    def test_text_on_the_keyword_line_is_dropped(self, parser, speaker, settings):
        modified = _feed(parser, "Vision: You are standing in front of the bar.", speaker, settings)
        assert modified.text == ""

    def test_generation_stops(self, parser, speaker, settings):
        _feed(parser, "Vision:", speaker, settings)
        assert settings.stop_generation is True

    def test_later_sentences_are_dropped_too(self, parser, speaker, settings):
        """Whatever already arrived in the same chunk is narration, not dialogue."""
        _feed(parser, "Vision:", speaker, settings)
        modified = _feed(parser, "The world has turned completely, impossibly dark.", speaker, settings)
        assert modified.text == ""


class TestNonSuppressingAction:
    def test_dialogue_after_the_keyword_survives(self, parser, speaker, settings):
        modified = _feed(parser, "Listen: Take your time.", speaker, settings)
        assert modified.text == "Take your time."

    def test_generation_continues(self, parser, speaker, settings):
        _feed(parser, "Listen: Take your time.", speaker, settings)
        assert settings.stop_generation is False

    def test_a_plain_sentence_is_untouched(self, parser, speaker, settings):
        modified = _feed(parser, "Good to see you.", speaker, settings)
        assert modified.text == "Good to see you."
