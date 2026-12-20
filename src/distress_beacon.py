"""The distress beacon: SKK Settlement Attack System's attacks, told to whoever is in
the conversation.

SKK runs an attack in three steps (its own messages: "You hear that X may soon be
attacked." / "X is under attack." / "X is safe."). Mantella's game script reads
SKK's state by name on every request (scripts v84, SKKAttackState) and sends it as
the custom context value "mantella_skk_attack":
    ""                                     no attack (or SKK not installed)
    "warning|<settlement>"
    "attack|<settlement>|<names>|<alive>"  up to four attacker names, comma separated
A missing value (scripts before v84) changes nothing.

One line per step change, per conversation. A conversation that starts in the middle
of an attack hears where it stands; one that starts after it hears nothing.
"""
import re

KEY = "mantella_skk_attack"

# Attacker display names -> the group they belong to. Leveled names vary
# ("Raider Psycho", "Gunner Conscript", "Super Mutant Brute"); the first match wins.
_GROUPS = (
    ("super mutant", "super mutants"), ("mutant", "super mutants"), ("behemoth", "super mutants"),
    ("deathclaw", "deathclaws"), ("feral", "feral ghouls"), ("ghoul", "ghouls"),
    ("synth", "synths"), ("courser", "synths"), ("gunner", "Gunners"), ("raider", "raiders"),
    ("triggerm", "Triggermen"), ("atom", "Children of Atom"), ("disciple", "Disciples"),
    ("operator", "Operators"), ("pack", "the Pack"), ("rust devil", "Rust Devils"),
    ("vertibird", "a vertibird"), ("paladin", "the Brotherhood"), ("knight", "the Brotherhood"),
    ("brotherhood", "the Brotherhood"), ("scribe", "the Brotherhood"), ("minutem", "Minutemen"),
    ("railroad", "the Railroad"), ("agent", "the Railroad"),
)


def parse(raw) -> tuple[str, str, list[str], int] | None:
    """(step, settlement, attacker names, alive) - step "" = no attack. None = not sent."""
    if raw is None:
        return None
    parts = str(raw).split("|")
    step = parts[0].strip().lower()
    if step not in ("warning", "attack"):
        return ("", "", [], 0)
    place = parts[1].strip() if len(parts) > 1 else ""
    names = [n.strip() for n in parts[2].split(",") if n.strip()] if len(parts) > 2 else []
    try:
        alive = int(parts[3]) if len(parts) > 3 else len(names)
    except ValueError:
        alive = len(names)
    return (step, place, names, alive)


def who(names: list[str]) -> str:
    """'raiders', 'Gunners and a vertibird' - the groups the attackers' names belong to."""
    groups = []
    for name in names:
        low = name.lower()
        group = next((g for key, g in _GROUPS if key in low), "")
        if not group:
            group = re.sub(r"\s+", " ", name).strip()
            group = group + "s" if group and not group.endswith("s") else group
        if group and group not in groups:
            groups.append(group)
    if not groups:
        return "hostiles"
    return groups[0] if len(groups) == 1 else ", ".join(groups[:-1]) + " and " + groups[-1]


def _count(alive: int) -> str:
    if alive <= 0:
        return ""
    if alive == 1:
        return " - just one left standing"
    words = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight",
             9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}
    return f" - about {words.get(alive, str(alive))} of them"


def warning_line(place: str) -> str:
    where = place or "one of the player's settlements"
    return (f"Distress beacon from {where}: the settlers report hostiles closing in. "
            f"An attack on the settlement is coming soon.")


def attack_line(place: str, names: list[str], alive: int) -> str:
    where = place or "one of the player's settlements"
    return f"Distress beacon from {where}: the settlement is under attack right now by {who(names)}{_count(alive)}."


def clear_line(place: str) -> str:
    where = place or "the settlement"
    return f"{where} calls the all-clear on the distress beacon: the attack is over."


class DistressBeacon:
    """What the current conversation has already been told about SKK's attack."""

    def __init__(self) -> None:
        self._conversation = None
        self._step, self._place = "", ""

    def observe(self, raw, conversation) -> str:
        """The line for this request, or "" - one per change of step, per conversation."""
        state = parse(raw)
        if state is None:
            return ""
        step, place, names, alive = state
        if conversation is not self._conversation:
            # a new conversation: it has heard nothing yet - an attack in progress is news
            self._conversation, self._step, self._place = conversation, "", ""
        before_step, before_place = self._step, self._place
        self._step, self._place = step, (place or before_place)
        if step == before_step and (place == before_place or not place):
            return ""
        if step == "warning":
            return warning_line(place)
        if step == "attack":
            return attack_line(place, names, alive)
        return clear_line(before_place) if before_step else ""
