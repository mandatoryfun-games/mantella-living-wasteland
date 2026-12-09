"""A settler is never given a named character's name.

A settler was registered as "Deacon Nye" while the real Deacon stood beside the player: the conversation had both
"Deacon" and "Deacon Nye" in it, the player's "Deacon" could mean either, and the settler's lines read as Deacon's.
The name pools hold first names that belong to companions and other named people (Deacon, Preston, Ada, Nora,
Daisy, Virgil...). A new settler's first name and surname are never one of a named character's names. Settlers
already registered keep theirs: nobody the player knows is renamed.
"""
import csv
from pathlib import Path

import pytest

from src.generic_npc_registry import GenericNPCRegistry

CSV_FILE = Path(__file__).resolve().parents[1] / "data" / "Fallout4" / "fallout4_characters.csv"
POOL = {"male": ["rand_m1"], "female": ["rand_f1"]}


def _named() -> tuple[set[str], set[str]]:
    firsts, words = set(), set()
    with CSV_FILE.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = (row.get("name") or "").strip()
            if name:
                firsts.add(name.split()[0].lower())
                words.update(w.lower() for w in name.split())
    return firsts, words


@pytest.fixture
def registry(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "registry.json"))


@pytest.mark.parametrize("gender", [0, 1])
def test_no_new_settler_shares_a_name_with_a_named_character(registry, gender):
    firsts, words = _named()
    clashes = []
    for i in range(600):
        name = registry.register(f"{0x100000 + i:06X}", gender, "HumanRace", "Settler", POOL).assigned_name
        given, surname = name.split()[0].lower(), name.split()[-1].lower()
        if given in firsts or surname in words:
            clashes.append(name)
    assert not clashes, clashes[:10]


def test_deacon_preston_and_nora_are_never_handed_out(registry):
    names = [registry.register(f"{0x200000 + i:06X}", i % 2, "HumanRace", "Settler", POOL).assigned_name
             for i in range(1500)]
    assert not [n for n in names if n.split()[0] in ("Deacon", "Preston", "Nora", "Ada", "Virgil")]


def test_a_settler_already_registered_keeps_their_name(tmp_path):
    path = tmp_path / "registry.json"
    first = GenericNPCRegistry(str(path))
    entry = first.register("0011B9", 0, "HumanRace", "Settler", POOL)
    entry.assigned_name = "Deacon Nye"
    first.save()
    again = GenericNPCRegistry(str(path))
    assert again.lookup("0011B9").assigned_name == "Deacon Nye"
