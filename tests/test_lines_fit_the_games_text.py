"""Every voice line fits the game's text field. Fallout 4 shows at most 148 bytes of a line and cuts a longer
one at 144 with "..." after it, mid-phrase, while the voice says the whole thing: Deacon's "Hey, Sebastian.
It's been a couple of weeks, so I figured I'd check in and make sure you haven't accidentally walked into a
Mirelurk nest or something." (148 bytes, the short greeting joined to the long sentence) read as nonsense."""
from unittest.mock import MagicMock

import pytest

from src.llm.output.output_parser import sentence_generation_settings
from src.llm.output.sentence_end_parser import sentence_end_parser
from src.llm.output.sentence_length_parser import sentence_length_parser
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
from tests.test_reply_behaviour import chunkings, party, pipeline  # noqa: F401  (fixtures)

LIMIT = sentence_end_parser.MAX_BYTES_PER_LINE
LONG = ("It's been a couple of weeks, so I figured I'd check in and make sure you haven't accidentally walked "
        "into a Mirelurk nest or something stupid like that.")                                   # 152 bytes
NO_BOUNDARY = ("I figured I would check in and make sure you have not accidentally walked into a Mirelurk nest "
               "or something equally stupid and painful out there today.")                       # 151 bytes


def _lines(text):
    p = sentence_end_parser()
    s = MagicMock(spec=sentence_generation_settings)
    s.current_speaker = MagicMock()
    s.sentence_type = MagicMock()
    out, rest = [], text
    for _ in range(10):
        content, rest = p.cut_sentence(rest, s)
        if content is None:
            break
        out.append(content.text)
    return out


class TestALineOverTheGamesLimitIsCut:

    def test_at_a_clause_boundary_even_an_early_one(self):
        lines = _lines(LONG)
        assert lines[0] == "It's been a couple of weeks," and len(lines) == 2
        assert all(len(l.encode()) <= LIMIT for l in lines), lines

    def test_at_the_last_space_when_it_has_no_boundary(self):
        lines = _lines(NO_BOUNDARY)
        assert len(lines) == 2 and " ".join(lines) == NO_BOUNDARY
        assert all(len(l.encode()) <= LIMIT for l in lines), lines

    def test_a_boundary_sitting_right_on_the_limit_is_not_taken(self):
        # the comma is the character after the last one that fits: the head with it was one byte over
        text = "abcdefghij " * 12 + "abcdefgh" + ", then the rest."
        assert len(text[:LIMIT].encode()) == LIMIT and text[LIMIT] == ","
        lines = _lines(text)
        assert len(lines) == 2 and all(len(l.encode()) <= LIMIT for l in lines), [len(l.encode()) for l in lines]

    def test_a_line_within_the_limit_is_left_whole(self):
        assert _lines(LONG[:-23] + ".") == [LONG[:-23] + "."]


class TestShortLinesAreNotJoinedPastTheLimit:

    def _content(self, text, speaker):
        return SentenceContent(speaker, text, SentenceTypeEnum.SPEECH, False)

    def test_the_greeting_stays_its_own_line(self):
        joiner, deacon = sentence_length_parser(min_words_tts=4), MagicMock()
        hey, long = self._content("Hey, Sebastian.", deacon), self._content(LONG[:-23] + ".", deacon)
        parsed, pending = joiner.modify_sentence_content(long, hey, MagicMock())
        assert parsed is hey and pending is long            # not merged: 148 bytes together

    def test_short_lines_that_fit_still_join(self):
        joiner, deacon = sentence_length_parser(min_words_tts=4), MagicMock()
        hey, more = self._content("Hey, Sebastian.", deacon), self._content("Good to see you.", deacon)
        parsed, pending = joiner.modify_sentence_content(more, hey, MagicMock())
        assert parsed is hey and pending is None and parsed.text == "Hey, Sebastian. Good to see you."


class TestThroughTheReply:

    @pytest.mark.parametrize("how", ["whole", "words"])
    def test_every_spoken_line_fits_the_game(self, pipeline, party, how):
        reply = "Deacon: Hey, Sebastian. " + LONG[:-23] + ". What's the word out there?"
        out = pipeline(chunkings(reply)[how], party, "Deacon")
        texts = [t for _, t, _ in out["spoken"] if t.strip()]
        assert texts and all(len(t.encode()) < 148 for t in texts), texts
        assert "".join(texts).replace(" ", "") == reply.replace("Deacon: ", "").replace(" ", "")
