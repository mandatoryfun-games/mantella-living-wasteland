from typing import Callable, OrderedDict
from src.character_manager import Character
from src.characters_manager import Characters
from src.llm.output.output_parser import MarkedTextStateEnum, output_parser, sentence_generation_settings
from src.llm.sentence_content import SentenceContent
import src.utils as utils

logger = utils.get_logger()


_PLACES: set[str] | None = None


def _place_names() -> set[str]:
    """Every named map marker, lower case, with and without a leading "the"."""
    global _PLACES
    if _PLACES is None:
        try:
            from src.fo4_map_markers import MAP_MARKERS
            names = {" ".join(str(n).lower().split()) for n in MAP_MARKERS}
        except Exception:
            names = set()
        _PLACES = names | {n[4:] for n in names if n.startswith("the ")}
    return _PLACES


class change_character_parser(output_parser):
    """Class to check if character change is in the current output of the LLM."""
    # Words that open a line with a colon in ordinary speech, or are command
    # keywords, and must never be read as a speaker label.
    _OPENERS = {
        "listen", "look", "note", "remember", "wait", "warning", "okay", "right",
        "well", "fine", "yes", "no", "now", "so", "then", "also", "alright", "hey",
        "oh", "hmm", "ah", "um", "first", "second", "third", "finally", "question",
        "answer", "plan", "reminder", "anyway", "honestly", "seriously", "example",
        "update", "result", "reason", "rule", "rules", "tip", "tips", "step", "steps",
        "option", "options", "idea", "point", "fact", "facts", "summary", "recap",
        "because", "however", "otherwise", "meanwhile", "later", "today", "tonight",
        "tomorrow", "here", "there", "inside", "outside", "basically", "truth",
        "problem", "solution", "verdict", "decision", "deal", "mission", "objective",
        "target", "location", "directions", "orders", "status", "report", "caution",
        "careful", "attention", "important", "advice", "suggestion", "request", "offer",
        "price", "cost", "total", "payment", "trade", "sale", "translation", "meaning",
        "as", "like", "and", "but", "what", "that", "this", "just", "one", "two",
    }
    # Things, not people: a line can open with them and a colon ("Caps: 50 and it's yours.").
    _THINGS = {
        "caps", "bottlecaps", "ammo", "ammunition", "food", "water", "supplies", "gear", "loot", "weapons",
        "weapon", "armor", "armour", "chems", "stimpaks", "stimpak", "radaway", "money", "rent", "reward",
        "fee", "fees", "bounty", "job", "work", "contract", "terms", "rate", "rates", "stock", "inventory",
        "prices", "goods", "wares", "menu", "drinks", "rooms", "scrap", "salvage", "power", "defense",
        "defence", "beds", "crops", "purified", "fusion", "jet", "psycho", "buffout", "mentats", "nuka",
    }
    _REPORTING_VERBS = ("said", "says", "asked", "asks", "replied", "replies", "added",
                        "adds", "shouted", "shouts", "muttered", "mutters", "yelled",
                        "yells", "whispered", "whispers", "called", "calls", "answered",
                        "answers", "told", "tells")
    _QUOTES = '"\u201c\u201d'

    def __init__(self, characters_in_conversation: Characters, reserved_words=()) -> None:
        super().__init__()
        self.__dict_name_permutations: OrderedDict[str, Character] = OrderedDict() #Dictionary to hold permutations of the name for easy checks. e.g. "Svana Far-Shield" -> ["Svana Far-Shield", "Svana", "Far-Shield"]
        for actor in characters_in_conversation.get_all_characters():
            if actor.is_player_character:
                self.__dict_name_permutations["player"] = actor
            self.__dict_name_permutations[actor.name] = actor
            # The PROMPT introduces characters by prompt_name, so that is
            # what the model writes. For every generic NPC the registry sets
            # prompt_name (a given full name) while name stays the game's own
            # (e.g. "Settler") - so matching only on name meant the prefix the
            # model was told to use matched nothing, and the whole line,
            # literal "<prompt_name>:" included, went to whoever was added last.
            prompt_name = getattr(actor, "prompt_name", None)
            if prompt_name and prompt_name not in self.__dict_name_permutations:
                self.__dict_name_permutations[prompt_name] = actor
        
        split_names_to_add: OrderedDict[str, Character] = OrderedDict()
        for name, character in self.__dict_name_permutations.items():
            # Split BOTH names: the surname of a prompt_name is just as
            # likely to be used as the surname of the underlying one.
            for full in {character.name, getattr(character, "prompt_name", None)}:
                if not full:
                    continue
                split_name = full.split()
                if len(split_name) > 1:
                    for part in split_name:
                        if not split_names_to_add.__contains__(part):
                            split_names_to_add[part] = character
        
        self.__reserved = set(self._OPENERS) | {str(w).lower() for w in reserved_words}
        for name, character in split_names_to_add.items():
            self.__dict_name_permutations[name] = character
        

    def __try_match_character(self, prefix: str) -> tuple[Character | None, str]:
        """Try to match a character name in the text before a colon.

        Checks both endswith (standard) and startswith (handles LLM using full names
        like "First Last" when character is registered as "First").

        Returns (matched_character, remaining_prefix_text) or (None, prefix).
        """
        prefix_lower = prefix.lower()
        # First pass: endswith (original behavior, handles "some text Name:")
        for name, character in self.__dict_name_permutations.items():
            if prefix_lower.endswith(name.lower()):
                remaining = prefix[:-len(name)].strip()
                return character, remaining

        # Second pass: startswith (handles "First Last:" when registered as "First")
        prefix_stripped = prefix.strip()
        prefix_stripped_lower = prefix_stripped.lower()
        for name, character in self.__dict_name_permutations.items():
            name_lower = name.lower()
            if prefix_stripped_lower.startswith(name_lower):
                after_name = prefix_stripped[len(name):].strip()
                # Only match if the extra text is short (1-2 words, likely a surname)
                extra_words = after_name.split()
                # a surname is capitalised: "Nick was right:" is Nick talked about, not Nick talking
                # ("Lydia said:" is still Lydia, her line written as reported speech)
                reported = len(extra_words) == 1 and extra_words[0].lower() in self._REPORTING_VERBS
                if len(extra_words) <= 2 and (reported or all(w.isalpha() and w[:1].isupper() for w in extra_words)):
                    return character, ""

        # Third pass: a near-miss spelling of a present character's name - a misspelt label
        # dropped that NPC's half of a reply as "someone not in the conversation". One or two words
        # only, close enough that no other present name competes; never the player.
        import difflib
        words = prefix_stripped.split()
        if 1 <= len(words) <= 2 and all(w.replace("'", "").isalpha() for w in words) and len(prefix_stripped) >= 4:
            names = [n for n, c in self.__dict_name_permutations.items()
                     if len(n) >= 4 and not c.is_player_character and n.lower() not in self.__reserved]
            close = difflib.get_close_matches(prefix_stripped, names, n=2, cutoff=0.8)
            if len(close) == 1 or (len(close) == 2 and
                                   self.__dict_name_permutations[close[0]] is self.__dict_name_permutations[close[1]]):
                return self.__dict_name_permutations[close[0]], ""

        return None, prefix

    def cut_sentence(self, output: str, current_settings: sentence_generation_settings) -> tuple[SentenceContent | None, str]:
        if getattr(current_settings, "drop_reported_line", False):
            return None, self.__drop_reported_words(output, current_settings)
        if getattr(current_settings, "drop_absent_speaker", False):
            # Someone who is not here is still "talking". Their words are
            # dropped piece by piece; a present speaker's own label ends it,
            # and whatever sat in front of that label was theirs too.
            if ':' in output:
                head, _, tail = output.partition(':')
                character, _ = self.__try_match_character(head)
                if character is not None:
                    current_settings.drop_absent_speaker = False
                    output = character.name + ":" + tail
                else:
                    return None, ""
            else:
                return None, ""
        if not ':' in output:
            return None, output

        # "EndConversation:\nName: [mood: amused] Wonder if..." - an action keyword,
        # then a speaker label. Only the text before the FIRST colon was tried as a name, so
        # "Name:" was spoken aloud in the previous speaker's voice. The label goes first, the keyword after it:
        # the speaker switches, and the actions parser still finds the keyword in the line.
        head, _, tail = output.partition(':')
        if head.strip().lower() in self.__reserved and ':' in tail:
            label, _, after = tail.lstrip().partition(':')
            character, rest_prefix = self.__try_match_character(label)
            if character is not None and not rest_prefix and "\n" not in label.strip():
                output = f"{label.strip()}: {head.strip()}: {after.lstrip()}"

        parts = output.split(':', 1)
        character, cleaned_prefix_rest = self.__try_match_character(parts[0])
        if character is not None:
            if not len(cleaned_prefix_rest) == 0: #Special case where there is still text in front of a character change that needs to be processed first somehow
                rest = str.join("", [character.name, ":", parts[1]])
                return SentenceContent(current_settings.current_speaker, cleaned_prefix_rest, current_settings.sentence_type, False), rest
            else: #New sentence starts with character change
                if character.is_player_character:
                    logger.log(28, f"Stopped LLM from speaking on behalf of the player")
                    current_settings.stop_generation = True
                    return None, ""
                current_settings.current_speaker = character
                current_settings.sentence_type = current_settings.unmarked_text #Reset to the last unmarked text type
                current_settings.current_text_state = MarkedTextStateEnum.UNMARKED
                return None, parts[1]

        # A name that is nobody in the conversation. The model answered as
        # "Pilot <Name>:" while the pilot was not a participant, and the whole
        # line - name included - went to the current speaker's voice.
        # Two or three capitalised words before the colon, at the very start,
        # is a name. The label AND the words go: keeping the words gave them
        # to whoever held the floor, and an NPC greeted themselves with the
        # departed pilot's line. Dropping continues until
        # a present speaker's label. "Listen:" and lower-case clauses stay.
        head = parts[0].strip()
        words = head.split()
        if current_settings.current_speaker is not None:
            # Reported speech for someone who is not here: "<Absent> said: "I'm
            # with you..."" - the current speaker read the absent NPC's line,
            # quote marks and attribution included, in their own voice. The
            # model copies the format the overheard chatter arrives in. Drop
            # the label, and the quoted words that follow it.
            if self.__is_reported_label(words):
                logger.log(28, f"Dropped reported speech for someone not in the conversation: '{head}'")
                current_settings.drop_reported_line = True
                current_settings.reported_quote_open = None
                return None, self.__drop_reported_words(parts[1], current_settings)
            if self.__is_thing(head):
                return None, output         # "Diamond City: that's where..." / "Caps: 50" - spoken as it is
            if (2 <= len(words) <= 3 and all(w[:1].isupper() and w.replace("'", "").replace("-", "").isalpha() for w in words)):
                logger.log(28, f"Dropped the words of someone not in the conversation: '{head}'")
                current_settings.drop_absent_speaker = True
                return None, ""
            # A single capitalised word that is not a line opener or a command
            # keyword: "<Absent>:" for someone not in the conversation went
            # out as text, glued to the previous fragment, in the current
            # speaker's voice. "Listen:" and friends are still left alone.
            if self.__is_lone_name(words):
                logger.log(28, f"Dropped the words of someone not in the conversation: '{head}'")
                current_settings.drop_absent_speaker = True
                return None, ""
        return None, output #There is a ':' in the text, but it doesn't seem to be part of a character change

    def __is_thing(self, head: str) -> bool:
        """A place on the map, one of the player's settlements, or a thing - not someone talking."""
        low = " ".join(head.lower().split())
        if low in self._THINGS:
            return True
        return low in _place_names()

    def __is_name_word(self, word: str) -> bool:
        return (len(word) >= 2 and word[:1].isupper()
                and word.replace("'", "").replace("-", "").isalpha())

    def __is_reported_label(self, words: list[str]) -> bool:
        """'Name said', 'Old Name says', 'First Last asked'.
        Every word before the verb must look like a name; the first must not
        be an ordinary opener, so 'Like I said:' and 'As Name said:' stay."""
        if len(words) < 2 or len(words) > 4 or words[-1].lower() not in self._REPORTING_VERBS:
            return False
        names = words[:-1]
        if names[0].lower() in self.__reserved:
            return False
        return all(self.__is_name_word(w) for w in names)

    def __is_lone_name(self, words: list[str]) -> bool:
        if len(words) != 1:
            return False
        word = words[0]
        return (len(word) >= 3 and self.__is_name_word(word)
                and word.lower() not in self.__reserved)

    def __drop_reported_words(self, text: str, settings: sentence_generation_settings) -> str:
        """Swallow the quoted words after a dropped 'Name said:' label.

        The accumulator hands over one sentence-sized piece at a time, so the
        opening quote arrives with the first piece and the closing one may
        come pieces later. Drop until the quote closes, then hand back what
        follows it. Unquoted reported speech is dropped for one piece only."""
        piece = text
        stripped = piece.lstrip()
        if not stripped:
            return ""
        quotes = [i for i, ch in enumerate(piece) if ch in self._QUOTES]
        if settings.reported_quote_open is None:
            settings.reported_quote_open = stripped[0] in self._QUOTES
            if not settings.reported_quote_open:
                settings.drop_reported_line = False
                return ""
            quotes = quotes[1:]
        if quotes:
            settings.drop_reported_line = False
            settings.reported_quote_open = None
            return piece[quotes[0] + 1:].lstrip()
        return ""

    def modify_sentence_content(self, cut_content: SentenceContent, last_content: SentenceContent | None, settings: sentence_generation_settings) -> tuple[SentenceContent | None, SentenceContent | None]:
        return cut_content, last_content
    
    def get_cut_indicators(self) -> list[str]:
        return [":"]
