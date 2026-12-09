"""The companion dog does not talk.

There is no dog voice, so he gave orders in a human one. He is left out of conversations the way hostile dogs are:
opened on him alone, the game hears "Nobody here to talk to"; with others, they go on without him.
"""
import csv
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.config.definitions.game_definitions import GameEnum
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as comm_consts

CSV_FILE = Path(__file__).resolve().parents[1] / "data" / "Fallout4" / "fallout4_characters.csv"
HUMAN = "[Race <HumanRace (00013746)>]"
DOG = "[Race <DogmeatRace (0001D698)>]"


def _actor(name, race):
    return {
        comm_consts.KEY_ACTOR_BASEID: 1, comm_consts.KEY_ACTOR_REFID: 1, comm_consts.KEY_ACTOR_NAME: name,
        comm_consts.KEY_ACTOR_GENDER: 0, comm_consts.KEY_ACTOR_RACE: race, comm_consts.KEY_ACTOR_ISPLAYER: False,
        comm_consts.KEY_ACTOR_ISENEMY: False, comm_consts.KEY_ACTOR_ISINCOMBAT: False,
        comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0, comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <X (00013AD2)>]",
    }


@pytest.fixture
def server(tmp_path):
    config = MagicMock()
    config.game.base_game = GameEnum.FALLOUT4
    config.save_folder = str(tmp_path)
    return GameStateManager(MagicMock(), MagicMock(), config, {"alpha2": "en", "language": "English", "hello": "Hello"},
                            MagicMock(), "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")


@pytest.mark.parametrize("name, race", [
    ("Dogmeat", DOG),
    ("Dog", DOG),                                       # his name until the player learns it
    ("Dogmeat", "[Race <SomePatchedRace (0A000800)>]"),  # a mod's race: still him
    ("Dog", "[Race <SomePatchedRace (0A000800)>]"),
])
def test_he_is_left_out_of_conversations(server, name, race):
    assert server.load_character(_actor(name, race)) is None


def test_people_are_not(server):
    assert server.load_character(_actor("Dogmeat's Owner", HUMAN)) is not None


def test_the_csv_has_his_real_name():
    with CSV_FILE.open(encoding="utf-8", newline="") as f:
        assert next(r for r in csv.DictReader(f) if r["ref_id"] == "01D162")["name"] == "Dogmeat"
