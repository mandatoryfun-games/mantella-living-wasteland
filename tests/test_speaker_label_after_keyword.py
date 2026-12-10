"""Two ways a group reply could lose its speaker.

- An action keyword line followed by "Name: [mood: X] ..." - only the text before the FIRST colon
  was tried as a name, so the speaker label was spoken aloud in another character's voice.
- A misspelled name of a present character dropped that character's half of the reply as
  "someone not in the conversation".
"""
import copy

from src.characters_manager import Characters
from src.llm.output.change_character_parser import change_character_parser
from src.llm.output.output_parser import sentence_generation_settings


def _two(example):
    eugene = copy.copy(example)
    eugene.name = "Eugene Rowe"
    deacon = copy.copy(example)
    deacon.name = "Deacon"
    chars = Characters()
    chars.add_or_update_character(eugene)
    chars.add_or_update_character(deacon)
    return eugene, deacon, chars


def test_keyword_then_label_switches_speaker_and_keeps_the_keyword(example_skyrim_npc_character):
    eugene, deacon, chars = _two(example_skyrim_npc_character)
    p = change_character_parser(chars, reserved_words=["EndConversation"])
    s = sentence_generation_settings(eugene)
    cut, rest = p.cut_sentence("EndConversation:\nDeacon: Wonder if the radio's got anything.", s)
    assert s.current_speaker is deacon
    assert "Deacon:" not in rest
    assert rest.strip().startswith("EndConversation:")          # the actions parser still sees it


def test_misspelled_present_name_is_that_character(example_skyrim_npc_character):
    eugene, deacon, chars = _two(example_skyrim_npc_character)
    p = change_character_parser(chars)
    s = sentence_generation_settings(eugene)
    cut, rest = p.cut_sentence("Decon: Watch your back out there.", s)
    assert s.current_speaker is deacon
    assert rest.strip() == "Watch your back out there."


def test_a_real_stranger_is_still_not_matched(example_skyrim_npc_character):
    eugene, deacon, chars = _two(example_skyrim_npc_character)
    p = change_character_parser(chars)
    s = sentence_generation_settings(eugene)
    p.cut_sentence("Preston: We need to help them.", s)
    assert s.current_speaker is eugene
