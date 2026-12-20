"""Only people (and the robots and mutants who talk) are Mantella speakers.

The grip started conversations with a vertibird, a cat or a dog: the game said "Starting conversation with
Vertibird", and the server's short list of non-speakers (turrets, the vertibird, two dogs) missed cats, brahmin,
mole rats, creatures and ferals altogether. Who may speak is now a list of who CAN: the game says it for each actor
from the actor's keywords (people, synths, super mutants and robots - not eyebots), so a mod's humanoid race counts;
a game that does not say it (scripts from before this) is answered from the races known to talk.
"""
from unittest.mock import MagicMock

import pytest

from src.config.definitions.game_definitions import GameEnum
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as comm_consts


def _race(edid: str, form_id: str) -> str:
    return f"[Race <{edid} ({form_id})>]"


def _actor(name: str, race: str, can_speak: bool | None = None, player: bool = False) -> dict:
    actor = {
        comm_consts.KEY_ACTOR_BASEID: 1, comm_consts.KEY_ACTOR_REFID: 1, comm_consts.KEY_ACTOR_NAME: name,
        comm_consts.KEY_ACTOR_GENDER: 0, comm_consts.KEY_ACTOR_RACE: race, comm_consts.KEY_ACTOR_ISPLAYER: player,
        comm_consts.KEY_ACTOR_ISENEMY: False, comm_consts.KEY_ACTOR_ISINCOMBAT: False,
        comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0, comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <X (00013AD2)>]",
    }
    if can_speak is not None:
        actor[comm_consts.KEY_ACTOR_CANSPEAK] = can_speak
    return actor


@pytest.fixture
def server(tmp_path):
    config = MagicMock()
    config.game.base_game = GameEnum.FALLOUT4
    config.save_folder = str(tmp_path)
    return GameStateManager(MagicMock(), MagicMock(), config, {"alpha2": "en", "language": "English", "hello": "Hello"},
                            MagicMock(), "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")


TALKERS = [
    ("Settler", _race("HumanRace", "00013746")),
    ("Hancock", _race("GhoulRace", "000EAFB6")),
    ("Nick Valentine", _race("SynthGen2RaceValentine", "002261A4")),
    ("Synth", _race("SynthGen1Race", "000E8D09")),
    ("Strong", _race("SuperMutantRace", "0001A009")),
    ("Codsworth", _race("HandyRace", "000359F4")),
    ("Protectron", _race("ProtectronRace", "000DFB33")),
    ("Ada", _race("AssaultronRace", "000D8417")),
    ("Sentry Bot", _race("SentryBotRace", "000AE0B7")),
    ("Jezebel", _race("DLC01RoboBrainRace", "01001129")),
    ("DiMA", _race("DLC03_SynthGen2RaceDiMa", "01042EBB")),
]

NOT_TALKERS = [
    ("Vertibird", _race("VertibirdRace", "000D77E3")),
    ("Cat", _race("CatRace", "000C9ACF")),
    ("Brahmin", _race("BrahminRace", "0002047E")),
    ("Mongrel", _race("ViciousDogRace", "0003578A")),
    ("Mole Rat", _race("MoleratRace", "0001D810")),
    ("Feral Ghoul", _race("FeralGhoulRace", "0006B4EC")),
    ("Glowing One", _race("FeralGhoulGlowingRace", "000A96BF")),
    ("Mirelurk", _race("MirelurkRace", "00023FFC")),
    ("Deathclaw", _race("DeathclawRace", "0001DB4A")),
    ("Eyebot", _race("EyeBotRace", "000A563A")),
    ("Turret", _race("TurretTripodRace", "000B1F08")),
    ("Behemoth", _race("SupermutantBehemothRace", "000BB7D9")),
    ("Liberty Prime", _race("LibertyPrimeRace", "00108019")),
    ("Zeta", _race("AlienRace", "00184C4D")),
    ("Rack", _race("DLC05ArmorRackRace", "050008AB")),      # an actor, with the humanoid keyword on its race
]


def test_an_armor_rack_stays_out_even_when_an_older_game_says_it_can(server):
    assert server.load_character(_actor("Armor Rack", _race("DLC05ArmorRackRace", "050008AB"), can_speak=True)) is None


@pytest.mark.parametrize("name, race", TALKERS)
def test_people_synths_mutants_and_talking_robots_speak(server, name, race):
    assert server.load_character(_actor(name, race)) is not None


@pytest.mark.parametrize("name, race", NOT_TALKERS)
def test_animals_creatures_ferals_eyebots_turrets_and_the_vertibird_do_not(server, name, race):
    assert server.load_character(_actor(name, race)) is None


def test_a_mod_race_the_game_says_can_speak_speaks(server):
    assert server.load_character(_actor("Heather", _race("CustomCompanionRace", "0A000800"), can_speak=True)) is not None


def test_a_mod_race_the_game_says_nothing_about_does_not(server):
    assert server.load_character(_actor("Thing", _race("CustomCreatureRace", "0A000900"))) is None


def test_what_the_game_says_wins_over_the_race(server):
    """The game reads the actor's own keywords: an actor of a talking race the game says cannot speak does not."""
    assert server.load_character(_actor("Odd One", _race("HumanRace", "00013746"), can_speak=False)) is None


def test_the_player_is_always_in_it(server):
    assert server.load_character(_actor("Nora", _race("CustomPlayerRace", "0A000A00"), player=True)) is not None


def test_dogmeat_by_name_stays_out_even_when_the_game_says_he_can(server):
    """A mod can give him a race with the humanoid keyword; he still has no voice."""
    assert server.load_character(_actor("Dogmeat", _race("SomePatchedRace", "0A000800"), can_speak=True)) is None
