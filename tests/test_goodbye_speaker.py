"""The goodbye must come from the right NPC, and without a name in front.

The failure looked like this: goodbyes for three different settlers all came
back as "<Companion>: Stay safe out there." - one companion's name in front,
spoken by the wrong character.

Two faults with one symptom. The generated goodbye never passes through the
output parser chain that strips speaker prefixes from ordinary dialogue, so
the "<Name>:" label was spoken aloud. And the side thread built for it carries the
conversation history, which is formatted "Name: line" - so the model both
copies that format and continues as whoever spoke last, rather than as the
character who is actually saying goodbye.
"""
import pytest

from src.goodbye import choose_goodbye, GOODBYE_INSTRUCTION, instruction_for


class TestThePrefixIsStripped:

    @pytest.mark.parametrize("raw, expected", [
        ("MacCready: Stay safe out there.", "Stay safe out there."),
        ("Cait: Watch yourself.", "Watch yourself."),
        ("Nick Valentine: Keep your head down.", "Keep your head down."),
        ("Pilot Kessler: Clear skies.", "Clear skies."),
        ("  Piper:   See you around.  ", "See you around."),
    ])
    def test_a_leading_speaker_name_goes(self, raw, expected):
        assert choose_goodbye(lambda: raw, "Goodbye.") == expected

    def test_an_ordinary_line_is_untouched(self):
        assert choose_goodbye(lambda: "Stay safe out there.",
                              "Goodbye.") == "Stay safe out there."

    def test_a_colon_mid_sentence_survives(self):
        line = "One thing: watch the ferals."
        assert choose_goodbye(lambda: line, "Goodbye.") == line

    def test_a_time_is_not_a_speaker(self):
        line = "Be back by 5:30."
        assert choose_goodbye(lambda: line, "Goodbye.") == line

    def test_stripping_everything_falls_back(self):
        # A bare speaker label with nothing after it is not a goodbye.
        assert choose_goodbye(lambda: "MacCready:", "Farewell.") == "Farewell."


class TestTheInstructionNamesTheSpeaker:

    def test_the_npc_is_named(self):
        text = instruction_for("Flora Keene")
        assert "Flora Keene" in text

    def test_it_forbids_the_name_prefix(self):
        text = instruction_for("Flora Keene")
        assert "prefix" in text.lower() or "do not begin" in text.lower()

    def test_it_still_carries_the_original_rules(self):
        text = instruction_for("Cait")
        for rule in ("parting line", "dozen words"):
            assert rule in text

    def test_no_name_still_produces_an_instruction(self):
        assert instruction_for("").strip()
        assert instruction_for(None).strip()

    def test_the_constant_is_kept_for_compatibility(self):
        assert GOODBYE_INSTRUCTION.strip()
