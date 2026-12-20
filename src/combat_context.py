"""Name the enemy the player is fighting, so companions can react to it.

Companions were told only that combat was happening, never what it was
against: an enemy is named just when one lands a hit on the player, and the
hit spam-blocker silences that after two. Over one session that produced
378 weapon events and no enemy names at all, so a pilot in a fight with
gulpers had nothing to work from and guessed from the player's speech.

Papyrus already reads playerRef.GetCombatTarget() for death reporting, so
the name costs nothing extra. The rules below exist to stop it becoming the
running commentary that combat events tend to turn into: a target is named
once, a NEW target is named immediately, and a long fight against the same
thing is repeated only occasionally.
"""
import threading

import src.utils as utils

logger = utils.get_logger()

# A drawn-out fight should mention the enemy again eventually - the
# conversation moves on - but not every poll.
COMBAT_TARGET_COOLDOWN = 90.0

# Names that identify nothing. "None" is what Papyrus sends for an actor it
# could not resolve; the others are template leftovers.
_USELESS_NAMES = {"", "none", "actor", "npc", "creature", "unknown"}

# key -> (name last reported, when)
_last_reported: dict[str, tuple[str, float]] = {}
# Written from HTTP handler threads, same as the event cooldown table.
_lock = threading.Lock()


def combat_event(target_name: str | None, now: float, key: str = "player",
                 friends=None) -> str:
    """One line naming the current enemy, or "" when there is nothing new.

    `friends` are the people standing with the player - anyone in the
    conversation. GetCombatTarget() resolves to a companion readily enough,
    even one riding in the player's own vertibird. The prompt then said "The
    player is fighting <companion>.", and both the companion and the pilot
    accused the player of attacking them.
    Nothing else in the event stream said any such thing.

    Dropped rather than reported, and WITHOUT spending the cooldown, so the
    real enemy that follows is still announced.
    """
    name = (target_name or "").strip()
    if name.lower() in _USELESS_NAMES:
        return ""
    if friends:
        folded = name.lower()
        for friend in friends:
            if friend and str(friend).strip().lower() == folded:
                logger.debug(f"Combat target '{name}' is in the conversation - "
                             f"not reporting the player as fighting a friend")
                return ""

    with _lock:
        previous = _last_reported.get(key)
        if previous:
            last_name, last_time = previous
            same_enemy = last_name.lower() == name.lower()
            if same_enemy and (now - last_time) < COMBAT_TARGET_COOLDOWN:
                return ""
        _last_reported[key] = (name, now)
    logger.log(23, f"Combat target reported: {name}")
    return f"The player is fighting {_with_article(name)}."


# Words that make a name a KIND of thing rather than somebody.
#
# The vocabulary is the ONLY test. Two earlier rules both failed on real
# names: "capitalised and multi-word means a person" made it "The player is
# fighting Feral Ghoul", and "one word means a species" made it "fighting a
# Kellogg" - and the same for every one-word companion name. Every named character in the
# game is one word as often as not.
#
# So words that double as names are deliberately absent: hunter (a Far
# Harbor NPC), operator, child, atom, pack and zealot all name people -
# Grand Zealot Richter, Operator Lizzie, Child of Atom.
_CREATURE_WORDS = frozenset({
    "ghoul", "ghouls", "mutant", "mutants", "supermutant", "behemoth",
    "mirelurk", "mirelurks", "raider", "raiders", "gunner", "gunners",
    "synth", "synths", "coser", "courser", "deathclaw", "deathclaws",
    "radroach", "roach", "molerat", "bloatfly", "bloodbug", "stingwing",
    "gulper", "gulpers", "angler", "anglers", "hermit", "crab", "cricket",
    "yao", "guai", "brahmin", "radstag", "wolf", "wolves", "bear", "dog",
    "dogs", "mongrel", "rat", "rats", "ant", "ants", "fly", "flies",
    "protectron", "assaultron", "sentry", "bot", "bots", "robot", "turret",
    "eyebot", "securitron", "robobrain", "handy", "gutsy", "devil",
    "trapper", "trappers", "scavver", "scum", "waster", "wastelander",
    "settler", "dweller", "crawler", "swarm", "queen", "stalker", "brute",
    "warlord", "devourer", "conscript", "hollow", "glowing", "feral",
    "rabid", "legendary", "putrid", "charred", "rust", "cave",
})


def _with_article(name: str) -> str:
    """"a Gulper", "an Assaultron" - but a person's name gets no article."""
    if not name:
        return name
    words = [w.strip(".,!?").lower() for w in name.split()]
    if not any(w in _CREATURE_WORDS for w in words):
        return name                      # a named individual, not a species
    return ("an " if name[:1].lower() in "aeiou" else "a ") + name


def reset() -> None:
    """Forget what has been reported - for tests and new conversations."""
    with _lock:
        _last_reported.clear()
