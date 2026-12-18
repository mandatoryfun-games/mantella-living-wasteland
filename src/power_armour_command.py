"""The player's own "<name>, get in the power armour" goes to the game as the order itself.

Some models (e.g. Gemma on group replies) answer "I'm getting in!" or "Done. Ready to roll" without
the [enter power armour] tag - so no order was sent and the companion stood there out of the armour
insisting they were in it. The model writing the tag stays for moves
the companion decides on; a direct command from the player no longer depends on it.
"""
import re
from dataclasses import dataclass

ENTER, EXIT = "enter", "exit"
# "wait here" did not work from the model alone: models answer "Alright, staying put" and rarely write
# [stay]. Waiting and following go from the player's words the same way.
STAY, FOLLOW = "stay", "follow"

# speech-to-text: "power alma", "power arm", "power armer", "PA"
_PA = r"(?:power\s*(?:armou?r|armer|arma|alma|arm|armo)\w*|the\s+pa\b|your\s+pa\b|the\s+suit\b|the\s+frame\b)"
_ENTER = re.compile(r"\b(?:get|climb|jump|hop|step|go)\s+(?:back\s+)?in(?:to|side)?\s+(?:the\s+|your\s+|that\s+)?" + _PA
                    + r"|\bsuit\s+up\b|\bput\s+(?:on\s+)?(?:the\s+|your\s+)?" + _PA + r"(?:\s+on)?", re.I)
_EXIT = re.compile(r"\b(?:get|climb|jump|hop|step)\s+out\s+(?:of\s+)?(?:the\s+|your\s+|that\s+)?" + _PA
                   + r"|\b(?:exit|leave)\s+(?:the\s+|your\s+)?" + _PA, re.I)
_NEGATED = re.compile(r"\b(?:don'?t|do\s+not|never|no\s+need|not\s+yet|stay\s+out|wait)\b", re.I)


@dataclass
class Companion:
    name: str            # as the prompt names them
    full_ref_id: str | None
    sealed_in: bool      # a frame is in what they wear
    frame_near: bool     # the game reports a free frame within reach
    is_pilot: bool = False   # the pilot's "follow me" is a flight order (src/flight_command.py), never this


def _named(text: str, people: list[Companion]) -> list[Companion]:
    low = " " + re.sub(r"[^a-z' ]+", " ", text.lower()) + " "
    out = []
    for p in people:
        words = {w for w in p.name.lower().split() if len(w) > 2}
        if any(f" {w} " in low for w in words):
            out.append(p)
    return out


def spoken_move(text: str, people: list[Companion]) -> list[tuple[Companion, str]]:
    """Who the player told to get into or out of power armour, and which. Names said pick them; no
    name picks the only one who could do it. Ambiguous, negated or impossible: nobody."""
    if not text or _NEGATED.search(text):
        return []
    kind = EXIT if _EXIT.search(text) else ENTER if _ENTER.search(text) else None
    if kind is None:
        return []
    able = [p for p in people if (p.sealed_in if kind == EXIT else (not p.sealed_in and p.frame_near))]
    named = _named(text, people)
    if named:
        return [(p, kind) for p in named if p in able]
    return [(able[0], kind)] if len(able) == 1 else []


# Only an order: the clause STARTS with it, after names and the words said before an order. "We'll stay
# here for the night" and "Better stay in the settlement" are not orders.
_LEAD = r"^(?:(?:hey|ok|okay|alright|all right|right|so|now|just|please|you|guys|both of you|you two|everyone|everybody|all of you|and)\s+)*"
_STAY = re.compile(_LEAD + r"(?:(?:wait|stay|hold)(?:\s+(?:right\s+)?(?:here|there)|\s+put|\s+for\s+me)"
                           r"|stop\s+following(?:\s+(?:me|us))?)\b")
_FOLLOW = re.compile(_LEAD + r"(?:follow\s+me|come\s+with\s+me|come\s+along|you'?re\s+with\s+me)\b")
_ALL = re.compile(r"\b(?:both\s+of\s+you|you\s+two|everyone|everybody|all\s+of\s+you|guys)\b")


_FILLER = {"hey", "ok", "okay", "alright", "all", "right", "so", "now", "just", "please", "you", "guys",
           "both", "of", "two", "everyone", "everybody", "and", "well", "yeah"}


def _before_order(text: str) -> list[str]:
    """The words said before the stay/follow order, all clauses."""
    words = re.sub(r"[^a-z' ]+", " ", (text or "").lower().replace("\u2019", "'")).split()
    for i, w in enumerate(words):
        if w in ("wait", "stay", "hold", "follow", "come", "you're", "youre", "stop"):
            return words[:i]
    return words


def spoken_stay_follow(text: str, people: list[Companion],
                       said_to: Companion | None = None) -> list[tuple[Companion, str]]:
    """Who the player told to wait or to follow. Names said pick them; "both of you" / "everyone" picks
    everyone here; no name picks the only one here - or, of several, the one the line was said to (said_to: the
    one the player looked at or was speaking with; "Stop following me" went to nobody). The pilot never."""
    if not text:
        return []
    able = [p for p in people if not p.is_pilot]
    names = {w for p in people for w in p.name.lower().split() if len(w) > 2}
    kind = None
    for clause in re.split(r"[.,!?;:]+", text.lower().replace("’", "'")):
        words = [w for w in re.sub(r"[^a-z' ]+", " ", clause).split() if w not in names]
        c = " ".join(words)
        if _STAY.search(c):
            kind = STAY
            break
        if _FOLLOW.search(c):
            kind = FOLLOW
            break
    if kind is None:
        return []
    # "<pilot>, follow me" is the pilot's (a flight order) and "<someone else>, stay here" someone else's:
    # neither may fall through to "the only one here". Words before the order that are not a filler or the
    # name of someone here mean it was said to someone else.
    if any(w not in _FILLER and w not in names for w in _before_order(text)):
        return []
    named = _named(text, people)
    if named:
        return [(p, kind) for p in named if not p.is_pilot]
    if _ALL.search(text.lower()):
        return [(p, kind) for p in able]
    if len(able) == 1:
        return [(able[0], kind)]
    if said_to is not None and any(said_to is p for p in able):
        return [(said_to, kind)]
    return []


def order_event(who: str, kind: str) -> str:
    if kind == STAY:
        return (f"{who} waits here now - the player asked and the order has gone to the game. Do not write "
                f"[stay] for it; just answer.")
    if kind == FOLLOW:
        return (f"{who} follows the player now - the player asked and the order has gone to the game. Do not "
                f"write [follow] for it; just answer.")
    if kind == ENTER:
        return (f"{who} is walking over to the empty power armour now - the player asked and the order has gone "
                f"to the game. {who} is not in it yet: say so as heading over or getting in, never as already in. "
                f"Do not write [enter power armour] for it again; the game reports when {who} is in.")
    return (f"{who} is climbing out of the power armour now - the player asked and the order has gone to the "
            f"game. Do not write [exit power armour] for it again; the game reports when {who} is out.")
