"""Companions notice the player is hurt - once per real drop, never per turn.

The old way spammed: with the MCM's "track player state" on, every player line carried
a fresh "wounded & sneaking" event, and the model treated it as news each turn ("you're
bleeding" at a scratch, again and again), so it is better left off. This reads the
health fraction the scripts already send with every request
("mantella_player_health_percent": current health over what radiation leaves of the
maximum, so it is the part a stimpak would heal) and turns it into at most one line per
real drop:

    below HURT (0.5) from above  -> "taken a beating"      (once)
    below BADLY (0.25)           -> "badly hurt"           (once more)
    back above REARM (0.75)      -> nothing said; the next drop counts again
A conversation that starts with the player already hurt hears it once. What is said is
what a companion can SEE - never a number from the health bar.
"""
KEY = "mantella_player_health_percent"

HURT, BADLY, REARM = 0.5, 0.25, 0.75
_OK, _HURT, _BADLY = 0, 1, 2


def _level(health: float) -> int:
    if health < BADLY:
        return _BADLY
    if health < HURT:
        return _HURT
    return _OK


def hurt_line() -> str:
    return ("The player has just taken a beating: bloodied, breathing hard and noticeably slower - about "
            "half their strength is gone. Anyone with them can see it. Mention it at most once, and only "
            "if it fits the moment.")


def badly_line() -> str:
    return ("The player is badly hurt now: covered in blood and barely keeping their feet. Another hit or "
            "two could kill them. Anyone with them can see it.")


class HurtNotice:
    """What this conversation has been told about the player's wounds."""

    def __init__(self) -> None:
        self._conversation = None
        self._said = _OK          # the worst level announced since the player was last healthy

    def observe(self, raw, conversation) -> str:
        try:
            health = float(raw)
        except (TypeError, ValueError):
            return ""
        if health <= 0 or health > 1.5:
            # 0 = not measured (older scripts sent a field that only "track player state"
            # refreshes; with it off it read 0.0, "badly hurt" every conversation)
            return ""
        if conversation is not self._conversation:
            self._conversation, self._said = conversation, _OK
        if health >= REARM:
            self._said = _OK
            return ""
        level = _level(health)
        if level <= self._said:
            return ""
        self._said = level
        return badly_line() if level == _BADLY else hurt_line()
