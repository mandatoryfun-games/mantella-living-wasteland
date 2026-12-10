import re

from src.llm.output import sound_marks
from src.llm.output.clean_sentence_parser import clean_sentence_parser


class sentence_accumulator:
    """Accumulates the token-wise output of an LLM into raw sentences.
    """
    # An outfit token, "[wear: Vault Suit]" / "[remove: armour]". Lifted out
    # of the stream BEFORE sentences are cut: the colon inside it is a cut
    # indicator, so left in place it was split into "[wear:" and "Vault
    # Suit]" and spoken as two fragments, and a trailing token with no full
    # stop after it was never released at all.
    # (v86) [use: ...] / [give: ...] the same way
    # (v104) and the bare moves: "[enter power armour]", "[exit power armor]", "[sit]", "[sit down]"
    MOVE = (r"\[\s*(?:(?:enter|exit|get\s+in(?:to)?|get\s+out\s+of|climb\s+in(?:to)?|climb\s+out\s+of|leave|step\s+out\s+of"
            r"|suit\s+up\s+in)\s+(?:the\s+|my\s+|your\s+)?power\s*armou?r|sit(?:\s+down)?|take\s+a\s+seat"
            r"|follow(?:\s+(?:me|you|the\s+player|along))?|come\s+along|come\s+with\s+(?:me|you)"
            r"|stay(?:\s+here)?|wait\s+here|stop\s+following|unfollow)\s*\]")
    TOKEN = re.compile(r"\[\s*(?:wear|put on|remove|take off|use|eat|drink|give|mood)\s*:[^\]\n]*\]|" + MOVE, re.IGNORECASE)
    # The token with the list punctuation the model hangs on it: "alright,
    # [wear: X], [wear: Y], now" left "alright, , , now" to be spoken.
    # A trailing comma goes with the token; runs of commas
    # that survive are collapsed afterwards.
    TOKEN_IN_LIST = re.compile(r"\s*(?:\[\s*(?:wear|put on|remove|take off|use|eat|drink|give|mood)\s*:[^\]\n]*\]|" + MOVE + r")\s*,?", re.IGNORECASE)

    # The model's way to say nothing (the idle nudge asks for it): lifted out like a token, so it is never
    # cleaned into "(pass)" and read out as narration. A reply that was only this has no line at all.
    PASS = re.compile(r"\[\s*pass\s*\]", re.IGNORECASE)

    # A sound the voice performs, written as a tag or an emote: "[chuckle]", "(sighs)", "*laughs softly*". Asked of
    # the voice (sound_tag) only when it has a tag for sounds; marked in place before any step reads the text
    # (sound_marks). Every later step takes brackets, parentheses and asterisks for a stage direction and cuts it.
    SOUND_GROUP = re.compile(r"\[([^\[\]\n]{1,40})\]|\(([^()\n]{1,40})\)|\*([^*\n]{1,40})\*")
    SOUND_HOLD_MAX = 40       # an opener this close to the end may still close as a sound: kept for the next chunk

    def __init__(self, cut_indicators: list[str], on_token=None, names=None, sound_tag=None) -> None:
        self.__sound_tag = sound_tag
        self.__sound_held: str = ""
        self.__cut_indicators = cut_indicators
        self.__cleaned_llm_output: str = ""
        base_regex_def = "^.*?[{sentence_end_chars}]+"
        self.__sentence_end_reg = re.compile(base_regex_def.format(sentence_end_chars = "\\" + "\\".join(cut_indicators)))
        self.__unparseable: str = ""
        self.__prepared_match: str = ""
        self.__cleaner = clean_sentence_parser()
        self.__on_token = on_token
        # Raw text held back from the cleaner while a "[" is open: a token
        # arrives split across chunks ("[wear: Vau" + "lt Suit]"), and the
        # cleaner strips brackets, so it has to be lifted before cleaning.
        self.__held: str = ""
        # who wrote each lifted token: the "Name:" label last seen
        # before it in the stream, one entry per token (None before any label). A token
        # rides on the NEXT sentence through the parsers - in a group that can be the
        # next speaker's ("A: Here. [give: Stimpak]\nB: Hm." asked B to give it).
        self.token_speakers: list = []
        # labels used to be read per CHUNK, anchored at its start: a label split across
        # chunks ("Ali" + "ce:") gave the label "ce", and a group reply on one line ("...
        # [remove: armour] B: ... C: ... [remove: armour]") never showed "C:" at a line
        # start at all - so each token went to the wrong speaker and C's change was never
        # made. Labels are now read from the whole stream so far, and
        # when the conversation's names are known only those count as labels.
        self.__stream: str = ""
        self.__ended = False
        self.__emitted = 0          # sentences handed out so far in this stream
        self.__names = {str(n).strip().lower() for n in (names or []) if str(n).strip()}
        self.__names |= {n.split()[-1] for n in self.__names if n.split()}

    # A "[" that has run this long without a "]" is not a token. A shorter limit lost long
    # tokens such as "[wear: Combat Armor Helmet, Combat Armor Chest Piece, ..., Combat Armor
    # Right Leg]": the open bracket was let through as text before the "]" arrived, the
    # cleaner stripped it, and the armour never went on.
    HOLD_MAX = 240

    # Nothing to say in it: "." left behind by a cut narration ("[chuckle]."), "..." alone
    # Sentence punctuation and space only: a narration marker ("*", "(", ")") or a quote is not
    # nothing - the parsers need it to open or close what it marks.
    PUNCTUATION_ONLY = re.compile(r"^[\s.,;:!?\u2026-]*$")

    # "Name:" at a line start, or after a sentence end (or a token's "]") on the same line
    LABEL = re.compile(r"(?:^|\n|[.!?\]][\"'\u201d)\]]*\s+)\s*([A-Za-z][A-Za-z0-9' -]{0,40}):")

    def __label_before(self, pos: int) -> str | None:
        """The last "Name:" label in the stream before pos; with names known, the last that is one."""
        found = None
        for m in self.LABEL.finditer(self.__stream[:pos]):
            label = m.group(1).strip()
            if self.__names and label.lower() not in self.__names and label.lower().split()[-1] not in self.__names:
                continue
            found = label
        return found

    def __mark_sounds(self, raw: str) -> str:
        """Each sound the voice performs, marked in place; an opener that may still close as one is held back."""
        if self.__sound_tag is None:
            return raw
        text = self.__sound_held + raw
        self.__sound_held = ""

        def _mark(m: re.Match) -> str:
            inner = next(g for g in m.groups() if g is not None)
            tag = self.__sound_tag(inner)
            return sound_marks.mark(tag) if tag else m.group(0)
        text = self.SOUND_GROUP.sub(_mark, text)
        # the earliest opener with no closer yet: "[chuck" or "*laughs so" on its way. An odd "*" is an opener.
        opens = [i for i in (text.rfind("["), text.rfind("(")) if i >= 0 and not any(c in text[i:] for c in "])")]
        if text.count("*") % 2:
            opens.append(text.rfind("*"))
        if opens:
            start = min(opens)
            tail = text[start:]
            if len(tail) <= self.SOUND_HOLD_MAX and "\n" not in tail:
                self.__sound_held = tail
                text = text[:start]
        return text

    def __lift_tokens(self, raw: str) -> str:
        """Pass through what is certainly not a token; lift complete tokens
        to on_token; keep an open bracket back for the next chunk."""
        text = self.__held + raw
        base = len(self.__stream) - len(self.__held)      # where text starts in the stream
        self.__stream += raw
        self.__held = ""
        if self.__on_token is None or "[" not in text:
            return self.PASS.sub(" ", text)
        def _lift(m: re.Match) -> str:
            self.token_speakers.append(self.__label_before(base + m.start()))
            self.__on_token(self.TOKEN.search(m.group(0)).group(0))
            return " "
        text = self.TOKEN_IN_LIST.sub(_lift, text)
        # the marker goes after the tokens: taken out first, it moved every token after it in the text, and
        # the label read from the stream at that place was the passing NPC's ("A: [pass] B: [mood: x]" gave
        # B's mood to A)
        text = self.PASS.sub(" ", text)
        text = re.sub(r"\s*,(?:\s*,)+", ",", text)      # ", , ," -> ","
        text = re.sub(r"\s+,", ",", text)               # "alright ," -> "alright,"
        text = re.sub(r"[ \t]{2,}", " ", text)          # the spaces the tokens stood in
        start = text.rfind("[")
        if start >= 0 and "]" not in text[start:]:
            open_part = text[start:]
            if len(open_part) <= self.HOLD_MAX:
                # a token, a sound tag or a stage direction: all close before long
                self.__held = open_part
                text = text[:start]
            else:
                # a stray "[" that never closed: its words go through without it. With it, the cleaner made
                # it "(" and the rest of the reply was cut as narration
                text = text[:start] + open_part[1:]
        return text
    
    def has_next_sentence(self) -> bool:
        if len(self.__prepared_match) > 0:
            return True
        
        while True:
            text = self.__cleaned_llm_output
            match = self.__sentence_end_reg.match(text)
            if not match:
                return False
            end = match.end()
            # a decimal point is no sentence end: "We're about 2.5 kilometers out" streamed
            # as "...about 2." + "5 kilometers..." was spoken as two lines, "We're about 2." and "5
            # kilometers out". The parser's own decimal check never saw the pair - it was split here.
            # An ellipsis is a pause, not an ending: sentence_end_parser's rule, which never saw the
            # pair either - "I don't know... maybe... the roads aren't safe." came out as three lines.
            while end < len(text):
                # "2.5", and a calibre: "plenty of .308" - a point with a digit after it and a digit or a
                # space (or the start) before it
                decimal = (text[end - 1] == "." and text[end].isdigit()
                           and (end < 2 or text[end - 2].isdigit() or text[end - 2].isspace()))
                if not decimal and not self.__ends_with_ellipsis(text[:end]):
                    break
                further = self.__sentence_end_reg.match(text[end:])
                if not further:
                    if self.__ended and not text[end:].strip():
                        break             # the reply ended on the pause ("..." and a space)
                    return False          # the rest of the sentence has not arrived; take_rest has it at the end
                if not decimal and ":" in further.group():
                    break                 # "Well... Deacon: ..." - a speaker label ends the line at the pause
                end += further.end()
            # the terminator run may not be over: "Wait..." streamed as "Wait." +
            # ".." was cut at "Wait." and ".. that was" spoken as a line; "here?!" as "here?" + "!".
            # A match that reaches the end of what has arrived waits for the next chunk; the
            # stream's end releases it through take_rest.
            if end == len(text) and not self.__ended:
                return False
            candidate = text[:end]
            self.__cleaned_llm_output = self.__cleaned_llm_output.removeprefix(candidate)
            if self.PUNCTUATION_ONLY.match(candidate) and self.__emitted and not self.__unparseable:
                # "[chuckle]. Lead the way!" left ". " as a sentence of its own - mid-reply, between
                # real lines. A reply that is only "..." still goes through (to the no-line check,
                # drop_no_line, which drops it), and punctuation closing refused text (")" after
                # "(The guard sighs.") belongs to it.
                continue
            # a token's list comma that arrived in another chunk than the token ("now, , nice")
            candidate = re.sub(r"\s*,(?:\s*,)+", ",", candidate)
            candidate = re.sub(r"\s+,", ",", candidate)
            self.__prepared_match = candidate
            return True
    
    @staticmethod
    def __ends_with_ellipsis(text: str) -> bool:
        stripped = text.rstrip()
        if stripped.endswith("…"):
            return True
        return len(stripped) - len(stripped.rstrip(".")) >= 2

    def get_next_sentence(self) -> str:
        result = self.__unparseable + self.__prepared_match
        self.__unparseable = ""
        self.__prepared_match = ""
        # a bare "Name:" is the speaker switch, not a line: "Name: ..." still has nothing said
        # in it, and its "..." must reach the no-line check, which keeps any action riding on it
        if not re.fullmatch(r"\s*[A-Za-z][A-Za-z0-9' -]{0,40}:\s*", result):
            self.__emitted += 1
        return result
    
    def accumulate(self, llm_output: str):
        llm_output = self.__mark_sounds(llm_output)
        llm_output = self.__lift_tokens(llm_output)
        llm_output = self.__cleaner.clean_sentence(llm_output)
        self.__cleaned_llm_output += llm_output
    
    def refuse(self, refused_text: str):
        # the "." a cut narration leaves ("[chuckle]." -> ".") came back as the
        # start of the next line (". Lead the way!") or as a line of its own
        if self.__emitted and self.PUNCTUATION_ONLY.match(refused_text or ""):
            refused_text = ""
        self.__unparseable = refused_text

    def end_of_stream(self) -> None:
        """No more chunks are coming: a sentence ending exactly where the text ends is complete,
        and a "[" still waiting for its "]" is text after all."""
        self.__ended = True
        sound_held, self.__sound_held = self.__sound_held, ""
        if sound_held:
            self.__cleaned_llm_output += self.__cleaner.clean_sentence(self.__lift_tokens(sound_held))
        held, self.__held = self.__held, ""
        if held:
            # never closed: the words are text, the bracket a stray
            self.__cleaned_llm_output += self.__cleaner.clean_sentence(held[1:] if held.startswith("[") else held)

    def take_rest(self) -> str:
        """Everything still held when the stream has ended: text with no cut
        indicator after it never becomes a sentence on its own. A reply that
        ends without a full stop - "Hold on, here we go, lifting off now,
        let's move" - was dropped whole, and any action riding on it (such
        as a pilot's flight order) with it."""
        rest = self.__unparseable + self.__prepared_match + self.__cleaned_llm_output
        if self.__held:
            held = self.__held
            rest += self.__cleaner.clean_sentence(held[1:] if held.startswith("[") else held)
        if self.__sound_held:
            # later in the stream than the token hold: it never reached the token step
            rest += self.__cleaner.clean_sentence(self.__sound_held)
            self.__sound_held = ""
        self.__unparseable = self.__prepared_match = self.__cleaned_llm_output = self.__held = ""
        return rest
    


    
