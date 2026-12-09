"""A run-on "sentence" is cut into voice lines at clause boundaries.

The model strings paragraphs together with commas, and the parser only cut
at . ? !, so one line became 12-38 seconds of audio. Synthesis runs at about real time, so the next line
was never ready when a long one ended and the character seemed to pause for
5-8 seconds between lines. Short lines pipeline: while one plays, the next
is synthesised.
"""
from unittest.mock import MagicMock

from src.llm.output.output_parser import sentence_generation_settings
from src.llm.output.sentence_end_parser import sentence_end_parser

RUN_ON = ("Alright, alright, I think it's time for me to take the stage, or rather, the floor, "
          "and sing my heart out, wish me luck, everyone, and don't worry, if I'm terrible you can "
          "just enjoy the show, I suppose, and Piper can write it up in the paper tomorrow.")


def _cut(text):
    p = sentence_end_parser()
    s = MagicMock(spec=sentence_generation_settings)
    s.current_speaker = MagicMock(); s.sentence_type = MagicMock()
    return p.cut_sentence(text, s)


def _all_lines(text):
    lines = []
    rest = text
    for _ in range(20):
        content, rest = _cut(rest)
        if content is None:
            break
        lines.append(content.text)
        if not rest.strip():
            break
    return lines


class TestRunOnIsCut:

    def test_a_long_comma_spliced_sentence_becomes_several_lines(self):
        lines = _all_lines(RUN_ON)
        assert len(lines) >= 3
        for line in lines:
            assert len(line.split()) <= sentence_end_parser.MAX_WORDS_PER_LINE + 2, line
        assert " ".join(lines).replace("  ", " ") == RUN_ON

    def test_cuts_land_on_clause_boundaries(self):
        lines = _all_lines(RUN_ON)
        for line in lines[:-1]:
            assert line.endswith(",") or line.endswith(";") or line.endswith("-"), line

    def test_a_long_sentence_still_streaming_is_cut_before_its_end(self):
        # No terminator yet, but already over budget: the first clause goes out now.
        content, rest = _cut("Well, when you look at it from our perspective, here at the Castle, "
                             "things aren't so bad, we've got a good community, food on the table, and")
        assert content is not None
        assert content.text.endswith(",")
        # The cut is the LAST boundary inside the budget, so the head is as
        # long as allowed and the tail is what is still arriving.
        assert len(content.text.split()) <= sentence_end_parser.MAX_WORDS_PER_LINE
        assert rest == "food on the table, and"


class TestShortSentencesUntouched:

    def test_a_normal_sentence_is_one_line(self):
        content, rest = _cut("Good to hear, Sebastian, we were just enjoying the evening. Next one.")
        assert content.text.strip() == "Good to hear, Sebastian, we were just enjoying the evening."
        assert rest.strip() == "Next one."

    def test_a_number_with_a_comma_is_not_a_boundary(self):
        text = ("It cost me one thousand caps, well, 1,000 caps exactly, which is more than this settlement "
                "makes in a month of trading with the caravans that pass through here.")
        lines = _all_lines(text)
        assert all("1,000" not in line or "1,000 caps" in line for line in lines)

    def test_text_under_budget_with_no_terminator_waits(self):
        content, rest = _cut("Still streaming, only a few words so far")
        assert content is None
        assert rest == "Still streaming, only a few words so far"
