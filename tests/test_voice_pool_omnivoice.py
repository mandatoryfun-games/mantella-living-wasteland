"""With OmniVoice the settler voice pool comes from the reference manifest.

The voice repair could never run while `_ensure_voice_pool` fetched the
speaker list from the XTTS URL regardless of the configured TTS. With
OmniVoice selected that server is not running, the fetch failed every 30 s,
the pool stayed unknown, and every settler was registered voiceless - so
each fell back to the game's stock voice type (FemaleEvenToned for a
settler). OmniVoice has no listing endpoint; the names verified to exist
on its server are in data/tts_reference_manifest.txt, which already holds
the rand_f*/rand_m* settler voices the pool is built from.

Rule: OmniVoice -> pool from the manifest, no HTTP at all. Any other TTS ->
the speaker-list fetch as before.
"""
import pytest

from src.config.definitions.tts_definitions import TTSEnum
from src.games.fallout4 import Fallout4
from src.tts.omnivoice import Omnivoice


@pytest.fixture
def omni_game(default_config):
    default_config.tts_service = TTSEnum.OMNIVOICE
    return Fallout4(default_config)


def _no_http(*a, **k):
    raise AssertionError("OmniVoice has no speaker listing - nothing should be fetched")


class TestOmniVoicePoolComesFromTheManifest:

    def test_the_pool_is_the_manifests_rand_voices_by_gender(self, omni_game, monkeypatch):
        import requests
        monkeypatch.setattr(requests, "get", _no_http)
        monkeypatch.setattr(Omnivoice, "_load_manifest",
                            staticmethod(lambda: {"rand_f01", "rand_f02", "rand_m01", "npcfpiper"}))
        omni_game._ensure_voice_pool()
        pool = omni_game._generic_npc_voice_pool
        # The adult pools. The dict also carries male_child/female_child -
        # empty here, since this manifest has no child voices.
        assert pool["male"] == ["rand_m01"]
        assert pool["female"] == ["rand_f01", "rand_f02"]
        assert pool["male_child"] == [] and pool["female_child"] == []

    def test_nothing_is_fetched_over_http(self, omni_game, monkeypatch):
        import requests
        monkeypatch.setattr(requests, "get", _no_http)
        monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(lambda: {"rand_f01", "rand_m01"}))
        omni_game._ensure_voice_pool()          # raises through _no_http if it fetches

    def test_a_missing_manifest_leaves_the_pool_unknown(self, omni_game, monkeypatch):
        import requests
        monkeypatch.setattr(requests, "get", _no_http)
        monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(lambda: set()))
        omni_game._ensure_voice_pool()
        assert omni_game._generic_npc_voice_pool is None

    def test_a_voiceless_settler_is_repaired_from_the_manifest(self, omni_game, monkeypatch):
        # A settler end to end: registered without a voice, repaired on
        # the next lookup once the pool exists.
        monkeypatch.setattr(Omnivoice, "_load_manifest",
                            staticmethod(lambda: {"rand_f01", "rand_f02", "rand_m01"}))
        reg = omni_game._generic_npc_registry
        reg.register("0858C0", gender=1, race="Human", original_name="Settler",
                     voice_pool={"male": [], "female": []})
        assert reg.lookup("0858C0").voice_model == ""
        omni_game._ensure_voice_pool()
        voice = reg.repair_voice("0858C0", omni_game._generic_npc_voice_pool)
        assert voice in ("rand_f01", "rand_f02")
        assert reg.lookup("0858C0").voice_model == voice

    @pytest.mark.private_files
    def test_the_real_manifest_has_settler_voices_of_both_genders(self):
        # The shipped data file must actually be able to feed the pool.
        pool = Fallout4.build_voice_pool(sorted(Omnivoice._load_manifest()))
        assert len(pool["female"]) >= 10 and len(pool["male"]) >= 10


class TestOtherBackendsStillFetch:

    def test_xtts_still_asks_the_server(self, default_config, monkeypatch):
        import requests
        default_config.tts_service = TTSEnum.XTTS
        game = Fallout4(default_config)
        calls = []

        class _Resp:
            status_code = 200

            def json(self):
                return {"en": {"speakers": ["rand_f01", "rand_m01"]}}
        monkeypatch.setattr(requests, "get", lambda *a, **k: calls.append(1) or _Resp())
        game._ensure_voice_pool()
        assert calls == [1]
        pool = game._generic_npc_voice_pool
        assert pool["male"] == ["rand_m01"] and pool["female"] == ["rand_f01"]
        assert pool["male_child"] == [] and pool["female_child"] == []
