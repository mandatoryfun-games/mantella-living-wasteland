"""The speaker-prefix parser must match the name the LLM was GIVEN.

The prompt introduces characters by `prompt_name` (conversation_type.py
builds it from get_all_prompt_names), but change_character_parser built its
permutations from `actor.name`. Those differ for every generic NPC - the
registry assigns "Phil Crane" as prompt_name while `name` stays the game's
own - and for any overridden character.

So the model writes "Phil Crane:" exactly as instructed, nothing matches,
and the whole line INCLUDING the literal prefix is handed to whoever was
added last - one character speaking another's line - and
it also leaves "Phil Crane:" in the spoken text.
"""
import types

from src.llm.output.change_character_parser import change_character_parser
from src.llm.output.output_parser import sentence_generation_settings


def character(name, prompt_name=None, player=False):
    return types.SimpleNamespace(
        name=name, prompt_name=prompt_name or name,
        is_player_character=player)


class FakeCollection:
    def __init__(self, chars):
        self.__chars = chars

    def get_all_characters(self):
        return list(self.__chars)


class TestItMatchesThePromptName:

    def test_a_generic_npc_is_matched_by_the_name_the_llm_was_given(self):
        settler = character("Sturges", prompt_name="Phil Crane")
        parser = change_character_parser(FakeCollection([settler]))
        matched, rest = parser._change_character_parser__try_match_character("Phil Crane")
        assert matched is settler
        assert rest == ""

    def test_the_underlying_name_still_matches(self):
        settler = character("Sturges", prompt_name="Phil Crane")
        parser = change_character_parser(FakeCollection([settler]))
        matched, _ = parser._change_character_parser__try_match_character("Sturges")
        assert matched is settler

    def test_a_plain_character_is_unaffected(self):
        piper = character("Piper")
        parser = change_character_parser(FakeCollection([piper]))
        matched, _ = parser._change_character_parser__try_match_character("Piper")
        assert matched is piper

    def test_a_surname_of_the_prompt_name_matches(self):
        settler = character("Sturges", prompt_name="Phil Crane")
        parser = change_character_parser(FakeCollection([settler]))
        matched, _ = parser._change_character_parser__try_match_character("Crane")
        assert matched is settler

    def test_an_unknown_name_still_matches_nobody(self):
        piper = character("Piper")
        parser = change_character_parser(FakeCollection([piper]))
        matched, _ = parser._change_character_parser__try_match_character("Hancock")
        assert matched is None
