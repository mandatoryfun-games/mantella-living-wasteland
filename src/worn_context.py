"""What an NPC is wearing and carrying.

Papyrus reads the actor's worn apparel and equipped weapon through F4SE's
Actor.GetWornItem() and Actor.GetEquippedWeapon(), and sends a compact string per
NPC. Fallout 4 layers armour pieces over an outfit, so body and armour can both
be present; either can be absent, and wearing nothing is a real answer that has
to be stated rather than left to the LLM's imagination.

Wire format (fields optional, order irrelevant):

    body:<outfit>|armor:<piece>,<piece>|head:<hat>|weapon:<weapon>|power_armor:1
"""
from __future__ import annotations

import re


def _parse(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split("|"):
        if ":" in part:
            k, _, v = part.partition(":")
            out[k.strip().lower()] = v.strip()
    return out


def describe_worn(raw: str | None, subject: str | None = None) -> str:
    """What someone has on, or "" when nothing is known.

    subject=None addresses the NPC about themselves ("You are wearing ...").
    Passing a name describes someone else instead - used for the player, whose
    outfit is the most visible thing about them and which NPCs could not see."""
    if not raw:
        return ""
    f = _parse(raw)
    if not f:
        return ""

    # Power armour swallows everything else - what is underneath is not visible
    # and not the point.
    if f.get("power_armor") in ("1", "true", "yes"):
        frame = f.get("power_armor_name") or "power armor"
        weapon = f.get("weapon")
        who, verb = (subject, "is") if subject else ("You", "are")
        line = f"{who} {verb} wearing {frame}, sealed in."
        holder = "They have" if subject else "You have"
        return line + (f" {holder} a {weapon} in hand." if weapon else "")

    parts: list[str] = []
    body = f.get("body", "")
    armor = [a.strip() for a in f.get("armor", "").split(",") if a.strip()]
    head = f.get("head", "")

    if body:
        parts.append(body)
    if armor:
        parts.append(("with " if body else "") + _listing(armor) + " over the top" if body else _listing(armor))
    if head:
        possessive = "their" if subject else "your"
        # "and" only joins - a hat with nothing else read
        # "wearing and Fedora on your head".
        joiner = "and " if parts else ""
        parts.append(f"{joiner}{head} on {possessive} head")

    if not parts:
        # "body:" present but empty means genuinely unclothed - say so, because
        # an NPC left to guess will invent an outfit.
        worn = f"{subject} is wearing nothing at all." if subject else "You are wearing nothing at all."
    else:
        opener = f"{subject} is wearing " if subject else "You are wearing "
        worn = opener + " ".join(parts).rstrip(".") + "."

    weapon = f.get("weapon")
    if weapon:
        holder = "They have" if subject else "You have"
        worn += f" {holder} a {weapon} in hand."
    return worn


# The player's words turning to what somebody has on. "put/take ... on/off"
# needs something worn as its object: "let's take off" to the pilot, "put the turret on the
# roof", "I'm worn out" and "power armor station" all matched.
_THING = r"(it|them|that|this|those|these|everything|something|clothes|your \w+|my \w+|her \w+|his \w+|some \w+)"
CLOTHES_TALK = re.compile(
    r"\b(wear|wears|wearing|worn(?! out)|clothes|clothed|clothing|dress|dressed|undress|undressed|naked|nude|"
    r"topless|outfit|(?<!power )armou?r|bikini|underwear|lingerie|coat|jacket|pants|trousers|shirt|"
    r"put on|put " + _THING + r"( \w+)? on|take " + _THING + r"( \w+)? off|took " + _THING + r"( \w+)? off|"
    r"take off (your|my|her|his|the|that|those|this|these|everything)|"
    r"get changed|cover up|covered up|strip)\b",
    re.IGNORECASE)


def clothes_note(player_text: str | None, worn_by_name: list[tuple[str, str | None]]) -> str:
    """When the player talks about clothes: what the game shows each NPC
    wearing right now, to go out beside the player's words.

    The worn line sits deep in a long prompt while the NPC's own earlier
    lines about their coat are right there in the history: asked "what are
    you wearing?" with nothing on, an NPC described the coat from its earlier
    lines although the prompt had said "wearing nothing at all" for minutes."""
    if not player_text or not CLOTHES_TALK.search(player_text):
        return ""
    lines = [d for d in (describe_worn(raw, subject=name) for name, raw in worn_by_name if raw) if d]
    if not lines:
        return ""
    return ("The player is talking about what someone has on. This is what the game shows right now, "
            "and so what the player is looking at: " + " ".join(lines) + " Answer from this and not from "
            "what was said earlier. Anyone who meant to be wearing something else says so plainly and "
            "puts it right now with [wear: item].")


def _listing(items: list[str]) -> str:
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f" and {items[-1]}"
