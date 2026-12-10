"""Where a settler actually is: at their work, at home, or neither.

A job assignment says nothing about standing at it. A bartender who walks away is
still in the same settlement, so the location never changes and they carry on as
though behind the bar. Beds are assigned through the same mechanism, so "at home"
comes free - and the awkward case is a bed built beside the shop, which puts both
in range at once.

Wire format (per actor, empty when nothing is assigned):

    post:<name>|post_dist:<units>[|home:<name>|home_dist:<units>]

Distances are game units and are only ever compared, never spoken - an NPC
quoting a number in engine units is worse than saying nothing.
"""
from __future__ import annotations

# ~5 m. Close enough to be working it or sleeping in it, rather than merely passing.
AT_RANGE = 400.0
# Within this of each other, work and home are effectively the same spot and saying
# "away from your bed" while standing at the bar beside it would be nonsense.
SAME_SPOT = 600.0


def _parse(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split("|"):
        if ":" in part:
            k, _, v = part.partition(":")
            out[k.strip().lower()] = v.strip()
    return out


def _dist(fields: dict[str, str], key: str) -> float | None:
    try:
        return float(fields[key])
    except (KeyError, TypeError, ValueError):
        return None


def describe_post(name: str, raw: str | None) -> str:
    """One line about where this NPC is in relation to their work and bed."""
    if not raw:
        return ""
    f = _parse(raw)
    post, home = f.get("post") or "", f.get("home") or ""
    pd, hd = _dist(f, "post_dist"), _dist(f, "home_dist")
    if pd is None and hd is None:
        return ""

    # Occupying the station is not the same as standing beside it. A shopkeeper in
    # the shop furniture is serving; one who has wandered a few steps is merely
    # near it, and saying they are serving is what made the bartender wrong.
    using = f.get("using") in ("1", "true", "yes")
    at_post = pd is not None and pd <= AT_RANGE
    at_home = hd is not None and hd <= AT_RANGE
    near_post = at_post and "using" in f and not using
    where_post = f"their {post}" if post else "their post"
    # Assigned, not merely nearest. Papyrus used to fill `home` from the
    # closest bed in range whoever it belonged to, so a settler stood beside
    # somebody else's bunk was told it was theirs. The flag says the game's
    # own assignment record backs it up.
    owns_it = f.get("home_owned") in ("1", "true", "yes")
    if home:
        where_home = f"their own {home}" if owns_it else f"the {home}"
    else:
        where_home = "their own bed" if owns_it else "a bed"

    if at_post and at_home and not near_post:
        # Both in range: name the nearer, and say so, rather than claiming they are
        # in two places.
        nearer, other = ((where_post, where_home) if pd <= hd else (where_home, where_post))
        return (f"{name} is at {nearer} right now - {other} is right beside it, "
                f"so they are both at work and at home here.")
    if near_post:
        return (f"{name} is near {where_post} but not actually working it right now "
                f"- they have stepped away from it.")
    if at_post:
        return f"{name} is at {where_post} right now, working."
    if at_home:
        return f"{name} is at home by {where_home} right now, off duty."
    parts = []
    if pd is not None:
        parts.append(f"away from {where_post}")
    if hd is not None:
        parts.append(f"away from {where_home}")
    return f"{name} is " + " and ".join(parts) + " at the moment - not working."


JOB_KEY = "mantella_actor_job"


def job_that_keeps(character) -> str:
    """The job that keeps this one from coming along with the player, or "" when nothing does.

    Anyone with a job - a companion left at a settlement and given one there as much as a settler: a casual
    "follow me" made one the companion again and took her off the clinic she ran. Only one already following
    is not held (told to wait and to follow again, or taken along before)."""
    try:
        job = str(character.get_custom_character_value(JOB_KEY) or "").strip()
    except Exception:
        return ""
    if not job or getattr(character, "is_teammate", False):
        return ""
    return job


def stays_at_work_event(who: str, job: str) -> str:
    """What the conversation is told when the player asked someone with a job to come along."""
    return (f"{who} works here as a {job} and does not leave that to follow the player: no order has gone to "
            f"the game and {who} stays. {who} says so in their own words - they have to be at work - and does "
            f"not write [follow].")


def stayed_at_work_note(who: str, job: str) -> str:
    """What the conversation is told when they said they would come and the game was never asked."""
    return (f"{who} did not go along with the player after all: {who} works here as a {job} and has to be at "
            f"work. No order went to the game; {who} is still where they were.")


def stays_at_work_rule(names: list[str]) -> str:
    """The prompt's line for those a job keeps, in place of the way to come along."""
    who = ", ".join(names)
    return (f"{who}: you have work here and do not come along with the player. Asked to, you say in your own "
            f"words that you have to be at work, and you never write [follow].")
