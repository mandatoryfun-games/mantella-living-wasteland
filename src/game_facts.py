"""Facts the game reports in a fixed shape, worded for the NPC.

Scripts v178 send some happenings as "mantella_fact|<kind>|<field>|..." instead of a sentence, so the words, the
grouping and what is left out are decided here (and tested) rather than in Papyrus. Measured in game first
(scripts v176, 2 December): what a trade, a workbench, the tracked stats, a wait, a fall and a find carry.

Kinds:
  trade|<vendor>|<bought: name~count;...>|<sold: name~count;...>|<caps paid>|<caps got>
  modded|<item>|<mod>                       several on one item in a row become one line
  stat|<stat name>|<new value>|<place>      only the stats worth a remark; the place for a new or cleared one
  waited|<whole hours>
  fall|<percent of health lost>
  find|bobblehead|<name>|  find|magazine|<name>|  find|special|<item>|<body's name>
The word "legendary" is the game's menu word, never a person's: it never reaches the NPC.
"""
from __future__ import annotations

import re

PREFIX = "mantella_fact|"
MAX_ITEMS_NAMED = 6
FALL_PERCENT_TOLD = 10          # measured: 6.5 damage on 1044 health is nothing anyone would notice

_STATS = {
    "Locks Picked": "The player picked a lock.",
    "Computers Hacked": "The player hacked a terminal.",
    "Pockets Picked": "The player picked someone's pocket.",
    "Items Stolen": "The player stole something.",
}
_MODDED = re.compile(r"^The player fitted (.+) to their (.+)\.$")


def is_fact(event: str) -> bool:
    return isinstance(event, str) and event.startswith(PREFIX)


def _no_legendary(name: str) -> str:
    return re.sub(r"\s*\blegendary\b\s*", " ", name, flags=re.I).strip()


def _article(name: str) -> str:
    return ("an " if name[:1].lower() in "aeiou" else "a ") + name


def _items(field: str) -> list[tuple[str, int]]:
    out = []
    for part in (field or "").split(";"):
        if not part.strip():
            continue
        name, _, count = part.partition("~")
        try:
            n = int(count) if count.strip() else 1
        except ValueError:
            n = 1
        name = _no_legendary(name.strip())
        if name and n > 0:
            out.append((name, n))
    return out


def _list(items: list[tuple[str, int]]) -> str:
    named = [(_article(name) if n == 1 else f"{n} {name}") for name, n in items[:MAX_ITEMS_NAMED]]
    more = len(items) - MAX_ITEMS_NAMED
    if more > 0:
        named.append(f"{more} more things")
    if len(named) == 1:
        return named[0]
    return ", ".join(named[:-1]) + " and " + named[-1]


def _caps(field: str) -> int:
    try:
        return max(0, int(float(field)))
    except (TypeError, ValueError):
        return 0


def _trade(fields: list[str]) -> str | None:
    vendor = _no_legendary(fields[0]) if fields else ""
    bought = _items(fields[1] if len(fields) > 1 else "")
    sold = _items(fields[2] if len(fields) > 2 else "")
    paid = _caps(fields[3] if len(fields) > 3 else "0")
    got = _caps(fields[4] if len(fields) > 4 else "0")
    if not vendor or not (bought or sold):
        return None
    parts = []
    if bought:
        parts.append(f"The player bought {_list(bought)} from {vendor}" + (f" for {paid} caps" if paid else ""))
    if sold:
        sale = f"sold {vendor} {_list(sold)}" + (f" for {got} caps" if got else "")
        parts.append(("and " + sale) if bought else ("The player " + sale))
    return ", ".join(parts) + "."


def _how_long_ago(minutes: int) -> str:
    if minutes < 2:
        return "Just before this conversation"
    if minutes < 15:
        return "A few minutes before this conversation"
    if minutes < 90:
        return f"About {int(round(minutes / 5.0)) * 5} minutes before this conversation"
    hours = int(round(minutes / 60.0))
    return f"About {hours} hours before this conversation"


def word(event: str) -> str | None:
    """The sentence for one fact, or None when it is not worth telling (or not understood)."""
    fields = event[len(PREFIX):].split("|")
    kind, rest = fields[0], fields[1:]
    if kind == "earlier" and len(rest) >= 2:
        # earlier|<minutes ago>|<the event as it came: a fact or a sentence>
        inner = "|".join(rest[1:])
        said = word(inner) if is_fact(inner) else inner.strip()
        return f"{_how_long_ago(_caps(rest[0]))}: {said}" if said else None
    if kind == "trade":
        return _trade(rest)
    if kind == "modded" and len(rest) >= 2 and rest[0].strip() and rest[1].strip():
        return f"The player fitted {_article(_no_legendary(rest[1].strip()))} to their {_no_legendary(rest[0].strip())}."
    if kind == "stat" and rest:
        stat = rest[0].strip()
        place = _no_legendary(rest[2].strip()) if len(rest) > 2 else ""
        if stat in _STATS:
            return _STATS[stat]
        if stat == "Locations Discovered" and place:
            return f"The player found a place they had not been before: {place}."
        if stat == "Dungeons Cleared" and place:
            return f"The player cleared out {place}."
        return None
    if kind == "waited" and rest:
        hours = _caps(rest[0])
        if hours < 1:
            return None
        return "The player waited about an hour." if hours == 1 else f"The player waited about {hours} hours."
    if kind == "fall" and rest:
        return "The player took a nasty fall." if _caps(rest[0]) >= FALL_PERCENT_TOLD else None
    if kind == "find" and len(rest) >= 2:
        what, name = rest[0], _no_legendary(rest[1].strip())
        if not name:
            return None
        if what == "bobblehead":
            return f"The player picked up {_article(name)}."
        if what == "magazine":
            return f"The player picked up a copy of {name}."
        if what == "special":
            body = _no_legendary(rest[2].strip()) if len(rest) > 2 else ""
            return f"The player took an unusual {name} off the dead {body}." if body else f"The player took an unusual {name}."
    return None


def add_worded(events: list[str], event: str) -> None:
    """Add a fact to an event list, worded. Mods fitted to the same item one after another become one line."""
    sentence = word(event)
    if not sentence:
        return
    m = _MODDED.match(sentence)
    if m and events:
        prev = _MODDED.match(events[-1])
        if prev and prev.group(2) == m.group(2):
            mods = re.split(r", | and ", prev.group(1)) + [m.group(1)]
            events[-1] = f"The player fitted {', '.join(mods[:-1])} and {mods[-1]} to their {m.group(2)}."
            return
    if sentence not in events:
        events.append(sentence)
