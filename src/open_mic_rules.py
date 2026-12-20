"""The open-mic rules: who what the player says goes to, who is in the conversation, when one drops out or it ends.

Worked out from what the MantellaGazeVR plugin sees - who is near, who can hear the player, who is looked at, the
menus open, who Mantella has in its conversation. Used two ways: tools/open_mic_dryrun.py replays a play session's
logs through them, and src/live_link.py runs them on the plugin's live picture (phase 1: logged, nothing acts on it).

  who it is said to   the NPC called by name (not one only spoken of), else the one looked at, else the one last spoken to, else the
                      nearest in the conversation who is in earshot; nobody in the conversation in earshot: nobody -
                      one not in it is never picked for merely standing near. "In earshot" is the plugin's: near and
                      seen, or very near.
  who is in it        everyone spoken to, every follower in earshot, and everyone in a radiant conversation the
                      player joined by speaking to one of them.
  dropping out        a participant out of earshot for drop_seconds, while someone else in it still hears.
  ending              nobody in it has heard the player for end_seconds (walked away), or the player said nothing
                      for silence_seconds.
"""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Npc:
    ref: str
    name: str
    distance: float
    degrees: float
    in_cone: bool
    hears: bool
    follower: bool
    in_convo: bool
    dead: bool
    speaker: bool = True            # people, synths, super mutants, talking robots - not a cat or the vertibird


@dataclass
class Snapshot:
    time: datetime
    npcs: dict[str, Npc] = field(default_factory=dict)


@dataclass(frozen=True)
class Look:
    time: datetime
    ref: str | None
    name: str | None


@dataclass(frozen=True)
class Conversation:
    time: datetime
    ids: tuple[str, ...]            # the NPCs in it, as the plugin listed them (the player is player_in)
    player_in: bool


@dataclass
class Timeline:
    snapshots: list[Snapshot] = field(default_factory=list)
    looks: list[Look] = field(default_factory=list)
    conversations: list[Conversation] = field(default_factory=list)
    menus: list[tuple[datetime, str, bool]] = field(default_factory=list)    # (when, menu, opened)
    names: dict[str, str] = field(default_factory=dict)
    start: datetime | None = None
    end: datetime | None = None


@dataclass(frozen=True)
class Utterance:
    start: datetime
    end: datetime
    text: str


# --- the rules ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Rules:
    drop_seconds: float = 20.0      # out of earshot this long (while others still hear): out of the conversation
    end_seconds: float = 30.0       # nobody in it has heard the player this long: it ends (walked away)
    silence_seconds: float = 120.0  # the player has said nothing this long: it ends
    stale_seconds: float = 2.5      # no table this recent: nobody was near (the plugin logs one a second while anyone is)
    settle_seconds: float = 5.0     # what Mantella had this long after the speech: it adds the player to a radiant then
    # A reply stays with the one being spoken with. In VR the head is turned to someone else as often as not while
    # answering (a shop's counter, whoever stands beside them), and a look alone moved the line to that one.
    partner_seconds: float = 15.0   # spoken with this recently: a look at someone not in it does not take the line
    stick_seconds: float = 60.0     # ... and this recently, when the partner is right beside where the look fell:
    stick_metres: float = 6.0       #     no further off than this,
    stick_degrees: float = 20.0     #     and within this of the look
    everyone_metres: float = 5.0    # "Hey everyone" calls everyone who can hear the player this close


@dataclass(frozen=True)
class Event:
    kind: str                       # "said", "join", "drop", "end"
    time: datetime
    # said
    text: str = ""
    addressee: str | None = None
    reason: str = ""
    in_earshot: tuple[str, ...] = ()
    also: tuple[str, ...] = ()      # the others called by name in the same line ("Hey Piper and Nick")
    would_have: tuple[str, ...] = ()
    joins_radiant: bool = False
    mantella_had: tuple[str, ...] = ()
    mantella_player_in: bool = False
    mantella_then: tuple[str, ...] = ()
    mantella_then_player_in: bool = False
    # join, drop, end
    who: str | tuple[str, ...] | None = None


@dataclass
class Result:
    events: list[Event]
    timeline: Timeline
    rules: Rules
    names: dict[str, str]


LOOK_LEAD_SECONDS = 0.5          # the look just before the first word counts: people look, then speak
RADIO_RELAY_NAME = "mantella radio"
# menus where nothing said reaches anyone: the game's own conversation is running, or the game is paused
SILENT_MENUS = frozenset({"DialogueMenu", "PauseMenu"})
# menus that deal with someone: what is said there is said to them
# menus that keep the player busy building, not reading: a conversation already running goes on in them
TALK_ON_MENUS = frozenset({"WorkshopMenu"})
PARTNER_MENUS = frozenset({"BarterMenu", "ContainerMenu"})     # the actor standing in for whoever is on the other end of a radio call


# said on its own or in a few words, these end the conversation: "see you later", not a goodbye told of in a sentence
GOODBYES = ("goodbye", "good bye", "bye", "see you", "see ya", "so long", "farewell", "take care", "over and out",
            "catch you later", "talk to you later")
GOODBYE_MAX_WORDS = 6


def is_goodbye(text: str, names=()) -> bool:
    said = _words(text)
    if not said or len(said) > GOODBYE_MAX_WORDS:
        return False
    joined = " " + " ".join(said) + " "
    return any(" " + g + " " in joined for g in GOODBYES)


def keyword_goodbye(keywords):
    """A goodbye by the words set on the settings page (End Conversation Keywords), by the rule Mantella's own
    conversations use (src/goodbye.said_goodbye): said as a goodbye, not its words inside a longer sentence.
    `names`: those it could be said to - "bye Piper"."""
    words = [str(k).strip().lower() for k in (keywords or []) if str(k).strip()]

    def check(text: str, names=()) -> bool:
        from src.goodbye import said_goodbye
        return said_goodbye(text or "", words, names)
    return check


def _alias_key(ref: str) -> str:
    """Mantella's ref_id for a form id: the last six digits, or for a light plugin's (FE...) the last three."""
    return ref[-3:].rjust(6, "0") if ref.upper().startswith("FE") else ref[-6:]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


# words that are part of many names and would name half the room on their own
_NOT_A_NAME = {"the", "old", "young", "big", "little", "pilot", "doctor", "mister", "miss", "mr", "mrs", "sister",
               "brother", "father", "mother", "captain", "sergeant", "knight", "paladin", "scribe", "elder", "lancer",
               "proctor", "initiate", "guard", "security", "officer", "city", "settler", "provisioner", "trader",
               "merchant", "vendor", "raider", "gunner", "minuteman", "minutemen", "synth", "ghoul", "mutant",
               "super", "robot", "protectron", "assaultron", "sentry", "bot", "mister", "handy", "gutsy"}
_FORM_ID = re.compile(r"^[0-9A-F]{8}$")


# no word of their own in a name: "De Luca" is one name, as "O'Brien" is
_PARTICLES = {"de", "la", "le", "da", "di", "del", "della", "van", "von", "der", "den", "o", "mc"}


def _name_forms(name: str) -> list[list[str]]:
    """The ways a name is said, as words: in full, and for a name of one or two names each of them that is not
    a title or a common word ("Nick", "Valentine" - not "Doctor"). A particle belongs to the name after it:
    "Tina De Luca" is Tina, and De Luca (also heard as one word, "DeLuca"). A name of three or more ("Diamond
    City Security") counts only in full. A bare form id has none."""
    if _FORM_ID.match(name.strip()):
        return []
    parts = _words(name)
    if not parts:
        return []
    units: list[list[str]] = []
    i = 0
    while i < len(parts):
        j = i
        while j < len(parts) - 1 and parts[j] in _PARTICLES:
            j += 1
        units.append(parts[i:j + 1])
        i = j + 1
    if len(units) == 1 and len(parts) == 1:
        return [parts] if len(parts[0]) >= 3 else []
    forms = [parts]
    joined = ["".join(u) for u in units]
    if joined != parts:
        forms.append(joined)
    if len(units) == 2:
        for u in units:
            if len(u) > 1:
                forms += [u, ["".join(u)]]
            elif len(u[0]) >= 3 and u[0] not in _NOT_A_NAME:
                forms.append(u)
                if u[0].endswith("es") and len(u[0]) > 4:
                    forms.append([u[0][:-2] + "s"])     # "Oakes" comes back from speech-to-text as "Oaks"
    return forms


# said before a name, these make it a call whatever follows: "hey Bob where you going"
GREETINGS = (("excuse", "me"), ("pardon", "me"), ("scuse", "me"), ("good", "morning"), ("good", "afternoon"),
             ("good", "evening"), ("thank", "you"), ("hey",), ("hi",), ("hello",), ("hiya",), ("howdy",), ("yo",),
             ("oi",), ("morning",), ("evening",), ("thanks",))
# said before a name, these change nothing: "so, Bob, ..." is a call by its pause, "and Bob is here" is not one
_FILLERS = {"so", "and", "well", "oh", "ok", "okay", "now", "right", "alright", "but", "listen", "look", "say", "um",
            "uh", "ah", "anyway", "actually"}
# said before a name as part of calling it: "Miss De Luca, a word?"
_TITLES = {"mister", "mr", "miss", "mrs", "ms", "missus", "doctor", "dr", "doc", "captain", "sergeant", "general",
           "sir", "madam", "professor", "elder", "paladin", "knight", "scribe", "sister", "brother", "father",
           "mother", "old", "young"}


# names some carry here that are also something shouted
_ALSO_AN_EXCLAMATION = {"idiot", "bandit"}


def _spoken(text: str) -> list[str]:
    """What was said as words and pauses (the commas and stops speech-to-text writes)."""
    return re.findall(r"[a-z]+|[,.!?;:]", (text or "").lower())


def _greeting_at(words: list[str], i: int) -> int:
    """How many words of a greeting start at i (0: none does)."""
    for g in GREETINGS:
        if tuple(words[i:i + len(g)]) == g:
            return len(g)
    return 0


def _plural(word: str) -> str:
    """Several of what someone is: "settlers", "Minutemen"."""
    return word[:-3] + "men" if word.endswith("man") else word + "s"


def _one_of(word: str) -> str:
    """What one of them is, from what several are called: "Minutemen" -> "minuteman", "guards" -> "guard"."""
    if word.endswith("men"):
        return word[:-3] + "man"
    return word[:-1] if word.endswith("s") and len(word) > 3 else word


# after a list that ends "... and <name>", with no comma written: said TO them ("Piper, Nick and Bob come here")
_SAID_TO_THEM = {"come", "listen", "look", "wait", "stay", "follow", "stop", "hold", "lets"}
# in a later sentence of a line, what makes "<name>, ..." said to them and not an answer naming them
_TO_YOU = _SAID_TO_THEM | {"you", "your"}
# written with a stop that ends no sentence
_ABBREVIATED = {"mr", "mrs", "ms", "dr"}


def _sentences(tokens: list[str]) -> list[tuple[list[str], str]]:
    """What was said, a sentence at a time, each with the stop it ended on ("" when none was written). Commas
    stay as pauses; "Mr." ends nothing, and a trailing-off ("I don't know... Bob, maybe") is a pause."""
    out: list[tuple[list[str], str]] = []
    current: list[str] = []
    i = 0
    while i < len(tokens):
        if tokens[i] not in (".", "!", "?"):
            current.append(tokens[i])
            i += 1
            continue
        j = i
        while j < len(tokens) and tokens[j] in (".", "!", "?"):
            j += 1
        stops = tokens[i:j]
        if stops == ["."] and current and current[-1] in _ABBREVIATED:
            pass
        elif len(stops) > 1 and set(stops) == {"."}:
            current.append(",")
        else:
            if current:
                out.append((current, "?" if "?" in stops else "!" if "!" in stops else "."))
            current = []
        i = j
    if current:
        out.append((current, ""))
    return out


def _called_in(sentence: list[str], at: int, length: int, listed: set[str], first_sentence: bool, stop: str) -> bool:
    """Whether the name standing at `at` in this sentence is called. Names said together - joined by "and", by
    commas, each with a greeting or a title of its own, or run together by speech-to-text - are one: called
    together or spoken of together. Where a word follows the last of them directly, the names after the last plain
    comma are what the sentence is about ("Hey Piper, Bob wants to see you"), and only those in front of it are
    called."""
    def name_starts(k: int) -> bool:
        return k == at or (k < len(sentence) and sentence[k] in listed and not at < k < at + length)

    def run(k: int) -> int:
        """Where the name of one of the others that starts at k ends (k: none starts there)."""
        e = k
        while e < len(sentence) and sentence[e] in listed and not at <= e < at + length:
            e += 1
        return e

    def link(k: int) -> tuple[int, bool, bool] | None:
        """What joins a name ending at k to the next: (where the next starts, by a plain comma, by "and"). A
        greeting of its own ("..., hey Bob") joins it for good; a title ("..., Mr Bob") is part of the name."""
        q, comma, with_and, greeted = k, False, False, False
        if q < len(sentence) and sentence[q] == ",":
            comma, q = True, q + 1
        if q < len(sentence) and sentence[q] == "and":
            with_and, q = True, q + 1
        while q < len(sentence) and not name_starts(q):
            g = _greeting_at(sentence, q)
            if g:
                greeted, q = True, q + g
            elif sentence[q] in _TITLES:
                q += 1
            else:
                break
        if not name_starts(q):
            return None
        return q, comma and not with_and and not greeted, with_and

    # the names said with this one: back to the first of them, on to the last
    spans = [(at, at + length)]
    links: list[tuple[bool, bool]] = []     # for each name after the first: (by a plain comma, by "and")
    k = 0
    while k < at:                           # a group that starts in front of this name and reaches it
        e = run(k)
        if e == k:
            k += 1
            continue
        chain, joins, pos = [(k, e)], [], e
        while True:
            nxt = link(pos)
            if nxt is None:
                break
            begin, by_comma, by_and = nxt
            joins.append((by_comma, by_and))
            if begin == at:
                spans, links = chain + [(at, at + length)], joins
                break
            finish = run(begin)
            if finish == begin or begin > at:
                break
            chain.append((begin, finish))
            pos = finish
        if len(spans) > 1:
            break
        k = e
    pos = spans[-1][1]
    while True:
        nxt = link(pos)
        if nxt is None or nxt[0] == at:
            break
        begin, by_comma, by_and = nxt
        finish = run(begin)
        if finish == begin:
            break
        spans.append((begin, finish))
        links.append((by_comma, by_and))
        pos = finish
    mine = next(i for i, span in enumerate(spans) if span[0] == at)

    def is_called(count: int) -> bool:
        """The single-name rule for the first `count` of them, taken as one name."""
        first, last = spans[0][0], spans[count - 1][1]
        after = sentence[last:]
        lead = [t for t in sentence[:first] if t.isalpha()]
        greeted, i = False, 0
        while i < len(lead):
            g = _greeting_at(lead, i)
            if g:
                greeted, i = True, i + g
            elif lead[i] in _FILLERS or lead[i] in _TITLES:
                i += 1
            else:
                break
        before = first
        while before > 0 and sentence[before - 1] in _TITLES:       # "what do you think, Mr Bob?"
            before -= 1
        if not any(t.isalpha() for t in after) and before > 0 and not sentence[before - 1].isalpha():
            return True                                     # the last thing said, after a pause
        if i != len(lead) or not (greeted or not after or not after[0].isalpha()):
            return False
        # the first thing said: greeted, or with a pause after. In a later sentence of the line a name with a
        # pause after it is as often an answer that names them ("Who did it? Bob, I think."): there it takes
        # a greeting, a question or a shout, or words said to them
        return first_sentence or greeted or stop in ("?", "!") or any(t in _TO_YOU for t in after)

    tail = sentence[spans[-1][1]:]
    closes = (not tail or not tail[0].isalpha()
              or (bool(links) and links[-1][1] and tail[0] in _SAID_TO_THEM))
    cuts = [i + 1 for i, (by_comma, _) in enumerate(links) if by_comma]    # how many stand in front of each plain comma
    tries = ([len(spans)] if closes or not cuts else []) + sorted(cuts, reverse=True)
    return any(count > mine and is_called(count) for count in tries)


def called_form(name: str, text: str, with_names=()) -> tuple[str, ...] | None:
    """The form of their name what was said CALLS them by, or None when it does not (see called_by_name)."""
    tokens = _spoken(text)
    whole = _words(name)
    listed = {w for other in with_names for form in _name_forms(other) for w in form}
    # a name of one word that is a word of its own - what someone is ("Settler", "Raider"), or something shouted
    # ("Idiot!") - said alone is a shout, not a call. "Settler, you too" and "Hey, settler" call them.
    said = [t for t in tokens if t.isalpha()]
    forms = _name_forms(name)
    if len(whole) == 1 and whole[0] in _NOT_A_NAME:
        # what someone is has a plural, and several of them are called by it ("Hey, Minutemen"): one of them
        # is called - a given name has none ("Bobs")
        several = [_plural(whole[0])]
        if said == several:
            return None
        forms = forms + [several]
    if len(whole) == 1 and (whole[0] in _NOT_A_NAME or whole[0] in _ALSO_AN_EXCLAMATION) and said == whole:
        return None
    for number, (sentence, stop) in enumerate(_sentences(tokens)):
        for form in forms:
            n = len(form)
            for i in range(len(sentence) - n + 1):
                if sentence[i:i + n] == form and _called_in(sentence, i, n, listed, number == 0, stop):
                    return tuple(form)
    return None


def called_by_name(name: str, text: str, with_names=()) -> bool:
    """Whether what was said CALLS them by name, not merely names them. In a sentence of it, at the start: after a
    greeting ("hey Bob where you going"), or with a pause after it ("Bob, ...", "So, Bob, ...", "Bob?"). At the
    end: after a pause ("what do you think, Bob?"). "Here's Bob", "I'm not sure Bob can hear us" and "Bob is
    singing" speak of him.
    with_names: the names of the others who could be called. A name said together with theirs is called with it -
    "Hey Piper and Bob", "Piper, Bob, listen", "Hey Piper, hey Bob" - where "Piper and Bob are at the bar" speaks
    of both and "Hey Piper, Bob wants to see you" of him."""
    return called_form(name, text, with_names) is not None


# a hail on their own, whatever follows: nobody says these to the one they are already talking with
_STRONG_HAILS = (("excuse", "me"), ("pardon", "me"), ("scuse", "me"))
_WEAK_HAILS = {"hey", "hi", "hello", "hiya", "howdy", "yo", "oi"}
# what a stranger is called to their face
_ADDRESSES = {"you", "there", "friend", "buddy", "pal", "dude", "mate", "fella", "stranger", "sir", "madam", "maam", "lady", "miss",
              "mister", "kid", "folks", "settler", "guard", "doctor", "doc", "trader", "merchant", "vendor",
              "provisioner", "officer", "soldier", "pilot", "captain", "sergeant", "knight", "paladin", "scribe",
              "elder", "sister", "brother", "minuteman", "traveler", "traveller", "bartender", "barkeep",
              "shopkeeper", "guys", "everyone", "everybody"}


# what everyone near is called together: "Hey everyone", "Hey guys", "Listen up, all of you"
_EVERYONE = (("everyone",), ("everybody",), ("all",), ("guys",), ("you", "guys"), ("folks",), ("yall",), ("y", "all"),
             ("you", "all"), ("all", "of", "you"), ("people",))
# said in front of it, these make it a call to them: "Hey everyone", "Listen up, everyone", "Alright everybody"
_TO_EVERYONE = (("listen", "up"), ("listen",), ("alright",), ("all", "right"), ("okay",), ("ok",), ("right",))
# said after "Everyone," these make it a call: "Everyone, listen up", "Everybody, gather round"
_EVERYONE_DO = {"listen", "gather", "come", "over", "follow", "stay", "wait", "look", "hold", "quiet", "hey"}


def calls_everyone(text: str) -> bool:
    """Whether a sentence of what was said calls everyone near together - a greeting, or "listen up", with what
    everyone is called ("Hey everyone", "Hey guys", "Listen up, all of you"), or that said first with a pause and
    something said to them ("Everyone, listen up"). "Everyone is here" and "Thanks guys for the help yesterday"
    speak of them."""
    for part in re.split(r"[.!?]+|[ ]{2,}", (text or "").lower().replace("y'all", "yall")):
        tokens = _spoken(part)
        words = [t for t in tokens if t.isalpha()]
        if not words:
            continue
        i, greeted = 0, False
        while i < len(words):
            g = _greeting_at(words, i)
            lead = next((len(p) for p in _TO_EVERYONE if tuple(words[i:i + len(p)]) == p), 0)
            if g and not (g == 1 and words[i] == "thanks"):
                greeted, i = True, i + g
            elif lead:
                greeted, i = True, i + lead
            else:
                break
        for name in sorted(_EVERYONE, key=len, reverse=True):
            if tuple(words[i:i + len(name)]) != name:
                continue
            after = words[i + len(name):]
            if greeted and (not after or _paused_after(tokens, name) or after[0] in _EVERYONE_DO
                            or after[0] in ("come", "gather", "listen", "over", "let's", "lets")):
                return True
            if not greeted and i == 0 and after and _paused_after(tokens, name) and after[0] in _EVERYONE_DO:
                return True
    return False


def _paused_after(tokens: list[str], name: tuple[str, ...]) -> bool:
    """Whether a pause (a comma or stop) follows the first place these words stand."""
    n = len(name)
    for k in range(len(tokens) - n + 1):
        if tuple(tokens[k:k + n]) == name:
            return k + n < len(tokens) and not tokens[k + n].isalpha()
    return False


def hails(text: str) -> bool:
    """Whether what was said hails someone - the one looked at: "Excuse me" (whatever follows), or a greeting on
    its own or with what a stranger is called ("Hey.", "Hey you", "Hey, settler", "Hey mister, got a light?").
    "Hey, let's go and see the bar" is a sentence to whoever is being spoken with. Any sentence of the line may be
    the hail - the stops speech-to-text writes, or the two spaces it leaves where it wrote none: "I said settler
    Hey settler, what's your name?"."""
    return any(_hails(part) for part in re.split(r"[.!?]+|[ ]{2,}", text or "") if part.strip())


def _hails(text: str) -> bool:
    tokens = _spoken(text)
    words = [t for t in tokens if t.isalpha()]
    if not words:
        return False
    if tuple(words[:2]) in _STRONG_HAILS:
        return True
    if tokens[0] not in _WEAK_HAILS:
        return False
    rest = tokens[1:]
    if not any(t.isalpha() for t in rest):
        return True                                         # the greeting alone
    while rest and not rest[0].isalpha():
        rest = rest[1:]
    called = 0
    # several of them hailed together ("Hey, settlers") are hailed as one is: the one looked at answers
    while called < len(rest) and (rest[called] in _ADDRESSES or _one_of(rest[called]) in _ADDRESSES):
        called += 1
    # what they are called, and then a pause or nothing: "Hey you", "Hey mister, got a light?" - not "Hey, you
    # know what?" or "Hey, there's the bar", which are sentences to whoever is being spoken with
    return called > 0 and (called == len(rest) or not rest[called].isalpha())


class Replay:
    def __init__(self, timeline: Timeline, rules: Rules, generic_names: dict[str, str]):
        self.t = timeline
        self.rules = rules
        self.snap_times = [s.time for s in timeline.snapshots]
        self.look_times = [l.time for l in timeline.looks]
        self.convo_times = [c.time for c in timeline.conversations]
        self.names = dict(timeline.names)
        self.spoken_names = {ref: [n] for ref, n in self.names.items()}
        for ref in self.names:
            alias = generic_names.get(_alias_key(ref))
            if alias:
                self.spoken_names[ref] = [alias]            # the name the player hears and reads
                self.names[ref] = f"{self.names[ref]} \"{alias}\""
        self.events: list[Event] = []
        self.members: dict[str, datetime] = {}        # in the conversation -> when they last heard the player
        self.last_addressee: str | None = None
        self.last_said: datetime | None = None
        self.on_call = False
        self.call_lines: list[str] = []             # what the player said down the line, for those near
        self.goodbye = is_goodbye                   # the server sets the settings page's words (keyword_goodbye)

    def names_near(self, near=(), also=()) -> list[str]:
        """The names a goodbye could be said to: those in earshot and those in the conversation, as the game
        has them and as the player hears them."""
        out: list[str] = []
        for ref in list(near) + list(also):
            out.extend(self.spoken_names.get(ref, []))
            plain = self.t.names.get(ref) or (near[ref].name if isinstance(near, dict) and ref in near else "")
            if plain:
                out.append(plain)
        return out

    # the live picture (src/live_link.py): appended as it arrives, in time order
    def add_snapshot(self, snapshot: Snapshot):
        self.t.snapshots.append(snapshot)
        self.snap_times.append(snapshot.time)
        for ref, npc in snapshot.npcs.items():
            if ref not in self.names:
                self.names[ref] = npc.name
                self.spoken_names[ref] = [npc.name]

    def add_look(self, look: Look):
        self.t.looks.append(look)
        self.look_times.append(look.time)

    def add_conversation(self, convo: Conversation):
        self.t.conversations.append(convo)
        self.convo_times.append(convo.time)

    def add_menu(self, when: datetime, menu: str, opened: bool):
        self.t.menus.append((when, menu, opened))

    def forget_before(self, when: datetime):
        """Drops what is older than `when`, keeping the last look, conversation and snapshot before it (they still
        hold) and every menu still open."""
        def keep_from(times: list[datetime]) -> int:
            return max(bisect.bisect_right(times, when) - 1, 0)
        i = keep_from(self.snap_times)
        del self.t.snapshots[:i], self.snap_times[:i]
        i = keep_from(self.look_times)
        del self.t.looks[:i], self.look_times[:i]
        i = keep_from(self.convo_times)
        del self.t.conversations[:i], self.convo_times[:i]
        still_open: dict[str, tuple[datetime, str, bool]] = {}
        recent = []
        for m in self.t.menus:
            if m[0] >= when:
                recent.append(m)
            elif m[2]:
                still_open[m[1]] = m
            else:
                still_open.pop(m[1], None)
        self.t.menus[:] = sorted(still_open.values()) + recent

    # what the logs say at a moment
    def earshot(self, when: datetime) -> dict[str, Npc]:
        i = bisect.bisect_right(self.snap_times, when) - 1
        if i < 0 or (when - self.snap_times[i]).total_seconds() > self.rules.stale_seconds:
            return {}
        return {ref: npc for ref, npc in self.t.snapshots[i].npcs.items() if npc.hears and not npc.dead and npc.speaker}

    def look(self, start: datetime, end: datetime) -> str | None:
        """Who was looked at longest while the player spoke (from just before the first word). In a crowd the
        look flickers: a head turning to someone sweeps past others, and the one it passed at the very moment
        speech started was not the one spoken to."""
        frm = start - timedelta(seconds=LOOK_LEAD_SECONDS)
        i = bisect.bisect_right(self.look_times, frm) - 1
        held: dict[str, float] = {}
        current = self.t.looks[i].ref if i >= 0 else None
        since = frm
        for look in self.t.looks[max(i + 1, 0):]:
            if look.time > end:
                break
            if current:
                held[current] = held.get(current, 0.0) + (look.time - since).total_seconds()
            current, since = look.ref, look.time
        if current:
            held[current] = held.get(current, 0.0) + (end - since).total_seconds()
        return max(held, key=held.get) if held else None

    def menu_open(self, when: datetime) -> tuple[str, datetime] | None:
        """The menu open then (the workshop, the Pip-Boy, a terminal...) and when it opened, or None."""
        open_now: list[tuple[str, datetime]] = []
        for t, name, opened in self.t.menus:
            if t > when:
                break
            open_now = [m for m in open_now if m[0] != name]
            if opened:
                open_now.append((name, t))
        return open_now[-1] if open_now else None

    def look_at(self, when: datetime) -> str | None:
        """Who was looked at at that moment."""
        i = bisect.bisect_right(self.look_times, when) - 1
        return self.t.looks[i].ref if i >= 0 else None

    def called(self, u: Utterance, near: dict[str, Npc]) -> list[str]:
        """Those in earshot the player called by name: a name only mentioned ("Here's Bob") calls nobody."""
        names = {ref: self.spoken_names.get(ref, [near[ref].name]) for ref in near}
        return [ref for ref in near
                if any(called_by_name(n, u.text, [o for r, other in names.items() if r != ref for o in other])
                       for n in names[ref])]

    def called_along(self, u: Utterance, near: dict[str, Npc], to: str) -> tuple[str, ...]:
        """The others called by name in the line said to `to`. A name several carry ("Settler", "Minuteman")
        calls one of them: nobody who shares the name of the one spoken to comes along for it, and of several
        who share another name the one looked at, else the nearest, does."""
        def names_of(ref: str) -> list[str]:
            # the one spoken to may not be near (the pilot overhead, reached by name)
            return self.spoken_names.get(ref) or [near[ref].name if ref in near else self.t.names.get(ref, ref)]

        def carried(ref: str) -> tuple[str, ...]:
            """The name the line called them by: two who answer to it ("Nick" - a detective and a settler given
            the name) are one call. Not called by any (the one spoken to, reached another way): their names."""
            others = [o for r in near if r != ref for o in names_of(r)]
            for own in names_of(ref):
                form = called_form(own, u.text, others)
                if form is not None:
                    return form
            return tuple(sorted(n.lower() for n in names_of(ref)))
        looked = self.look(u.start, u.end)
        taken, along = {carried(to)}, []
        for ref in sorted((r for r in self.called(u, near) if r != to),
                          key=lambda r: (r != looked, near[r].distance)):
            if carried(ref) not in taken:
                taken.add(carried(ref))
                along.append(ref)
        return tuple(along)

    def named(self, u: Utterance, near: dict[str, Npc]) -> str | None:
        """The one in earshot the player called by name (the nearest, when the name fits several)."""
        named = self.called(u, near)
        return min(named, key=lambda r: near[r].distance) if named else None

    def replied(self, ref: str, when: datetime):
        """The one being spoken with said a line that ends then: "just spoken with" counts from the last line
        either said. Counted from the player's line alone, a reply eight seconds long used up half of it."""
        if ref == self.last_addressee and self.last_said is not None and when > self.last_said:
            self.last_said = when

    def in_menu(self, u: Utterance, near: dict[str, Npc], menu: str, opened: datetime) -> tuple[str | None, str]:
        """In a menu the player looks at the screen, so a look picks nobody. The game's own dialogue and the pause
        menu: nothing goes. Trading, or someone's inventory: said to the one dealt with, the one looked at as it
        opened. The workshop: a name, else whoever the conversation running is with. Any other (Pip-Boy, terminal,
        crafting): only a name reaches anyone."""
        if menu in SILENT_MENUS:
            return None, f"in the {menu}"
        named = self.named(u, near)
        if named:
            return named, "named"
        if menu in PARTNER_MENUS:
            partner = self.look_at(opened)
            if partner in near:
                return partner, "trading with them"
        if menu in TALK_ON_MENUS and self.members:
            if self.last_addressee in near:
                return self.last_addressee, f"in the {menu}, still talking with them"
            in_it = [ref for ref in near if ref in self.members]
            if in_it:
                return min(in_it, key=lambda r: near[r].distance), f"in the {menu}, still talking with them"
        return None, f"in the {menu}, nobody named"

    def mantella(self, when: datetime) -> Conversation | None:
        i = bisect.bisect_right(self.convo_times, when) - 1
        return self.t.conversations[i] if i >= 0 else None

    # the rules
    def everyone_near(self, near: dict[str, Npc]) -> list[str]:
        """Those "Hey everyone" calls: everyone who can hear the player within everyone_metres, nearest first."""
        return sorted((r for r, n in near.items() if n.distance <= self.rules.everyone_metres),
                      key=lambda r: near[r].distance)

    def addressee(self, u: Utterance, near: dict[str, Npc]) -> tuple[str | None, str]:
        looked = self.look(u.start, u.end)
        if calls_everyone(u.text):
            everyone = self.everyone_near(near)
            if everyone:
                # said to them all: the one looked at answers first, else the nearest
                return (looked if looked in everyone else everyone[0]), "everyone"
        named = self.called(u, near)
        if named:
            if looked in named:
                return looked, "named"
            return min(named, key=lambda r: near[r].distance), "named"
        # One in Mantella's conversation is reached by name wherever they are: the pilot overhead, on the radio,
        # was in it all along, and "<pilot>, take off" went to whoever stood beside the player.
        convo = self.mantella(u.start)
        if convo is not None and convo.player_in:
            for ref in convo.ids:
                if ref not in near and any(called_by_name(n, u.text)
                                           for n in self.spoken_names.get(ref, [self.t.names.get(ref, "")])):
                    return ref, "named"
        if not near:
            return None, "nobody in earshot"
        if looked in near:
            if hails(u.text):
                return looked, "hailed"             # "Excuse me", "Hey you": for the one looked at, partner or not
            partner = self.last_addressee
            if partner and partner != looked and partner in near and self.last_said is not None:
                since = (u.start - self.last_said).total_seconds()
                r = self.rules
                if looked not in self.members and since <= r.partner_seconds:
                    return partner, "still with them"
                if (since <= r.stick_seconds and near[partner].distance <= r.stick_metres
                        and near[partner].degrees <= r.stick_degrees):
                    return partner, "still with them"
            return looked, "looked at"
        if not self.members:
            # talking to oneself, or at the game: a new conversation needs a name or a look
            return None, "nobody named or looked at"
        if self.last_addressee in near:
            return self.last_addressee, "last spoken to"
        # Those in the conversation hear what is said; anyone else needs a look, a name or a hail. In a fight
        # "Careful" went to a raider - not looked at, not named - for being the only one in earshot.
        in_it = [ref for ref in near if ref in self.members]
        if len(near) == 1 and in_it:
            return in_it[0], "only one in earshot"
        if in_it:
            return min(in_it, key=lambda r: near[r].distance), "nearest in the conversation"
        return None, "nobody in the conversation in earshot"

    def radio_relay(self, when: datetime) -> str | None:
        """The relay of a radio call running then (the call's stand-in actor, "Mantella Radio"), or None."""
        convo = self.mantella(when)
        for ref in (convo.ids if convo else ()):
            if self.t.names.get(ref, "").strip().lower() == RADIO_RELAY_NAME:
                return ref
        return None

    def said(self, u: Utterance):
        near = self.earshot(u.start) or self.earshot(u.end)
        relay = self.radio_relay(u.start)
        self.track_call(u.start)
        if relay:
            self.call_lines.append(u.text)
            # On a call everything said goes down the line until it is hung up: "Piper, you there?" is for the
            # Piper on the radio, not the one standing here. Those near are not spoken to, and nothing local
            # starts or carries on from it.
            had = self.mantella(u.end)
            self.events.append(Event(
                "said", u.start, text=u.text, addressee=relay, reason="on the radio",
                in_earshot=tuple(sorted(near, key=lambda r: near[r].distance)), would_have=(relay,),
                mantella_had=had.ids if had else (), mantella_player_in=bool(had and had.player_in),
                mantella_then=had.ids if had else (), mantella_then_player_in=bool(had and had.player_in)))
            return
        if not self.members and self.goodbye(u.text, self.names_near(near)):
            # "Bye" as the player walks off, the conversation already over: it starts none
            had = self.mantella(u.end)
            self.events.append(Event(
                "said", u.start, text=u.text, addressee=None, reason="a goodbye with nobody in a conversation",
                in_earshot=tuple(sorted(near, key=lambda r: near[r].distance)),
                mantella_had=had.ids if had else (), mantella_player_in=bool(had and had.player_in),
                mantella_then=had.ids if had else (), mantella_then_player_in=bool(had and had.player_in)))
            return
        menu = self.menu_open(u.start)
        if menu:
            to, reason = self.in_menu(u, near, *menu)
        else:
            to, reason = self.addressee(u, near)
        radiant = self.mantella(u.start)
        joins = bool(to and radiant and not radiant.player_in and to in radiant.ids
                     and not set(radiant.ids) <= set(self.members))
        # called by name with others ("Hey Piper and Nick"): said to one, and the others are spoken to as well
        also = self.called_along(u, near, to) if to and reason == "named" else ()
        if to and reason == "everyone":
            also = tuple(r for r in self.everyone_near(near) if r != to)
        if to:
            # joining a radiant takes in those of it who can hear the player, not the far end of it
            joined = [r for r in radiant.ids if r in near] if joins else []
            for ref in [to] + list(also) + [r for r, n in near.items() if n.follower] + joined:
                self.members.setdefault(ref, u.end)
            for ref in self.members:
                if ref in near:
                    self.members[ref] = max(self.members[ref], u.end)
            self.last_addressee = to
            self.last_said = u.end
        had = self.mantella(u.end)
        then = self.mantella(u.end + timedelta(seconds=self.rules.settle_seconds))
        self.events.append(Event(
            "said", u.start, text=u.text, addressee=to, reason=reason, also=also,
            in_earshot=tuple(sorted(near, key=lambda r: near[r].distance)), would_have=tuple(self.members),
            joins_radiant=joins, mantella_had=had.ids if had else (), mantella_player_in=bool(had and had.player_in),
            mantella_then=then.ids if then else (), mantella_then_player_in=bool(then and then.player_in)))
        if self.members and self.goodbye(u.text, self.names_near(near, self.members)):
            self.finish(u.end, "goodbye")

    def track_call(self, when: datetime):
        """A call is one to one: it ends the conversation with those near. When it ends, those in earshot have
        heard the player's side of it - only theirs, the other end is in the player's ear."""
        relay = self.radio_relay(when)
        if relay and not self.on_call:
            self.on_call, self.call_lines = True, []
            if self.members:
                self.finish(when, "radio call")
        elif not relay and self.on_call:
            self.on_call = False
            near = self.earshot(when)
            if self.call_lines:
                self.events.append(Event("call end", when, who=tuple(sorted(near, key=lambda r: near[r].distance)),
                                         text=" / ".join(self.call_lines), reason=f"{len(self.call_lines)} line(s)"))
            self.call_lines = []

    def check(self, when: datetime):
        self.track_call(when)
        if not self.members or self.on_call:
            return
        near = self.earshot(when)
        for ref in self.members:
            if ref in near:
                self.members[ref] = max(self.members[ref], when)
        if self.last_said and (when - self.last_said).total_seconds() > self.rules.silence_seconds:
            self.finish(when, "silence")
            return
        if (when - max(self.members.values())).total_seconds() > self.rules.end_seconds:
            self.finish(when, "walked away")
            return
        for ref, npc in near.items():                       # a follower who comes into earshot is in it
            if npc.follower and ref not in self.members:
                self.members[ref] = when
                self.events.append(Event("join", when, who=ref, reason="follower in earshot"))
        if any(ref in near for ref in self.members):        # dropping out: only while someone in it still hears
            for ref, heard in list(self.members.items()):
                if (when - heard).total_seconds() > self.rules.drop_seconds:
                    del self.members[ref]
                    if ref == self.last_addressee:
                        self.last_addressee = None
                    self.events.append(Event("drop", when, who=ref))

    def finish(self, when: datetime, reason: str):
        self.events.append(Event("end", when, reason=reason, who=tuple(self.members)))
        self.members = {}
        self.last_addressee = None
        self.last_said = None


def simulate(timeline: Timeline, utterances: list[Utterance], rules: Rules = Rules(),
             generic_names: dict[str, str] | None = None) -> Result:
    replay = Replay(timeline, rules, generic_names or {})
    pending = sorted(utterances, key=lambda u: u.start)
    moments = [x for x in (timeline.start, timeline.end) if x] + [u.start for u in pending] + [u.end for u in pending]
    if moments:
        tick = min(moments).replace(microsecond=0)
        last = max(moments) + timedelta(seconds=1)
        i = 0
        while tick <= last:
            while i < len(pending) and pending[i].start <= tick:
                replay.said(pending[i])
                i += 1
            replay.check(tick)
            tick += timedelta(seconds=1)
    return Result(replay.events, timeline, rules, replay.names)
