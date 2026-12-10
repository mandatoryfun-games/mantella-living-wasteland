"""What a model wraps around a memory never reaches the prompt.

Models write preambles: a diary entry beginning "Here's my attempt at
writing a diary entry as <character> from Fallout 4, based on the provided
conversation summaries:" and an arc beginning "**Diary Entry**".
Both were read back into every prompt as the character's own words. And the
arc tier held five successive rewrites of the same identity per companion.
"""
import sqlite3

from src.remember.clean import clean_memory_text


class TestCleaning:

    def test_a_preamble_line_is_dropped(self):
        text = ("Here's my attempt at writing a diary entry as Piper from Fallout 4, "
                "based on the provided conversation summaries:\n\nIt's been a wild few days.")
        assert clean_memory_text(text) == "It's been a wild few days."

    def test_a_bold_heading_is_dropped(self):
        assert clean_memory_text("**Diary Entry**\n\nI came to this island hardened.") == \
            "I came to this island hardened."

    def test_here_is_variants(self):
        for pre in ("Here is the summary:", "Sure! Here's a diary entry for Cait:",
                    "Certainly, here is Piper's entry:", "Summary:", "Character arc:"):
            assert clean_memory_text(pre + "\nI remember the fog.") == "I remember the fog."

    def test_ordinary_text_is_untouched(self):
        text = "Here's the thing about Nate: he never quits. I remember the fog.\nSecond line."
        assert clean_memory_text(text) == text

    def test_a_mid_text_here_is_is_not_a_preamble(self):
        text = "I remember the fog.\nHere's my attempt at a joke: it was cold."
        assert clean_memory_text(text) == text

    def test_empty(self):
        assert clean_memory_text("") == ""
        assert clean_memory_text(None) == ""


class TestTheDatabaseCleansOnSave:

    def test_all_three_tiers(self, tmp_path):
        from src.conversation.conversation_db import ConversationDB
        db = ConversationDB(str(tmp_path / "c.db"))
        db.save_summary("w", "Piper", "1", "Summary:\nI remember one.", 1.0, 2.0, game_days=3.0)
        db.save_diary_entry("w", "Piper", "1", "Here's my attempt at a diary entry:\nI remember two.",
                            0.0, 3.0, 1.0, 2.0)
        db.save_character_arc("w", "Piper", "1", "**Diary Entry**\n\nI remember three.", 0.0, 3.0, 1.0, 2.0)
        assert db.get_all_summaries("w", "Piper", "1")[0]["content"] == "I remember one."
        assert db.get_all_diary_entries("w", "Piper", "1")[0]["content"] == "I remember two."
        assert db.get_all_character_arcs("w", "Piper", "1")[0]["content"] == "I remember three."


class TestTheArcTierIsSmall:

    def test_two_arcs_three_diaries(self):
        from src.remember.summaries import Summaries
        assert Summaries.MAX_ARCS == 2
        assert Summaries.MAX_DIARIES == 3
        assert Summaries.RECENT_GUARANTEED == 2
