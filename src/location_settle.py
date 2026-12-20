"""Where the player is, told to the conversation once it has settled.

Walking through a dense city area crosses a named location every few seconds, and the conversation
was told each one - by two sources at once, two "location is now ..." lines in the same batch, and
NPCs remarked on the player teleporting. Now one source (the context poll), and a place is reported
once the player has been in it SETTLE_SECONDS; the ones crossed on the way are "walked past".
Through a door (the game's interior flag, when the scripts send it) it is
told at once: a door is one crossing, never a flicker.
"""

SETTLE_SECONDS = 20.0
# the open ground between named places is crossed, not arrived at: a short stretch of it between two
# named places was told as "now out in the Commonwealth", and the next place moments later
OPEN_SETTLE_SECONDS = 45.0
# (future scripts) the player's IsInInterior(), sent each poll; absent = not known
KEY_PLAYER_INTERIOR = "mantella_player_interior"
MAX_PASSED = 3
# The open world between named places: never something walked past
_GENERIC = {"commonwealth", "the commonwealth", "boston area", "the island"}


def _generic(name: str) -> bool:
    # the context qualifies a place: "The Island (on the island of Far Harbor, Maine)"
    bare = (name or "").split(" (")[0]
    return bare.strip().lower() in _GENERIC


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


class LocationSettle:

    def __init__(self) -> None:
        self.reported: str | None = None      # what the conversation was last told
        self.current: str | None = None
        self.since: float = 0.0
        self.passed: list[str] = []
        self.interior: bool | None = None

    def observe(self, name: str | None, now: float, airborne: bool = False, interior: bool | None = None) -> str | None:
        """Every poll: the game's location. Returns an event to tell now, or None."""
        if not name:
            return None
        if self.reported is None:              # the conversation's own opening place: nothing to announce
            self.reported = self.current = name
            self.since, self.interior = now, interior
            return None
        if airborne:
            # (as before) no place-by-place commentary from the air; where it lands is told once settled
            self.passed = []
            if name != self.current:
                self.current, self.since = name, now
            self.interior = interior
            return None
        door = interior is not None and self.interior is not None and interior != self.interior
        self.interior = interior if interior is not None else self.interior
        if name != self.current:
            if self.current and self.current != self.reported and not _generic(self.current) \
                    and self.current != name and self.current not in self.passed:
                self.passed.append(self.current)
            self.current, self.since = name, now
        if door and name != self.reported:
            return self._tell(name, "Went inside" if interior else "Stepped back outside")
        hold = OPEN_SETTLE_SECONDS if _generic(self.current) else SETTLE_SECONDS
        if self.current != self.reported and now - self.since >= hold:
            return self._tell(self.current)
        return None

    def _tell(self, name: str, door: str = "") -> str:
        passed = [p for p in self.passed if p != name][-MAX_PASSED:]
        self.passed = []
        self.reported = name
        if door == "Went inside":
            return f"Went inside: {name}."
        if door:
            return f"Stepped back outside: {name}."
        bare = name.split(" (")[0]
        bare = bare[4:] if bare.lower().startswith("the ") else bare
        where = f"now out in the {bare}" if _generic(name) else f"now at {name}"
        if passed:
            return f"Walked past {_join(passed)}; {where}."
        return f"The location is now {name}."
