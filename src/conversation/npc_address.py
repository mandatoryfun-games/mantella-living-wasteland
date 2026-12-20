"""Whether an NPC just spoke TO another NPC, rather than about them.

Multi-NPC conversations wait for the player after every NPC turn, because
the player is a participant and will speak. That is right nearly always and
wrong in one case: an NPC turns to another and asks them something, and the
exchange stalls until the player prompts it:

    NPC A:  <B>, you should play it on the show sometime.
            (silence until the player says something)
    NPC B:  I'll, uh, consider it.

Radiant conversations already self-drive. This lets a multi-NPC one take a
turn on its own, but only when the last line was actually ADDRESSED to
another NPC - so a line aimed at the player still waits for the player and
the floor is never taken away.

Addressed is not the same as mentioned, and the difference is grammatical
position rather than content: a vocative sits at the start followed by a
comma, or at the end after one. "What do you reckon, <Name>?" is a question
to them; "I saw <Name> earlier" is not.
"""
from __future__ import annotations

import re

import src.utils as utils

logger = utils.get_logger()

# How many turns the NPCs may take between player inputs. Two is an
# exchange - a question and an answer, possibly a brief reply to that. More
# than that and the player is watching a play rather than being in a
# conversation, and their own line queues behind it.
MAX_CONSECUTIVE_NPC_TURNS = 2


def _vocative_patterns(name: str) -> list[re.Pattern]:
    """Where a name has to sit to count as being spoken to."""
    n = re.escape(name)
    return [
        # "<Name>, you should..."  /  "<Name>? You listening?"
        re.compile(rf"^\s*(?:hey|hi|hello|oi|so|well|now|come on)?\s*,?\s*{n}\s*[,?!:]", re.I),
        # "...what do you reckon, <Name>?"  /  "Come on, <Name>!"
        re.compile(rf",\s*{n}\s*[.?!]*\s*$", re.I),
        # "...<Name>?" as the whole tail of a question
        re.compile(rf"(?:^|[,;]\s*){n}\s*\?\s*$", re.I),
    ]


def addressed_npc(line: str | None, speaker_name: str | None,
                  npc_names) -> str | None:
    """The NPC this line was spoken TO, or None.

    `npc_names` is every NPC in the conversation. The speaker is skipped -
    talking to yourself must not start a turn - and the player is not in the
    list, so a line aimed at them correctly returns None.
    """
    text = (line or "").strip()
    if not text or not npc_names:
        return None
    speaker = (speaker_name or "").strip().lower()

    for name in npc_names:
        if not name or name.strip().lower() == speaker:
            continue
        # A two-word name is also addressed by its first word (the first
        # name alone), which is how people actually speak.
        forms = {name}
        first = name.split()[0] if name.split() else ""
        if len(first) > 2:
            forms.add(first)
        for form in forms:
            for pattern in _vocative_patterns(form):
                if pattern.search(text):
                    return name
    return None


def follow_up_prompt(target_name: str | None) -> str:
    """The nudge that lets the addressed NPC answer.

    Deliberately NOT radiant_continue_prompt, which reads "Continue the
    conversation, or call the EndConversation action if the conversation has
    naturally concluded." That is right for two NPCs talking alone and
    dangerous here: it let an NPC-to-NPC aside hang up on the player.

    It also NAMES who should reply. Without that, an unprefixed response is
    attributed to whoever the game added last, which is how lines end up in
    the wrong mouth.
    """
    who = (target_name or "").strip()
    if not who:
        return ("[Let the character who was just addressed reply, briefly and "
                "in character. Do not end the conversation.]")
    return (f"[{who} was just spoken to. Give {who}'s brief reply, in "
            f"character. Do not end the conversation.]")
