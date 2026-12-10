"""Facts about the game's own Papyrus that our scripts must not forget.

Actor.IsInPowerArmor() is not a native: Base/Actor.psc returns HasPerk(PowerArmorPerk), a perk a
magic effect can leave on an actor after a frame exit (a companion in ordinary clothes then reads as
"in power armour"). The player's own answer is trustworthy; for an NPC the worn gear is read
instead (InPowerArmourFrame). The v103 cup guard called it on an NPC and nobody noticed until the
game test, so the source is checked here: the call may only ever be made on playerRef.
"""
import pathlib
import re

PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"
CALL = re.compile(r"(\w+)\s*\.\s*IsInPowerArmor\s*\(")


def _code(line: str) -> str:
    return line.split(";", 1)[0]


def test_is_in_power_armor_is_only_asked_about_the_player():
    offenders = []
    for psc in sorted(PAPYRUS.glob("*.psc")):
        for n, line in enumerate(psc.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for m in CALL.finditer(_code(line)):
                if m.group(1).lower() != "playerref":
                    offenders.append(f"{psc.name}:{n}: {line.strip()}")
    assert not offenders, "IsInPowerArmor() on an NPC (it is HasPerk(PowerArmorPerk), stuck after a frame exit):\n" + "\n".join(offenders)
