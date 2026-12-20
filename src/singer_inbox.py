"""The bar singer messages of a save load, kept until the playthrough is known.

On a load the game reports every settler on a singer's microphone ("assigned", one each) and then the full
list ("roster"). Which playthrough was loaded comes in another message (the load check, the idle call check or
a conversation start), usually a moment later. Taken at once, the list was compared with the acts of the
playthrough served before, or of the first one after a server start: its singers lost their acts, and the
loaded save's singers were registered there.

- No playthrough known yet: "assigned", "unassigned" and "roster" wait, and so does everything after them.
- One is known: the roster still waits, because it may belong to another save. A microphone given in the
  workshop is taken at once; if it turns out to be part of a load of another playthrough, it is undone there and
  taken again in the right one.
"""
import threading
import time
from collections import deque
from typing import Callable

import src.utils as utils

logger = utils.get_logger()

WAITING = {"ok": True, "waiting": True}
CHANGES = ("assigned", "unassigned", "roster")


def _event(request: dict) -> str:
    """Papyrus may change a string's case, of a key as well."""
    return str(next((v for k, v in request.items() if str(k).lower() == "event"), "")).lower()


class SingerInbox:
    LOAD_SECONDS = 10.0         # a load's "assigned" messages come this close before its roster
    CHECK_SECONDS = 20.0        # a load check this recent belongs to the same load as the roster after it
    MOST_HELD = 500

    def __init__(self, apply: Callable[[dict], dict], has_act: Callable[[dict], bool],
                 give_back: Callable[[dict], None], clock: Callable[[], float] = time.monotonic):
        """apply: carries a message out in the playthrough now served. has_act: whether its settler holds an act
        there. give_back: takes that act away again."""
        self._apply, self._has_act, self._give_back, self._clock = apply, has_act, give_back, clock
        self._lock = threading.RLock()
        self._world: str | None = None
        self._held: deque[dict] = deque(maxlen=self.MOST_HELD)
        self._recent: list[tuple[float, dict, bool]] = []      # taken at once: (when, message, a new act was given)
        self._checked_at: float | None = None                  # a load check whose roster has not come yet

    def take(self, request: dict) -> dict:
        event = _event(request)
        with self._lock:
            if self._world is None:
                if event in CHANGES or self._held:
                    self._hold(request, event)
                    return dict(WAITING)
                return self._apply(request)
            now = self._clock()
            if event == "roster":
                checked, self._checked_at = self._checked_at, None
                if checked is not None and now - checked <= self.CHECK_SECONDS:
                    self._recent.clear()
                    return self._apply(request)
                self._forget_old(now)
                self._hold(request, event)
                return dict(WAITING)
            if event not in CHANGES:
                return self._apply(request)
            if not self._held:
                self._forget_old(now)
            had = self._has_act(request)
            reply = self._apply(request)
            self._recent.append((now, request, event == "assigned" and not had and self._has_act(request)))
            return reply

    def world_told(self, world: str, switch: Callable[[], None], load_check: bool = False) -> None:
        """The playthrough now loaded. switch: makes it the one served; always called, once."""
        with self._lock:
            known, moved = self._world, []
            if known is not None and world != known:
                if not self._held:
                    self._forget_old(self._clock())
                moved = [request for _, request, _ in self._recent]
                for _, request, given in reversed(self._recent):
                    if given:
                        self._safely(self._give_back, request)
            waiting = moved + list(self._held)
            self._held.clear()
            self._recent.clear()
            switch()
            self._world = world
            if load_check:
                had_roster = any(_event(r) == "roster" for r in waiting)
                self._checked_at = None if had_roster else self._clock()
            if waiting:
                logger.log(23, f"Bar singers: {len(waiting)} message(s) taken in playthrough {world}, now that it is known")
            for request in waiting:
                self._safely(self._apply, request)

    def _hold(self, request: dict, event: str) -> None:
        if event == "roster":
            # one load, one list: an earlier one is of a save no longer loaded
            kept = [r for r in self._held if _event(r) != "roster"]
            self._held.clear()
            self._held.extend(kept)
        self._held.append(request)

    def _forget_old(self, now: float) -> None:
        self._recent = [r for r in self._recent if now - r[0] <= self.LOAD_SECONDS]

    @staticmethod
    def _safely(do: Callable, request: dict) -> None:
        try:
            do(request)
        except Exception as e:
            logger.warning(f"Bar singer message not carried out ({e}): {request}")
