import re
import threading
import pytest
from pathlib import Path
from src.generic_npc_registry import GenericNPCRegistry, ACCENT_POOL, _hash_pick, GUNNER_RANKS, RAIDER_NICKNAMES, BROTHERHOOD_RANKS, FEMALE_NAME_POOL, is_generic_name


class TestGenericNPCRegistry:
    def test_empty_lookup_returns_none(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        assert registry.lookup("13C4A4") is None

    def test_register_returns_identity(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01", "rand_m02"], "female": ["rand_f01", "rand_f02"]}
        identity = registry.register("13C4A4", gender=1, race="Human", original_name="Settler", voice_pool=voice_pool)
        assert identity.ref_id == "13C4A4"
        assert identity.assigned_name != "Settler"
        assert len(identity.assigned_name) > 0
        assert identity.gender == 1
        assert identity.race == "Human"
        assert identity.original_game_name == "Settler"

    def test_lookup_after_register(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        registered = registry.register("AABB01", gender=0, race="Human", original_name="Resident", voice_pool=voice_pool)
        looked_up = registry.lookup("AABB01")
        assert looked_up is not None
        assert looked_up.ref_id == registered.ref_id
        assert looked_up.assigned_name == registered.assigned_name
        assert looked_up.voice_model == registered.voice_model

    def test_persists_to_disk(self, tmp_path: Path):
        path = str(tmp_path / "registry.json")
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        registry1 = GenericNPCRegistry(path)
        registry1.register("PERSIST1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        # Create a new registry from the same file
        registry2 = GenericNPCRegistry(path)
        found = registry2.lookup("PERSIST1")
        assert found is not None
        assert found.assigned_name == registry1.lookup("PERSIST1").assigned_name

    def test_deterministic_names(self, tmp_path: Path):
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        reg1 = GenericNPCRegistry(str(tmp_path / "reg1.json"))
        reg2 = GenericNPCRegistry(str(tmp_path / "reg2.json"))
        id1 = reg1.register("DETERM1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        id2 = reg2.register("DETERM1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        assert id1.assigned_name == id2.assigned_name

    def test_unique_names(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01", "rand_m02", "rand_m03"], "female": ["rand_f01", "rand_f02", "rand_f03"]}
        names = set()
        for i in range(10):
            identity = registry.register(f"UNIQUE{i:04d}", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
            names.add(identity.assigned_name)
        assert len(names) == 10

    def test_gender_appropriate_voice(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {
            "male": ["rand_m01", "rand_m02", "rand_m03"],
            "female": ["rand_f01", "rand_f02", "rand_f03"],
        }
        female = registry.register("VOICE_F1", gender=1, race="Human", original_name="Settler", voice_pool=voice_pool)
        male = registry.register("VOICE_M1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        assert female.voice_model.startswith("rand_f")
        assert male.voice_model.startswith("rand_m")

    def test_bio_contains_name_and_race(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        identity = registry.register("BIO_TEST", gender=0, race="Ghoul", original_name="Settler", voice_pool=voice_pool)
        assert identity.assigned_name in identity.bio
        assert "ghoul" in identity.bio.lower()

    def test_generic_name_detection(self):
        from src.generic_npc_registry import GENERIC_NPC_NAMES
        assert "Settler" in GENERIC_NPC_NAMES
        assert "Resident" in GENERIC_NPC_NAMES
        assert "Provisioner" in GENERIC_NPC_NAMES
        assert "Piper" not in GENERIC_NPC_NAMES
        assert "Preston Garvey" not in GENERIC_NPC_NAMES
        assert "Nick Valentine" not in GENERIC_NPC_NAMES

    def test_corrupted_json_loads_empty(self, tmp_path: Path):
        """A corrupted registry file should not crash — load as empty and back up the bad file."""
        path = tmp_path / "registry.json"
        path.write_text("{this is not valid json!!!", encoding="utf-8")
        registry = GenericNPCRegistry(str(path))
        # Should load successfully with no entries (not crash with JSONDecodeError)
        assert registry.lookup("anything") is None

    def test_corrupted_json_backs_up_bad_file(self, tmp_path: Path):
        """When loading corrupted JSON, the bad file should be backed up before
        overwriting - under a UNIQUE name, so a second corruption event does
        not destroy the evidence of the first."""
        path = tmp_path / "registry.json"
        bad_content = "{this is not valid json!!!"
        path.write_text(bad_content, encoding="utf-8")
        GenericNPCRegistry(str(path))
        backups = list(tmp_path.glob("registry.json.corrupt*"))
        assert backups, "Corrupted file should be backed up"
        assert backups[0].read_text(encoding="utf-8") == bad_content

    def test_concurrent_register_preserves_all_entries(self, tmp_path: Path):
        """Concurrent register() calls must not lose entries due to race conditions."""
        path = str(tmp_path / "registry.json")
        registry = GenericNPCRegistry(path)
        voice_pool = {"male": ["rand_m01", "rand_m02", "rand_m03"], "female": ["rand_f01", "rand_f02", "rand_f03"]}
        n_threads = 10
        barrier = threading.Barrier(n_threads)
        errors = []

        def register_one(i):
            try:
                barrier.wait(timeout=5)
                registry.register(f"RACE{i:04d}", gender=i % 2, race="Human",
                                  original_name="Settler", voice_pool=voice_pool)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=register_one, args=(i,)) for i in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert not errors, f"Threads raised errors: {errors}"
        # All entries must survive — no overwrites
        for i in range(n_threads):
            assert registry.lookup(f"RACE{i:04d}") is not None, f"Entry RACE{i:04d} lost to race condition"
        # Verify persistence: reload from disk
        registry2 = GenericNPCRegistry(path)
        for i in range(n_threads):
            assert registry2.lookup(f"RACE{i:04d}") is not None, f"Entry RACE{i:04d} lost on disk"

    def test_non_generic_unknown_keeps_name(self, tmp_path: Path):
        """A non-generic NPC name (e.g. 'Custom Mod NPC') should NOT be renamed by the registry."""
        from src.generic_npc_registry import GENERIC_NPC_NAMES
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        # "Custom Mod NPC" is not in GENERIC_NPC_NAMES, so it should not be registered
        assert "Custom Mod NPC" not in GENERIC_NPC_NAMES
        # Calling register would assign a new name, but the caller should only call
        # register when the name IS generic. Verify the detection logic works:
        assert "Settler" in GENERIC_NPC_NAMES
        assert "Custom Mod NPC" not in GENERIC_NPC_NAMES
        # If we do register it (bug scenario), it still works — but the point is
        # the caller checks GENERIC_NPC_NAMES first
        identity = registry.register("MODDED1", gender=0, race="Human", original_name="Custom Mod NPC", voice_pool=voice_pool)
        assert identity.original_game_name == "Custom Mod NPC"

    def test_register_sets_voice_accent(self, tmp_path: Path):
        """register() must populate voice_accent from the accent pool."""
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        identity = registry.register("ACCENT_1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        assert identity.voice_accent in ACCENT_POOL

    def test_accent_is_deterministic(self, tmp_path: Path):
        """The same ref_id must always receive the same accent."""
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        reg1 = GenericNPCRegistry(str(tmp_path / "reg1.json"))
        reg2 = GenericNPCRegistry(str(tmp_path / "reg2.json"))
        id1 = reg1.register("DET_ACC1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        id2 = reg2.register("DET_ACC1", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
        assert id1.voice_accent == id2.voice_accent

    def test_accent_varies_across_npcs(self, tmp_path: Path):
        """Not all NPCs should receive the same accent — the pool must produce variety."""
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        accents = {
            registry.register(f"VAR{i:04d}", gender=0, race="Human", original_name="Settler", voice_pool=voice_pool).voice_accent
            for i in range(30)
        }
        # With 30 NPCs and a pool that is 80% empty string + 20% accented,
        # we expect at least the empty string and at least one non-empty accent.
        assert "" in accents
        assert any(a != "" for a in accents)

    def test_accent_bio_note_included_when_accented(self, tmp_path: Path):
        """When a non-empty accent is assigned the bio should include the accent note."""
        from src.generic_npc_registry import _ACCENT_BIO_NOTES
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        voice_pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        # Find a ref_id that gets a non-empty accent deterministically
        for i in range(200):
            ref_id = f"BIO_ACC{i:04d}"
            accent = ACCENT_POOL[_hash_pick(ref_id, "accent", ACCENT_POOL)]
            if accent:
                identity = registry.register(ref_id, gender=0, race="Human", original_name="Settler", voice_pool=voice_pool)
                # The notes carry {pronoun}/{possessive} so they agree with the
                # rest of the bio; gender=0 resolves them to He/his.
                expected = _ACCENT_BIO_NOTES[accent].format(pronoun="He", possessive="his")
                assert expected in identity.bio
                return
        pytest.skip("No ref_id produced a non-empty accent in 200 tries — pool may have changed")


class TestFactionNaming:
    """Generic NPCs outside the settler pool read wrong with a plain civilian
    name - a Gunner introducing herself with a settler-style first and last name
    says nothing about who she is, and the LLM has only the bio to go on. Name them by the convention
    their faction actually uses."""

    VOICES = {"male": ["rand_m01", "rand_m02"], "female": ["rand_f01", "rand_f02"]}

    def test_gunner_gets_a_rank(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        identity = registry.register("GUN001", gender=0, race="Human",
                                     original_name="Gunner", voice_pool=self.VOICES)
        assert any(identity.assigned_name.startswith(r + " ") for r in GUNNER_RANKS), (
            f"expected a Gunner rank, got {identity.assigned_name!r}"
        )

    def test_raider_gets_a_nickname(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        identity = registry.register("RAID001", gender=1, race="Human",
                                     original_name="Raider", voice_pool=self.VOICES)
        first = identity.assigned_name.split()[0]
        assert first in RAIDER_NICKNAMES, (
            f"expected a raider nickname, got {identity.assigned_name!r}"
        )

    def test_brotherhood_gets_a_rank(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        identity = registry.register("BOS001", gender=0, race="Human",
                                     original_name="Brotherhood Knight", voice_pool=self.VOICES)
        assert any(identity.assigned_name.startswith(r + " ") for r in BROTHERHOOD_RANKS), (
            f"expected a Brotherhood rank, got {identity.assigned_name!r}"
        )

    def test_synth_gets_a_designation(self, tmp_path: Path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        identity = registry.register("SYN001", gender=0, race="Human",
                                     original_name="Synth", voice_pool=self.VOICES)
        # Institute synths are designated, not named: a letter then digits.
        assert re.fullmatch(r"[A-Z]\d-\d\d", identity.assigned_name), (
            f"expected a synth designation like 'A1-23', got {identity.assigned_name!r}"
        )

    def test_settler_still_gets_a_plain_name(self, tmp_path: Path):
        """Regression guard: the faction dispatch must not disturb the default.

        Checks the SHAPE - a personal first name and surname - rather than
        membership of FEMALE_NAME_POOL. Names are now built by combining the two
        lists independently, so the fixed pairs no longer appear verbatim.
        """
        from src.generic_npc_registry import FEMALE_FIRST_NAMES, SURNAME_POOL
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        identity = registry.register("SET001", gender=1, race="Human",
                                     original_name="Settler", voice_pool=self.VOICES)
        given, surname = identity.assigned_name.split()
        assert given in FEMALE_FIRST_NAMES
        assert surname in SURNAME_POOL

    def test_faction_name_is_stable_for_the_same_ref(self, tmp_path: Path):
        """Names are derived from ref_id, so a re-register must not rename anyone."""
        a = GenericNPCRegistry(str(tmp_path / "a.json")).register(
            "GUN777", gender=0, race="Human", original_name="Gunner", voice_pool=self.VOICES)
        b = GenericNPCRegistry(str(tmp_path / "b.json")).register(
            "GUN777", gender=0, race="Human", original_name="Gunner", voice_pool=self.VOICES)
        assert a.assigned_name == b.assigned_name

    def test_faction_npcs_are_recognised_as_generic(self):
        """The caller gates on this before ever reaching the registry, so a
        faction NPC that is not recognised here never gets named at all."""
        for name in ["Gunner", "Gunner Conscript", "Raider", "Raider Scum",
                     "Synth", "Courser", "Brotherhood Knight"]:
            assert is_generic_name(name), f"{name!r} should be treated as generic"

    def test_named_characters_are_not_generic(self):
        for name in ["Piper", "Cait", "Curie", "Preston Garvey"]:
            assert not is_generic_name(name), f"{name!r} must not be renamed"

    def test_rank_in_the_game_name_is_kept(self, tmp_path: Path):
        """The game often states the rank - "Brotherhood Knight", "Gunner
        Sergeant". Assigning a random one contradicts what the player is told,
        so an explicit rank wins over the pool."""
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        knight = registry.register("BOS900", gender=0, race="Human",
                                   original_name="Brotherhood Knight", voice_pool=self.VOICES)
        assert knight.assigned_name.startswith("Knight "), knight.assigned_name

        sergeant = registry.register("GUN900", gender=0, race="Human",
                                     original_name="Gunner Sergeant", voice_pool=self.VOICES)
        assert sergeant.assigned_name.startswith("Sergeant "), sergeant.assigned_name


class TestNameCollisions:
    """466 registered NPCs drew on ~100 full names per gender, so 129 names were
    shared - "Felicia Bright" landed on six different settlers between February
    and August. Combining first names and surnames independently turns ~100
    options into thousands."""

    VOICES = {"male": ["rand_m01"], "female": ["rand_f01"]}

    def _names(self, tmp_path: Path, gender: int, count: int) -> list[str]:
        registry = GenericNPCRegistry(str(tmp_path / f"r{gender}.json"))
        return [registry.register(f"REF{gender}{i:05d}", gender=gender, race="Human",
                                  original_name="Settler",
                                  voice_pool=self.VOICES).assigned_name
                for i in range(count)]

    def test_five_hundred_settlers_are_all_distinct(self, tmp_path: Path):
        names = self._names(tmp_path, 1, 500)
        distinct = len(set(names))
        assert distinct == 500, f"{500 - distinct} duplicate name(s) - must be ALL distinct"

    def test_male_pool_is_also_wide(self, tmp_path: Path):
        names = self._names(tmp_path, 0, 500)
        assert len(set(names)) == 500, f"{500 - len(set(names))} duplicate name(s)"

    def test_names_are_still_two_words(self, tmp_path: Path):
        for n in self._names(tmp_path, 1, 20):
            assert len(n.split()) == 2, n

    def test_still_stable_for_the_same_ref(self, tmp_path: Path):
        a = GenericNPCRegistry(str(tmp_path / "a.json")).register(
            "STABLE1", gender=1, race="Human", original_name="Settler", voice_pool=self.VOICES)
        b = GenericNPCRegistry(str(tmp_path / "b.json")).register(
            "STABLE1", gender=1, race="Human", original_name="Settler", voice_pool=self.VOICES)
        assert a.assigned_name == b.assigned_name


class TestOneBadEntry:

    def test_the_others_are_kept(self, tmp_path: Path):
        import json
        path = tmp_path / "registry.json"
        first = GenericNPCRegistry(str(path))
        first.register("0000A1", 0, "HumanRace", "Settler", {"male": ["rand_m01"], "female": ["rand_f01"]})
        first.register("0000A2", 1, "HumanRace", "Settler", {"male": ["rand_m01"], "female": ["rand_f01"]})
        data = json.loads(path.read_text(encoding="utf-8"))
        data["0000A3"] = "not an entry"
        path.write_text(json.dumps(data), encoding="utf-8")
        again = GenericNPCRegistry(str(path))
        assert again.lookup("0000A1") is not None and again.lookup("0000A2") is not None
        assert list(tmp_path.glob("registry.json.bad-entries.*"))


class TestACaravanCarrierIsSomeone:
    """The caravans' carriers answered to nothing but "Caravan Carrier" ("What's your name?" - "I'm the Caravan
    Carrier") and had no profile, so a woman among them said she was not one. A role, like Caravan Guard: they get
    a name and a profile of their own."""

    def test_the_role_is_a_generic_name(self):
        from src.generic_npc_registry import is_generic_name
        assert is_generic_name("Caravan Carrier")
        assert is_generic_name("Caravan Guard")
        assert not is_generic_name("Lucas Miller")


class TestACarrierKeepsTheBrahminsName:
    """In this list the caravans' pack brahmin are people in power armour who kept the animals' names (Idiot, Spot,
    Ol' Girl). With no profile, one of them told the player she was not a woman. They keep the name - it is the
    caravan's joke - and get a profile like anyone else."""

    def test_the_names_are_known_but_are_not_roles(self):
        from src.generic_npc_registry import is_carrier_nickname, is_generic_name
        for name in ("Idiot", "Spot", "Ol' Girl"):
            assert is_carrier_nickname(name) and not is_generic_name(name)
        assert not is_carrier_nickname("Piper")

    def test_registered_under_the_nickname_with_a_profile_that_explains_it(self, tmp_path):
        from src.generic_npc_registry import GenericNPCRegistry
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        pool = {"male": ["rand_m01"], "female": ["rand_f01"]}
        identity = registry.register("130B82", gender=1, race="Human", original_name="Idiot", voice_pool=pool,
                                     keep_name=True)
        assert identity.assigned_name == "Idiot"
        assert "Idiot" in identity.bio and "brahmin" in identity.bio.lower()
        assert registry.lookup("130B82").assigned_name == "Idiot"
