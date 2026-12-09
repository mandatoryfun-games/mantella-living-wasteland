"""With no speech indicators configured, a quoted word inside a line is just a word.

A line such as '...my "exploits" on the road...' must not reach the voice as
only its quoted words. With quotation marks taken as the start of speech,
everything unquoted became narration and was cut. When the speech indicators
are configured empty, the parser must leave quotation marks alone while still
cutting asterisk narration.
"""
from src.llm.output.narration_parser import narration_parser
from src.llm.output.output_parser import sentence_generation_settings, MarkedTextStateEnum
from src.llm.sentence_content import SentenceTypeEnum


def _settings():
    s = sentence_generation_settings.__new__(sentence_generation_settings)
    s.current_speaker = None
    s.current_text_state = MarkedTextStateEnum.UNMARKED
    s.sentence_type = SentenceTypeEnum.SPEECH
    s.unmarked_text = SentenceTypeEnum.SPEECH
    return s


class TestQuotesIgnored:

    def test_a_quoted_word_does_not_split_the_line(self):
        parser = narration_parser(["*", "(", "["], ["*", ")", "]"], [], [])
        text = 'so I started telling them tales of my "exploits" on the road, and they bought it.'
        cut, rest = parser.cut_sentence(text, _settings())
        assert cut is None
        assert rest == text

    def test_asterisk_narration_is_still_marked(self):
        parser = narration_parser(["*", "(", "["], ["*", ")", "]"], [], [])
        settings = _settings()
        cut, rest = parser.cut_sentence("Fine. *she sighs* Fine.", settings)
        assert cut is not None and cut.text.strip() == "Fine."
        assert settings.current_text_state == MarkedTextStateEnum.MARKED_NARRATION


class TestTheOldBehaviourForReference:

    def test_with_quote_indicators_the_line_is_split(self):
        parser = narration_parser(["*", "(", "["], ["*", ")", "]"], ['"'], ['"'])
        text = 'tales of my "exploits" on the road.'
        cut, rest = parser.cut_sentence(text, _settings())
        assert cut is not None and cut.sentence_type == SentenceTypeEnum.NARRATION
