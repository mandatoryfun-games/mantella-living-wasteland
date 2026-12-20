"""Who has the floor once an NPC stops talking.

A group of people does not fall silent and stare at one person until they
speak. The only time they hold for the player is when someone has just asked
the player something directly. Everything else is a short beat and the
conversation carries on among the characters - the player can cut in at any
point through the microphone.
"""
import re

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def last_sentence(text: str | None) -> str:
    if not text:
        return ""
    parts = [p.strip() for p in _SENTENCE_END.split(text.strip()) if p.strip()]
    return parts[-1] if parts else ""


def _first_names(names) -> list[str]:
    out = []
    for name in names or []:
        for part in str(name).replace("-", " ").split():
            if len(part) > 2:
                out.append(part.lower())
    return out


def is_direct_question_to_player(text: str | None, other_npc_names, player_name: str | None = None) -> bool:
    """True when the NPC's last sentence is a question put to the PLAYER.

    A question addressed to another character by name ("Tell us, <Name>, did
    you manage it?") is theirs to answer; the group keeps the floor. A
    question with no name in it, or with the player's name, waits for the
    player. Rhetorical questions cannot be told apart from real ones here;
    they cost one wait, which is the safer error.
    """
    # The stored reply carries speaker prefixes ("<Name>: You want the long
    # version?"); the speaker is not the addressee.
    stripped = text or ""
    for name in other_npc_names or []:
        stripped = re.sub(rf"(?i)(?:^|(?<=\s)){re.escape(str(name))}\s*:\s*", "", stripped)
    sentence = last_sentence(stripped)
    if not sentence.endswith("?"):
        return False
    lowered = sentence.lower()
    if player_name:
        for part in _first_names([player_name]):
            if re.search(rf"\b{re.escape(part)}\b", lowered):
                return True
    for part in _first_names(other_npc_names):
        if re.search(rf"\b{re.escape(part)}\b", lowered):
            return False
    return True
