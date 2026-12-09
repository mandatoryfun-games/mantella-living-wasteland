"""What a caller on the radio is allowed to know.

In-game events describe the PLAYER's surroundings: who is shooting, what
they sat on, where they walked. Someone on the far end of a radio can see
none of it, and feeding it to them produces nonsense - a caller at a distant
settlement telling the player to take out a turret beside them and asking
why a settler was shooting at a companion they cannot see.

So during a call the event stream is withheld: the callee learns what is
happening around the player only if the player tells them, which is how a
telephone works. Vision and overheard dialogue are already blocked for the
same reason.
"""

# The one class of event that happens at the CALLEE's end rather than the
# player's: the vertibird carries the pilot, so its takeoff and landing are
# theirs to report.
_CALLEE_SIDE_MARKERS = (
    "the vertibird has taken off",
    "the vertibird has landed",
)

# Lines the game writes ABOUT the callee: where they are on the road after a
# summons, that they have arrived. Papyrus prefixes them so they can be told
# from the player-side stream without pattern-matching the wording.
CALLEE_EVENT_PREFIX = "[Radio]"


# A radio carries sound. Someone on the line hears a firefight at the other
# end - what they cannot know is who is shooting whom, or where the turret
# is. So combat collapses to this one line and the tactical detail goes.
AUDIBLE_COMBAT = ("You can hear gunfire and shouting from the player's end of "
                  "the radio - you cannot see any of it.")

# Fighting produces an event every time anyone connects a hit. Mentioning
# that once is atmosphere; mentioning it every second is a running
# commentary on a fight the caller cannot see.
AUDIBLE_COMBAT_COOLDOWN = 60.0

import re as _re

_COMBAT_MARKERS = _re.compile(
    r"\bin combat\b|\bis attacking\b|\bis fighting\b|\bhit (the player|[A-Z])|\bdamaged\b"
    r"|\bpunched\b|\bkilled\b|\battacked\b|unseen enemy", _re.I)


def events_for_radio_call(events, radio_call: bool, now: float | None = None):
    """Filter in-game events for delivery to someone on the radio."""
    if not radio_call or not events:
        return events
    kept, combat = [], False
    for event in events:
        text = (event or "")
        # Already-filtered output must survive being filtered again. The
        # summary line this function produces matches none of the markers
        # below, so a second pass used to delete it - and the cooldown was
        # spent, so nothing replaced it.
        if text == AUDIBLE_COMBAT:
            kept.append(event)
        elif text.lstrip().startswith(CALLEE_EVENT_PREFIX):
            kept.append(event)
        elif any(marker in text.lower() for marker in _CALLEE_SIDE_MARKERS):
            kept.append(event)
        elif _COMBAT_MARKERS.search(text):
            combat = True          # audible, but only ever reported once
    if combat and AUDIBLE_COMBAT not in kept:
        from src.event_cooldown import should_report
        if should_report("radio:audible_combat", now=now,
                         cooldown=AUDIBLE_COMBAT_COOLDOWN):
            kept.append(AUDIBLE_COMBAT)
    return kept
