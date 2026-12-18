"""Choose which in-game events reach the prompt when there are too many.

Only the last few events are sent (five by default), which in a firefight
means the interesting ones lose their place to whatever happened most
recently. Measured across a whole session: kills were reported by the game,
sat in the queue while the player finished shooting, and were pushed out by
routine notices before anyone spoke - so no companion ever remarked on one.

Recency is a poor proxy for interest. A death is worth mentioning minutes
later; being overencumbered is not worth mentioning at all. So notable
events claim the budget first, and the remainder goes to the newest of the
rest. What survives is emitted in the order it happened - an NPC should
hear the fight in sequence, not sorted by importance.
"""
import re

import src.utils as utils

logger = utils.get_logger()

# Ranked worst-to-best. The budget is filled from the top down, so the
# dullest events are the ones that get dumped - being overencumbered should
# never cost you a death report.
_RANKS: list[tuple[int, re.Pattern]] = [
    # 4 - someone died. Worth saying minutes later.
    (4, re.compile(r"\bkilled\b|\bis dead\b|\bdied\b|\bhas fallen\b", re.I)),
    # 3 - a fight is happening, or someone is hurt.
    (3, re.compile(r"\bin combat\b|\bis attacking\b|\bis fighting\b|\bhit \b"
                   r"|\bdamaged\b|\bcrippled\b|severely irradiated", re.I)),
    # 2 - the cast or the place changed, or a companion just reacted to
    # the player; NPCs notice these.
    (2, re.compile(r"has joined the conversation|has left the conversation"
                   r"|location is now|has taken off|has landed|has set down|^walked past|^went inside|^stepped back outside"
                   r"|speaks first|let out a loud|was sick on the ground|slumped down on the ground|came round"
                   r"|approved of what the player"
                   # (scripts v178, src/game_facts.py) a trade, a theft, a find, a new place, a bad fall
                   r"|(?:^|: )The player (?:bought|sold) |picked someone's pocket|stole something|took an unusual"
                   r"|picked up (?:a|an) |found a place they had not been|(?:^|: )The player cleared out|took a nasty fall", re.I)),
    # 1 - ordinary business worth a passing mention.
    (1, re.compile(r"\bequipped\b|\bused their\b|\bslept\b|\bsat down\b"
                   r"|(?:^|: )The player fitted |picked a lock|hacked a terminal|(?:^|: )The player waited about", re.I)),
]
# 0 - chores nobody comments on: encumbrance, furniture, tidying up.
DEFAULT_RANK = 0


# What an UNPROMPTED line may be about. With the player quiet, the idle
# turn was handed every combat notice and fetch chore and narrated them
# all. A death, a change of cast or place - those are reasons
# to speak up. The rest is not.
_UNPROMPTED_REASONS = re.compile(
    r"\bkilled\b|\bis dead\b|\bdied\b|\bhas fallen\b"
    r"|has joined the conversation|has left the conversation"
    r"|location is now|has taken off|has landed|has set down|^walked past|^went inside|^stepped back outside"
    r"|speaks first|let out a loud|was sick on the ground|slumped down on the ground|came round", re.I)


def worth_an_unprompted_line(event: str) -> bool:
    """Whether an event is reason enough for an NPC to speak unasked."""
    return bool(_UNPROMPTED_REASONS.search(event or ""))


def rank_of(event: str) -> int:
    """How much an event deserves its place in the prompt."""
    for score, pattern in _RANKS:
        if pattern.search(event or ""):
            return score
    return DEFAULT_RANK


def select_events(events, limit: int) -> list[str]:
    """The `limit` most worthwhile events, in the order they occurred."""
    events = [e for e in (events or []) if e]
    if limit <= 0:
        return []
    if len(events) <= limit:
        return events

    # Best rank first; recency breaks ties, so of two equally dull events the
    # newer one survives.
    order = sorted(range(len(events)),
                   key=lambda i: (rank_of(events[i]), i), reverse=True)
    chosen = set(order[:limit])
    logger.debug(f"Event budget: kept {len(chosen)} of {len(events)}, "
                 f"dropped ranks {sorted(rank_of(events[i]) for i in range(len(events)) if i not in chosen)}")
    return [e for i, e in enumerate(events) if i in chosen]
