"""The "<companion> liked that" moment, made visible to the companion it belongs to.

Fallout 4 adjusts a hidden approval score (0-1100) at specific moments -
pick a lock, help a stranger - and shows the player a popup. Mantella
received that score every poll and rendered only a static relationship
sentence, so the companion knew the STATE of the bond but never that it had
just moved. The most characterful mechanic in the game was invisible to the
one person it describes.

The delta between polls IS the moment. It fires only on a change, per
companion, on a cooldown, and never speaks the number - eventful, not
ambient, per the standing rule against state spam.
"""
from __future__ import annotations

import math

import src.utils as utils

logger = utils.get_logger()

# One reaction per companion per this many seconds. Quest turn-ins can move
# affinity twice in quick succession; one remark covers the beat.
COOLDOWN_SECONDS = 120.0

# Below this, engine drift rather than a moment. FO4's real steps are
# +-15ish and larger.
MIN_STEP = 1.0

# At or past this, the game's own "loved/hated that" tier.
STRONG_STEP = 30.0


class AffinityTracker:
    """Remembers each companion's score between polls and names the change."""

    def __init__(self) -> None:
        # ref_id -> (last_score, last_report_time)
        self.__seen: dict[str, tuple[float, float]] = {}

    def observe(self, name: str, ref_id: str, value, now: float) -> str:
        """One line when this companion's approval just moved, else ""."""
        try:
            score = float(value)
        except (TypeError, ValueError):
            return ""
        if math.isnan(score) or math.isinf(score):
            return ""

        prior = self.__seen.get(ref_id)
        if prior is None:
            # Meeting someone is not them reacting to you. The report clock
            # starts fully expired, or the first real moment inside the
            # cooldown window of process start would be swallowed.
            self.__seen[ref_id] = (score, -math.inf)
            return ""

        last_score, last_report = prior
        delta = score - last_score
        if abs(delta) < MIN_STEP:
            return ""

        # The baseline always advances, reported or not - a change swallowed
        # by the cooldown must not fire minutes later, attached to nothing.
        if now - last_report < COOLDOWN_SECONDS:
            self.__seen[ref_id] = (score, last_report)
            return ""
        self.__seen[ref_id] = (score, now)

        strongly = "strongly " if abs(delta) >= STRONG_STEP else ""
        verb = "approved" if delta > 0 else "disapproved"
        line = f"{name} {strongly}{verb} of what the player just did."
        logger.info(f"Affinity moved for {name} ({delta:+.0f}): {line}")
        return line
