"""Spoken vertibird destinations, with the pilot's read-back.

"Take us to Diamond City" does not launch anything by itself. STT garbles
place names, so the request is held, the pilot reads it back in his own
words ("setting the location for Diamond City - we'll take off when you're
ready, say when"), and only "ready" / "go" / "take off" / "yes" sets the
course. "No" / "cancel" drops it; unanswered, it expires.

Candidates are the player's own settlements (the game sends them when the
pilot is about) and every named map marker in the game's masters
(src/fo4_map_markers.py). Whether a marker is discovered, and whether FPV
can find somewhere to set down near it, is decided in game at fly time.

Matching is forgiving of STT: "sunshine tidings" hits "Sunshine Tidings
Co-op", "nakano residents" hits "Nakano Residence". It is strict about
the trigger: a place merely mentioned in conversation does nothing.
"""
import difflib
import re
import time
from dataclasses import dataclass

from src import spoken_phrases
from src.fo4_map_markers import MAP_MARKERS

SETTLEMENT_SEPARATOR = "|"
ACTION_PREFIX = "mantella_fpv_fly_to_"            # settlement, by name
MARKER_ACTION_PREFIX = "mantella_fpv_fly_marker_"  # plugin:localid:name
CONFIRM_TIMEOUT_SECONDS = 90.0

# Longest first so "fly us to" wins over "fly to".
TRIGGERS = (
    "take us to", "take me to", "take us over to", "bring us to",
    "fly us to", "fly me to", "fly us over to", "fly over to", "fly to",
    "set course for", "set a course for", "plot a course for", "plot a course to", "plot course for",
    "course for", "course to", "head for", "head to", "head over to",
    "let's go to", "lets go to", "let's fly to", "lets fly to", "go to", "flight to",
    # What speech recognition hands back for the above ("flies to" for
    # "fly us to"), and plain talk.
    "flies us to", "flies to", "flyers to", "flyer to", "flying to", "heading for", "heading to", "headed for", "headed to",
    "we're going to", "going to",
    # "We're heading out to Greentop Nursery": said, and only remembered as a place mentioned
    "destination is", "destination's", "our destination is", "the destination is", "set the destination to",
    "set the destination for", "set destination to", "set destination for",
    "head out to", "heading out to", "headed out to", "going out to", "fly out to", "flying out to",
    "take us out to", "get us to",
    # "go back to Jamaica Plain" matched nothing: back to a place is a flight there
    "go back to", "going back to", "head back to", "heading back to", "fly back to", "get back to", "return to",
    # "fly to Murkwater" came back from speech-to-text as "Flight of Merkwater"
    "flight of", "flights to", "fly it to",
    # "take the vertibird (back) to Finch Farm": the aircraft named between the verb and "to" is left out first
    "take to", "take it to", "take her to", "take back to", "take it back to", "take her back to",
)

READY_PHRASES = (
    "ready", "we're ready", "were ready", "i'm ready", "im ready", "ready when you are",
    "go", "go ahead", "go go go", "let's go", "lets go", "take off", "take us up",
    "lift off", "punch it", "do it", "hit it", "yes", "yeah", "yep", "yup", "aye",
    "confirmed", "confirm", "affirmative", "roger", "roger that", "that's right", "when", "go now",
    "thats right", "correct", "when you're ready", "when youre ready", "now",
)

CANCEL_PHRASES = (
    "no", "nope", "negative", "cancel", "cancel that", "scratch that", "belay that",
    "hold on", "hold up", "wait", "never mind", "nevermind", "forget it", "stand down",
    "that's wrong", "thats wrong", "wrong place",
)

_STOP = {"the", "a", "to", "at", "please", "now", "then", "ok", "okay"}
_MIN_RATIO = 0.75
_MAX_CONFIRM_WORDS = 7


@dataclass
class Destination:
    name: str
    kind: str                 # "settlement" | "marker" | "order"
    plugin: str = ""          # for an order: its key (ORDERS)
    local_id: int = 0

    @property
    def action(self) -> str:
        if self.kind == "settlement":
            return ACTION_PREFIX + self.name
        if self.kind == "order":
            return ORDER_ACTION_PREFIX + self.plugin
        return f"{MARKER_ACTION_PREFIX}{self.plugin}:{self.local_id}:{self.name}"


# (scripts v92) Orders to the pilot that need no destination - FPV's own remote
# menu (FPV_Command) commands, said aloud, in person or over the radio. Read back and
# confirmed like a flight. key -> (what the pilot reads back, trigger phrases).
ORDER_ACTION_PREFIX = "mantella_fpv_cmd:"
ORDERS = {
    "pickup": ("coming to pick the player up, landing near them", (
        "pick me up", "pick us up", "come pick me up", "come pick us up", "come and pick me up",
        "come get me", "come and get me", "come get us", "come and get us", "extract me", "extraction",
        "come to me", "come to my position", "fly to me", "fly to my position", "come here", "get over here",
        # "land near me" - FPV's pick-up IS "fly to the player and land"
        "land near me", "land by me", "land next to me", "lands near me", "land close to me", "come land near me")),
    "home": ("flying the aircraft home to its pad", (
        "fly home", "go home", "head home", "return home", "back to base", "return to base", "head back to base",
        "go back home", "take her home", "take it home")),
    # the cargo words count as filler (see _resolve_order_one), so "fly home and unload the cargo"
    # is recognised
    "home_unload": ("flying home to unload the cargo", (
        "unload the cargo", "drop off the cargo", "fly home and unload", "take the cargo home",
        "home and unload", "unload everything", "drop off the loot", "take the loot home", "drop the cargo off")),
    "unload_return": ("flying home to unload the cargo, then coming back", (
        "unload and come back", "unload and return", "drop the cargo and come back")),
    "orbit": ("circling overhead, following the player", (
        "circle overhead", "orbit me", "orbit overhead", "follow me", "follow us", "cover me", "cover us",
        "stay overhead", "keep circling", "keep me covered", "provide air cover", "air cover",
        "orbit", "circle", "circle around", "circle me", "circle us",
        # "why don't you patrol our position while we move": the player's position, as they go
        "patrol our position", "patrol my position", "cover our position", "cover my position",
        "watch over us", "watch over me", "keep us covered")),
    "patrol": ("patrolling over this spot", (
        "patrol here", "patrol this area", "patrol this position", "keep watch here", "watch this area",
        "guard this area", "circle here", "patrol", "patrol the area", "patrol around here", "patrol around",
        "do a patrol", "patrol this spot",
        # common phrasings for a patrol
        "control the area", "control this area", "secure the area", "secure this area",
        "orbit the area", "orbit this area", "circle the area", "circle this area", "watch the area",
        # the aircraft cannot hover; patrolling over the spot is the nearest thing it does
        "hover", "hover here", "hover over here", "hover over this spot", "hover over this area", "hover around here")),          # not "hold ...": "hold" is a don't-go word ("hold on")
    "stop_combat": ("breaking off the fight", (
        "stop fighting", "break off", "cease fire", "disengage", "stop shooting", "pull out",
        "leave combat", "stop combat", "end combat", "exit combat", "out of combat", "get out of combat",
        "leave the fight", "break off combat")),
    "land": ("setting down", (
        "land", "land now", "land here", "set down", "set her down", "put her down", "touch down", "land the bird",
        "bring her down", "bring it down", "come down", "take her down", "land it", "land her")),
}


# these are also said to companions, so with anyone else in the conversation they must name the
# pilot to count as an order.
NEEDS_NAME = {"follow me", "follow us", "cover me", "cover us", "come here", "come to me", "get over here",
              "keep me covered", "circle me", "circle us", "orbit me",
              # also said to companions: "Go home." dismissing a companion must not send the
              # aircraft home, "Stop shooting!" in a fight must not break off its attack
              "go home", "head home", "return home", "go back home", "back to base", "return to base",
              "head back to base", "come and get me", "come get me", "come get us", "come and get us",
              "keep watch here", "watch this area", "watch the area", "guard this area", "come down", "bring it down",
              "cover our position", "cover my position", "watch over us", "watch over me", "keep us covered",
              *ORDERS["stop_combat"][1]}
# "<pilot>, why don't you patrol this area?" must not be read as a refusal ("don't")
_POLITE = ("why don't you ", "why dont you ", "can you ", "could you ", "would you ", "will you ")
# words that set a condition: what follows the comma is for then, not now ("if we see raiders, land")
_CONDITIONS = {"if", "when", "once", "after", "before", "until", "unless", "whenever"}
# Speech-to-text runs an order into one word: "orbit us" can come back as "Orbitus"
_HEARD = {"orbitus": "orbit us", "orbitas": "orbit us", "orbitz": "orbit", "orbits": "orbit",
          "circleus": "circle us", "circlus": "circle us", "orbitme": "orbit me", "circleme": "circle me",
          "coverus": "cover us", "coveras": "cover us", "coverme": "cover me"}
# "circle us" as one made-up word: "Circolas", "Circulous", "circulus" (not "circus": no l in it)
_HEARD_CIRCLE_US = re.compile(r"^cir[ck]+[aeiou]*l[aeiou]*[aeu]s$")


def _as_heard(word: str) -> str:
    if word in _HEARD:
        return _HEARD[word]
    return "circle us" if _HEARD_CIRCLE_US.match(word) else word


# what speech-to-text is told to expect while a pilot is in the conversation: said in two short words, the
# orders were the ones it mangled
STT_ORDER_WORDS = ("circle us", "cover us", "take off", "land", "fly to", "pick us up", "patrol", "leave combat")


# The words of the pilot's name in the current conversation (set_pilot_names), with the forms speech
# recognition commonly makes of them: a name around an order is filler, not part of the order.
_pilot_names: set = set()


def name_forms(names) -> set:
    """Each name word with its possessive and the forms speech recognition makes of a trailing "s" or "es"."""
    out = set()
    for name in names or ():
        for w in re.findall(r"[a-z']+", str(name).lower().replace("\u2019", "'")):
            base = w[:-2] if w.endswith("'s") else w
            if len(base) < 3 or base == "pilot":
                continue
            forms = {base, base + "'s"}
            if base.endswith("es"):
                forms.add(base[:-2] + "s")
            if base.endswith("s"):
                forms.add(base[:-1])
            for f in list(forms):
                if f.endswith("s") and len(f) > 3:
                    forms.add(f[:-1])
            out |= forms
    return out


def set_pilot_names(names) -> set:
    """The pilot(s) in this conversation; returns the name words now counted as filler."""
    global _pilot_names
    _pilot_names = name_forms(names)
    return set(_pilot_names)


def resolve_order(player_text: str, named: bool = True) -> Destination | None:
    """An order for the pilot in the line. Each sentence is tried on its own, the
    whole line last: "Pilot, land. You're out of ammunition." is the order "land"."""
    # (review) a don't-go word anywhere in the line - not only in the sentence with the order - is no order:
    # "Land? No, don't land!" landed at once with the bird up
    whole_text = " " + re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")) + " "
    # "why don't you patrol this area?" asks for it: its "don't" is no don't-go word
    for polite in _POLITE:
        whole_text = whole_text.replace(" " + polite, " ")
    whole = whole_text.split()
    if any(w in _NEGATIONS - {"stop"} for w in whole):
        return None
    parts = [p for p in re.split(r"[.!?;]+", player_text or "") if p.strip()]
    candidates = parts + [player_text] if len(parts) > 1 else [player_text]
    # The last comma clause of each sentence too: speech-to-text writes a comma where a stop was said - "We just
    # need to do a test, circle us" was "I didn't quite catch the order". Not in a line that sets a condition:
    # "if we see raiders, land" is no order to land now.
    # Only after a clause that is a sentence of its own: "Reyes, land" and "Hey Nick, circle us" are said to someone.
    if not any(w in _CONDITIONS for w in whole):
        for part in parts:
            clauses = [c for c in part.split(",") if c.strip()]
            if len(clauses) > 1 and len(re.findall(r"[a-z']+", clauses[-2].lower())) >= 3:
                candidates.append(clauses[-1])
    for part in candidates:
        found = _resolve_order_one(part, named)
        if found is not None:
            return found
    # Speech-to-text writes much of a line without a stop: "... by the looks of it Hey <pilot> Exit Combat Take
    # the vertibird back to <place>". What follows his name is tried from its start, shorter and shorter: the
    # order and nothing but fillers, as everywhere - what is said of a fight later in the line is no order.
    after = _after_the_pilots_name(player_text)
    for length in range(min(len(after), 9), 0, -1):
        found = _resolve_order_one(" ".join(after[:length]), named)
        if found is not None:
            return found
    return None


def _after_the_pilots_name(player_text: str) -> list[str]:
    """The words after the pilot is named in the line (his name, or "pilot"), or none when he is not."""
    words = re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")).split()
    named = [i for i, w in enumerate(words) if w == "pilot" or w in _pilot_names]
    return words[named[-1] + 1:] if named else []


def goes_without_readback(destination: "Destination", aircraft_airborne: bool, player_aboard: bool) -> bool:
    """An order to the pilot (patrol, circle overhead, pick up, land, home, unload) goes at once, with no
    read-back: the player gave the order and did not think of saying "go" after it - the order was held, the
    pilot said "say the word", and it expired. A flight to a named place keeps its read-back."""
    return destination is not None and destination.kind == "order"


def _resolve_order_one(player_text: str, named: bool = True) -> Destination | None:
    """An order for the pilot named in the line - only when the line is short and starts with or
    is the order ("Pilot, come pick me up", "pick us up please"), so a mention in conversation
    ("we should fly home soon") is not one."""
    low = " " + re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("’", "'")) + " "
    for polite in _POLITE:
        low = low.replace(" " + polite, " ")
    words = " ".join(_as_heard(w) for w in low.split()).split()
    # the don't-go words block an order too - except "stop", which is one ("stop fighting")
    if not words or len(words) > 9 or any(w in _NEGATIONS - {"stop"} for w in words):
        return None
    filler = {"pilot", "please", "now", "then", "ok", "okay", "alright", "hey", "can", "you",
              "could", "would", "will", "just", "go", "ahead", "and", "the", "to", "right", "away", "asap",
              # "<pilot>, just take off and patrol this area"
              "take", "off", "lift", "get", "up", "in", "into", "air", "start", "a", "bit", "little",
              # "All right, land"
              "all", "alright", "yeah", "so", "well", "uh", "um", "mate",
              # "Need you to come and pick us up", "Pilot, land the Vertibird here"
              "need", "i", "we", "come", "vertibird", "bird", "it", "her", "this", "now", "for", "us", "here"}
    filler |= _pilot_names
    # "F***ing Land!" - swearing around an order is still the order
    filler |= {"fucking", "fuckin", "f", "ing", "bloody", "damn", "goddamn", "god", "for", "sake"}
    # "fly home and unload the cargo" - the cargo, and the verbs said before an order
    filler |= {"fly", "head", "cargo", "loot", "stuff", "gear", "everything"}
    text = " ".join(words)
    # "patrol our position while we move": what the player does meanwhile is no part of the order
    text = re.split(r" (?:while|whilst) ", f" {text} ")[0].strip()
    # "... unload the cargo and come back" / "then come back" / "and return": the unload order, coming back
    returning = False
    for tail in (" and come back", " then come back", " and come straight back", " and return", " then return"):
        # not when the line is already a come-back phrase: "drop the cargo and come back"
        if any(f" {p} " in f" {text} " for p in ORDERS["unload_return"][1]):
            break
        if text.endswith(tail) and text != tail.strip():
            text, returning = text[: -len(tail)], True
            break
    # unnamed, a companion phrase anywhere in the line is no order - not just as
    # the matched phrase: "Circle us" was skipped as "circle us" but then matched as "circle" + the filler "us"
    if not named and any(f" {n} " in f" {text} " for n in NEEDS_NAME):
        return None
    best = None
    for key, (readback, phrases) in ORDERS.items():
        for p in spoken_phrases.with_added(spoken_phrases.ORDER_PREFIX + key, phrases):
            # the order and nothing but names and fillers around it: "Pilot, come pick me up",
            # "pick us up please" - not "the land here is cursed"
            if not (text == p or text.startswith(p + " ") or text.endswith(" " + p) or f" {p} " in f" {text} "):
                continue
            rest = f" {text} ".replace(f" {p} ", " ", 1).split()
            # "land the Vertibird here, land": the order said twice is still the order
            if all(w in filler or w in p.split() for w in rest) and (best is None or len(p) > best[0]):
                best = (len(p), key, readback)
    if best is None:
        return None
    _, key, readback = best
    if returning:
        if key != "home_unload":
            return None               # "patrol and come back" is not an order the aircraft takes
        key = "unload_return"
        readback = ORDERS[key][0]
    return Destination(readback, "order", plugin=key)


TAKEOFF_PHRASES = ("take off", "lift off", "get airborne", "get in the air", "take to the air")
_TAKEOFF_FILLER = {"pilot", "please", "now", "then", "ok", "okay", "alright", "all", "right", "hey", "and", "just",
                   "go", "ahead", "oh", "well", "so", "yeah", "can", "you", "could", "would", "will"}


def takeoff_order(player_text: str, bare_only: bool = False) -> Destination | None:
    """ "Take off", said with nowhere to fly to and the player staying on the ground: the aircraft goes up and
    circles overhead. Only the words themselves, around the pilot's name - not "we should take off before
    dark", not "take off your armour". bare_only: others are in the conversation and the pilot was not named -
    then nothing but the two words ("All right, take off then" may be said to anyone)."""
    if "?" in (player_text or ""):
        return None
    words = re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")).split()
    if bare_only and " ".join(words) not in ("take off", "lift off"):
        return None
    said = " ".join(w for w in words if w not in _TAKEOFF_FILLER and w not in _pilot_names)
    if said not in TAKEOFF_PHRASES:
        return None
    return Destination(ORDERS["orbit"][0], "order", plugin="orbit")


# What an order to the aircraft starts with. Heard at the head of a clause in a line that matched no order, the
# pilot is told he missed one. At the head of a clause only: "how was the flight?", "this land is beautiful" and
# "of course" are talk.
_ORDER_STARTS = re.compile(
    r"^(?:fly|land|circle|orbit|patrol|hover|divert|strafe|engage|extract|take off|lift off|touch down|"
    r"set (?:her |it )?down|pick (?:me|us) up|come (?:and )?get|cover (?:me|us)|head (?:to|for|back|home)|"
    r"go (?:back|home)|return to|open fire|cease fire|hold fire|break off|disengage|"
    r"(?:leave|stop|end|exit) (?:the )?(?:combat|fight|fighting|shooting)|(?:set|plot) (?:a )?course)\b")
_ASKS = {"how", "what", "why", "when", "where", "who", "which", "did", "do", "does", "is", "are", "was", "were",
         "have", "has", "had"}
_CLAUSE_FILLER = {"pilot", "please", "now", "then", "ok", "okay", "alright", "all", "right", "hey", "just", "go",
                  "ahead", "oh", "well", "so", "yeah", "and", "quickly", "quick"}
# said to the pilot by name in a word or two, these are talk, not an order he missed
_NOT_AN_ORDER = {"thanks", "thank", "you", "yes", "no", "yeah", "yep", "nope", "hello", "hi", "hey", "bye",
                 "goodbye", "good", "great", "nice", "sorry", "what", "why", "how", "really", "sure", "right",
                 "okay", "ok", "alright", "well", "oh", "cheers", "copy", "roger", "understood", "please", "pilot",
                 "morning", "evening", "night", "job", "work", "done", "there", "here", "now", "wait", "go",
                 "ready", "and", "the", "a", "that", "this", "it", "is", "for", "to", "of", "all", "so"}


def sounds_like_an_order(player_text: str) -> bool:
    """Whether some clause of the line starts as an order to the aircraft would - and is not a question about
    flying ("how was the flight?"). A request ("can you land on that roof?") is an order."""
    low = (player_text or "").lower().replace("\u2019", "'")
    for polite in _POLITE:
        low = low.replace(polite, "")
    for clause in re.split(r"[,.!?;:]+|\b(?:and|then)\b", low):
        words = re.sub(r"[^a-z' ]+", " ", clause).split()
        while words and (words[0] in _CLAUSE_FILLER or words[0] in _pilot_names):
            words = words[1:]
        if not words or words[0] in _ASKS:
            continue
        if _ORDER_STARTS.match(" ".join(words)):
            return True
    return False


def garbled_to_the_pilot(player_text: str) -> bool:
    """One word said to the pilot by name that is no word he would know ("Oakes, Circolas"): most likely an
    order speech-to-text mangled. Two words and more are talk ("Oakes, how are you?")."""
    words = re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")).split()
    if not words or len(words) > 3 or not any(w in _pilot_names or w == "pilot" for w in words):
        return False
    rest = [w for w in words if w not in _pilot_names and w not in _NOT_AN_ORDER]
    return len(rest) == 1 and len(rest[0]) >= 5


def no_order_event() -> str:
    return ("No order for the aircraft was recognised in what the player just said: the aircraft goes on "
            "exactly as it was and nothing new is being done. If the player was telling you to fly somewhere, "
            "take off, land, circle, fight or break off, you did not catch it - say so in a few words and ask "
            "them to say it again. Do not say you are doing it.")


# No order switches the aircraft to manual; without a note the pilot plays along ("switching to
# manual, you're taking the controls") while nothing has changed.
_MANUAL_ASKS = ("manual", "manually", "take the controls", "take over the controls",
                "let me fly", "i'll fly", "i will fly", "give me the controls", "hand me the controls",
                "hand over the controls", "you have control", "i have control", "my controls", "autopilot")


def asks_for_manual(player_text: str) -> bool:
    low = " " + re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")) + " "
    low = " ".join(low.split())
    return any(f" {p} " in f" {low} " for p in _MANUAL_ASKS)


def no_manual_event() -> str:
    return ("The player asked to switch the aircraft to manual or to hand over the controls. That is not "
            "an order the aircraft takes: nothing about it has changed and the pilot is still flying it. "
            "Say so plainly - do not act as if the controls changed hands.")


@dataclass
class PendingFlight:
    destination: Destination
    asked_at: float

    def expired(self, now: float | None = None) -> bool:
        return ((now if now is not None else time.time()) - self.asked_at) > CONFIRM_TIMEOUT_SECONDS


def _norm(text: str) -> str:
    text = re.sub(r"[^a-z0-9' ]+", " ", (text or "").lower())
    return " ".join(w for w in text.split() if w not in _STOP and w not in _pilot_names)


# "you fly the vertibird to X" is "fly to X": the aircraft named between the verb and "to"
# (the longer first: "the birdie bird" is speech-to-text for "the vertibird")
_AIRCRAFT_WORDS = (" the birdie bird", " the birdy bird", " the vertibird", " the birdie", " the bird", " the aircraft",
                   " the chopper", " the vb", " vertibird")
# After a trigger, these are not places: "going to stay here", "heading to bed", "going to wait"
_NOT_A_PLACE = {"not", "no", "nowhere", "stay", "wait", "be", "remain", "stick", "hang", "rest", "sleep", "camp", "keep", "sit",
                "hold", "stop", "leave", "need", "have", "get", "do", "make", "try", "see", "take", "bed",
                "talk", "look", "check", "find", "grab", "drop", "build", "work"}


def _remainder(text: str) -> str | None:
    low = (text or "").lower()
    for w in _AIRCRAFT_WORDS:
        low = low.replace(w, "")
    # every trigger in the line, earliest first (the longest where two start together): a verb after
    # the first one moves on to the next - "I'm going to need you to fly us to Sanctuary Hills" was
    # "going to" + "need" and nothing at all
    found: dict[int, int] = {}
    for trig in spoken_phrases.with_added("flight_go", TRIGGERS):
        for m in re.finditer(re.escape(trig), low):
            found[m.start()] = max(found.get(m.start(), 0), m.end())
    for start in sorted(found):
        spoken = _after_trigger(low, (start, found[start]))
        if spoken is not _NEXT_TRIGGER:
            return spoken
    return None


_NEXT_TRIGGER = object()


def _after_trigger(low: str, best: tuple[int, int]):
    """The place after this trigger, None when the line asks for no flight, or _NEXT_TRIGGER when
    a verb follows it and a later trigger may still name one."""
    # "don't fly to Diamond City", "we're not going to Covenant": ruled out, not asked for
    # its own clause only: "No problem, take us to Diamond City" is a request
    # (a dash breaks a clause too: "Not a problem - take us to X")
    clause = re.split(r"[,.;!?–—]|\s-\s", low[:best[0]])[-1]
    before = re.sub(r"[^a-z' ]+", " ", clause.replace("’", "'")).split()[-3:]
    # ... but a request asked the polite way round is still one: "why don't you take us to X",
    # "can't you fly us to X?", "won't we head out to X"
    polite = re.search(r"\bwhy (?:don'?t|not)\b|\b(?:can'?t|won'?t|couldn'?t|wouldn'?t) (?:you|we)\b",
                       " ".join(before))
    if not polite and any(w in ("don't", "dont", "not", "never", "no", "won't", "wont", "can't", "cant",
                                "shouldn't", "shouldnt") for w in before):
        return None
    rest = low[best[1]:]
    # Stop at a clause break: "take us to sanctuary, we need supplies".
    rest = re.split(r"[,.;!?]", rest, 1)[0]
    words = rest.split()
    # "going to stay here at Covenant": "here", or a verb after the trigger, is no destination
    if "here" in words:
        return None
    if words and words[0] in _NOT_A_PLACE:
        return _NEXT_TRIGGER
    return _norm(rest)


def _score(spoken: str, name: str) -> float:
    n = _norm(name)
    if not spoken or not n:
        return 0.0
    if spoken == n:
        return 1.0
    words = spoken.split()
    # A fragment counts only as WHOLE words of the name ("sunshine tidings"
    # in "Sunshine Tidings Co-op", "castle" in "The Castle"). A bare "good"
    # is a perfect substring of "goodneighbor" and must not fly the player
    # there.
    name_words = n.split()
    if all(w in name_words for w in words) or all(w in words for w in name_words):
        return 0.98          # below an exact name: "sanctuary hills" is Sanctuary Hills, not Sanctuary
    best = difflib.SequenceMatcher(None, spoken, n).ratio()
    # A prefix of the name ("sunshine tidings" for "Sunshine Tidings Co-op")
    # or the spoken words squeezed together ("star light" for "starlight").
    head = " ".join(n.split()[:len(words)])
    best = max(best, difflib.SequenceMatcher(None, spoken, head).ratio())
    best = max(best, difflib.SequenceMatcher(None, "".join(words), "".join(head.split())).ratio())
    return best


def _best_place(spoken: str, settlements: list[str], min_ratio: float) -> Destination | None:
    """The candidate closest to the spoken words. Settlements win ties: a
    settlement named after a marker (Sanctuary Hills) flies to its own pad."""
    if not spoken:
        return None
    # Ties: settlement over marker, then the SHORTER name - "the castle"
    # is The Castle, not King Cola's Castle.
    best: tuple[float, int, int, Destination] | None = None
    for s in settlements or []:
        cand = (_score(spoken, s), 1, -len(s), Destination(s, "settlement"))
        if best is None or cand[:3] > best[:3]:
            best = cand
    for name, (plugin, local_id, _ws) in MAP_MARKERS.items():
        cand = (_score(spoken, name), 0, -len(name), Destination(name, "marker", plugin, local_id))
        if best is None or cand[:3] > best[:3]:
            best = cand
    if best and best[0] >= min_ratio:
        return best[3]
    return None


# "take us there", "set a course" with nothing after: the place named in
# an earlier line: "What about Fens Street Sewer", then "set a course",
# "let's go", "take us there" - no single line carries a trigger AND a place.
THERE_TRIGGERS = (
    "take us there", "take me there", "fly us there", "fly there", "head there",
    "let's go there", "lets go there", "go there", "set a course", "set course",
    "plot a course", "plot the course", "take us then", "off we go",
)

# A place standing more or less alone in a line: "Fenstreet Sewers." or
# "what about the fens street sewer". Stricter than a triggered request,
# because any line at all is a candidate.
_MENTION_MIN_RATIO = 0.85
_MENTION_MAX_WORDS = 8
_MENTION_LEAD = ("what about", "how about", "how far is", "how far away is", "how far to",
                 "can we get to", "can we fly to", "can we go to", "could we go to",
                 "is it far to", "what's at", "whats at")


# How long "there" can refer back: a place named ten minutes ago and
# forgotten by the player must not be where "take us there" flies.
PLACE_MEMORY_SECONDS = 300.0       # the pilot and the others can talk for three minutes before the "go"

_CORRECTION_LEAD = ("not ", "no ", "no,", "not,")
# The first word of a clause that names a place to be ruled out, not flown to: "no, NOT Sanctuary"
_RULED_OUT = {"not", "no", "don't", "dont", "never", "nowhere"}


def _rules_out(clause: str) -> bool:
    words = re.sub(r"[^a-z' ]+", " ", (clause or "").lower().replace("’", "'")).split()
    return bool(words) and words[0] in _RULED_OUT


class PlaceMemory:
    """The last place the player named, for 'there' - for a few minutes."""

    def __init__(self, now=time.time) -> None:
        self.__now = now
        self.__last: Destination | None = None
        self.__when: float = 0.0

    @property
    def last(self) -> Destination | None:
        if self.__last is not None and self.__now() - self.__when > PLACE_MEMORY_SECONDS:
            self.__last = None
        return self.__last

    def forget(self) -> None:
        self.__last = None

    def note(self, player_text: str, settlements: list[str]) -> Destination | None:
        """Remembers a place if this line names one. Returns it, or None."""
        low = (player_text or "").lower().strip()
        words = re.sub(r"[^a-z0-9' ]+", " ", low).split()
        if not words or len(words) > _MENTION_MAX_WORDS:
            return None
        clauses = [c for c in re.split(r"[,.;!?]", low) if c.strip()]
        if not clauses:
            return None
        # "not Goodneighbor, Sanctuary Hills" / "no, the Castle": the LAST
        # clause is the place meant; the first names the mistake.
        corrected = low.startswith(_CORRECTION_LEAD) and len(clauses) >= 2
        candidate = clauses[-1] if corrected else clauses[0]
        # "no, not Sanctuary" / "not Sanctuary": the place named is the one ruled out
        if _rules_out(candidate):
            return None
        if not corrected:
            # a triggered request is handled by resolve_destination; a lead-in
            # question or a bare name is what this is for
            led = False
            for lead in sorted(_MENTION_LEAD, key=len, reverse=True):
                i = candidate.find(lead)
                if i >= 0:
                    candidate = candidate[i + len(lead):]
                    led = True
                    break
            if not led and _is_question(player_text):
                # "Is there a cave nearby?" asks about the world; it names no place to go
                return None
        spoken = _norm(candidate)
        spoken = re.sub(r"\bfrom here\b|\bthen\b", "", spoken).strip()
        found = _best_place(spoken, settlements, _MENTION_MIN_RATIO)
        if found:
            self.__last = found
            self.__when = self.__now()
        return found


def is_correction(player_text: str) -> bool:
    return (player_text or "").lower().strip().startswith(_CORRECTION_LEAD)


# The whole utterance is a place: "Goodneighbor", "Spectacle Island.",
# "Goodneighbor, please" - the answer to "where to?".
# The read-back makes a false hit cheap, so this is deliberately loose
# about wrapping and strict about the match.
_BARE_MAX_WORDS = 4
_BARE_MIN_RATIO = 0.9


def _bare_place(player_text: str, settlements: list[str]) -> Destination | None:
    """Only a clause that IS the name - whole-string closeness, not the
    containment the triggered path allows: "Goodneighbor is a dump" must
    not fly. Any comma clause may be the name ("Pilot, Goodneighbor")."""
    low = (player_text or "").lower()
    all_words = re.sub(r"[^a-z0-9' ]+", " ", low).split()
    if not all_words or len(all_words) > _BARE_MAX_WORDS:
        return None
    for clause in re.split(r"[,.;!?]", low):
        spoken = _norm(clause)
        if not spoken or len(spoken) < 4:
            continue
        best: tuple[float, int, int, Destination] | None = None
        for s in settlements or []:
            r = difflib.SequenceMatcher(None, spoken, _norm(s)).ratio()
            cand = (r, 1, -len(s), Destination(s, "settlement"))
            if best is None or cand[:3] > best[:3]:
                best = cand
        for name, (plugin, local_id, _ws) in MAP_MARKERS.items():
            n = _norm(name)
            r = max(difflib.SequenceMatcher(None, spoken, n).ratio(),
                    difflib.SequenceMatcher(None, "".join(spoken.split()), "".join(n.split())).ratio())
            cand = (r, 0, -len(name), Destination(name, "marker", plugin, local_id))
            if best is None or cand[:3] > best[:3]:
                best = cand
        if best and best[0] >= _BARE_MIN_RATIO:
            return best[3]
    return None


def course_line(held: "Destination | None", just_landed: str = "") -> str:
    """A standing fact for the pilot on the ground: what course there really is. Without it the pilot (and the
    others) filled the wait with "engines roaring, let's get moving", "destination set" and "everything's set"
    while nothing was held, and the player could not tell why the aircraft never left. `just_landed`: where a flight
    set down a moment ago - "nobody has given you a destination yet" had her answer "we're still on the ground"."""
    if held is None and just_landed:
        return (f" You flew here and landed at {just_landed}; that flight is over and no new course is set. Never say "
                f"a new course is set or that you are taking off - if the player wants to fly on, ask where to.")
    if held is None:
        return (" No course is set: nobody has given you a destination yet. Never say a course or destination is "
                "set, that the engines are running or that you are taking off - if the player wants to fly, ask "
                "where to. You carry out an order only when you are told here that it was given: if you did not "
                "catch what the player wants of the aircraft, say so and ask them to say it again.")
    if held.kind == "order":
        return (f" The player's order ({held.name}) has been read back and waits for their word. Do not carry it "
                f"out or say you are doing it until they say go.")
    return (f" {held.name} has been read back as the destination and waits for the player's word (\"ready\", \"go\"). "
            f"Until they say it, you are not taking off - do not say you are, and do not ask again.")


def no_course_event() -> str:
    return ("The player says they are ready, but no destination has been set - nothing to "
            "fly to yet. Ask where to; do not take off or say a course is set.")


def resolve_destination(player_text: str, settlements: list[str],
                        memory: "PlaceMemory | None" = None, here: str = "") -> Destination | None:
    """The place the player asked to be flown to, or None.

    A trigger with a place names it outright; a place on its own is a
    request too; a trigger with "there" (or a bare "set a course") means
    the place last named, when one is known. The place the player is
    standing in (`here`) is never a destination.
    """
    found = None
    spoken = _remainder(player_text)
    if spoken:
        found = _best_place(spoken, settlements, _MIN_RATIO)
        if found is not None and _only_a_back_trigger(player_text) and not _names_in_full(spoken, found.name):
            # "let's get back to the point" is not a flight to a place with "Point" in its name
            found = None
    if found is None:
        found = _bare_place(player_text, settlements)
    if found is None and memory is not None and memory.last is not None:
        if _short_match(player_text, spoken_phrases.with_added("flight_there", THERE_TRIGGERS)):
            found = memory.last
    if is_here(found, here):
        return None
    return found


# "back to" a place is a flight there, and also how people talk ("get back to the point", "return to camp"): with
# these alone the place has to be named by its own name, not by one word of it
BACK_TRIGGERS = ("go back to", "going back to", "head back to", "heading back to", "fly back to", "get back to",
                 "return to", "take back to", "take it back to", "take her back to")


def _only_a_back_trigger(player_text: str) -> bool:
    low = (player_text or "").lower()
    if not any(b in low for b in BACK_TRIGGERS):
        return False
    stripped = low
    for b in BACK_TRIGGERS:
        stripped = stripped.replace(b, " ")
    return not any(trig in stripped for trig in TRIGGERS if trig not in BACK_TRIGGERS)


def _names_in_full(spoken: str, name: str) -> bool:
    """Every word of the place's name (bar "the") was said, give or take what speech-to-text does to a word."""
    said = spoken.split()
    wanted = [w for w in _norm(name).split() if w != "the"]
    return bool(wanted) and all(
        any(difflib.SequenceMatcher(None, w, s).ratio() >= 0.75 for s in said) for w in wanted)


def is_here(destination: "Destination | None", here: str) -> bool:
    """The place named is where the aircraft stands - never a destination."""
    return destination is not None and bool(here) and _norm(destination.name) == _norm(here)


def fly_to_request(player_text: str, settlements: list[str]) -> str | None:
    """The settlement the player asked to be flown to, or None. Settlements only."""
    if not settlements:
        return None
    spoken = _remainder(player_text)
    if not spoken:
        return None
    ranked = sorted(((_score(spoken, s), s) for s in settlements), reverse=True)
    score, name = ranked[0]
    return name if score >= _MIN_RATIO else None


def _short_match(text: str, phrases: tuple[str, ...]) -> bool:
    words = re.sub(r"[^a-z' ]+", " ", (text or "").lower()).split()
    if not words or len(words) > _MAX_CONFIRM_WORDS:
        return False
    # As said, and without the fillers: the fillers alone broke "that's right" (-> "that's") and
    # "take us then" (-> "take us"), two phrases of the lists.
    joined = " ".join(w for w in words if w not in _pilot_names
                      and w not in ("pilot", "then", "ok", "okay", "alright", "right"))
    forms = {" ".join(words), joined} - {""}
    return any(f == p or f.startswith(p + " ") or f.endswith(" " + p) for f in forms for p in phrases)


# A sentence with any of these is never a confirmation: "Yeah, you don't have to go"
# ends in "go" but must not fly the bird away.
_NEGATIONS = {"don't", "dont", "do not", "not", "no", "nope", "never", "won't", "wont", "can't", "cant",
              "shouldn't", "shouldnt", "didn't", "didnt", "isn't", "isnt", "aren't", "arent", "doesn't",
              "doesnt", "wasn't", "wasnt", "mustn't", "mustnt", "wait", "hold", "stop", "nah"}


def _negated(player_text: str) -> bool:
    words = re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("\u2019", "'")).split()
    return any(w in _NEGATIONS for w in words)


# A question is never the word: "Are you ready?" ends in "ready", "What now?" in "now".
# ("do" stays out: "do it" is a go)
_QUESTION_WORDS = {"are", "is", "am", "when", "what", "where", "why", "how", "who", "which", "can", "could",
                   "should", "shall", "will", "would"}


def _is_question(player_text: str) -> bool:
    text = (player_text or "").strip()
    if "?" in text:
        return True
    words = re.sub(r"[^a-z' ]+", " ", text.lower()).split()
    # "When." alone is the answer to "say when"
    return len(words) > 1 and words[0] in _QUESTION_WORDS


def is_ready(player_text: str) -> bool:
    if _negated(player_text):
        return False
    said = " ".join(re.sub(r"[^a-z' ]+", " ", (player_text or "").lower().replace("’", "'")).split())
    ready = spoken_phrases.with_added("flight_ready", READY_PHRASES)
    if said in ready and "?" not in (player_text or ""):
        return True                     # one of the words exactly ("when you're ready")
    if _is_question(player_text):
        return False
    return _short_match(player_text, ready)


def spoken_parts(player_text: str) -> list[str]:
    """What was said, a part at a time: each sentence with the stop it ended on (or the two spaces speech-to-text
    leaves where it wrote none), and what is said to someone else from where they are hailed ("Go Hey Nick, get
    out of the power armor" is "Go" and a line to Nick)."""
    parts: list[str] = []
    for chunk in re.split(r"\s{2,}", player_text or ""):
        for sentence in re.findall(r"[^.!?;]+[.!?;]*", chunk):
            parts += [p.strip() for p in re.split(r"(?i)\s+(?=hey\b)", sentence.strip()) if p.strip()]
    return parts


def gives_the_word(player_text: str) -> bool:
    """is_ready for a line that may say more than the word: the word as what the line opens or closes on, with
    something else - to someone else - around it. Nothing in the line may call the flight off."""
    if is_ready(player_text):
        return True
    parts = spoken_parts(player_text)
    if len(parts) < 2 or any(is_cancel(p) for p in parts):
        return False
    return is_ready(parts[0]) or is_ready(parts[-1])


def said_with_the_word(player_text: str, place: str) -> bool:
    """The place and the word in one breath: "Fly to <place>, go". Only with the place's name as it stands on
    the chart - one heard roughly is read back first - and not when the place was asked after ("Can we fly to
    <place>? Go on, tell me")."""
    name = [re.escape(w) for w in (place or "").split()]
    if not name:
        return False
    found = list(re.finditer(r"(?i)\b" + r"[\s,]+".join(name) + r"\b", player_text or ""))
    if not found:
        return False
    tail = (player_text or "")[found[-1].end():].strip()
    if not tail or tail.startswith("?"):
        return False
    return is_ready(tail.lstrip(" ,.;!-"))


def pilot_answers_event(pilot: str) -> str:
    """An order that has gone to the aircraft is the pilot's to answer: with companions in the conversation
    they answered it, and the pilot said nothing."""
    who = (pilot or "").strip() or "The pilot"
    return (f"It is {who} who answers this: a few words in his own voice acknowledging the order. The others "
            f"leave it to him.")


def already_under_way_event(place: str) -> str:
    return (f"The player gives the word or names {place} again, but the flight to {place} is already under way: "
            f"nothing new was ordered. Say so in a few words - you are already on your way to {place} - and do "
            f"not ask where to.")


def still_waiting_event(destination: "Destination") -> str:
    return (f"The flight to {destination.name} still waits for the player's word: the aircraft has not taken off "
            f"and nothing has been ordered. Do not say you are lifting off, under way or on course. If you speak, "
            f"you are still waiting for the word to go.")


def is_cancel(player_text: str) -> bool:
    return _short_match(player_text, spoken_phrases.with_added("flight_cancel", CANCEL_PHRASES))


def rules_out(player_text: str, destination: "Destination") -> bool:
    """True when a clause rules out this very place: "not Sanctuary!" while Sanctuary Hills is held.
    "Not yet" names no place and keeps the request."""
    if destination is None or destination.kind == "order":
        return False
    for clause in re.split(r"[,.;!?]", (player_text or "").lower()):
        if not _rules_out(clause):
            continue
        rest = " ".join(re.sub(r"[^a-z0-9' ]+", " ", clause.replace("’", "'")).split()[1:])
        rest = re.sub(r"^(?:to|fly to|go to|going to)\s+", "", rest)
        if rest and _score(_norm(rest), destination.name) >= _MENTION_MIN_RATIO:
            return True
    return False


def parse_settlements(raw: str) -> list[str]:
    return [s.strip() for s in (raw or "").split(SETTLEMENT_SEPARATOR) if s.strip()]


# The player sent the aircraft off from the ground ("fly it over there and wait"): the pilot goes alone and must not
# talk as if the player sat behind him.
LEFT_BEHIND = "The player is not aboard and stays behind on the ground: you fly there without them."


def request_event(destination: Destination, pilot_present: bool = True, player_aboard: bool = True,
                  airborne: bool = False) -> str:
    if destination.kind == "order":
        return (f"Order from the player to the pilot: {destination.name}. As the pilot, read it back in "
                f"your own words and say you will do it when the player gives the word; ask them to say "
                f"when. Do not do it yet.")
    if pilot_present and airborne:
        # in the air there is no take-off: a new course is a turn, from a hover (scripts v157)
        return (f"Flight request from the player: {destination.name}. As the pilot, read the destination back in "
                f"your own words - you will turn towards {destination.name} when the player gives the word; ask "
                f"them to say when. Until then you keep to the course you are on.")
    if pilot_present and not player_aboard:
        return (f"Flight request from the player: {destination.name}. {LEFT_BEHIND} As the pilot, read the "
                f"destination back in your own words - you are setting the location for {destination.name} and "
                f"will take off when the player gives the word; ask them to say when. Do not take off yet.")
    if pilot_present:
        return (f"Flight request from the player: {destination.name}. As the pilot, read the "
                f"destination back in your own words - you are setting the location for "
                f"{destination.name} and will take off when the player is ready; ask them to "
                f"say when. Do not take off yet.")
    # The pilot is up front and not in this conversation. Addressed to the
    # passengers, or the model answers as a pilot who is not here and his
    # lines come out in someone else's voice.
    return (f"Over the intercom, the pilot - who is not in this conversation - acknowledges "
            f"the player's request: location set for {destination.name}, waiting for the player to "
            f"say when. You are passengers; you may remark on it, but do not speak "
            f"as the pilot and do not read anything back yourself.")


# orders that need the aircraft to lift off; FPV will not with the front guns empty
_NEEDS_TAKEOFF = {"pickup", "home", "home_unload", "unload_return", "orbit", "patrol"}


def empty_guns_event(destination: Destination, gun_ammo: int | None, airborne: bool, ammo_type: str = "") -> str | None:
    """The event to give instead of "takes off now" when the aircraft is on the ground with no gun
    ammunition: FPV does not lift off, and the pilot must not say she is flying."""
    if destination is None or airborne or gun_ammo != 0:
        return None
    if destination.kind == "order" and destination.plugin not in _NEEDS_TAKEOFF:
        return None
    what = ammo_type or "ammunition for the front guns"
    return (f"The player gave the word, but the vertibird does not lift off: its front guns are empty and it "
            f"will not fly until someone loads {what} into its cargo. As the pilot, say so plainly - it stays "
            f"on the ground.")


# (v155) the passengers' part of a take-off: without it the companion opened every flight with the same line
# about the view ("The view from up here is quite lovely, isn't it?" four times in a day, word for word)
PASSENGER_NOTE = (" Anyone aboard who is not the pilot: a flight is a few minutes of ordinary talk - no remark on "
                  "the view, the scenery or the coastline unless the player asks about it.")


def confirmed_event(destination: Destination, airborne: bool = False, player_aboard: bool = True) -> str:
    if destination.kind == "order":
        return f"The player gave the word. The pilot is {destination.name} now."
    if not player_aboard:
        how = ("the vertibird, already in the air, slows to a hover, then turns towards it" if airborne
               else "the vertibird takes off now")
        return f"The player gave the word. Course set for {destination.name}; {how}. {LEFT_BEHIND}" + PASSENGER_NOTE
    if airborne:
        # already in the air: no take-off to describe. FPV takes a new course only from a hover (scripts v157)
        return (f"The player is ready. Course set for {destination.name}; the vertibird, already in the air, slows to "
                f"a hover, then turns towards it." + PASSENGER_NOTE)
    return f"The player is ready. Course set for {destination.name}; the vertibird takes off now." + PASSENGER_NOTE


# (v155) "You pick where we go": the player hands the choice to the companions aboard. A companion's next line
# naming a place on the chart is the request, flown at once - no read-back, the player already said go.
_PICK_PHRASES = ("you pick", "you choose", "you decide", "your call", "your choice", "up to you", "surprise me",
                 "wherever you like", "wherever you want", "anywhere you like", "anywhere you want", "pick a place",
                 "pick somewhere", "choose somewhere", "choose a place", "pick the destination", "choose the destination",
                 "you tell the pilot", "tell the pilot where", "tell the pilot the destination",
                 "give the pilot the destination", "tell him where", "give him the destination",
                 "tell him the destination")
GROUP_BEAT_HOLD_AFTER_TAKEOFF = 60.0        # no companion carry-on line in the minute after a take-off


def asks_companion_to_pick(player_text: str, names: list[str] | None = None) -> bool:
    """The player hands the choice over: "you pick", or by name - "it's up to <name>", "wherever <name> wants to go",
    "let <name> choose"."""
    low = " " + re.sub(r"[^a-z0-9' ]+", " ", (player_text or "").lower()) + " "
    low = re.sub(r"\s+", " ", low)
    low = low.replace(" pick up ", " pickup ").replace(" picks up ", " pickup ")      # "you pick up the gear"
    # "tell Pilot Oakes where you want to go": the pilot by name is "the pilot"
    for form in sorted(_pilot_names, key=len, reverse=True):
        low = low.replace(f" pilot {form} ", " the pilot ").replace(f" {form} ", " the pilot ")
    low = low.replace(" the the pilot ", " the pilot ")
    for name in names or []:
        for part in {name, name.split()[-1] if name.split() else name}:
            if part:
                low = low.replace(f" {part.lower()}'s ", " your ").replace(f" {part.lower()} ", " you ")
    for third, second in (("wants", "want"), ("likes", "like"), ("decides", "decide"), ("chooses", "choose"),
                          ("picks", "pick")):
        low = low.replace(f" you {third} ", f" you {second} ")
    return any(f" {p} " in low for p in spoken_phrases.with_added("flight_pick", _PICK_PHRASES))


def addressed_companion(player_text: str, names: list[str]) -> str:
    """The companion the player's line names ("Curie, pick a place"; "you choose, Piper"), or "" for anyone."""
    low = " " + re.sub(r"[^a-z0-9' ]+", " ", (player_text or "").lower()) + " "
    low = re.sub(r"\s+", " ", low)
    for name in names or []:
        for part in (name, name.split()[-1] if name.split() else name):
            if part and f" {part.lower()} " in low:
                return name
    return ""


def companion_pick_event(settlements: list[str], picker: str = "") -> str:
    some = ", ".join(settlements[:6])
    who = (f"{picker}: the player has asked YOU to choose where to fly. In your next line" if picker else
           "The player has left the choice of where to fly to their companions. Whoever is not the pilot: in your "
           "next line")
    return (f"{who} name ONE place from the pilot's chart that YOU would want to go to, for a reason of your own "
            "- somewhere you have been, someone you know there, something you want to see or settle, a worry about "
            f"the place - and say the reason in your own voice. The chart has {some} and more. The pilot will take "
            "everyone there at once; no read-back needed."
            + (" Nobody else names a place: the choice is " + picker + "'s." if picker else ""))


def place_in(text: str, settlements: list[str]) -> Destination | None:
    """A chart destination named anywhere in a line of any length - an NPC's, not the player's: the companion's
    pick, or the pilot's own word. The longest name wins; a settlement over a marker of the same name."""
    low = " " + _norm(text) + " "
    best: tuple[int, int, Destination] | None = None
    for s in settlements or []:
        n = _norm(s)
        if n and f" {n} " in low:
            cand = (len(n), 1, Destination(s, "settlement"))
            if best is None or cand[:2] > best[:2]:
                best = cand
    for name, (plugin, local_id, _ws) in MAP_MARKERS.items():
        n = _norm(name)
        if n and f" {n} " in low:
            cand = (len(n), 0, Destination(name, "marker", plugin, local_id))
            if best is None or cand[:2] > best[:2]:
                best = cand
    return best[2] if best else None


# The pilot's own word that a place is set: "Boston Airport it is, then", "destination set for the Castle".
# He said it in answer to a companion's suggestion while the server held nothing, then told the player no
# destination was set. His word now holds the place for the player's go.
_PILOT_ACK = (" it is", "destination set", "destination is set", "course set", "setting course", "setting a course",
              "course for", "course laid", "heading to", "heading for", "heading out to", "destination is", "next stop")
# her read-back asking for the word ("Finch Farm. Say the word and we're gone."): nothing was held, and the player's
# "Let's go" was answered "Where to?". Only a short line naming one place: "Finch Farm's lovely - say the word if you
# ever want to go" is no read-back, and "Sanctuary or Finch Farm? Say the word." is a question
_PILOT_ASKS_THE_WORD = ("say the word", "give the word", "on your word")
_ASKS_THE_WORD_MAX_WORDS = 12


def pilot_acknowledges(text: str, settlements: list[str]) -> Destination | None:
    low = " " + re.sub(r"[^a-z0-9' ]+", " ", (text or "").lower().replace("\u2019", "'")) + " "
    low = re.sub(r"\s+", " ", low)
    if any(p in low for p in _PILOT_ACK):
        return place_in(text, settlements)
    if any(p in low for p in _PILOT_ASKS_THE_WORD):
        if len(low.split()) > _ASKS_THE_WORD_MAX_WORDS or " if " in low or " or " in low:
            return None
        return place_in(text, settlements)
    return None


def cancelled_event(destination: Destination, airborne: bool = False) -> str:
    if destination.kind == "order" or airborne:
        what = f"the order ({destination.name})" if destination.kind == "order" else f"the flight to {destination.name}"
        return f"The player called off {what}. The aircraft carries on as it was."
    return f"The player cancelled the flight to {destination.name}. The aircraft stays put."
