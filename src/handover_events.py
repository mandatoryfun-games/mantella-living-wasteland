"""The game's hand-over notices in plain words.

MantellaEffectScript reports what passed between the player and an NPC through the pack menu
as "The player handed Settler: Combat Armor Helmet, Combat Armor Chest Piece and 1 more." and
"The player took from Settler: .45 Round.". Together with the game's stock trade-menu lines
(dropped now, subtitle_feed.TradeMenu) that read as a trade. It is the player going through
someone's pack: gear changing hands, never buying or selling - barter with a vendor moves
goods through the vendor's chest and raises no such notice.
"""
import re

HANDED = re.compile(r"^The player handed (?P<who>.+?): (?P<items>.+)\.$")
TOOK = re.compile(r"^The player took from (?P<who>.+?): (?P<items>.+)\.$")

NOTE = " Gear changing hands, not a trade and not theft: nothing was bought, sold or stolen."


def _whose(who: str) -> str:
    from src.generic_npc_registry import is_generic_name
    if is_generic_name(who):
        return f"the {who.lower()}"
    return who


def plain_words(events):
    """Each hand-over notice reworded; one NPC's handed and took notices in one batch become one."""
    out = []
    by_who: dict[str, dict] = {}
    for e in events or []:
        m = HANDED.match(e) if isinstance(e, str) else None
        kind = "handed"
        if m is None and isinstance(e, str):
            m = TOOK.match(e)
            kind = "took"
        if m is None:
            out.append(e)
            continue
        who = m.group("who")
        slot = by_who.get(who)
        if slot is None:
            slot = by_who[who] = {"index": len(out), "handed": "", "took": ""}
            out.append(None)
        # two notices of one kind for one NPC in a batch (bundled 1.5 s apart) both count
        slot[kind] = (slot[kind] + ", " if slot[kind] else "") + m.group("items")
    for who, slot in by_who.items():
        name = _whose(who)
        # a gift is a gift: "went through X's pack and handed over" (the old wording) read as the
        # player rifling through their things, and they said so
        if slot["handed"] and slot["took"]:
            line = f"The player gave {name} {slot['handed']} and took {slot['took']} from their pack."
        elif slot["handed"]:
            line = f"The player gave {name} {slot['handed']}."
        else:
            line = f"The player took {slot['took']} from {name}'s pack."
        out[slot["index"]] = line + NOTE
    return [e for e in out if e is not None]
