"""Children are children: first name, a child's voice, a child's bio.

HumanChild settlers came out as "<name> is a humanchild wastelander...
survived alone in the ruins for years", in an old woman's voice. Also: two
neighbours shared one voice while other voices sat unused - voices are
handed out least-used first.
"""
from src.generic_npc_registry import (GenericNPCRegistry, is_child_race)

POOL = {"male": ["rand_m01", "rand_m02", "rand_m03"], "female": ["rand_f01", "rand_f02", "rand_f03"],
        "male_child": ["malechild"], "female_child": ["femalechild"]}


def _registry(tmp_path):
    return GenericNPCRegistry(str(tmp_path / "registry.json"))


class TestChildIdentity:

    def test_race_detection(self):
        assert is_child_race("HumanChild")
        assert is_child_race("HumanChildRace")
        assert not is_child_race("Human")
        assert not is_child_race(None)

    def test_a_child_gets_first_name_child_voice_and_child_bio(self, tmp_path):
        reg = _registry(tmp_path)
        kid = reg.register("1E81D7", 1, "HumanChild", "Settler", POOL)
        assert " " not in kid.assigned_name
        assert kid.voice_model == "femalechild"
        assert " is a child of about " in kid.bio
        assert "wastelander" not in kid.bio
        assert "tanning" not in kid.bio
        assert "talks like a kid" in kid.bio

    def test_no_child_voice_means_no_voice_rather_than_an_adults(self, tmp_path):
        reg = _registry(tmp_path)
        kid = reg.register("1E81D8", 0, "HumanChild", "Settler", {"male": ["rand_m06"], "female": []})
        assert kid.voice_model == ""

    def test_an_adult_is_unchanged(self, tmp_path):
        reg = _registry(tmp_path)
        adult = reg.register("1E81D6", 0, "Human", "Settler", POOL)
        assert " " in adult.assigned_name
        assert adult.voice_model.startswith("rand_m")
        assert " is a human wastelander" in adult.bio


class TestRepairOfExistingChildren:

    def test_the_first_name_they_already_answer_to_is_kept(self, tmp_path):
        # Re-rolling from the hash renamed "Pat Sloan" to "Davis": his adult
        # name was drawn when first names and surnames were still fixed pairs.
        reg = _registry(tmp_path)
        kid = reg.register("09B1B8", 0, "Human", "Settler", POOL)
        kid.assigned_name = "Pat Sloan"
        kid.race = "HumanChild"
        reg.save()
        reg.repair_child("09B1B8", POOL)
        assert reg.lookup("09B1B8").assigned_name == "Pat"

    def test_a_taken_first_name_is_re_rolled(self, tmp_path):
        reg = _registry(tmp_path)
        other = reg.register("000009", 0, "Human", "Settler", POOL)
        other.assigned_name = "Pat"
        kid = reg.register("09B1B8", 0, "Human", "Settler", POOL)
        kid.assigned_name = "Pat Sloan"
        kid.race = "HumanChild"
        reg.save()
        reg.repair_child("09B1B8", POOL)
        name = reg.lookup("09B1B8").assigned_name
        assert name != "Pat" and " " not in name

    def test_a_rank_or_title_is_not_kept_as_a_first_name(self, tmp_path):
        from src.generic_npc_registry import PILOT_PREFIX
        reg = _registry(tmp_path)
        kid = reg.register("000010", 0, "Human", "Settler", POOL)
        kid.assigned_name = f"{PILOT_PREFIX} Kessler"
        kid.race = "HumanChild"
        reg.save()
        reg.repair_child("000010", POOL)
        assert reg.lookup("000010").assigned_name != PILOT_PREFIX

    def test_an_adult_identity_on_a_child_is_rewritten_once(self, tmp_path):
        reg = _registry(tmp_path)
        # Registered before the registry knew about children.
        kid = reg.register("1E81D7", 1, "Human", "Settler", POOL)
        kid.race = "HumanChild"
        reg.save()
        assert reg.repair_child("1E81D7", POOL) is True
        again = reg.lookup("1E81D7")
        assert " " not in again.assigned_name
        assert again.voice_model == "femalechild"
        assert " is a child of about " in again.bio
        assert reg.repair_child("1E81D7", POOL) is False
        # Persisted.
        assert _registry(tmp_path).lookup("1E81D7").bio == again.bio

    def test_adults_are_never_touched(self, tmp_path):
        reg = _registry(tmp_path)
        reg.register("1E81D6", 0, "Human", "Settler", POOL)
        assert reg.repair_child("1E81D6", POOL) is False


class TestVoicesSpread:

    def test_least_used_voice_first(self, tmp_path):
        reg = _registry(tmp_path)
        voices = [reg.register(f"{i:06X}", 1, "Human", "Settler", POOL).voice_model for i in range(6)]
        # Six settlers over three voices: each voice exactly twice.
        assert sorted(voices.count(v) for v in POOL["female"]) == [2, 2, 2]

    def test_stable_for_a_given_registry(self, tmp_path):
        reg = _registry(tmp_path)
        first = reg.register("AAAAAA", 0, "Human", "Settler", POOL).voice_model
        assert reg._assign_voice("AAAAAA", 0, POOL, "Human") == first


class TestThePoolCarriesChildVoices:

    def test_build_voice_pool(self):
        from src.games.fallout4 import Fallout4
        pool = Fallout4.build_voice_pool(["rand_m01", "rand_f01", "malechild", "femalechild", "npcfcait"])
        assert pool["male_child"] == ["malechild"]
        assert pool["female_child"] == ["femalechild"]
        assert pool["male"] == ["rand_m01"] and pool["female"] == ["rand_f01"]

    def test_named_child_voice_types_count_children_of_atom_do_not(self):
        # "childrenofatom*" are adult cultists whose name merely contains the
        # word child; NPCFJuliaThompsonChild is an actual child.
        from src.games.fallout4 import Fallout4
        pool = Fallout4.build_voice_pool([
            "rand_m01", "rand_f01", "malechild", "femalechild",
            "npcfjuliathompsonchild", "childrenofatomfemale01",
            "childrenofatommale01", "childrenofatommale02"])
        assert pool["female_child"] == ["femalechild", "npcfjuliathompsonchild"]
        assert pool["male_child"] == ["malechild"]
        children = set(pool["male_child"]) | set(pool["female_child"])
        assert not children & set(pool["male"] + pool["female"])
        # the cultists are adults - settler voices like any other
        assert "childrenofatomfemale01" in pool["female"]
        assert {"childrenofatommale01", "childrenofatommale02"} <= set(pool["male"])

    def test_a_pool_with_no_rand_voices_still_keeps_children_out_of_the_adult_pools(self):
        from src.games.fallout4 import Fallout4
        pool = Fallout4.build_voice_pool(["npcfcait", "npcmnick", "malechild", "femalechild"])
        assert pool["male"] == ["npcfcait", "npcmnick"] == pool["female"]
        assert pool["male_child"] == ["malechild"] and pool["female_child"] == ["femalechild"]

    def test_two_girls_get_the_two_different_child_voices(self, tmp_path):
        reg = _registry(tmp_path)
        pool = dict(POOL, female_child=["femalechild", "npcfjuliathompsonchild"])
        a = reg.register("000001", 1, "HumanChild", "Settler", pool)
        b = reg.register("000002", 1, "HumanChild", "Settler", pool)
        assert {a.voice_model, b.voice_model} == {"femalechild", "npcfjuliathompsonchild"}


class TestTheSweep:

    def test_every_child_is_repaired_not_only_the_ones_met_again(self, tmp_path):
        reg = _registry(tmp_path)
        # Registered before the registry knew about children, in settlements
        # the player may never return to.
        for ref in ("09B1B8", "1E81D7", "1E81D8"):
            reg.register(ref, 1, "Human", "Settler", POOL)
            reg.lookup(ref).race = "HumanChild"
        reg.register("1E81D6", 0, "Human", "Settler", POOL)   # an adult
        reg.save()
        assert reg.repair_children(POOL) == 3
        for ref in ("09B1B8", "1E81D7", "1E81D8"):
            entry = reg.lookup(ref)
            assert " " not in entry.assigned_name
            assert entry.voice_model == "femalechild"
            assert " is a child of about " in entry.bio
        assert " " in reg.lookup("1E81D6").assigned_name
        # Idempotent.
        assert reg.repair_children(POOL) == 0

    def test_the_game_runs_the_sweep_when_the_pool_is_built(self, default_config, monkeypatch):
        # OmniVoice path: the pool comes from the manifest and keeps its child voices,
        # and a child registered with an adult voice is repaired as it is built
        from src.config.definitions.tts_definitions import TTSEnum
        from src.games.fallout4 import Fallout4
        from src.tts.omnivoice import Omnivoice
        default_config.tts_service = TTSEnum.OMNIVOICE
        monkeypatch.setattr(Omnivoice, "_load_manifest",
                            staticmethod(lambda: {"rand_f01", "rand_m01", "femalechild", "malechild"}))
        game = Fallout4(default_config)
        reg = game._generic_npc_registry
        reg.register("0C0001", 1, "Human", "Settler", {"male": ["rand_m01"], "female": ["rand_f01"]})
        reg.lookup("0C0001").race = "HumanChild"
        game._ensure_voice_pool()
        assert game._generic_npc_voice_pool["female_child"] == ["femalechild"]
        assert game._generic_npc_voice_pool["male_child"] == ["malechild"]
        assert reg.lookup("0C0001").voice_model == "femalechild"
