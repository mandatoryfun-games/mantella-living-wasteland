import re
import unicodedata
from src.llm.output.output_parser import output_parser, sentence_generation_settings
from src.llm.sentence_content import SentenceContent


class sentence_end_parser(output_parser):
    """Class to cut the LLM output at the end of a sentence."""
    def __init__(self, end_of_sentence_chars: list[str] = ['.', '?', '!', ';', '。', '？', '！', '；']) -> None:
        super().__init__()
        self.__end_of_sentence_chars = [unicodedata.normalize('NFKC', char) for char in end_of_sentence_chars]
        base_regex_def = "^.*?[{sentence_end_chars}]+"
        self.__sentence_end_reg = re.compile(base_regex_def.format(sentence_end_chars = "\\" + "\\".join(self.__end_of_sentence_chars)))

    # A voice line longer than this is cut at a clause boundary. The model
    # strings whole paragraphs together with commas - "Alright, alright, I
    # think it's time for me to take the stage, or rather, the floor, and
    # sing my heart out, wish me luck, everyone, and don't worry, ..." - and
    # each such "sentence" became one 12-38 s voice line. Synthesis runs at about real time, so the
    # next line was never ready when a long one ended: 5-8 s of dead air
    # between lines, heard as the character "pausing". Short lines pipeline.
    MAX_WORDS_PER_LINE = 22
    MIN_WORDS_BEFORE_CUT = 8
    # Fallout 4 shows at most 148 bytes of a line: a longer one was cut by the game at 144 with "..." after
    # it, mid-phrase, while the voice said the whole thing ("...walked into a Mirelurk nest or s...")
    MAX_BYTES_PER_LINE = 140
    MIN_WORDS_BEFORE_A_FORCED_CUT = 3
    _CLAUSE_BOUNDARY = re.compile(r",\s|;\s|\s[-–—]\s")

    def cut_sentence(self, output: str, current_settings: sentence_generation_settings) -> tuple[SentenceContent | None, str]:
        match = self.__sentence_end_reg.match(output)
        if not match:
            long_cut = self.__cut_long(output)
            if long_cut:
                head, tail = long_cut
                return SentenceContent(current_settings.current_speaker, head, current_settings.sentence_type, False), tail
            return None, output

        matched_text = match.group()
        rest = output.removeprefix(matched_text)

        # An ellipsis is a pause, not an ending. Any run of dots used to terminate a
        # sentence, so "Wait... I think... yes, this way." became three voice lines,
        # each with its own synthesis and playback - a line every two seconds. Keep
        # extending past a trailing ellipsis until a real terminator, or the text
        # runs out (a reply that genuinely ends on a trailing off still gets spoken).
        # A calibre - ".308", ".45", ".38" - puts a period in front of a digit,
        # and the non-greedy match above stops dead on it: "Got plenty of ."
        # followed by "308, but 10mm's drying up.". Extend past those too.
        while rest and (self.__ends_with_ellipsis(matched_text)
                        or self.__ends_mid_number(matched_text, rest)):
            next_match = self.__sentence_end_reg.match(rest)
            if not next_match:
                break
            matched_text += next_match.group()
            rest = rest.removeprefix(next_match.group())

        long_cut = self.__cut_long(matched_text)
        if long_cut:
            head, tail = long_cut
            return SentenceContent(current_settings.current_speaker, head, current_settings.sentence_type, False), tail + rest

        return SentenceContent(current_settings.current_speaker, matched_text, current_settings.sentence_type, False), rest

    @classmethod
    def __cut_long(cls, text: str) -> tuple[str, str] | None:
        """Split a run-on at the last clause boundary inside the word budget.

        Returns (head, tail) or None when the text fits or has no boundary
        to cut at. A comma inside a number ("1,000") is not a boundary: the
        boundary needs whitespace after it.
        """
        words = list(re.finditer(r"\S+", text))
        over_bytes = len(text.encode("utf-8")) > cls.MAX_BYTES_PER_LINE
        if len(words) <= cls.MAX_WORDS_PER_LINE and not over_bytes:
            return None
        limit = words[cls.MAX_WORDS_PER_LINE - 1].end() if len(words) > cls.MAX_WORDS_PER_LINE else len(text)
        if over_bytes:
            # the game's limit, in characters of this text
            limit = min(limit, len(text.encode("utf-8")[:cls.MAX_BYTES_PER_LINE].decode("utf-8", "ignore")))
        min_pos = words[min(cls.MIN_WORDS_BEFORE_CUT, len(words)) - 1].end()
        best = None
        first_after = None
        for m in cls._CLAUSE_BOUNDARY.finditer(text):
            if m.end() < min_pos:
                continue
            if m.start() < limit:           # the boundary's own character must fit too (at the limit it was one byte over)
                best = m.end()
            elif first_after is None:
                first_after = m.end()
        if best is None and over_bytes:
            # the game's limit is not a budget to stretch: a boundary after fewer words, failing that the
            # last space inside it - a pause mid-phrase beats a subtitle cut to nonsense
            floor = words[min(cls.MIN_WORDS_BEFORE_A_FORCED_CUT, len(words)) - 1].end()
            inside = [m.end() for m in cls._CLAUSE_BOUNDARY.finditer(text) if floor <= m.end() and m.start() < limit]
            spaces = [m.end() for m in re.finditer(r"\s+", text) if floor <= m.end() <= limit]
            best = (inside or spaces or [None])[-1]
        # No boundary inside the budget: take the first one after it rather
        # than none at all, as long as it is not most of the way to the end.
        if best is None and first_after is not None and first_after < len(text) * 0.75:
            best = first_after
        if best is None:
            return None
        head = text[:best].rstrip()
        tail = text[best:].lstrip()
        if not tail:
            return None
        return head, tail

    @staticmethod
    def __ends_mid_number(text: str, rest: str) -> bool:
        """True when the match stopped on a decimal point rather than a full stop.

        The digit must follow immediately - "cost 5. 38 people saw" is two
        real sentences and keeps its break.
        """
        return text.endswith(".") and rest[:1].isdigit()

    @staticmethod
    def __ends_with_ellipsis(text: str) -> bool:
        stripped = text.rstrip()
        if stripped.endswith("…"):
            return True
        trailing = len(stripped) - len(stripped.rstrip("."))
        return trailing >= 2

    def modify_sentence_content(self, cut_content: SentenceContent, last_content: SentenceContent | None, settings: sentence_generation_settings) -> tuple[SentenceContent | None, SentenceContent | None]:
        return cut_content, last_content
    
    def get_cut_indicators(self) -> list[str]:
        return self.__end_of_sentence_chars
