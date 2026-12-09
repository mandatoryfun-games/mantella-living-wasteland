"""Actions waiting to ride along with the next line the NPC speaks.

Fallout 4 discards action-only replies - `game_manager` skips them outright for
`GameEnum.FALLOUT4` because FO4VR's Papyrus has no handler for that reply type. So an
action only reaches the game attached to a sentence that is actually spoken, and an
action raised without a line was silently lost: a bare keyword from the LLM, or a
command typed by the player.

Queueing it here means it goes out with the next spoken sentence instead.
"""
import threading

import src.utils as utils

logger = utils.get_logger()

_pending: list[str] = []
# Queued from the generation thread, consumed from the request thread. The
# bare list-then-clear lost any action landing between the two statements -
# and this is the only route an action has to Papyrus on FO4, so a dropped
# entry meant the order was silently never carried out.
_pending_lock = threading.Lock()
# The last order given to the aircraft ("patrol", "orbit", "pickup", "land", "home", "fly_to"),
# for the flight trackers: a patrol over the player's own spot is not the bird coming to fetch
# them ("The vertibird you called has taken off and is on its way here" after a patrol order
# sent the companions aboard in their heads). Cleared when the bird lands.
_last_flight_order: str | None = None


def queue_action(identifier: str) -> None:
    """Hold an action until there is a spoken line to attach it to."""
    identifier = (identifier or "").strip()
    if not identifier:
        return
    global _last_flight_order
    if identifier.startswith("mantella_fpv_cmd:"):
        _last_flight_order = identifier.split(":", 1)[1].strip().lower() or None
    elif identifier.startswith("mantella_fpv_fly_to_"):
        _last_flight_order = "fly_to"
    with _pending_lock:
        if identifier in _pending:
            return
        _pending.append(identifier)
    logger.log(23, f"Action queued for the next spoken line: {identifier}")


def last_flight_order() -> str | None:
    return _last_flight_order


def clear_flight_order() -> None:
    global _last_flight_order
    _last_flight_order = None


def has_pending_actions() -> bool:
    return bool(_pending)


def take_pending_actions() -> list[dict]:
    """Consume the queue as action dicts, in the order they were raised."""
    with _pending_lock:
        out = [{"identifier": i} for i in _pending]
        _pending.clear()
    return out
