"""The Vault-Tec Rep at the door in 2077 is a living man.

The stock character list gave his pre-war entry the ghoul voice and the whole wiki bio, ghoul years included, so the
salesman at the door spoke as a ghoul of "this godforsaken wasteland". His ghoul entry, met in Goodneighbor, keeps both.
"""
import pytest

from src import game_voices

PREWAR_BASE = "0ABF9E"
GHOUL_BASE = "031FB3"


@pytest.fixture
def game(tmp_path, default_config):
    from src.games.fallout4 import Fallout4
    default_config.mod_path_base = str(tmp_path)
    default_config.save_folder = str(tmp_path)
    return Fallout4(default_config)


def _heard(info, in_game_voice, built_only):
    """The voice the engine takes for him on a new player's install: only the voices Setup builds are known."""
    from src.tts.omnivoice import Omnivoice
    tts = Omnivoice.__new__(Omnivoice)
    tts._manifest = {j.voice for j in game_voices.plan()} if built_only else {in_game_voice.lower()}
    return Omnivoice._resolve_reference(tts, info.tts_voice_model, in_game_voice, info.csv_in_game_voice_model,
                                        info.advanced_voice_model, gender=0)


def test_the_man_at_the_door_speaks_with_a_living_voice_on_a_new_install(game):
    info = game.load_external_character_info(PREWAR_BASE, "Vault-Tec Rep", "Human", 0, "NPCMVaultTecRep")
    heard = _heard(info, "NPCMVaultTecRep", built_only=True)
    assert "ghoul" not in heard and not heard.startswith("rand_")


def test_with_his_own_voice_on_the_server_he_keeps_it(game):
    info = game.load_external_character_info(PREWAR_BASE, "Vault-Tec Rep", "Human", 0, "NPCMVaultTecRep")
    assert _heard(info, "NPCMVaultTecRep", built_only=False) == "npcmvaulttecrep"


def test_the_man_at_the_door_knows_nothing_after_the_bombs(game):
    bio = game.load_external_character_info(PREWAR_BASE, "Vault-Tec Rep", "Human", 0, "NPCMVaultTecRep").bio
    assert "door-to-door" in bio
    for later in ("ghoul", "Goodneighbor", "Rexford", "2287", "200 years", "fallout"):
        assert later.lower() not in bio.lower(), later


def test_the_ghoul_he_became_keeps_his_ghoul_voice_and_his_story(game):
    info = game.load_external_character_info(GHOUL_BASE, "Vault-Tec Rep", "Ghoul", 0, "NPCMVaultTecRepGhoul")
    assert info.tts_voice_model.lower() == "maleghoul"
    assert "Goodneighbor" in info.bio
