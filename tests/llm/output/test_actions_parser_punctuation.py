"""An action keyword ending in a full stop was spoken aloud as dialogue.

Observed in game: an NPC said "End Conversation dot". The LLM had written
`EndConversation.` instead of `EndConversation:`, the matcher only ever looked
for `keyword + ":"`, so it fell through to TTS - which pronounces the trailing
period as the word "dot".

The looser match has to stay narrow: `Vision` and `Listen` are ordinary English
words, so matching them before any full stop would swallow a real line like
"I have blurry vision." Matching only when the WHOLE sentence is the keyword
keeps that safe.
"""
import pytest

from src.conversation.action import Action
from src.llm.output.actions_parser import actions_parser
from src.llm.sentence_content import SentenceContent


def _action(identifier: str, keyword: str, suppress: bool = False) -> Action:
    return Action(identifier=identifier, name=keyword, keyword=keyword,
                  description="", prompt_text="", requires_response=False,
                  is_interrupting=False, one_on_one=True, multi_npc=True,
                  radiant=False, suppress_response=suppress)


ACTIONS = [
    _action("mantella_end_conversation", "EndConversation", suppress=True),
    _action("mantella_npc_vision", "Vision", suppress=True),
]


def _parse(text: str):
    parser = actions_parser(ACTIONS)
    content = SentenceContent(None, text, None, False)  # speaker, text, voice, narration
    out, _ = parser.modify_sentence_content(content, None, _Settings())
    return out


class _Settings:
    stop_generation = False


class TestKeywordPunctuation:
    def test_colon_form_still_works(self):
        out = _parse("EndConversation:")
        assert out.actions and out.actions[0]["identifier"] == "mantella_end_conversation"
        assert out.text == ""

    def test_full_stop_form_is_recognised(self):
        """The reported bug: spoken aloud as 'End Conversation dot'."""
        out = _parse("EndConversation.")
        assert out.actions and out.actions[0]["identifier"] == "mantella_end_conversation"
        assert out.text == "", "must not reach TTS"

    def test_bare_keyword_is_recognised(self):
        out = _parse("EndConversation")
        assert out.actions and out.actions[0]["identifier"] == "mantella_end_conversation"

    def test_ordinary_word_ending_a_line_is_left_alone(self):
        """'Vision' is a real word - this must stay dialogue."""
        out = _parse("The rads have left me with blurry vision.")
        assert not out.actions
        assert out.text == "The rads have left me with blurry vision."

    def test_keyword_as_a_word_mid_sentence_is_left_alone(self):
        out = _parse("My vision. It comes and goes.")
        assert not out.actions
