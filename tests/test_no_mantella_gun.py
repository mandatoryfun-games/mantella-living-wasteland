"""No Mantella Gun out of the vault: conversations start by speaking (open mic) and looking at someone, and in VR
the tutorial never even mentions the gun. It was one more item in the player's inventory doing nothing.

These read the script: Papyrus has no harness here, and the compiled build is checked by
tools/mantella_scripts/build.py.
"""
import re
from pathlib import Path

PAPYRUS = Path(__file__).resolve().parents[1] / "papyrus"


def _give_items():
    source = (PAPYRUS / "MantellaListenerScript.psc").read_text(encoding="utf-8", errors="replace")
    body = source[source.index("Function TryToGiveItems()"):]
    return body[:body.index("EndFunction")]


def test_the_vault_exit_gives_no_gun():
    code = "\n".join(line.split(";")[0] for line in _give_items().splitlines())
    assert "MantellaGun" not in code


def test_the_settings_holotape_and_the_talk_perk_still_come():
    code = _give_items()
    assert re.search(r"PlayerRef\.AddItem\(MantellaSettingsHolotape, 1, false\)", code)
    assert "PlayerRef.AddPerk(repository.ActivatePerk" in code
    assert "itemsGiven=true" in code


def test_no_tutorial_out_of_the_vault():
    """The tutorial told a VR player to grip people and use the holotape's keys: out of date with the open mic.
    Leaving the vault asks nothing and turns every tutorial box off (the answer "No" gave)."""
    code = "\n".join(line.split(";")[0] for line in _give_items().splitlines())
    assert "showAndResolveTutorialMessage()" not in code
    assert "doTutorialIntro()" not in code
    assert "repository.TriggerTutorialVariables(false)" in code
