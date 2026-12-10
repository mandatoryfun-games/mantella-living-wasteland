"""A remembered place below: once per flight, the pilot or a companion who has been somewhere the vertibird is
passing over says one line about it, from their own past words.

The game's reported location follows the player across the named places under the aircraft (src/flight_events
notes it churns while flying over them). Each new one is looked up in the speakers' own past conversations
(src/remember/recollect.lookup); the first with a memory gets an NPC turn quoting it. The take-off place, the
destination and the worldspace itself are not news. One line per flight: a running tour guide is the
post-release pilot feature, this is a small remark.
"""
from __future__ import annotations

import src.utils as utils

logger = utils.get_logger()

# places that are the whole region, not somewhere below
_NOT_A_PLACE = {"", "commonwealth", "the commonwealth", "wilderness", "boston"}


class Overflight:

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.flying = False
        self.done = False
        self.start = ""
        self.seen: set[str] = set()
        self.line = ""                             # the NPC turn asked for, until it is heard or lost

    def observe(self, airborne: bool, location: str, destination: str = "", worldspace: str = "") -> str:
        """The place newly under the aircraft to look up, "" when there is none. Landing ends the flight."""
        if not airborne:
            if self.flying:
                self.reset()
            return ""
        loc = (location or "").strip()
        low = loc.lower()
        if not self.flying:
            self.flying = True
            self.start = low                       # where it took off: the flight did not pass over it
            return ""
        if (self.done or low in _NOT_A_PLACE or low == self.start or low == (worldspace or "").strip().lower()
                or low == (destination or "").strip().lower() or low in self.seen):
            return ""
        self.seen.add(low)
        return loc

    @staticmethod
    def search_names(place: str) -> list[str]:
        """The place as named, and without a last word like Farm or Hills ("Abernathy Farm" is talked about as
        Abernathy) when what is left is a name on its own."""
        names = [place]
        words = place.split()
        if len(words) > 1:
            rest = " ".join(words[:-1])
            if len(rest) >= 6 and rest.lower() not in {"the old", "the great", "north", "south", "east", "west"}:
                names.append(rest)
        return names

    def remembered_line(self, db, world_id: str, speakers: list[str], place: str,
                        exclude_conversation: str | None = None) -> str:
        """The NPC turn for the first speaker with a memory of place, "" when none has one. Marks the flight
        done when it returns a line."""
        from src.remember.recollect import lookup
        if not db or not place:
            return ""
        for who in speakers:
            try:
                lines = lookup(db, world_id, who, self.search_names(place), exclude_conversation, limit=2)
            except Exception as e:
                logger.debug(f"Overflight lookup for {who} skipped: {e}")
                continue
            if not lines:
                continue
            last = lines[-1]
            day = last.get("game_days")
            when = f" (day {int(day)})" if isinstance(day, (int, float)) and day > 1 else ""
            said_by = "they said" if last["role"] == "assistant" else "the player told them"
            self.done = True
            logger.log(23, f"Overflight: {who} remembers {place}")
            self.line = (f"[The vertibird is passing over {place}. {who} has been there before - {said_by} back "
                         f"then{when}: \"{last['text']}\". {who} says one short line about {place} as you fly "
                         f"over, from that memory only - nothing invented. Speak, do not narrate.]")
            return self.line
        return ""

    def settle(self, outcome: str) -> None:
        """The flight's one line counts only once heard: one the player talked over before any of it reached the
        game leaves the next remembered place below its turn."""
        if not self.line or not outcome:
            return
        if outcome == "lost" and self.flying:
            self.done = False
            logger.log(23, "Overflight: the line was talked over before it was heard - the next place gets a turn")
        self.line = ""
