"""What a companion is carrying, and the tokens they use to change clothes.

Papyrus scans a teammate's inventory (MantellaConversation.InventorySummary)
once a minute at most and sends a compact string in the actor's custom
values; NPCs who are not teammates send nothing. Companions only: a
settler's pockets are not conversation, a companion's pack is.

Wire format (groups optional, order irrelevant, entries comma-separated,
"xN" a count above one):

    weapons:Combat Shotgun,10mm Pistol|apparel:Vault Suit,Combat Armor Chest Piece
    |aid:Stimpak x4,RadAway x2|ammo:Shotgun Shell x120|notable:Bottlecap x312

Outfit changes ride back in the NPC's own line as a bracketed token that is
stripped before speech: "[wear: Vault Suit]" / "[remove: Combat Helmet]".
The game side matches the name against the inventory and equips it.

Whether clothing takes armour over it comes from data/Fallout4/clothing_slots.json
(tools/build_clothing_slots.py, built from the load order's ARMO biped masks):
armour pieces sit in slots 41-45 and a full outfit claims them, so putting on
the coveralls silently drops the plates. The tag lets the NPC know that.
"""
from __future__ import annotations

import json
import pathlib
import re

from src.http.communication_constants import communication_constants as cc

GROUP_ORDER = ("weapons", "apparel", "aid", "ammo", "notable")

# Square brackets as written; parentheses too, because the sentence cleaner
# turns "[" into "(" for anything that reaches it un-lifted.
WEAR_TOKEN = re.compile(r"\[\s*(wear|put on|remove|take off|use|eat|drink|give)\s*:\s*([^\]\n]+?)\s*\]"
                        r"|\(\s*(wear|put on|remove|take off|use|eat|drink|give)\s*:\s*([^)\n]+?)\s*\)", re.IGNORECASE)
# (scripts v86) the verbs that consume or hand over a carried item rather than dress
USE_VERBS = ("use", "eat", "drink")
GIVE_VERBS = ("give",)

# (scripts v104) a move, no item: into or out of a power armour frame, or onto a chair.
# "[enter power armour]", "[get into the power armor]", "[exit power armour]", "[sit]",
# "[sit down]", "[take a seat]"; parentheses too, as with the wear tokens.
MOVE_TOKEN = re.compile(
    r"[\[(]\s*(?:(?P<enter>enter|get\s+in(?:to)?|climb\s+in(?:to)?|suit\s+up\s+in)"
    r"|(?P<exit>exit|get\s+out\s+of|climb\s+out\s+of|leave|step\s+out\s+of))"
    r"\s+(?:the\s+|my\s+|your\s+)?power\s*armou?r\s*[\])]"
    r"|[\[(]\s*(?P<sit>sit(?:\s+down)?|take\s+a\s+seat)\s*[\])]"
    # (v105) coming along and staying put: "[follow]", "[follow me]", "[come along]", "[stay]",
    # "[stay here]", "[stop following]"
    r"|[\[(]\s*(?P<follow>follow(?:\s+(?:me|you|the\s+player|along))?|come\s+along|come\s+with\s+(?:me|you))\s*[\])]"
    r"|[\[(]\s*(?P<stay>stay(?:\s+here)?|wait\s+here|stop\s+following|unfollow)\s*[\])]", re.IGNORECASE)
MOVES = {"enter": "enter_power_armor", "exit": "exit_power_armor", "sit": "sit", "follow": "follow", "stay": "stay"}
# a move that needs the actor on their feet: refused where a [use:] is (aboard, seated)
STANDING_MOVES = ("enter_power_armor", "sit")

_SLOTS_PATH = pathlib.Path("data/Fallout4/clothing_slots.json")
_slots_cache: dict[str, str] | None = None


# ARMO records that are not clothes: weapon mod plugs, vertibird seat rings
# and the like sit in the inventory as "armour" and would take the clothing
# slots ("Plug - Mini Nuke", "Vertibird Passenger Standing Right Ring").
# Extend as new ones show up in a WHAT YOU ARE CARRYING line.
JUNK_APPAREL = re.compile(r"^(Plug - |Vertibird Passenger|Pip-?Boy|Pipboy)", re.IGNORECASE)


def parse_inventory(raw: str | None) -> dict[str, list[tuple[str, int]]]:
    out: dict[str, list[tuple[str, int]]] = {}
    if not raw:
        return out
    for part in str(raw).split("|"):
        if ":" not in part:
            continue
        group, _, body = part.partition(":")
        group = group.strip().lower()
        entries: list[tuple[str, int]] = []
        for e in body.split(","):
            e = e.strip()
            if not e:
                continue
            name, count, _ = _split_entry(e)
            if name and not (group == "apparel" and JUNK_APPAREL.match(name)):
                entries.append((name, count))
        if entries:
            out[group] = entries
    return out


def _split_entry(e: str) -> tuple[str, int, int | None]:
    """"Stimpak x5 @75" -> ("Stimpak", 5, 75): the name, how many, and (stock only, scripts v183) each one's worth."""
    m = re.match(r"^(.*?)(?:\s+x(\d+))?(?:\s+@(\d+))?$", e)
    if not m:
        return e.strip(), 1, None
    return m.group(1).strip(), int(m.group(2)) if m.group(2) else 1, int(m.group(3)) if m.group(3) else None


def parse_stock(raw: str | None) -> dict[str, list[tuple[str, int, int | None]]]:
    """A trader's goods: like parse_inventory, with each item's worth in caps where the game sent it."""
    out: dict[str, list[tuple[str, int, int | None]]] = {}
    for part in str(raw or "").split("|"):
        if ":" not in part:
            continue
        group, _, body = part.partition(":")
        group = group.strip().lower()
        entries = [_split_entry(e.strip()) for e in body.split(",") if e.strip()]
        entries = [x for x in entries if x[0] and not (group == "apparel" and JUNK_APPAREL.match(x[0]))]
        if entries:
            out[group] = entries
    return out


def _stock_entry(name: str, count: int, worth: int | None) -> str:
    text = _entry(name, count)
    if worth is None:
        return text
    caps = "cap" if worth == 1 else "caps"
    return f"{text} ({worth} {caps}{' each' if count > 1 else ''})"


def inventory_names(raw: str | None) -> frozenset[str]:
    """The item names alone, for change detection: counts tick (ammo, aid)
    and must not rebuild the prompt every scan."""
    return frozenset(name.lower() for entries in parse_inventory(raw).values() for name, _ in entries)


def clothing_slots(path: pathlib.Path | str | None = None) -> dict[str, str]:
    """name (lower) -> tag, from the generated table; {} when absent."""
    global _slots_cache
    if path is None and _slots_cache is not None:
        return _slots_cache
    p = pathlib.Path(path) if path else _SLOTS_PATH
    table: dict[str, str] = {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        table = {str(k).lower(): str(v) for k, v in data.get("items", data).items()}
    except (OSError, ValueError):
        table = {}
    if path is None:
        from src import addons
        # an add-on pack's mods bring items of their own
        table.update({str(k).lower(): str(v) for k, v in addons.clothing_slots().items()})
        _slots_cache = table
    return table


_PIECE_SUFFIX = re.compile(r"\b(chest piece|torso|left arm|right arm|left leg|right leg|helmet|helm)$", re.IGNORECASE)


def slot_tag(name: str, slots: dict[str, str]) -> str:
    """The armour-compatibility tag for a carried item, or "".

    Exact table hit first. Vanilla armour pieces cannot be in the table
    under the name the game reports - "Combat Armor Chest Piece" is built
    at runtime by instance naming rules from a base record called "Epic"
    or "Lining F" - so they are recognised by their suffix. Clothing with
    a legendary prefix ("Assassin's Vault Suit") falls back to the longest
    clothing entry the name contains."""
    key = name.lower()
    tag = slots.get(key, "")
    if tag:
        return tag
    if _PIECE_SUFFIX.search(name):
        return "armour piece"
    best = ""
    for entry, entry_tag in slots.items():
        # Cheap containment first; the word-boundary check only for the
        # few entries that survive it (~450 rows, run per apparel item per
        # prompt build).
        if (entry_tag.startswith("armour piece") or len(entry) < 8
                or entry not in key or len(entry) <= len(best)):
            continue
        if re.search(r"\b" + re.escape(entry) + r"\b", key):
            best, tag = entry, entry_tag
    return tag


def _tag(name: str, slots: dict[str, str]) -> str:
    tag = slot_tag(name, slots)
    return f" ({tag})" if tag else ""


def _entry(name: str, count: int, slots: dict[str, str] | None = None) -> str:
    text = f"{name} x{count}" if count > 1 else name
    if slots is not None:
        text += _tag(name, slots)
    return text


def describe_inventory(raw: str | None, subject: str | None = None,
                       slots: dict[str, str] | None = None) -> str:
    """The carrying line(s) for the prompt, or "" when nothing is known.

    subject=None addresses the NPC ("You are carrying ..."); a name
    describes someone else, for a group's shared prompt."""
    inv = parse_inventory(raw)
    if not inv:
        return ""
    if slots is None:
        slots = clothing_slots()
    who, verb = (subject, "is") if subject else ("You", "are")
    lines = [f"{who} {verb} carrying:"]
    labels = {"weapons": "weapons", "apparel": "clothing and armour", "aid": "aid and food",
              "ammo": "ammunition", "notable": "also"}
    for group in GROUP_ORDER:
        entries = inv.get(group)
        if not entries:
            continue
        rendered = ", ".join(_entry(n, c, slots if group == "apparel" else None) for n, c in entries)
        lines.append(f"  {labels[group]}: {rendered}")
    for group, entries in inv.items():
        if group not in GROUP_ORDER:
            lines.append(f"  {group}: " + ", ".join(_entry(n, c) for n, c in entries))
    return "\n".join(lines)


def describe_stock(raw: str | None, subject: str | None = None) -> str:
    """(scripts v179) A trader's goods for sale, in the carried-items format, or "" when none are known.
    subject=None addresses the trader; a name describes them in a group's shared prompt."""
    inv = parse_stock(raw)
    if not inv:
        return ""
    lines = [f"{subject} has for sale:" if subject else "You have for sale:"]
    labels = {"weapons": "weapons", "apparel": "clothing and armour", "aid": "aid and food",
              "ammo": "ammunition", "notable": "also"}
    for group in list(GROUP_ORDER) + [g for g in inv if g not in GROUP_ORDER]:
        entries = inv.get(group)
        if entries:
            lines.append(f"  {labels.get(group, group)}: " + ", ".join(_stock_entry(n, c, w) for n, c, w in entries))
    return "\n".join(lines)


STOCK_RULE = ("These are goods for sale, not things you wear or use. Name them when asked what you have; the player "
              "buys them through trade, and you do not hand them over. The figure beside an item is its worth in caps: a price you "
              "name is about that much - a little more is haggling, never several times it.")


# "[remove: armour]" / "[remove: all my armor]": the whole set of plates.
ALL_ARMOUR = re.compile(r"^(all |my |the |all my |all of my )?(armou?r|armou?r pieces|plates)$", re.IGNORECASE)
ARMOUR_KEYWORD = "armour"

POWER_ARMOUR_NOTE = ("You are sealed in power armour, which locks your outfit: you cannot change "
                     "clothes or armour until you climb out of the frame.")

WEAR_RULE = (
    "To put on or take off something from that list, write [wear: exact item name] "
    "or [remove: exact item name] inside your line - it is acted on and not spoken; "
    "[remove: armour] takes every armour piece off at once, helmet included. "
    "Clothing marked 'replaces armour' knocks your armour pieces off when you put it on; "
    "say so if it matters. Change only when the player asks, or when you have a reason "
    "of your own that you say out loud - never mid-fight, and never every line. "
    "Swimwear, underwear and nightwear are for indoors: outside, put them on only if the "
    "player asks for it. "
    "What you are wearing is what WHAT YOU ARE WEARING says - it comes from the game and is "
    "what the player sees, and it changes only when a [wear: ...] or [remove: ...] has been "
    "acted on. If the player says you have something else on, or nothing, the player is "
    "looking at you: check that section, agree with what it says, and put it right - never "
    "argue from what you remember putting on."
)


# (scripts v86) Food, drink and aid from the same list.
ITEM_RULE = (
    "To eat, drink or use an aid item you carry (a stimpak, RadAway, food, a drink), write "
    "[use: exact item name] inside your line; to hand one to the player, [give: exact item name]. "
    "Do it when it makes sense - you are hurt, hungry or thirsty, the player asks for it, or you "
    "offer something they need - one item at a time and never every line. Only items on your list. "
    "The token is the only way it happens: a line that says you drink, eat or use something without "
    "[use: ...] in it did nothing, so never claim to have had one without writing it. When asked to "
    "drink, write the token in that same reply. [use: ...] only ever treats YOU: asked to heal or patch "
    "up the player, hand them the stimpak with [give: Stimpak] - a line about treating them with "
    "[use: Stimpak] in it healed you and left them as they were."
)


def is_item_action(identifier: str) -> bool:
    """A [use: ...] / [give: ...] action, or a move (v104) - not an outfit change. All of them
    go to their writer as an addressed order, never through the outfit planner."""
    return identifier.startswith((cc.ACTION_NPC_USE_PREFIX, cc.ACTION_NPC_GIVE_PREFIX, cc.ACTION_NPC_MOVE_PREFIX))


def needs_their_feet(identifier: str) -> bool:
    """An action refused for a seated actor (aboard the vertibird): an EquipItem pops them
    out of the seat, and a frame or a chair needs them standing. Handing over does not."""
    if identifier.startswith(cc.ACTION_NPC_USE_PREFIX):
        return True
    if identifier.startswith(cc.ACTION_NPC_MOVE_PREFIX):
        return identifier[len(cc.ACTION_NPC_MOVE_PREFIX):] in STANDING_MOVES
    return False


KEY_ACTOR_FRAME_NEAR = "mantella_actor_frame_near"    # scripts v104: 1 = a free frame within reach, 0 = none, absent = older scripts
KEY_ACTOR_SITTING = "mantella_actor_sitting"          # scripts v139: the game's sit state, 3 = seated; absent = older scripts
SEATED = 3


FOLLOW_RULE = (
    "If the player asks you to come along, write [follow] inside your line and answer in your own "
    "words; to stop following and stay where you are, [stay]. Only when the player asks for it, or "
    "when it is plainly your own wish and you say so."
)



def is_companion(character) -> bool:
    """One of the game's companions (or one the game has as its companion) - not a settler following the player."""
    from src.radio_contacts import is_known_companion
    name = str(getattr(character, "prompt_name", "") or getattr(character, "name", "") or "")
    if is_known_companion(name) or is_known_companion(getattr(character, "name", "")):
        return True
    try:
        return str(character.get_custom_character_value(cc.KEY_ACTOR_FACTION) or "").strip().lower() == "companion"
    except Exception:
        return False


def companion_rule(names: list[str]) -> str:
    """(decided with the player) A companion follows until dismissed from the game's companion menu: told so, or a
    goodbye said to others at a settlement had them answer [stay] and the player flew on without them."""
    if not names:
        return ""
    who = ", ".join(names)
    return (f"{who}: you are the player's companion. You go wherever the player goes and never stay behind or stop "
            f"following - not when the player says goodbye or \"see you later\" (that is said to others, you come "
            f"along), not when asked to wait. Only the player sends you away, through the game's companion menu. "
            f"You never write [stay]; asked to wait, you say you are coming along.")


def keeps_following_note(name: str) -> str:
    return (f"{name} is the player's companion and keeps following: only the companion menu sends a companion "
            f"away.")


def following_rule(names: list[str]) -> str:
    """For those the game has following the player: said outright. Left to guess, a settler walking behind the
    player answered "Why would I be following you?" and nobody could tell her to stop."""
    if not names:
        return ""
    who = ", ".join(names)
    return (f"{who}: you are following the player at present - you go where they go, by your own choice or "
            f"because they asked. Asked why you are there, you say so. Told to stop following, to stay or to go "
            f"home, you write [stay] and answer in your own words.")


KEY_ACTOR_DRINKS = "mantella_actor_drinks"              # scripts v105: units by the bottle, less one per game hour
KEY_ACTOR_PASSED_OUT = "mantella_actor_passed_out"      # scripts v105: out cold on the ground


def drunk_tier(units, passed_out=None) -> int:
    """0 sober, 1 tipsy (2+), 2 drunk (5+), 3 blind drunk (8+, still on their feet or in a chair),
    4 out cold (only when the game says they are down: a seated or commanded companion at 9+ was
    otherwise told they were "out cold on the ground" while sitting up and talking)."""
    try:
        u = float(units or 0)
    except (TypeError, ValueError):
        u = 0.0
    if passed_out in (True, 1, "1", "true", "True"):
        return 4
    if u >= 8:                 # two bottles of spirits, as in the game's DRUNK_OUT
        return 3
    if u >= 5:
        return 2
    if u >= 2:
        return 1
    return 0


def drunk_line(units, passed_out=None, subject: str | None = None) -> str:
    """(v105) how the drink shows in what they say; empty when sober."""
    tier = drunk_tier(units, passed_out)
    if tier == 0:
        return ""
    who = f"{subject} is" if subject else "You are"
    if tier == 4:
        # the game shows them sitting slumped on the ground (the sit-on-the-ground marker - there is
        # no lying-down one for a human), and a group model gives them lines while "out cold"
        # anyway: the words match what the player sees. Always something the voice can say: dots are
        # no speech (output_manager.drop_no_line drops them) and "zzz" is read out as a word.
        return (f"{who} slumped on the ground, blind drunk and barely conscious, too far gone to get up. "
                f"{'Their' if subject else 'Your'} replies are a few slurred, mumbled words at most - never a "
                "full sentence, never getting up, drinking or doing anything. Often just a groan, written as a "
                "word that can be said aloud: Ugh. Mmph. Nnngh.")
    if tier == 3:
        return (f"{who} blind drunk but still awake: slurring, losing the thread, nodding off mid-sentence, "
                "one more drink from passing out. The list of what "
                f"{'they carry' if subject else 'you carry'} above is still exact: asked what is left, "
                "answer from it.")
    if tier == 2:
        return (f"{who} drunk: slurred and rambling, over-friendly or maudlin, unsteady. "
                "It wears off at about a drink an hour.")
    return f"{who} tipsy: looser and warmer than usual, a little loud."


def posture_line(sitting_names=(), standing_names=(), you: bool = False) -> str:
    """What the game sees right now: who is seated, who is on their feet. Without it a companion who
    stood up and followed the player still said "I'm already sitting" to the next order and called the
    player confused."""
    said = []
    if you:
        if sitting_names:
            said.append("You are sitting")
        elif standing_names:
            said.append("You are standing, not sitting")
    else:
        if sitting_names:
            said.append(", ".join(sitting_names) + (" is" if len(sitting_names) == 1 else " are") + " sitting")
        if standing_names:
            said.append(", ".join(standing_names) + (" is" if len(standing_names) == 1 else " are") + " standing, not sitting")
    if not said:
        return ""
    return ("; ".join(said) + ". That is what the game sees this moment, and the player can see you. "
            "The player is right about anything in front of them - where you are, what you are doing, what you wear: "
            "never tell them they are confused, mistaken or imagining it. Asked to sit while on your feet, sit")


def move_rule(frame_near: bool, sealed_in: bool, enter_names=(), exit_names=(), sitting_names=(), standing_names=(),
              you: bool = False) -> str:
    """(scripts v104) The one-line rule for the moves a companion can make: sitting always,
    a frame only when the game reports a free one nearby, climbing out only when sealed in.
    Both at once in a group: one companion sealed in hid another's way in (the rule had only the
    way out), so that one wrote no token and insisted they were "already in it". Names say whose part is whose.
    (scripts v139) Opens with the posture the game reports, when it does."""
    def who(names):
        return (", ".join(names) + ", ") if names else ""
    parts = ["To sit down on a chair nearby, write [sit] inside your line"]
    posture = posture_line(sitting_names, standing_names, you)
    if posture:
        parts.insert(0, posture)
    if sealed_in:
        parts.append(who(exit_names) + "to climb out of the power armour, [exit power armour]")
    if frame_near:
        parts.append(who(enter_names) + "to climb into the empty power armour nearby when asked to get in, jump in or suit up, "
                     "[enter power armour] (that is not a [follow]" + (", and not for anyone already sealed in" if sealed_in else "") + "). "
                     "Writing it only starts the walk to the frame: say you are heading over or getting in, never that you are in it already. "
                     "Armour pieces worn over clothes are not power armour: you are in it only once a frame is listed in what you wear")
    return ("; ".join(parts) + ". These are acted on and not spoken. Only when the player asks, "
            "or for a reason of your own that you say out loud - never mid-fight.")


def in_power_armour_frame(worn: str | None) -> bool:
    """Whether the worn string shows a power armour frame - the only test the
    outfit code uses. Never the game's IsInPowerArmor() flag: it lies for
    NPCs, and it can lie at the worst moment - true for a companion wearing
    nothing, so the prompt told them they were sealed in a frame, they never
    wrote a token, and the wardrobe skipped them as un-dressable. A frame occupies the body slot; an empty body slot is not
    a frame."""
    w = str(worn or "").lower()
    if not w:
        return False
    if "power_armor:1" in w:
        return True
    return "armor frame" in _body_item(w)


def _body_item(worn: str | None) -> str:
    for part in (worn or "").split("|"):
        k, _, v = part.partition(":")
        if k.strip().lower() == "body":
            return v.strip()
    return ""


def underlayer_for(worn: str | None, inventory: str | None, slots: dict[str, str] | None = None) -> str | None:
    """What to put on under armour when the body slot is bare or blocking.

    E.g. Red Dress -> Combat Armor Chest Piece: the chest piece
    knocked the dress off, the plates went on a bare body, and the player
    had to ask for the corset by name. Armour fits over some clothes and
    not others (the slot table); this picks one from the pack that it
    does, preferring what is on now if that already qualifies (-> None).
    """
    if slots is None:
        slots = clothing_slots()
    body = _body_item(worn)
    if body and slot_tag(body, slots) == "armour fits over":
        return None
    # Proper clothes first: the first match used to win, and a bikini at the
    # top of the pack became the layer under the plates.
    from src.outfit_plan import is_skimpy
    fits = [name for name, _ in parse_inventory(inventory).get("apparel", [])
            if name.lower() != body.lower() and slot_tag(name, slots) == "armour fits over"]
    proper = [name for name in fits if not is_skimpy(name)]
    if proper:
        return proper[0]
    # Only swimwear would go under the plates: better than plates on bare
    # skin for a piece named one by one. "All armour" goes through
    # outfit_plan.rearm, which keeps a full outfit on instead.
    return fits[0] if fits else None


def with_underlayer(actions: list[dict], worn: str | None, inventory: str | None,
                    slots: dict[str, str] | None = None) -> list[dict]:
    """Put a base layer ahead of the first armour piece in an action list
    when the body slot would be bare or blocking under it."""
    if slots is None:
        slots = clothing_slots()
    equip = cc.ACTION_NPC_EQUIP_PREFIX
    out: list[dict] = []
    added = False
    for action in actions:
        ident = action.get("identifier", "")
        if not added and ident.startswith(equip):
            name = ident[len(equip):]
            if slot_tag(name, slots).startswith("armour piece"):
                # A body garment earlier in the same list counts as the layer.
                earlier = [a["identifier"][len(equip):] for a in out if a["identifier"].startswith(equip)]
                worn_now = worn
                for e in earlier:
                    if not slot_tag(e, slots).startswith("armour piece"):
                        worn_now = f"body:{e}"
                under = underlayer_for(worn_now, inventory, slots)
                if under:
                    out.append({"identifier": f"{equip}{under}"})
                added = True
        out.append(action)
    return out


def extract_wear_tokens(text: str) -> tuple[str, list[dict]]:
    """Strip [wear: X] / [remove: X] from a line and return the equip actions
    they stand for, in order. Text without tokens comes back unchanged."""
    # round brackets count too (the WEAR_TOKEN form for a line the sentence cleaner reached);
    # this early return skipped them, so "(wear: Road Leathers)" was spoken aloud
    if not text or ("[" not in text and "(" not in text):
        return text, []
    actions: list[dict] = []

    def _swap_list(m: re.Match) -> str:
        # "[wear: Combat Armor Chest Piece, Combat Armor Helmet, ...]" - one
        # token, several items (taken as one name it matched nothing). Item names never contain a comma: the game
        # side replaces them before sending the list.
        verb = (m.group(1) or m.group(3) or "")
        raw_names = (m.group(2) or m.group(4) or "")
        for part in raw_names.split(","):
            _one(verb, part)
        return ""

    def _one(verb: str, name: str) -> None:
        verb = verb.lower()
        name = name.strip().strip("'\"")
        if not name:
            return
        # The list shows "Vault Suit (armour fits over)" and "Stimpak x4";
        # a model that copies the entry whole must still match the item.
        # The parenthesised form can lose its closing bracket to the tag's.
        name = re.sub(r"\s*\([^)]*\)?\s*$", "", name)
        name = re.sub(r"\s+x\d+$", "", name).strip()
        if not name:
            return
        if verb in USE_VERBS or verb in GIVE_VERBS:
            prefix = cc.ACTION_NPC_USE_PREFIX if verb in USE_VERBS else cc.ACTION_NPC_GIVE_PREFIX
            actions.append({"identifier": f"{prefix}{name}"})
            return
        taking_off = verb in ("remove", "take off")
        if ALL_ARMOUR.match(name):
            # "[remove: armour]": every armour piece off at once; "[wear:
            # armour]": every carried piece on (Papyrus EquipByName treats
            # this name specially either way).
            name = ARMOUR_KEYWORD
        prefix = cc.ACTION_NPC_UNEQUIP_PREFIX if taking_off else cc.ACTION_NPC_EQUIP_PREFIX
        if not taking_off and name != ARMOUR_KEYWORD:
            # A dress over plates: an NPC's EquipItem fails silently while
            # the armour holds the slots, so the
            # plates come off first. The game side clears the body slot.
            tag = slot_tag(name, clothing_slots())
            if tag == "replaces armour" or tag.startswith("no "):
                actions.append({"identifier": f"{cc.ACTION_NPC_UNEQUIP_PREFIX}{ARMOUR_KEYWORD}"})
        actions.append({"identifier": f"{prefix}{name}"})
        return

    cleaned = WEAR_TOKEN.sub(_swap_list, text)

    def _move(m: re.Match) -> str:
        kind = next(k for k in MOVES if m.group(k))
        actions.append({"identifier": f"{cc.ACTION_NPC_MOVE_PREFIX}{MOVES[kind]}"})
        return ""

    cleaned = MOVE_TOKEN.sub(_move, cleaned)
    if not actions:
        return text, []         # a line with brackets but no token stays exactly as it was
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, actions


def send_item_action(action: dict, speaker, carrier=None) -> str:
    """An NPC's [use:]/[give:] goes to that NPC as an addressed order when
    the game takes them (scripts v97) - not ridden on a line, which was lost after the last
    sentence, on an unspoken narration line, or landed on the next speaker in a group. Older
    scripts: on `carrier`, the speaker's line, as before. Returns how it went, for the log."""
    from src import outfit_orders
    from src.radio_contacts import FULL_REF_ID_KEY
    name = str(getattr(speaker, "prompt_name", "") or getattr(speaker, "name", "") or "")
    if action["identifier"] == f"{cc.ACTION_NPC_MOVE_PREFIX}{MOVES['stay']}" and is_companion(speaker):
        # (decided with the player) a companion follows until dismissed from the companion menu
        outfit_orders.add_note(keeps_following_note(name))
        return f"not sent: {name} is a companion and keeps following"
    if action["identifier"] == f"{cc.ACTION_NPC_MOVE_PREFIX}{MOVES['follow']}":
        # someone with a job is not pulled off it: nothing goes to the game, and the conversation is told
        from src.work_context import job_that_keeps, stayed_at_work_note
        job = job_that_keeps(speaker)
        if job:
            outfit_orders.add_note(stayed_at_work_note(name, job))
            return f"not sent: {name} has work as a {job}"
    if outfit_orders.items_supported():
        ref = None
        try:
            ref = speaker.get_custom_character_value(FULL_REF_ID_KEY)
        except Exception:
            ref = None
        if outfit_orders.file_orders(ref if isinstance(ref, str) else None, [action["identifier"]], name):
            return "ordered"
    if carrier is not None:
        carrier.actions.append(action)
        return "on the line"
    return "dropped"
