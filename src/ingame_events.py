"""The game's events, cleaned before they reach the prompt: repeated companion orders repaired and de-duplicated,
a run of location changes reduced to where the player ended up, a wall of equips to one line per person."""
import re

from src import addons

_LOCATION = re.compile(r"^Current location is now .+\.$")
_EQUIPPED = re.compile(r"^(?P<who>.+?) equipped .+", re.S)


# Companion orders, which the give-command and complete-command handlers
# each report - so they arrive doubled.
_COMMAND_MARKER = re.compile(
    r"at the player's request|by the player|following the player", re.I)


def _clean_command_events(events: list[str]) -> list[str]:
    """Repair and de-duplicate companion command events.

    Straight from the game: the same order arrives four times, half of them
    with an empty target ("was aked to enter  at the player's request"), and
    the verb is misspelt in the Papyrus source. The give-command and
    complete-command handlers both report, hence the doubling.
    """
    cleaned: list[str] = []
    seen_commands: set[str] = set()
    for event in events or []:
        event = (event or "").strip()
        if not event:
            continue
        event = event.replace(" was aked to ", " was asked to ")
        # A command whose target did not resolve says nothing at all -
        # "asked to enter  at the player's request" names no object.
        if re.search(r"(enter|use|retrieve|attack|heal)\s{2,}", event):
            continue
        # Only COMMANDS are de-duplicated. Repeats matter elsewhere: two
        # identical location events mean the player stepped over a boundary
        # and came back, which the location rule below reads as "stayed".
        if _COMMAND_MARKER.search(event):
            if event in seen_commands:
                continue
            seen_commands.add(event)
        cleaned.append(event)
    return cleaned

def filter_ingame_events(events: list[str]) -> list[str]:
    """Collapse the noisiest in-game events before they reach the prompt.

    Papyrus reports every location change and every equip slot. Standing on a
    boundary ping-pongs two locations, and getting dressed emits one event per
    piece, which floods the prompt and gets commented on. Only the final location
    matters, and a wall of equips says no more than one line does.
    """
    events = _clean_command_events(events)
    kept: list[str] = []
    location_at: int | None = None
    equip_at: dict[str, int] = {}
    equip_count: dict[str, int] = {}

    from src.event_cooldown import should_report

    for event in events:
        text = event.strip()
        if not text:
            continue

        # An add-on's markers drive its own pipeline, and locations have their own
        # collapse below that depends on seeing every one - neither may be held back.
        exempt = addons.event_exempt(text) or _LOCATION.match(text)
        if not exempt and not should_report(text):
            continue

        if _LOCATION.match(text):
            if location_at is None:
                location_at = len(kept)
                kept.append(text)
            else:
                kept[location_at] = text  # keep only where they ended up
            continue

        match = _EQUIPPED.match(text)
        if match:
            who = match.group("who")
            equip_count[who] = equip_count.get(who, 0) + 1
            if who not in equip_at:
                equip_at[who] = len(kept)
                kept.append(text)
            else:
                kept[equip_at[who]] = f"{who} changed what they are wearing or carrying."
            continue

        kept.append(text)

    return kept
