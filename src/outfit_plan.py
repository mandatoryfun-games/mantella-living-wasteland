"""What an automatic outfit change may do - so that none of them can leave a
companion with nothing on.

Without these rules: a companion in a long coat gets a false "leaving the
settlement" that puts "all armour" on - the plates share body slots with the
coat, the game drops the coat, nothing goes on underneath - and the "arrived"
that follows takes the plates off again. Nothing left. Likewise the first
garment in the pack that armour fits over could be picked as the layer under
the plates: a bikini, and with the plates off again that was all they wore.

Three rules, used by every automatic change and by the "armour" keyword in a
companion's own [wear: armour] / [remove: armour]:

  1. Armour goes on over proper clothes. Swimwear, underwear and nightwear
     are the last choice for the layer underneath, and a full outfit that
     armour cannot go over is left on rather than stripped for the plates.
  2. Armour coming off ends in a full outfit: what they wore last, or proper
     clothes from the pack. Outdoors a bikini is not an outfit; indoors at a
     settlement it may stay.
  3. A bare body is dressed from the pack.

Everything here is a pure function of the game's worn string, the pack and
the slot table; the callers decide when.
"""
from __future__ import annotations

import re

from src.http.communication_constants import communication_constants as cc
from src.inventory_context import ARMOUR_KEYWORD, clothing_slots, parse_inventory, slot_tag

# Not clothes for outdoors. Matched on the item's name: the slot table knows
# what armour fits over, not what a garment is.
SKIMPY = re.compile(r"\b(bikinis?|swimsuits?|swimwear|bathing|lingerie|underwear|undies|bra|panties|thong|"
                    r"nightgown|nightwear|nightie|negligee|pajamas?|pyjamas?|bathrobe|lacy|topless|nobody)\b",
                    re.IGNORECASE)

EQUIP = cc.ACTION_NPC_EQUIP_PREFIX
UNEQUIP = cc.ACTION_NPC_UNEQUIP_PREFIX


def is_skimpy(name: str | None) -> bool:
    return bool(name) and bool(SKIMPY.search(name))


def worn_body(worn: str | None) -> str:
    for part in (worn or "").split("|"):
        k, _, v = part.partition(":")
        if k.strip().lower() == "body":
            return v.strip()
    return ""


def worn_armour(worn: str | None) -> list[str]:
    for part in (worn or "").split("|"):
        k, _, v = part.partition(":")
        if k.strip().lower() == "armor":
            return [a.strip() for a in v.split(",") if a.strip()]
    return []


def _apparel(inventory: str | None) -> list[str]:
    return [name for name, _ in parse_inventory(inventory).get("apparel", [])]


def _is_piece(name: str, slots: dict[str, str]) -> bool:
    return slot_tag(name, slots).startswith("armour piece")


def _is_garment(name: str, slots: dict[str, str]) -> bool:
    """Something that fills the body slot: the table tags those and nothing
    else (hats, glasses and rings have no tag)."""
    tag = slot_tag(name, slots)
    return bool(tag) and not tag.startswith("armour piece")


def _takes_armour(name: str, slots: dict[str, str]) -> bool:
    return slot_tag(name, slots) == "armour fits over"


def proper_outfit(worn: str | None, inventory: str | None, last_outfit: str | None = None,
                  slots: dict[str, str] | None = None, allow_skimpy: bool = False) -> str | None:
    """The garment to dress in when the body slot has to be filled: what was
    worn last if it is still carried, else a full outfit, else clothes armour
    fits over; swimwear and the like only when nothing else is in the pack
    (or allow_skimpy)."""
    if slots is None:
        slots = clothing_slots()
    carried = _apparel(inventory)
    garments = [n for n in carried if _is_garment(n, slots)]
    proper = [n for n in garments if not is_skimpy(n)]
    if last_outfit and (allow_skimpy or not is_skimpy(last_outfit)):
        # Seen in the body slot, so a garment whether the table knows it or not.
        for n in carried:
            if n.lower() == last_outfit.lower():
                return n
    full = [n for n in proper if not _takes_armour(n, slots)]
    if full:
        return full[0]
    if proper:
        return proper[0]
    return garments[0] if garments else None


def rearm(worn: str | None, inventory: str | None, slots: dict[str, str] | None = None,
          explicit: bool = False) -> list[str]:
    """Travelling gear on: the action identifiers, in order. [] = stay as you are.

    `explicit`: the companion wrote [wear: armour] herself (the player asked,
    or she has her reason) - then the plates go on over swimwear if that is
    all they fit over, where the automatic re-arm would leave a full outfit
    on instead."""
    if slots is None:
        slots = clothing_slots()
    body = worn_body(worn)
    carried = _apparel(inventory)
    has_plates = any(_is_piece(n, slots) for n in carried)
    all_armour = f"{EQUIP}{ARMOUR_KEYWORD}"
    if not has_plates:
        if body and not is_skimpy(body):
            return []
        outfit = proper_outfit(worn, inventory, None, slots)
        return [f"{EQUIP}{outfit}"] if outfit and outfit.lower() != body.lower() else []
    if body and _takes_armour(body, slots) and not is_skimpy(body):
        return [all_armour]
    under = [n for n in carried if _takes_armour(n, slots) and not is_skimpy(n)]
    if under:
        return [f"{EQUIP}{under[0]}", all_armour]
    if explicit:
        if body and _takes_armour(body, slots):
            return [all_armour]
        any_under = [n for n in carried if _takes_armour(n, slots)]
        if any_under:
            return [f"{EQUIP}{any_under[0]}", all_armour]
    if body and not is_skimpy(body):
        # A full outfit the plates do not fit over (a trench coat) and nothing
        # in the pack they do fit over: the coat is the travelling outfit.
        return []
    full = [n for n in carried if _is_garment(n, slots) and not is_skimpy(n)]
    if full:
        return [f"{EQUIP}{full[0]}"]
    if body and _takes_armour(body, slots):
        return [all_armour]                      # swimwear under plates beats swimwear alone
    skimpy_under = [n for n in carried if _takes_armour(n, slots)]
    if skimpy_under:
        return [f"{EQUIP}{skimpy_under[0]}", all_armour]
    return [all_armour]


def disarm(worn: str | None, inventory: str | None, last_outfit: str | None = None,
           indoors: bool = False, slots: dict[str, str] | None = None) -> list[str]:
    """Armour off, ending in a full outfit. [] = keep the armour on (nothing
    else to wear: plates on a bare body are better than a bare body)."""
    if slots is None:
        slots = clothing_slots()
    body = worn_body(worn)
    off = f"{UNEQUIP}{ARMOUR_KEYWORD}"
    if body and (indoors or not is_skimpy(body)):
        return [off]
    outfit = proper_outfit(worn, inventory, last_outfit, slots)
    if outfit and outfit.lower() != body.lower() and (indoors or not is_skimpy(outfit) or not body):
        return [off, f"{EQUIP}{outfit}"]
    if body:
        return [off]            # only swimwear to her name: nothing better to change into
    return []


def carries_plates(inventory: str | None, slots: dict[str, str] | None = None) -> bool:
    """Any armour piece in the pack."""
    if slots is None:
        slots = clothing_slots()
    return any(_is_piece(n, slots) for n in _apparel(inventory))


def dress(worn: str | None, inventory: str | None, last_outfit: str | None = None,
          in_settlement: bool = True, slots: dict[str, str] | None = None) -> list[str]:
    """A bare body gets dressed: clothes in a settlement, travelling gear on
    the road. [] when something is on already or the pack holds nothing."""
    if slots is None:
        slots = clothing_slots()
    if worn_body(worn):
        return []
    if not in_settlement:
        plan = rearm(worn, inventory, slots)
        if plan and plan != [f"{EQUIP}{ARMOUR_KEYWORD}"]:
            return plan
    outfit = proper_outfit(worn, inventory, last_outfit, slots)
    if outfit:
        return [f"{EQUIP}{outfit}"]
    # nothing to wear but the plates: plates beat a bare body, as in disarm
    return rearm(worn, inventory, slots, explicit=True) if carries_plates(inventory, slots) else []


def covered_up(worn: str | None, inventory: str | None, last_outfit: str | None = None,
               slots: dict[str, str] | None = None) -> list[str]:
    """Stepping outside in swimwear put on indoors: proper clothes back on.
    [] when what she wears is fine or the pack holds nothing better."""
    if slots is None:
        slots = clothing_slots()
    body = worn_body(worn)
    if body and not is_skimpy(body):
        return []
    outfit = proper_outfit(worn, inventory, last_outfit, slots)
    if outfit and not is_skimpy(outfit) and outfit.lower() != body.lower():
        return [f"{EQUIP}{outfit}"]
    return []


def describe(actions: list[str]) -> str:
    """"your Road Leathers and all your armour" - for the line that tells the
    companion what she has just done."""
    on: list[str] = []
    off: list[str] = []
    for a in actions:
        if a.startswith(EQUIP):
            name = a[len(EQUIP):]
            on.append("all your armour" if name == ARMOUR_KEYWORD else f"your {name}")
        elif a.startswith(UNEQUIP):
            name = a[len(UNEQUIP):]
            off.append("all your armour" if name == ARMOUR_KEYWORD else f"your {name}")
    parts = []
    if off:
        parts.append("taken off " + " and ".join(off))
    if on:
        parts.append("put on " + " and ".join(on))
    return " and ".join(parts)
