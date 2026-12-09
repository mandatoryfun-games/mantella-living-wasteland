"""The line an NPC says as the conversation ends.

It used to be drawn at random from a comma-separated config list, which
across a session cycles the same phrases until they read as a menu. A
parting line is also one of the places context matters most: leaving
mid-quest, walking away from a fight and hanging up a radio call should not
sound the same.

So the model writes it, and the configured list stays as the fallback. A
conversation must always be able to end - if the model is unreachable, slow
or returns nothing, the old behaviour takes over rather than leaving the
player unable to say goodbye.
"""
import random
import re

import src.utils as utils

logger = utils.get_logger()

GOODBYE_INSTRUCTION = (
    "The player is leaving. Say ONE short parting line, in character, "
    "suited to what you have just been talking about. No more than a "
    "dozen words. Speak it aloud - no quotation marks, no narration, no "
    "stage directions, no asterisks.")


def instruction_for(name: str | None) -> str:
    """The goodbye instruction, addressed to a particular character.

    The unnamed version was not enough. The thread this is sent with
    carries the conversation so far, and that history is formatted
    "Name: line" - so the model copied the format AND continued as whoever
    spoke last: settlers said goodbye as the companion who had spoken before
    them.
    """
    speaker = (name or "").strip()
    if not speaker:
        return GOODBYE_INSTRUCTION
    return (f"You are {speaker}. {GOODBYE_INSTRUCTION} "
            f"Give only the words {speaker} speaks - do not prefix them with "
            f"a name, and do not answer as anybody else in the conversation.")

# Long enough for a natural sign-off, short enough that the game's wait on
# the line's duration does not stall the ending.
MAX_GOODBYE_CHARS = 160

# The conversation is closing and the game is waiting on it. A dozen words
# either arrive quickly or are not worth having - the configured list is
# right there. Well inside Papyrus' own ~115s deadline for the exchange.
GOODBYE_TIMEOUT = 10.0


def choose_goodbye(generate, fallback: str) -> str:
    """The parting line: generated if possible, configured list if not.

    `generate` is a zero-argument callable so the caller owns how the model
    is reached; any failure in it is caught here, because failing to say
    goodbye would leave the conversation unable to close.
    """
    try:
        line = (generate() or "").strip()
    except Exception as e:
        logger.warning(f"Could not generate a goodbye ({e}); using the configured list")
        line = ""

    if line:
        line = _tidy(line)
    if line:
        return line
    return _from_list(fallback)


# "<Name>: Stay safe out there." - the model copies the transcript format
# it was shown. Ordinary dialogue has a parser chain that strips this; the
# goodbye is generated outside that chain, so it strips its own.
# Deliberately narrow: one or two capitalised words then a colon. It must not
# eat "One thing: watch the ferals" or "Be back by 5:30".
_SPEAKER_PREFIX = re.compile(
    r"^\s*[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*){0,2}\s*:\s*")


# "[mood: somber] Stay safe out there" - the goodbye skips the parser chain that
# lifts [mood:]/[wear:]/[use:]/[give:] tags, so the tag was read aloud. Any bracketed tag goes.
_TAG = re.compile(r"\s*\[[^\]\n]{0,60}\]\s*")


def _tidy(line: str) -> str:
    line = _TAG.sub(" ", line).strip()
    line = line.strip().strip('"').strip("*").strip()
    matched = _SPEAKER_PREFIX.match(line)
    if matched:
        # A bare "<Name>:" with nothing after it is not a goodbye - the
        # empty result falls back to the configured list.
        line = line[matched.end():].strip()
    # Models sometimes answer with a whole paragraph; keep the first
    # sentence and cap the length either way.
    if len(line) > MAX_GOODBYE_CHARS:
        for end in (". ", "! ", "? "):
            head = line.split(end)[0]
            if head and len(head) <= MAX_GOODBYE_CHARS:
                return head + end.strip()
        line = line[:MAX_GOODBYE_CHARS].rsplit(" ", 1)[0]
    return line.strip()


def _from_list(fallback: str) -> str:
    options = [g.strip() for g in (fallback or "").split(",") if g.strip()]
    return random.choice(options) if options else "Goodbye."


# What people put around a goodbye without making it a sentence about something else: "okay, bye then",
# "I've got to go, see you later", "good night everyone", "have a good night". A word that is not here, not
# part of a goodbye and not the name of someone in the conversation makes it a sentence that merely has the
# words in it: "never mind THAT", "I never SAID goodbye", "it's a good night for a WALK".
_AROUND_A_GOODBYE = frozenset("""
    ok okay alright all right well so anyway anyways yeah yes yep yup oh ah um uh hmm and but then now for
    thanks thank you cheers great good fine cool sure hey
    i i'll i'm i've i'd we we'll we're we've gotta got to go going gonna get off be should must have need
    better head out leave leaving a
    everyone everybody guys folks friend friends my mate buddy pal sir ma'am madam doc there two both again
    please just later soon around tomorrow tonight y'all yall love dear kid boss bro man dude
""".split())
_CLAUSE_END = re.compile(r"[.!?;:,\n]+|\s[-–—]+\s")


def _spoken(word: str) -> str:
    """A word as it is compared: lower case, nothing but letters, digits and the apostrophe ("Good-bye." ->
    "goodbye")."""
    return re.sub(r"[^a-z0-9']+", "", word.lower().replace("’", "'")).strip("'")


def _stands_alone(raw: list[str], phrases: list[tuple[str, ...]], known: frozenset) -> bool:
    """Whether these words - one sentence, or a part of one set off by commas - are a goodbye and nothing else."""
    words = [_spoken(w) for w in raw]
    covered = [False] * len(words)
    found = []
    i = 0
    while i < len(words):
        hit = next((p for p in phrases if tuple(words[i:i + len(p)]) == p), None)
        if hit is None:
            i += 1
            continue
        found.append(i)
        for j in range(i, i + len(hit)):
            covered[j] = True
        i += len(hit)
    if not found:
        return False
    if all(c or not w or w in _AROUND_A_GOODBYE or w in known for w, c in zip(words, covered)):
        return True
    # speech written without punctuation still starts a sentence with a capital: "I'll see you here Goodbye"
    return any(at > 0 and raw[at][:1].isupper() and _stands_alone(raw[at:at + 1] + [w.lower() for w in raw[at + 1:]],
                                                                  phrases, known)
               for at in found)


def said_goodbye(text: str, keywords, names=()) -> bool:
    """Whether what was said is a goodbye, by the words set on the settings page (End Conversation Keywords).

    The words must be said as a goodbye: on their own or with only what goes around one, in a sentence of
    their own or a part of one set off by a comma. The same words inside a longer sentence end nothing.
    `names`: those in the conversation - "bye Piper" is a goodbye to Piper, "never mind that" is not one."""
    phrases = sorted({tuple(w for w in (_spoken(x) for x in str(k).split()) if w) for k in (keywords or [])} - {()},
                     key=len, reverse=True)
    if not text or not phrases:
        return False
    known = frozenset(w for n in (names or ()) for w in (_spoken(x) for x in str(n).split()) if w)
    return any(_stands_alone(clause.split(), phrases, known) for clause in _CLAUSE_END.split(text) if clause.strip())
