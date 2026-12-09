"""A period before a digit is a decimal point, not a full stop.

Ammunition calibres are written .308, .38, .45, and the parser cut at the first
terminator it found - so "Got plenty of .308, but 10mm's drying up." became
"Got plenty of ." followed by "308, but 10mm's drying up.". Nine lines in one
evening ended on a dangling number.
"""
from unittest.mock import MagicMock

from src.llm.output.sentence_end_parser import sentence_end_parser
from src.llm.output.output_parser import sentence_generation_settings


def _cut(text):
    p = sentence_end_parser()
    s = MagicMock(spec=sentence_generation_settings)
    s.current_speaker = MagicMock()
    s.sentence_type = MagicMock()
    return p.cut_sentence(text, s)


class TestCalibreIsNotASentenceEnd:

    def test_calibre_mid_sentence_does_not_cut(self):
        content, rest = _cut("Got plenty of .308, but 10mm's drying up.")
        assert content is not None
        assert content.text.strip() == "Got plenty of .308, but 10mm's drying up."
        assert rest.strip() == ""

    def test_sentence_after_a_calibre_still_cuts_normally(self):
        content, rest = _cut("I've got those .38 rounds. Always a steady seller.")
        assert content is not None
        assert content.text.strip() == "I've got those .38 rounds."
        assert rest.strip() == "Always a steady seller."

    def test_two_calibres_in_one_sentence(self):
        content, rest = _cut("Stocked up on .45 and .308 both. Good week.")
        assert content is not None
        assert content.text.strip() == "Stocked up on .45 and .308 both."

    def test_a_normal_sentence_is_unaffected(self):
        content, rest = _cut("Turrets did their job. But holding ain't winning.")
        assert content is not None
        assert content.text.strip() == "Turrets did their job."
        assert rest.strip() == "But holding ain't winning."

    def test_ellipsis_behaviour_is_preserved(self):
        content, rest = _cut("Wait... I'm coming... hold on. And then more.")
        assert content is not None
        assert content.text.strip() == "Wait... I'm coming... hold on."
