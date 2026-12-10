"""A settler registered while the voice pool was empty must not stay voiceless.

The voice pool is fetched from the TTS speaker list on first use with a 5s timeout,
and on failure it becomes EMPTY. A settler registered in that window gets
voice_model "" - and registration happens once, so the blank is persisted
for good. Every later conversation then hits the TTS fallback, which picks
a RANDOM rand_f* voice each time. The roster's Voice column showed blank
and the settler sounded different every time.

Repair on lookup: when the entry's voice is blank and a pool is available
now, assign it with the same deterministic hash registration would have
used, and persist. She gets a stable voice, the same one she would have had.
"""
import inspect

from src.generic_npc_registry import GenericNPCRegistry, _hash_pick

POOL = {"male": ["rand_m01", "rand_m02", "rand_m03"],
        "female": ["rand_f01", "rand_f02", "rand_f03"]}
EMPTY = {"male": [], "female": []}


def _registered_blank(tmp_path, ref="BETTY01", gender=1):
    registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
    identity = registry.register(ref, gender=gender, race="Human",
                                 original_name="Settler", voice_pool=EMPTY)
    assert identity.voice_model == "", "precondition: empty pool -> blank voice"
    return registry


class TestTheTrapIsReal:

    def test_empty_pool_at_registration_leaves_a_blank_voice(self, tmp_path):
        # Documents the failure, not the fix: this is what happened to the settler.
        registry = _registered_blank(tmp_path)
        assert registry.lookup("BETTY01").voice_model == ""


class TestRepairOnLookup:

    def test_blank_voice_is_assigned_when_a_pool_is_available(self, tmp_path):
        registry = _registered_blank(tmp_path)
        voice = registry.repair_voice("BETTY01", POOL)
        assert voice in POOL["female"]
        assert registry.lookup("BETTY01").voice_model == voice

    def test_repair_uses_the_same_hash_registration_would_have(self, tmp_path):
        # Repaired later == registered properly. No second identity.
        registry = _registered_blank(tmp_path)
        expected = POOL["female"][_hash_pick("BETTY01", "voice", POOL["female"])]
        assert registry.repair_voice("BETTY01", POOL) == expected

    def test_gender_comes_from_the_stored_entry(self, tmp_path):
        registry = _registered_blank(tmp_path, ref="MALE01", gender=0)
        assert registry.repair_voice("MALE01", POOL) in POOL["male"]

    def test_the_repair_is_persisted(self, tmp_path):
        path = str(tmp_path / "registry.json")
        registry = GenericNPCRegistry(path)
        registry.register("BETTY01", gender=1, race="Human",
                          original_name="Settler", voice_pool=EMPTY)
        voice = registry.repair_voice("BETTY01", POOL)
        reloaded = GenericNPCRegistry(path)
        assert reloaded.lookup("BETTY01").voice_model == voice

    def test_repair_returns_the_voice_it_settled_on(self, tmp_path):
        registry = _registered_blank(tmp_path)
        assert registry.repair_voice("BETTY01", POOL) != ""


class TestRepairNeverDisturbsAnyoneElse:

    def test_an_existing_voice_is_left_alone(self, tmp_path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        registry.register("OK01", gender=1, race="Human",
                          original_name="Settler", voice_pool=POOL)
        before = registry.lookup("OK01").voice_model
        assert before != ""
        other_pool = {"male": ["rand_m09"], "female": ["rand_f09"]}
        assert registry.repair_voice("OK01", other_pool) == before
        assert registry.lookup("OK01").voice_model == before

    def test_empty_pool_now_is_a_quiet_noop(self, tmp_path):
        registry = _registered_blank(tmp_path)
        assert registry.repair_voice("BETTY01", EMPTY) == ""
        assert registry.lookup("BETTY01").voice_model == ""

    def test_unknown_ref_is_a_quiet_noop(self, tmp_path):
        registry = GenericNPCRegistry(str(tmp_path / "registry.json"))
        assert registry.repair_voice("NOBODY", POOL) == ""


class TestTheGameActuallyCallsIt:

    def test_lookup_path_repairs_before_using_the_voice(self):
        from src.games.fallout4 import Fallout4
        src = inspect.getsource(Fallout4.load_external_character_info)
        call = ".repair_voice("      # the call, not a mention in a comment
        assert call in src, \
            "the game looks up the identity and uses its voice without " \
            "repairing a blank - Betty stays voiceless forever"
        # It must run after lookup and before the voice is read.
        assert src.index(call) > src.index(".lookup(")
        assert src.index(call) < src.index("identity.voice_model")
