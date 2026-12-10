"""Voices from the player's own game, built by the Setup page's button. A player's voice server starts with none of
the game's voices, and a voice it lacks comes out as a random one on every line. The voices are built on the
player's PC from the archives they own (they cannot be shipped), kept with their settings, and sent to the voice
server when a character first speaks in one."""
import io
import pathlib
import time

import pytest

from src import game_voices
from src import game_voice_references as gvr
from tests.test_game_voice_references import make_ba2, make_esm, make_fuz, make_ilstrings

ROOT = pathlib.Path(__file__).resolve().parents[1]
TONE = (ROOT / "tests" / "fixtures" / "audio" / "tone_3s.xwm").read_bytes()
NEUTRAL = 0xD755D
SENTENCES = [
    "I have been walking these roads for a very long time now.",
    "The settlement needs more water before the summer comes back again.",
    "We should get moving before the sun goes down over the river.",
    "There is always something that needs fixing around this old place.",
    "Keep your eyes open and your rifle loaded when we head out.",
    "I never thought the world would look this quiet after the bombs.",
]


def _game(tmp_path, voice="NPCFCait"):
    """A game folder whose Data holds one voice type with six calm, full sentences of three seconds each."""
    game = tmp_path / "Fallout 4 VR"
    data = game / "Data"
    data.mkdir(parents=True)
    (game / "Fallout4VR.exe").write_bytes(b"MZ")
    infos = {0x1000 + i: [(NEUTRAL, 100 + i)] for i in range(len(SENTENCES))}
    (data / "Fallout4.esm").write_bytes(make_esm(infos, {NEUTRAL: "AnimFaceArchetypeNeutral"}))
    (data / "Fallout4 - Interface.ba2").write_bytes(make_ba2(
        {r"Strings\Fallout4_en.ILSTRINGS": make_ilstrings({100 + i: s for i, s in enumerate(SENTENCES)})}))
    (data / "Fallout4 - Voices.ba2").write_bytes(make_ba2(
        {rf"Sound\Voice\Fallout4.esm\{voice}\{0x1000 + i:08X}_1.fuz": make_fuz(TONE) for i in range(len(SENTENCES))}))
    return game


def _finish(build, seconds=60):
    deadline = time.time() + seconds
    while build.state()["state"] in ("queued", "building") and time.time() < deadline:
        time.sleep(0.1)
    return build.state()


@pytest.fixture
def folder(tmp_path):
    game_voices.use_folder(tmp_path / "Mantella")
    yield tmp_path / "Mantella"
    game_voices.use_folder(None)


class TestBuilding:

    def test_a_voice_is_built_from_the_game_into_the_settings_folder(self, tmp_path, folder):
        import av  # noqa: F401  the decoding is done in this process
        game = _game(tmp_path)
        build = game_voices.start(game, mod_folder="", jobs=[game_voices.Job("npcfcait", "Fallout4.esm",
                                                                              "Fallout4 - Voices.ba2")])
        state = _finish(build)
        assert state["state"] == "done", state
        assert state["built"] == ["npcfcait"] and state["done"] == state["total"] == 1
        wav = game_voices.folder() / "npcfcait.wav"
        assert gvr.wav_seconds(wav) > 9          # several of the three-second lines, joined
        assert game_voices.built() == ["npcfcait"]

    def test_a_voice_the_game_does_not_have_is_skipped_and_the_rest_go_on(self, tmp_path, folder):
        game = _game(tmp_path)
        build = game_voices.start(game, mod_folder="", jobs=[
            game_voices.Job("npcmnobody", "Fallout4.esm", "Fallout4 - Voices.ba2"),
            game_voices.Job("npcfcait", "Fallout4.esm", "Fallout4 - Voices.ba2")])
        state = _finish(build)
        assert state["state"] == "done" and state["built"] == ["npcfcait"] and state["skipped"] == ["npcmnobody"]

    def test_the_lively_choice_for_one_voice_leaves_the_others_calm(self, tmp_path, folder):
        before = dict(gvr.EMOTION_RANK)
        game = _game(tmp_path)
        _finish(game_voices.start(game, mod_folder="", jobs=[
            game_voices.Job("npcfcait", "Fallout4.esm", "Fallout4 - Voices.ba2", lively=True)]))
        assert gvr.EMOTION_RANK == before

    def test_without_the_game_folder_nothing_starts(self, tmp_path, folder):
        assert isinstance(game_voices.start(tmp_path / "nowhere", mod_folder=""), str)

    def test_one_build_at_a_time(self, tmp_path, folder, monkeypatch):
        game = _game(tmp_path)
        monkeypatch.setattr(game_voices, "_build_one", lambda *a, **k: time.sleep(0.5) or None)
        first = game_voices.start(game, mod_folder="", jobs=[game_voices.Job("a", "Fallout4.esm", "x.ba2")])
        assert isinstance(game_voices.start(game, mod_folder=""), str)
        _finish(first)


class TestNamedCharacters:

    def test_the_button_builds_a_named_characters_voice_it_was_never_told_of(self, tmp_path, folder):
        import av  # noqa: F401  the decoding is done in this process
        game = _game(tmp_path, voice="NPCMSturges")
        state = _finish(game_voices.start(game, mod_folder=""), seconds=120)
        assert state["state"] == "done"
        assert "npcmsturges" in state["built"]
        assert (folder / "voices" / "npcmsturges.wav").is_file()


class TestThePlan:

    def test_it_has_the_companions_the_settler_pool_and_rex(self):
        voices = {job.voice for job in game_voices.plan()}
        from src.settler_voices import SETTLER_VOICES, GHOUL_VOICES
        assert {v for v, _p, _a in gvr.FOLLOWER_VOICES} <= voices
        for lists in (SETTLER_VOICES, GHOUL_VOICES):
            for names in lists.values():
                assert set(names) <= voices
        rex = [job for job in game_voices.plan() if job.voice == "npcmrexgoodman"]
        assert rex and rex[0].lively

    def test_with_the_game_it_also_has_every_named_characters_voice_after_the_others(self, tmp_path):
        """A player's test: Sturges and Mama Murphy spoke in settler pool voices, for only the companions, the
        pool and Rex were built. The game's archives hold every named character's lines."""
        data = tmp_path / "Data"
        data.mkdir()
        names = ["NPCMSturges", "NPCFMamaMurphy", "CrFeralDogVoice", "Announcer_SubwayVoice",
                 "DLC04_Announcer_NukaGalaxy_NPCF", "DLC04NPC_Crowd", "DN041_NPCMHolotape01Actor"]
        (data / "Fallout4 - Voices.ba2").write_bytes(make_ba2(
            {rf"Sound\Voice\Fallout4.esm\{n}\00001000_1.fuz": make_fuz(TONE) for n in names}))
        (data / "DLCCoast - Voices_en.ba2").write_bytes(make_ba2(
            {rf"Sound\Voice\DLCCoast.esm\{n}\00001000_1.fuz": make_fuz(TONE)
             for n in ("DLC03COAMaleBrotherKane", "NPCFCait", "DLC03CrWolfVoice")}))
        jobs = game_voices.plan(data)
        voices = [j.voice for j in jobs]
        assert {"npcmsturges", "npcfmamamurphy", "dlc03coamalebrotherkane"} <= set(voices)
        for not_a_character in ("crferaldogvoice", "announcer_subwayvoice", "dlc04_announcer_nukagalaxy_npcf",
                                "dlc04npc_crowd", "dn041_npcmholotape01actor", "dlc03crwolfvoice"):
            assert not_a_character not in voices
        assert voices.count("npcfcait") == 1                      # Cait is built from the base game, once
        assert voices.index("npcmsturges") > voices.index("npcmrexgoodman")    # the companions and pool first
        kane = [j for j in jobs if j.voice == "dlc03coamalebrotherkane"][0]
        assert (kane.plugin, kane.archive) == ("DLCCoast.esm", "DLCCoast - Voices_en.ba2")
        assert game_voices.plan() == game_voices.plan(None)      # without the game: as before

    def test_the_settlers_of_the_commonwealth_voices_come_through_the_mod_manager(self):
        for job in game_voices.plan():
            assert job.through_mo2 == job.voice.startswith("f3dnpc_"), job


class TestTheServerKnowsThem:

    def test_a_named_characters_built_voice_wins_over_the_pool_voice_in_their_row(self, folder, monkeypatch):
        """A player's test: Mama Murphy's row names femaleold and Marcy Long's femaleboston, both settler pool
        voices the button builds. Once their own voice types are built, those are what they speak in."""
        from src.tts import omnivoice
        monkeypatch.chdir(folder.parent)     # a player's PC: no list of this PC's voice server
        game_voices.folder().mkdir(parents=True, exist_ok=True)
        for v in ("femaleold", "femaleboston", "npcfmamamurphy", "npcfmarcylong"):
            (game_voices.folder() / f"{v}.wav").write_bytes(b"RIFF")
        tts = omnivoice.Omnivoice.__new__(omnivoice.Omnivoice)
        tts._loglevel = 20
        tts._manifest = omnivoice.Omnivoice._load_manifest()
        tts.change_voice("femaleold", in_game_voice="NPCFMamaMurphy (000BF9A5)", voice_gender=1)
        assert tts._last_voice == "npcfmamamurphy"
        tts.change_voice("femaleboston", in_game_voice="NPCFMarcyLong (00019FE1)", voice_gender=1)
        assert tts._last_voice == "npcfmarcylong"

    def test_a_voice_nobody_built_falls_back_to_a_built_pool_voice_of_their_gender(self, folder, caplog, monkeypatch):
        """A player's test: Sturges' voice was not built and he was sent as rand_m01, a name only this PC's voice
        server holds. A player's server lacks it, and the line comes out in a random voice."""
        from src.tts import omnivoice
        monkeypatch.chdir(folder.parent)     # a player's PC: no list of this PC's voice server
        game_voices.folder().mkdir(parents=True, exist_ok=True)
        for v in ("maleboston", "maleold", "femaleold", "npcfcait"):
            (game_voices.folder() / f"{v}.wav").write_bytes(b"RIFF")
        tts = omnivoice.Omnivoice.__new__(omnivoice.Omnivoice)
        tts._loglevel = 20
        tts._manifest = omnivoice.Omnivoice._load_manifest()
        tts.change_voice("Sturges", in_game_voice="NPCMSturges (00019FDF)", voice_gender=0)
        first = tts._last_voice
        assert first in ("maleboston", "maleold")
        tts.change_voice("Sturges", in_game_voice="NPCMSturges (00019FDF)", voice_gender=0)
        assert tts._last_voice == first                    # the same voice on every line
        tts.change_voice("Someone", in_game_voice="ModVoiceTypeF (01000800)", voice_gender=1)
        assert tts._last_voice == "femaleold"
        assert "npcmsturges" in caplog.text.lower()         # said, not silent

    def test_a_built_voice_is_a_known_voice_and_its_sample_is_found(self, folder):
        from src.tts import omnivoice
        game_voices.folder().mkdir(parents=True, exist_ok=True)
        (game_voices.folder() / "npcfcait.wav").write_bytes(b"RIFF")
        assert "npcfcait" in omnivoice.Omnivoice._load_manifest()
        assert omnivoice.local_sample("npcfcait") == game_voices.folder() / "npcfcait.wav"
