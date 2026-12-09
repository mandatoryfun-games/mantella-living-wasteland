"""The radio handset's contact book.

The handset calls people who are UNLOADED - that is its purpose - so their
identity (name, voice, gender) must be captured while they are around: every
conversation with the pilot or a companion records them here. Outgoing calls
are scoped to pilot + companions; bystanders and settlers are never contacts.

Matching is deliberately forgiving: STT may deliver the bare name, "call
<name> please", or the full "Pilot <name>".
"""
import re
import json
import pathlib
import threading

import src.utils as utils

logger = utils.get_logger()

# Only a last resort for callers with no save folder (tests, tooling). The
# real path comes from contacts_path_for: this one is CWD-relative, which
# meant launching Mantella from anywhere else read an empty book, and it
# was shared across every save.
DEFAULT_PATH = pathlib.Path("data/radio_contacts.json")


def contacts_path_for(save_folder: str,
                      legacy_path: pathlib.Path | str = DEFAULT_PATH) -> pathlib.Path:
    """The contact book's home: with the save, like every other store.

    generic_npc_registry.json and conversations.db already live under the
    save folder; the contact book alone sat CWD-relative and
    shared by all saves, so a new game could dial day-one contacts wearing
    another save's bio and ref_id. An existing install's book is migrated
    across once, so nobody loses their contacts to the move.
    """
    target = pathlib.Path(save_folder) / "radio_contacts.json"
    try:
        # Same rule as prepare_radio_audio: only into a folder that already
        # exists as a directory. A test's MagicMock config turns its repr
        # into a relative path, and the migration below was mkdir-ing it
        # under the repo root (guarded by test_no_repo_pollution).
        if not pathlib.Path(save_folder).is_dir():
            return target
        legacy = pathlib.Path(legacy_path)
        if not target.exists() and legacy.is_file():
            target.write_bytes(legacy.read_bytes())
            logger.info(f"Migrated the radio contact book to {target}")
    except OSError as e:
        logger.warning(f"Could not migrate the radio contact book: {e}")
    return target


class RadioContacts:

    def __init__(self, path: pathlib.Path | str = DEFAULT_PATH):
        self.__base_path = pathlib.Path(path)
        self.__path = self.__base_path
        self.__lock = threading.Lock()
        self.__contacts: dict[str, dict] = {}
        self.__load()

    def set_world(self, world_id: str | None) -> None:
        """The playthrough now loaded: who the player has met, and their bios, are that save's."""
        from src import worlds
        path = worlds.scoped_path(self.__base_path, world_id)
        with self.__lock:
            if path == self.__path:
                return
            self.__path = path
            self.__contacts = {}
            self.__load()

    def __load(self) -> None:
        try:
            self.__contacts = json.loads(self.__path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            pass
        except Exception as e:
            # A truncated file must not silently erase the book - keep the
            # evidence and start fresh (a call then reaches the fallback
            # operator instead of the pilot, which is recoverable).
            logger.error(f"radio contacts unreadable, backing up: {e}")
            # Timestamped in nanoseconds: a fixed name raises
            # FileExistsError on the second corruption on Windows, and two
            # corruptions in the same second must still keep two backups.
            # Retried briefly: on Windows a rename right
            # after a write can lose to an antivirus scan holding the file -
            # seen as an intermittent one-backup result under full-suite
            # load - and a corruption backup is exactly the file worth a
            # second try.
            import time as _time
            for attempt in range(3):
                try:
                    self.__path.rename(self.__path.with_suffix(
                        f".json.corrupt-{_time.time_ns()}"))
                    break
                except OSError:
                    if attempt == 2:
                        logger.warning("could not back up the corrupt contact book")
                    else:
                        _time.sleep(0.05)
            self.__contacts = {}

    def observe(self, name: str, is_companion: bool, is_pilot: bool,
                voice_model: str, gender: int, ref_id: str,
                bio: str = "", in_game_voice: str = "",
                csv_voice: str = "", advanced_voice: str = "",
                dial_ref_id: str = "") -> None:
        """Record (or refresh) a callable contact. Non-callable NPCs are
        ignored - a bystander must never become dialable. The bio is stored
        too: a call happens precisely when the NPC is unloaded, so the
        persona must be rebuildable from the book alone."""
        if not (is_companion or is_pilot) or not name:
            return
        entry = {
            "name": name,
            "is_pilot": bool(is_pilot),
            "is_companion": bool(is_companion),
            "voice_model": voice_model,
            "gender": gender,
            "ref_id": ref_id,
            # The reference the GAME can resolve, load index included. ref_id
            # keeps its stripped form: memories and the roster are keyed on it.
            # Empty for a contact captured before this was recorded; dialling
            # then falls back to ref_id, which is right for the base game and
            # wrong for an add-on (see FULL_REF_ID_KEY).
            "dial_ref_id": dial_ref_id or "",
            "bio": bio or "",
            # The whole voice identity, not just tts_voice_model: the
            # reference library is keyed by voice TYPE (npcfcait), while a
            # vanilla companion's tts_voice_model is the CSV name, which
            # the TTS cannot resolve - it silently used a default voice
            # instead.
            "in_game_voice": in_game_voice or "",
            "csv_voice": csv_voice or "",
            "advanced_voice": advanced_voice or "",
        }
        with self.__lock:
            # Carried over, not part of the observation itself - a recapture
            # must not wipe where the contact was last seen.
            prior = self.__contacts.get(name)
            if prior and prior.get("last_seen"):
                entry["last_seen"] = prior["last_seen"]
            if prior and prior.get("last_seen_world"):
                entry["last_seen_world"] = prior["last_seen_world"]
            # observe() runs per actor per context poll - hundreds of times a
            # session. Unchanged entries are not rewritten, and the write is
            # temp-then-replace so a crash mid-write cannot truncate the only
            # copy of the book.
            if prior == entry:
                return
            self.__contacts[name] = entry
            self.__write()

    def get(self, name: str) -> dict | None:
        return self.__contacts.get(name)

    def snapshot(self) -> dict[str, dict]:
        """A copy of the whole book, for picking who may call the player (src/incoming_calls.py)."""
        with self.__lock:
            return {name: dict(entry) for name, entry in self.__contacts.items()}

    def record_location(self, ref_id: str, settlement: str, world_id: str = "") -> None:
        """Note where a contact was last seen (written by the same sighting
        hook that feeds the roster). Vanilla companions are not in the
        settler registry, so the contact book carries their whereabouts."""
        if not ref_id or not settlement:
            return
        with self.__lock:
            for entry in self.__contacts.values():
                if entry.get("ref_id") == ref_id:
                    if entry.get("last_seen") == settlement and (not world_id or entry.get("last_seen_world") == world_id):
                        return
                    entry["last_seen"] = settlement
                    if world_id:
                        # the playthrough of the sighting: calls come from this world's people only
                        entry["last_seen_world"] = world_id
                    self.__write()
                    return

    def names(self, reachable_only: bool = True) -> list[str]:
        """Who the operator can offer. A contact marked unreachable (dead
        or hostile, see mark_unreachable) stays in the book but is not
        read out - the entry still holds the voice, bio and last sighting,
        and the player may want to know why the name has gone quiet."""
        # Snapshot under the lock: observe() inserts from the HTTP thread and
        # iterating the live dict concurrently raises RuntimeError.
        with self.__lock:
            return [name for name, entry in self.__contacts.items()
                    if not reachable_only or not entry.get("unreachable")]

    def unreachable(self, name: str) -> str | None:
        """Why this contact cannot be raised ("dead" / "hostile"), or None."""
        entry = self.__contacts.get(name)
        return (entry or {}).get("unreachable") or None

    def set_dial_ref(self, name: str, form_id: int) -> bool:
        """The game found this contact under another load index than the stored one (their plugin moved in
        the load order). True when the book changed."""
        full = f"{form_id & 0xFFFFFFFF:08X}"
        with self.__lock:
            entry = self.__contacts.get(name)
            if not entry or entry.get("dial_ref_id") == full:
                return False
            # the same record only: the last six digits are the contact's own
            if str(entry.get("ref_id") or "").upper()[-6:] != full[-6:]:
                return False
            entry["dial_ref_id"] = full
            self.__write()
        return True

    def mark_unreachable(self, name: str, reason: str) -> None:
        """The game reported the dialled contact dead or hostile. Marked,
        not deleted; a later face-to-face sighting
        through observe() clears it, since that is proof they are neither."""
        if not name or not reason:
            return
        with self.__lock:
            entry = self.__contacts.get(name)
            if not entry or entry.get("unreachable") == reason:
                return
            entry["unreachable"] = reason
            self.__write()

    def __write(self) -> None:
        """Temp-then-replace, so a crash mid-write cannot truncate the only
        copy of the book. Called under the lock."""
        try:
            # The parent must already exist: a real save folder always
            # does, while a test's MagicMock config yields a junk relative
            # path, and mkdir(parents=True) was faithfully creating
            # MagicMock/... under the repo root on every observed contact.
            # In memory the
            # book still works; it simply is not persisted to a folder that
            # does not exist.
            if not self.__path.parent.is_dir():
                logger.debug(f"radio contacts not saved: {self.__path.parent} "
                             f"is not an existing directory")
                return
            tmp = self.__path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.__contacts, indent=2), encoding="utf-8")
            tmp.replace(self.__path)
        except Exception as e:
            logger.warning(f"radio contacts not saved: {e}")

    def pilot(self) -> dict | None:
        """The most recently observed pilot - phase 1's only dial target."""
        with self.__lock:
            entries = list(self.__contacts.values())
        found = None
        for entry in entries:
            if entry.get("is_pilot"):
                found = entry
        return found

    # An explicit request to be put through. Any of these makes a hail
    # unambiguous however long the sentence is. Single words are matched as
    # WHOLE words: "call" as a substring also fired on "recall", and a verb
    # lifts both length limits at once.
    # Generous on purpose. Matching only ever runs while the switchboard is
    # waiting for an answer - once connected, hail() returns None and no
    # amount of conversation can re-dial - so the cost of a missed verb is a
    # dropped call, and the cost of an extra one is nothing ("give me
    # <name>" once failed because only "get me" was listed).
    # UNAMBIGUOUS only. "want", "need", "get", "give", "put" and "try" were
    # in here briefly and turned "i need water" into a call to the settler
    # named Water. They are ordinary words; they belong in _FILLER, where
    # they are ignored rather than treated as a request.
    _DIALLING_WORDS = ("call", "calling", "contact", "patch", "connect",
                       "raise", "reach", "dial", "ring", "hail", "gimme")
    _DIALLING_PHRASES = ("get me", "give me", "hand me", "come in",
                         "put me through", "putting me through", "put me on",
                         "talk to", "speak to", "speak with", "patch me",
                         "connect me", "call up", "get hold of",
                         "get a hold of", "reach out to")

    # Said around a hail without being part of it. Whisper returns
    # unpunctuated text with these attached ("yeah um <name> please"), and
    # counting them against the budget cut exactly where polite speech
    # lands.
    # Pure hesitation and politeness - sounds a person makes AROUND an
    # answer without adding a word to it. Kept separate from the wider
    # filler list because stripping determiners ("the water") or negations
    # ("no jokes") would turn a phrase into a bare name and dial it.
    _HESITATION = frozenset({
        "um", "uh", "er", "erm", "ah", "oh", "hm", "hmm", "please",
        "thanks", "thank", "yeah", "yea", "ok", "okay",
    })

    _FILLER = frozenset(_HESITATION) | frozenset({
        # Ordinary request words. Ignored rather than treated as dialling
        # verbs, so "I want <name>" reduces to the name while "i need water"
        # does not become a call.
        "want", "wants", "need", "needs", "try", "get", "give", "put",
        "right", "now", "soon", "quick", "quickly", "have", "let",
    }) | frozenset({
        "um", "uh", "er", "erm", "ah", "oh", "hm", "hmm", "yeah", "yea",
        "yes", "no", "ok", "okay", "please", "thanks", "thank", "you",
        "hi", "hello", "hey", "well", "so", "just", "like", "i", "it",
        "its", "it's", "is", "the", "a", "an", "to", "for", "me", "my",
        "want", "would", "like", "can", "could", "get", "there", "are",
        "if", "and", "then", "now", "over",
    })

    # How many CONTENT words an utterance may run to and still be read as an
    # answer to "who are you calling?" rather than as conversation.
    # "Pilot <name>" and "<name> are you there" are answers; "I saw <name>
    # over by the water pump earlier" is not.
    _HAIL_MAX_WORDS = 3

    # A contact whose name is also an everyday word ("Water", "Stone",
    # "Sun") cannot be recognised by the name alone - generic
    # settlers really are given names like these. They need an explicit
    # request, or the name on its own and nothing else.
    _COMMON_WORD_NAMES = frozenset({
        "water", "strong", "stone", "sun", "mayor", "doc", "marshal",
        "smith", "cook", "hunter", "fisher", "miller", "carter", "mason",
        "porter", "gray", "grey", "green", "white", "black", "brown",
        "young", "rich", "wood", "hill", "rivers", "banks", "fields",
        "sharp", "swift", "bishop", "chase", "drake", "duke", "king",
        "knight", "pope", "price", "ray", "reed", "rose", "shepherd",
    })

    # Shared by many contacts, so never enough on its own to pick one out.
    # With both Doc Sun and Doc Winters on file, "doc sun" reached Winters:
    # the shared title matched and the longer name won.
    _TITLES = frozenset({
        "doc", "dr", "pilot", "marshal", "sergeant", "sarge", "captain",
        "colonel", "major", "general", "elder", "mayor", "sheriff",
        "officer", "professor", "miss", "mister", "mrs", "sister",
        "brother", "father", "mother", "knight", "paladin", "scribe",
    })

    @classmethod
    def _distinctive_parts(cls, name_l: str) -> list[str]:
        """The parts of a name that can identify it on their own."""
        parts = [p for p in name_l.split()
                 if len(p) > 2 and p not in cls._NEVER_A_HAIL]
        named = [p for p in parts if p not in cls._TITLES]
        # A contact called only by a title ("Mayor") keeps it; one with a
        # real name does not answer to the title alone.
        return named or parts

    @classmethod
    def _words(cls, spoken_l: str) -> list[str]:
        """Words as a person would count them.

        Unicode aware: splitting on [^a-z0-9'] treated every accented or
        non-latin character as a separator, so a Cyrillic transcript came
        out as zero words and could never dial at all.
        """
        return [w for w in re.split(r"[^\w'-]+", spoken_l, flags=re.UNICODE) if w]

    @classmethod
    def _has_dialling_verb(cls, spoken_l: str, words: list[str]) -> bool:
        if any(phrase in spoken_l for phrase in cls._DIALLING_PHRASES):
            return True
        return any(w in cls._DIALLING_WORDS for w in words)

    @classmethod
    def _hail_shape(cls, spoken_l: str) -> tuple[bool, bool]:
        """Whether this utterance is shaped like a hail at all.

        Returns (may_match_by_name, may_match_phonetically).

        The score cannot tell a hail from conversation: the real hail
        "Colcate" ("call" + a short name) and the ordinary word "wait" can
        score the same against that name, and a three-letter name can score
        a perfect 1.000 inside an ordinary longer word. Only the shape of the utterance carries that
        information. The switchboard has just asked who the player wants,
        so a hail is a SHORT answer to that question or an explicit request.
        A running sentence with neither is conversation.

        The fuzzy path is held to the stricter bar of the two, because it is
        the one that invents a name out of a word that merely sounds like
        one.
        """
        words = cls._words(spoken_l)
        has_verb = cls._has_dialling_verb(spoken_l, words)
        # Whether a name COULD be read out of this at all. The real test is
        # per name and lives in match(): the utterance must be that name and
        # nothing but filler. Counting content words instead let an eleven
        # word sentence collapse to two and dial somebody.
        by_name = has_verb or bool(words)
        # The fuzzy path invents a name out of a word that merely sounds
        # like one, so it is held to the stricter bar: one word, or an
        # explicit request. It counts only hesitation as removable - with
        # the wider filler list "no jokes please" reduced to one word and
        # dialled a pilot.
        core = [w for w in words if w not in cls._HESITATION]
        # A verb alone is not enough here. "Why are you calling me Soul
        # Survivor?" contains "calling", and opening the fuzzy path on seven
        # words let it invent a contact out of one of them.
        phonetic = len(core) == 1 or (has_verb and len(core) <= 4)
        return by_name, phonetic

    def match(self, spoken: str) -> dict | None:
        """The contact whose name appears in the spoken phrase.

        Longest name wins so "Pilot <name>" beats a contact called just "<name>".
        """
        spoken_l = (spoken or "").lower()
        by_name, phonetically = self._hail_shape(spoken_l)
        if not by_name:
            return None
        best = None
        with self.__lock:
            items = list(self.__contacts.items())
        words = self._words(spoken_l)
        has_verb = self._has_dialling_verb(spoken_l, words)
        # Hesitation only: "the water" and "no water" must stay noun
        # phrases rather than reduce to the settler named Water.
        core = [w for w in words if w not in self._HESITATION]
        content = [w for w in words if w not in self._FILLER]
        for name, entry in items:
            name_l = name.lower()
            # Word boundaries, not bare substrings: a short name found inside
            # an ordinary longer word must not dial anyone.
            parts = self._distinctive_parts(name_l)
            hit = self._says(spoken_l, name_l) or any(
                self._says(spoken_l, part) for part in parts)
            if not hit:
                continue
            if not has_verb:
                # Without an explicit request, the utterance has to BE the
                # name: the name itself plus filler, and nothing else. "I
                # saw <name> over by the pump" is about them, not to them.
                # A name that is also an everyday word ("Water", "Stone")
                # gets the stricter list, or "the water" places a call.
                said = core if self._is_common_word_name(name_l, parts) else content
                spare = [w for w in said if not self._says(name_l, w)]
                if spare:
                    continue
            elif self._trails_off_after(words, name_l, parts):
                # With a verb the request may be phrased any way at all, but
                # the name has to be what is being ASKED FOR - so nothing of
                # substance may follow it. "Give me <name>" asks for them;
                # "i want to get <name> i mean the paper" does not.
                continue
            if best is None or len(name) > len(best["name"]):
                best = entry
        if best:
            return best
        if not phonetically:
            return None
        # Nothing matched outright. Speech recognition mangles short names
        # exactly when it matters - "call" + a short name can arrive as one
        # mangled word - so
        # fall back to the closest-sounding contact. Deliberately strict:
        # the threshold is high and only word-sized fragments are compared,
        # because ordinary conversation on an open channel must never
        # silently re-dial somebody.
        return self.__closest(spoken_l, items)

    @classmethod
    def _trails_off_after(cls, words: list[str], name_l: str,
                          parts: list[str]) -> bool:
        """Whether anything of substance follows the name in the utterance."""
        targets = set(parts) | set(name_l.split())
        last = max((i for i, w in enumerate(words) if w in targets), default=-1)
        if last < 0:
            return False
        # The request itself may follow the name rather than precede it -
        # "<name>, you there? Come in." - so the dialling words do not count
        # as substance either.
        ignorable = cls._FILLER | set(cls._DIALLING_WORDS) | {
            word for phrase in cls._DIALLING_PHRASES for word in phrase.split()}
        return any(w not in ignorable for w in words[last + 1:])

    @classmethod
    def _is_common_word_name(cls, name_l: str, parts: list[str]) -> bool:
        """Whether every distinctive part of this name is an ordinary word."""
        candidates = parts or [name_l]
        return all(p in cls._COMMON_WORD_NAMES for p in candidates)

    @staticmethod
    def _says(spoken_l: str, word: str) -> bool:
        """Whether the utterance contains that word as a whole word."""
        return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])",
                         spoken_l) is not None

    @staticmethod
    def _sounds_like(word: str) -> str:
        """Fold spellings that sound alike. "Cate" and "Kate" are the same
        name to the ear but share barely half their letters, which plain
        string similarity scores as a miss."""
        import re
        w = word.lower()
        w = w.replace("ph", "f").replace("ck", "k").replace("c", "k")
        w = w.replace("z", "s").replace("x", "ks").replace("y", "i")
        return re.sub(r"(.)\1+", r"\1", w)

    # Said constantly on an open channel and never a hail. "Okay" folds to
    # "okai", which scores 0.75 against a name folded to "kait" and would
    # dial it mid-conversation.
    _NEVER_A_HAIL = frozenset({
        "okay", "okey", "alright", "allright", "right", "yeah", "yes", "yep",
        "sure", "copy", "roger", "over", "thanks", "thank", "hello", "hallo",
        "hey", "well", "just", "that", "this", "then", "them", "they", "there",
        "here", "what", "when", "where", "which", "would", "could", "should",
        "have", "with", "from", "your", "youre", "about", "going", "good",
        "great", "later", "sorry", "please", "still", "like", "know", "think",
        "want", "need", "take", "come", "back", "down", "over", "into",
    })

    # Shortest folded name worth hunting for INSIDE another word. Three
    # letters is not enough to be sure it is a name at all.
    _MIN_WINDOW_NAME = 4

    @classmethod
    def __closest(cls, spoken_l: str, items) -> dict | None:
        import difflib, re
        fragments = [cls._sounds_like(w)
                     for w in re.split(r"[^a-z']+", spoken_l)
                     if len(w) > 3 and w not in cls._NEVER_A_HAIL]
        if not fragments:
            return None
        best, best_score = None, 0.0
        for name, entry in items:
            parts = [p for p in name.lower().split() if len(p) > 3] or [name.lower()]
            for part in [cls._sounds_like(p) for p in parts]:
                for fragment in fragments:
                    score = difflib.SequenceMatcher(None, part, fragment).ratio()
                    # A spoken word can also CONTAIN the name with the command
                    # glued onto it - "call" + the name run together. Only
                    # for names long enough to be distinctive: scanning for
                    # a three-letter name inside a longer word finds it in
                    # ordinary words at a perfect 1.000.
                    if len(part) >= cls._MIN_WINDOW_NAME and len(fragment) > len(part):
                        for start in range(len(fragment) - len(part) + 1):
                            window = fragment[start:start + len(part)]
                            score = max(score, difflib.SequenceMatcher(
                                None, part, window).ratio())
                    if score > best_score:
                        best, best_score = entry, score
        # 0.75 measured against real traffic: mangled hails ("Colcate",
        # "call kate", "mccreedy") land at 0.75-0.86, while ordinary lines on
        # an open channel ("see you later", "what's the plan") top out at 0.50.
        return best if best_score >= 0.75 else None


# Appended to the dialled contact's bio so the LLM plays the scene right:
# the caller is elsewhere, heard and not seen.
_RADIO_FRAMING = (
    " You are speaking with the player OVER THE RADIO - you are not "
    "physically present with them. You are wherever your own duties have "
    "you. Keep replies short and radio-like; you can only describe what is "
    "around YOU, and you cannot see anything around the player. If your "
    "memories show you spoke with the player only recently, treat this call "
    "as a continuation - no introductions, pick up where you left off.")

# When no pilot has ever been captured the call still has to connect to
# something coherent rather than fail.
_FALLBACK_OPERATOR = {
    "name": "Radio Operator",
    "voice_model": "rand_m01",
    "gender": 0,
    "ref_id": "",
    "bio": "A calm, anonymous radio operator holding the channel open.",
}


def _persona_from_contact(contact: dict) -> dict:
    return {
        "name": contact["name"],
        "voice_model": contact.get("voice_model") or _FALLBACK_OPERATOR["voice_model"],
        "gender": contact.get("gender", 0),
        "ref_id": contact.get("ref_id", ""),
        # What the game is told to look up. Falls back to the stripped id for
        # a contact captured before the full one was recorded.
        "dial_ref_id": contact.get("dial_ref_id") or contact.get("ref_id", ""),
        "bio": (contact.get("bio") or "").strip() + _RADIO_FRAMING,
        "last_seen": contact.get("last_seen", ""),
        "in_game_voice": contact.get("in_game_voice", ""),
        "csv_voice": contact.get("csv_voice", ""),
        "advanced_voice": contact.get("advanced_voice", ""),
        # Without these, a pilot dialled from the switchboard was not "the pilot": no
        # orders, a pending flight dropped, the last sighting given as their place
        "is_pilot": bool(contact.get("is_pilot")),
        "is_companion": bool(contact.get("is_companion")),
    }


def radio_persona(name: str, entry: dict) -> dict:
    """An incoming caller as the call speaks: the switchboard persona (radio framing - not
    standing with the player - and the fallback voice) over the raw entry, whose extra keys
    (settler_ref) the call still needs. With the raw entry alone, incoming callers
    talked as if they stood beside the player."""
    return {**entry, **_persona_from_contact({**entry, "name": entry.get("name") or name})}


def pilot_persona(contacts: RadioContacts) -> dict:
    """The identity Python swaps onto the "Mantella Radio" relay actor.

    The dialled party is unloaded - that is the handset's purpose - so
    everything (name, voice, gender, bio) must come from the contact book.
    """
    return _persona_from_contact(contacts.pilot() or _FALLBACK_OPERATOR)


def locate_persona(persona: dict, settlement: str) -> dict:
    """Give the callee their whereabouts, so the call speaks from the right
    place ("right context"). No-op when the location is unknown."""
    settlement = (settlement or "").strip()
    if settlement and settlement not in persona.get("bio", ""):
        persona = dict(persona)
        persona["bio"] = persona["bio"] + f" You are currently at {settlement}."
    return persona


def dial_persona(contacts: RadioContacts, spoken: str) -> dict | None:
    """The persona for whoever the player HAILED - their first line on the
    handset ("<name>, you there?") doubles as the dialing. None when no
    contact's name appears in it (the pilot default then stands)."""
    contact = contacts.match(spoken)
    return _persona_from_contact(contact) if contact else None


def apply_dial_to_character(character, persona: dict, characters=None) -> None:
    """Rewire the live relay Character to the dialled contact, mid-call.

    ref_id becomes the REAL contact's - memories written and recalled during
    the call land in the same stream as face-to-face conversations (calls
    keep FULL memories). game_name stays "Mantella Radio": that is the
    relay's identity on the Papyrus side and must never change.
    """
    # The participant collection is keyed by NAME, so renaming in place
    # orphans the old key and the next context batch adds the dialled
    # contact a second time - the prompt then described a two-person call as
    # a three-way one and the callee greeted the relay's old identity. Drop the
    # entry under the OLD name, then re-add under the new one.
    if characters is not None:
        characters.remove_character(character)
    character.name = persona["name"]
    character.prompt_name = persona["name"]
    if persona.get("ref_id"):
        character.ref_id = persona["ref_id"]
    character.gender = int(persona.get("gender", 0))
    character.tts_voice_model = persona["voice_model"]
    # Restore the FULL voice identity - the TTS resolves the reference wav
    # from the voice type, not from tts_voice_model.
    if persona.get("in_game_voice"):
        character.in_game_voice_model = persona["in_game_voice"]
    if persona.get("csv_voice"):
        character.csv_in_game_voice_model = persona["csv_voice"]
    if persona.get("advanced_voice"):
        character.advanced_voice_model = persona["advanced_voice"]
    character.bio = persona["bio"]
    # Where the contact was last seen, for the prompt's {location} until the
    # game reports where they really are (KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE).
    try:
        character.set_custom_character_value(CALLEE_LAST_SEEN_KEY,
                                             persona.get("last_seen", "") or "")
    except Exception:
        pass
    if characters is not None:
        characters.add_or_update_character(character)


# Custom character value carrying the dialled contact's last sighting.
CALLEE_LAST_SEEN_KEY = "mantella_callee_last_seen"

# Custom character value carrying the reference id WITH its load index, which
# is what Game.GetForm needs. ref_id has the index stripped so that memories
# and the registry survive a load-order reshuffle; that is fine for base-game
# characters, whose index is 00, and fatal for anyone from an add-on.
FULL_REF_ID_KEY = "mantella_actor_ref_full"


def deliver_in_head(sentence_is_narration: bool, radio_call_active: bool,
                    speaker_is_player: bool) -> bool:
    """The wire-level is_narration flag, which doubles as the delivery
    channel: Papyrus renders flagged lines with in-head Say - silent in VR
    and paced by the sent duration - which is exactly
    right for a caller who is not present. Mantella plays the audio in-ear.

    Only NPC lines are redirected; the player is physically holding the
    handset and their lines never need the channel.
    """
    if speaker_is_player:
        return bool(sentence_is_narration)
    return bool(sentence_is_narration or radio_call_active)


# Every companion in Fallout 4 and its add-ons. A fixed list rather than a
# lookup: there are sixteen of them, they do not change, and the wiki
# database that could answer this is 265MB and not always present.
# Confirmed against wiki.db, whose `role` column ends in "Companion" for
# each of them, while quest NPCs and traders carry other roles or none.
_COMPANIONS = frozenset({
    "cait", "codsworth", "curie", "danse", "paladin danse", "deacon",
    "dogmeat", "hancock", "john hancock", "maccready", "robert maccready",
    "robert joseph maccready", "nick valentine", "piper", "piper wright",
    "preston garvey", "strong", "x6-88", "ada", "old longfellow",
    "longfellow", "porter gage", "gage",
})


def is_known_companion(name: str | None) -> bool:
    """Whether this is one of the game's companions.

    Matched on the name because that is all the conversation carries; a
    settler given a companion's name by the generic registry would slip through, but
    the registry draws from its own pools and does not issue companion
    names.
    """
    return (name or "").strip().casefold() in _COMPANIONS


def observe_character(contacts: RadioContacts, actor, faction: str | None) -> None:
    """Feed one conversation participant into the contact book.

    Callable = a companion by role (the game's companions by name, or a
    CompanionFaction member), or a pilot. Pilots
    are recognised by the registry's role prefix - every Mantella-conversable
    pilot is named by generic_npc_registry as "Pilot <surname>".
    """
    if actor.is_player_character:
        return
    # The call relay wears the dialled contact's NAME (persona substitution)
    # but its own ref_id, and its bio has the radio framing appended.
    # Observing it would corrupt the real entry on every call.
    if getattr(actor, "game_name", None) == "Mantella Radio":
        return
    from src.generic_npc_registry import PILOT_PREFIX
    is_pilot = actor.name.startswith(PILOT_PREFIX + " ")
    # A companion you have spoken to is reachable, whether or not they
    # happen to be following you. A companion left working at a settlement
    # was never written down despite a full conversation, yet that is
    # exactly the person a radio is for; the fixed name list covers them.
    #
    # `faction` comes off the WIRE: Papyrus sets the literal "companion" for
    # CompanionFaction members with rank >= 0 (MantellaConversation.psc,
    # BuildActorContext). An earlier comment here claimed the clause below
    # was dead because faction_of() never returns "companion" - wrong
    # function, wrong call path. The clause is live, and it is the only
    # route in for a companion the name list cannot know: a player-built
    # Automatron, a renamed robot companion. Do not delete it.
    #
    # It does NOT fire for a companion parked at a settlement, so it cannot
    # be the only rule either.
    # Nobody shooting at you goes in the contact book.
    hostile = bool(getattr(actor, "is_enemy", False))
    # A radio reaches people who TRAVEL with you. "Any named character" was
    # far too generous: it filled the book with traders and stationary
    # quest NPCs, and crowded out the companions the player actually calls.
    #
    # Size is not merely cosmetic: every name is prepended to the Whisper
    # vocabulary, which hard-truncates at 850 characters, so a bloated book
    # degrades the transcription that the calls themselves depend on.
    # Companions by role only. Being a teammate is not enough: an NPC told to follow
    # (by the conversation or by another mod) is a teammate for a while, and is not
    # someone the player radios.
    is_companion = bool((is_known_companion(actor.name) and not hostile)
                        or faction == "companion")
    if not (is_companion or is_pilot):
        return
    try:
        dial_ref_id = str(actor.get_custom_character_value(FULL_REF_ID_KEY) or "")
    except Exception:
        dial_ref_id = ""
    contacts.observe(name=actor.name, is_companion=is_companion,
                     is_pilot=is_pilot, voice_model=actor.tts_voice_model,
                     gender=actor.gender, ref_id=actor.ref_id, bio=actor.bio,
                     dial_ref_id=dial_ref_id,
                     in_game_voice=getattr(actor, "in_game_voice_model", "") or "",
                     csv_voice=getattr(actor, "csv_in_game_voice_model", "") or "",
                     advanced_voice=getattr(actor, "advanced_voice_model", "") or "")
