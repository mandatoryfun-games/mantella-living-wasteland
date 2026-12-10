"""Faction NPCs were getting settler bios, which contradicted their own names.

Observed after adding faction naming: "Major Thorne ... spends most days
scavenging for supplies. Was rescued by Minutemen and decided to stay" - a Gunner
officer with a Minutemen rescue story. A raider who tans hides. A synth who used
to be a farmer. The name said one thing and the bio said another.

Occupation and backstory now follow the faction, falling back to the settler
pools when there is none.
"""
import pytest
from pathlib import Path

from src.generic_npc_registry import (
    GenericNPCRegistry, OCCUPATIONS, BACKSTORY_FRAGMENTS, is_generic_name, faction_of,
)

VOICES = {"male": ["rand_m01", "rand_m02"], "female": ["rand_f01", "rand_f02"]}


def _bio(tmp_path: Path, ref: str, game_name: str, gender: int = 0) -> str:
    registry = GenericNPCRegistry(str(tmp_path / f"{ref}.json"))
    return registry.register(ref, gender=gender, race="Human",
                             original_name=game_name, voice_pool=VOICES).bio


class TestPilotIsRecognised:
    def test_pilot_is_generic(self):
        for name in ["My Pilot", "Pilot", "Vertibird Pilot"]:
            assert is_generic_name(name), f"{name!r} should reach the registry"

    def test_pilot_has_its_own_faction(self):
        assert faction_of("My Pilot") == "pilot"

    def test_pilot_name_is_role_prefixed(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "r.json"))
        got = registry.register("PIL001", gender=0, race="Human",
                                original_name="My Pilot", voice_pool=VOICES).assigned_name
        assert got.startswith("Pilot "), got


class TestFactionBios:
    """A bio must not contradict the name it is attached to."""

    FARMING = ("tending crops", "caring for the brahmin", "cooking meals for the settlement")

    def test_pilot_bio_uses_the_pilot_pools(self, tmp_path: Path):
        """Asserting against the pools beats guessing keywords: the first version
        of this looked for fly|bird|rotor and rejected a perfectly good bio about
        studying approaches and a flight that ended badly."""
        from src.generic_npc_registry import FACTION_OCCUPATIONS, FACTION_BACKSTORIES
        bio = _bio(tmp_path, "PIL900", "My Pilot")
        assert any(o in bio for o in FACTION_OCCUPATIONS["pilot"]), bio
        assert any(b in bio for b in FACTION_BACKSTORIES["pilot"]), bio

    def test_gunner_bio_is_not_agricultural(self, tmp_path: Path):
        bio = _bio(tmp_path, "GUN900", "Gunner")
        assert not any(f in bio for f in self.FARMING), bio

    def test_raider_bio_is_not_agricultural(self, tmp_path: Path):
        bio = _bio(tmp_path, "RAI900", "Raider", gender=1)
        assert not any(f in bio for f in self.FARMING), bio

    def test_synth_bio_is_not_a_former_farmer(self, tmp_path: Path):
        bio = _bio(tmp_path, "SYN900", "Synth")
        assert "farmer before the crops failed" not in bio, bio

    def test_settler_bio_still_uses_the_settler_pools(self, tmp_path: Path):
        bio = _bio(tmp_path, "SET900", "Settler", gender=1)
        assert any(o in bio for o in OCCUPATIONS), bio
        assert any(b in bio for b in BACKSTORY_FRAGMENTS), bio

    def test_bio_is_stable_for_the_same_ref(self, tmp_path: Path):
        a = _bio(tmp_path, "GUN777", "Gunner")
        b = _bio(tmp_path, "GUN777", "Gunner")
        assert a == b
