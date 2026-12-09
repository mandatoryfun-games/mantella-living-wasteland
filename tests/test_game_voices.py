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

    def test_the_settlers_of_the_commonwealth_voices_come_through_the_mod_manager(self):
        for job in game_voices.plan():
            assert job.through_mo2 == job.voice.startswith("f3dnpc_"), job


class TestTheServerKnowsThem:

    def test_a_built_voice_is_a_known_voice_and_its_sample_is_found(self, folder):
        from src.tts import omnivoice
        game_voices.folder().mkdir(parents=True, exist_ok=True)
        (game_voices.folder() / "npcfcait.wav").write_bytes(b"RIFF")
        assert "npcfcait" in omnivoice.Omnivoice._load_manifest()
        assert omnivoice.local_sample("npcfcait") == game_voices.folder() / "npcfcait.wav"
