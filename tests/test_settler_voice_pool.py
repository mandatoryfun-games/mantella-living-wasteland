"""Unnamed settlers are voiced from game voice types every install has.

The rand_ voices are celebrity clips that cannot ship with the list, so the
default pool is the base game's generic voice types plus Settlers of the
Commonwealth's (src/settler_voices.py), which the player's own PC builds
into references. A player who has rand_ voices keeps every settler already on
one, and can still pick them on the roster - they are just never handed out
by default. Ghoul settlers get the ghoul voices only: a ghoul in an ordinary
human voice sounds wrong.
"""
import types

import pytest

from src.config.definitions.tts_definitions import TTSEnum
from src.games.fallout4 import Fallout4
from src.settler_voices import SETTLER_VOICES
from src.tts.omnivoice import Omnivoice
from src.ui.settler_roster import _voice_cell

# what a player's manifest looks like: settler voices, the ghoul voices, rand_ clips and named characters
MANIFEST = {"femaleboston", "femalerough", "f3dnpc_fo4settlervoice01", "maleboston", "f3dnpc_fo4settlervoice02",
            "femaleghoul", "maleghoul", "rand_f01", "rand_m01", "npcfpiper", "npcmnickvalentine",
            "f3dnpc_fo4settlervoice06"}


@pytest.fixture
def omni_game(default_config, monkeypatch):
    default_config.tts_service = TTSEnum.OMNIVOICE
    monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(lambda: set(MANIFEST)))
    game = Fallout4(default_config)
    game._ensure_voice_pool()
    return game


class TestThePool:

    def test_settlers_draw_from_the_game_and_settler_mod_voices(self, omni_game):
        pool = omni_game._generic_npc_voice_pool
        assert sorted(pool["female"]) == ["f3dnpc_fo4settlervoice01", "femaleboston", "femalerough"]
        assert sorted(pool["male"]) == ["f3dnpc_fo4settlervoice02", "maleboston"]

    def test_rand_voices_are_offered_but_not_handed_out(self, omni_game):
        pool = omni_game._generic_npc_voice_pool
        assert pool["female_extra"] == ["rand_f01"] and pool["male_extra"] == ["rand_m01"]

    def test_named_characters_and_dropped_voices_are_never_in_it(self, omni_game):
        pool = omni_game._generic_npc_voice_pool
        everyone = {v for k, vs in pool.items() for v in vs}
        assert not everyone & {"npcfpiper", "npcmnickvalentine", "f3dnpc_fo4settlervoice06"}

    def test_without_settler_voices_the_rand_voices_are_the_pool(self):
        pool = Fallout4.build_voice_pool(["rand_f01", "rand_m01", "npcfpiper"])
        assert pool["female"] == ["rand_f01"] and pool["male"] == ["rand_m01"]
        assert pool["female_extra"] == [] and pool["male_extra"] == []

    def test_the_list_has_no_ghoul_child_or_named_voice(self):
        for v in SETTLER_VOICES["female"] + SETTLER_VOICES["male"]:
            assert "ghoul" not in v and "child" not in v.replace("childrenofatom", "") and not v.startswith("npc")


class TestRegistration:

    def test_a_new_settler_gets_a_pool_voice(self, omni_game):
        reg = omni_game._generic_npc_registry
        e = reg.register("A1", gender=0, race="Human", original_name="Settler",
                         voice_pool=omni_game._generic_npc_voice_pool)
        assert e.voice_model in ("maleboston", "f3dnpc_fo4settlervoice02")

    def test_a_ghoul_settler_gets_a_ghoul_voice(self, omni_game):
        reg = omni_game._generic_npc_registry
        f = reg.register("G1", gender=1, race="Ghoul", original_name="Settler",
                         voice_pool=omni_game._generic_npc_voice_pool)
        m = reg.register("G2", gender=0, race="Ghoul", original_name="Settler",
                         voice_pool=omni_game._generic_npc_voice_pool)
        assert (f.voice_model, m.voice_model) == ("femaleghoul", "maleghoul")

    def test_a_ghoul_never_gets_a_human_voice(self, tmp_path):
        from src.generic_npc_registry import GenericNPCRegistry
        reg = GenericNPCRegistry(str(tmp_path / "reg.json"))
        e = reg.register("G3", gender=0, race="Ghoul", original_name="Settler",
                         voice_pool={"male": ["maleboston"], "female": ["femaleboston"]})
        assert e.voice_model == ""      # the game's own (ghoul) voice type then

    def test_a_voiceless_ghoul_is_repaired_with_a_ghoul_voice(self, omni_game):
        reg = omni_game._generic_npc_registry
        reg.register("G4", gender=0, race="Ghoul", original_name="Settler", voice_pool={"male": [], "female": []})
        assert reg.repair_voice("G4", omni_game._generic_npc_voice_pool) == "maleghoul"

    def test_a_settler_on_a_rand_voice_keeps_it(self, omni_game):
        reg = omni_game._generic_npc_registry
        reg.register("R1", gender=1, race="Human", original_name="Settler",
                     voice_pool={"male": ["rand_m01"], "female": ["rand_f01"]})
        reg.repair_voice("R1", omni_game._generic_npc_voice_pool)
        assert reg.lookup("R1").voice_model == "rand_f01"


class TestTheVoiceIsHeard:

    def _speak_as(self, game, ref_id, race):
        info = game.load_external_character_info("00000001", "Settler", f"[Race <{race}Race (00013746)>]",
                                                 0, "[VoiceType <MaleRough (00023323)>]", ref_id=ref_id)
        tts = types.SimpleNamespace(_manifest=MANIFEST | {"malerough"},  # their in-game type is on the server too
                                     _sanitize_voice_name=Omnivoice._sanitize_voice_name)
        return Omnivoice._resolve_reference(tts, info.tts_voice_model, "malerough", None,
                                            info.advanced_voice_model, gender=0)

    def test_the_pool_voice_wins_over_the_settlers_in_game_voice_type(self, omni_game):
        omni_game._generic_npc_registry.register("H1", gender=0, race="Human", original_name="Settler",
                                                 voice_pool={"male": ["maleboston"], "female": []})
        assert self._speak_as(omni_game, "H1", "Human") == "maleboston"

    def test_a_ghoul_speaks_in_the_ghoul_voice(self, omni_game):
        assert self._speak_as(omni_game, "H2", "Ghoul") == "maleghoul"

    def test_a_child_speaks_in_the_child_voice_they_were_given(self, default_config, monkeypatch):
        # a settler's adult voice type (FemaleBoston) is on the server too, and came before the child's voice
        manifest = MANIFEST | {"npcfjuliathompsonchild"}         # no femalechild, as on a player's server
        default_config.tts_service = TTSEnum.OMNIVOICE
        monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(lambda: set(manifest)))
        game = Fallout4(default_config)
        game._ensure_voice_pool()
        info = game.load_external_character_info("00000001", "Settler", "[Race <HumanChildRace (0002C59F)>]",
                                                 1, "[VoiceType <FemaleChild (00013AE9)>]", ref_id="C1")
        assert info.tts_voice_model == "npcfjuliathompsonchild"
        tts = types.SimpleNamespace(_manifest=manifest, _sanitize_voice_name=Omnivoice._sanitize_voice_name)
        spoken = Omnivoice._resolve_reference(tts, info.tts_voice_model, "FemaleChild (00013AE9)",
                                              "FemaleBoston", info.advanced_voice_model, gender=1)
        assert spoken == info.tts_voice_model


class TestRoster:

    def test_a_ghouls_dropdown_offers_the_ghoul_voice_and_the_rand_voices(self, omni_game):
        r = types.SimpleNamespace(ref_id="G9", gender=0, race="Ghoul", voice_model="maleghoul", assigned_name="A Ghoul")
        offered = {}                     # the lists of choices the cell picks from, kept once for the page
        cell = _voice_cell(r, omni_game._generic_npc_voice_pool, {}, offered)
        assert "voices-male-ghoul" in cell
        for v in ("maleghoul", "maleboston", "rand_m01"):
            assert v in offered["voices-male-ghoul"]

    def test_a_humans_dropdown_has_no_ghoul_voice(self, omni_game):
        r = types.SimpleNamespace(ref_id="H9", gender=0, race="Human", voice_model="maleboston", assigned_name="A Settler")
        offered = {}
        cell = _voice_cell(r, omni_game._generic_npc_voice_pool, {}, offered)
        assert "voices-male" in cell and "voices-male-ghoul" not in cell
        assert "maleghoul" not in offered["voices-male"] and "rand_m01" in offered["voices-male"]


class TestPerGender:
    """The rand_ fallback is decided for each gender on its own: a reference build with only female
    settler voices left every new male settler voiceless (his rand_ voices became roster-only)."""

    def test_a_gender_without_settler_voices_keeps_its_rand_voices(self):
        pool = Fallout4.build_voice_pool(["femaleboston", "rand_f01", "rand_m01", "rand_m02"])
        assert pool["female"] == ["femaleboston"] and pool["female_extra"] == ["rand_f01"]
        assert pool["male"] == ["rand_m01", "rand_m02"] and pool["male_extra"] == []

    def test_the_manifest_never_falls_back_to_named_characters(self):
        pool = Fallout4.build_voice_pool(["npcfpiper", "npcmnickvalentine"], every_speaker_fallback=False)
        assert pool["male"] == [] and pool["female"] == []


def test_voices_that_failed_the_listening_test_are_not_given_out():
    everyone = SETTLER_VOICES["female"] + SETTLER_VOICES["male"]
    assert "f3dnpc_fo4settlervoice16" not in everyone and "f3dnpc_fo4settlervoice26" not in everyone
