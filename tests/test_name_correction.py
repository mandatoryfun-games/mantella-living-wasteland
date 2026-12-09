"""Whisper mishears a companion's name (e.g. "Kate" for "Cait"), and the NPC corrects
the player for it.

The correction map used to be built only when the name appeared in the Whisper
prompt - that is, when that character was in the conversation. But the player talks
*about* absent companions constantly, and those are
exactly the lines that reached the LLM misspelt and got corrected back.
"""
import pytest

from src.stt import Transcriber


class TestAlwaysActive:
    def test_absent_companion_is_still_corrected(self):
        """The whole point: the misheard companion is not in the conversation being transcribed."""
        corrections = Transcriber._build_name_corrections("Curie, Piper, Diamond City.")
        assert corrections.get("kate") == "Cait"

    def test_present_companion_still_corrected(self):
        corrections = Transcriber._build_name_corrections("Cait, Coastal Cottage.")
        assert corrections.get("kate") == "Cait"

    def test_an_empty_prompt_still_yields_corrections(self):
        assert Transcriber._build_name_corrections("").get("dance") == "Danse"


class TestWordBoundaries:
    def test_a_name_inside_another_word_is_left_alone(self):
        t = Transcriber.__new__(Transcriber)
        t._name_corrections = {"dance": "Danse"}
        assert t._apply_name_corrections("they held a dancehall meeting") == "they held a dancehall meeting"

    def test_the_standalone_word_is_corrected(self):
        t = Transcriber.__new__(Transcriber)
        t._name_corrections = {"dance": "Danse"}
        assert t._apply_name_corrections("Dance is outside") == "Danse is outside"
