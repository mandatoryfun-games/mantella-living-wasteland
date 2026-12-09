"""An ellipsis is a pause, not the end of a sentence.

The parser treated any run of '.' as a terminator, so "Wait... I'm coming...
hold on." became three separate voice lines, each with its own TTS call and
playback. Hesitant dialogue is full of ellipses, so it fragmented worst exactly
where it was used most - 18 spoken lines in 65 seconds, which read as spam."""
from src.llm.output.sentence_end_parser import sentence_end_parser
from src.llm.output.output_parser import sentence_generation_settings
from unittest.mock import MagicMock


def _cut(text):
    p = sentence_end_parser()
    s = MagicMock(spec=sentence_generation_settings)
    s.current_speaker = MagicMock(); s.sentence_type = MagicMock()
    return p.cut_sentence(text, s)


class TestEllipsisIsAPause:

    def test_mid_sentence_ellipsis_does_not_cut(self):
        content, rest = _cut("Wait... I'm coming... hold on. And then more.")
        assert content is not None
        assert content.text.strip() == "Wait... I'm coming... hold on."

    def test_trailing_ellipsis_with_nothing_after_still_yields(self):
        content, rest = _cut("Yes... all of it...")
        assert content is not None
        assert content.text.strip() == "Yes... all of it..."
        assert rest.strip() == ""

    def test_two_dots_also_treated_as_a_pause(self):
        content, _ = _cut("Wait.. what are you doing. Really.")
        assert content.text.strip() == "Wait.. what are you doing."


class TestNormalPunctuationUnaffected:

    def test_full_stop_still_cuts(self):
        content, rest = _cut("First one. Second one.")
        assert content.text.strip() == "First one."
        assert rest.strip() == "Second one."

    def test_question_mark_still_cuts(self):
        content, rest = _cut("You okay? Looks rough.")
        assert content.text.strip() == "You okay?"

    def test_exclamation_still_cuts(self):
        content, rest = _cut("Watch out! Behind you.")
        assert content.text.strip() == "Watch out!"

    def test_no_terminator_returns_nothing(self):
        content, rest = _cut("unfinished text with no end")
        assert content is None
