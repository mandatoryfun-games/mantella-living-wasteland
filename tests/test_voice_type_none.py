"""A null voice type must not lose the character.

Papyrus normally sends "[VoiceType <NPCFCait (0007924A)>]". Sometimes it
sends the string "None" - the radio relay is a disabled actor whose fields
decay that way, and it is not the only case.

game_manager already guards its own parse of that field, and
find_best_voice_model guards all three of its parses. load_external_character_info
did not: a bare `.split('<')[1]` on "None" raises IndexError, which is caught
several frames up and logged as "Error loading character: list index out of
range". The character is then dropped entirely, and the conversation carries
on with nobody in it - the log shows "Skipping prompt regeneration - no NPC
characters present yet" immediately afterwards.
"""
import pytest

from src.games.fallout4 import voice_model_name_from


class TestParsingTheVoiceType:

    def test_the_normal_form(self):
        assert voice_model_name_from(
            "[VoiceType <NPCFCait (0007924A)>]") == "NPCFCait"

    def test_the_form_without_an_id(self):
        assert voice_model_name_from("[VoiceType <NPCMNickValentine>]") \
            == "NPCMNickValentine"

    @pytest.mark.parametrize("raw", ["None", "none", "", "   ", None])
    def test_nothing_useful_does_not_raise(self, raw):
        # The whole point: this used to take the character with it.
        assert voice_model_name_from(raw) == ""

    def test_a_bare_name_is_taken_as_is(self):
        assert voice_model_name_from("NPCFPiper") == "NPCFPiper"

    def test_brackets_without_angles(self):
        assert voice_model_name_from("[VoiceType]") == "VoiceType"

    def test_it_never_raises_on_anything(self):
        for raw in ("<", ">", "<>", "[<]", "()", "< >", "[VoiceType <>]",
                    "\\x00", "a" * 500):
            voice_model_name_from(raw)


class TestTheCallerUsesIt:

    def test_load_external_character_info_no_longer_splits_blind(self):
        import inspect
        from src.games.fallout4 import Fallout4
        source = inspect.getsource(Fallout4.load_external_character_info)
        assert "ingame_voice_model.split('<')[1]" not in source, \
            "still splits an unchecked voice type"
        assert "voice_model_name_from" in source

    def test_no_unguarded_split_remains_in_the_module(self):
        import pathlib
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / "src/games/fallout4.py").read_text(encoding="utf-8")
        for line_number, line in enumerate(source.splitlines(), 1):
            if ".split('<')[1]" in line and "if '<' in" not in line:
                assert "voice_model_name_from" in line or "race" in line, (
                    f"fallout4.py:{line_number} splits on '<' unguarded: "
                    f"{line.strip()}")
