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


def _list_with_mod_companions(tmp_path):
    """A modlist: the game, and a Mod Organizer profile with three mods. Maple's lines are in her archive, Heather's
    are loose files, and a third mod gives Cait a few lines of its own (a voice the game already has)."""
    from tests.test_game_voice_references import make_mod_esp
    game = _game(tmp_path)
    mo2 = tmp_path / "list"
    prof = mo2 / "profiles" / "P"
    prof.mkdir(parents=True)
    (mo2 / "overwrite").mkdir()
    (mo2 / "ModOrganizer.ini").write_text("[General]\nselected_profile=@ByteArray(P)\n", encoding="utf-8")
    (prof / "modlist.txt").write_text("+MantellaMod\n+Maple\n+Heather\n+CaitLines\n", encoding="utf-8")
    (prof / "plugins.txt").write_text("*CompanionMaple.esm\n*Heather.esp\n*CaitLines.esp\n", encoding="utf-8")
    (mo2 / "mods" / "MantellaMod").mkdir(parents=True)
    texts = {0x800 + i: [(0xFFFFFFFF, s)] for i, s in enumerate(SENTENCES)}
    for mod, plugin in (("Maple", "CompanionMaple.esm"), ("Heather", "Heather.esp"), ("CaitLines", "CaitLines.esp")):
        (mo2 / "mods" / mod).mkdir(parents=True)
        (mo2 / "mods" / mod / plugin).write_bytes(make_mod_esp(texts))
    (mo2 / "mods" / "Maple" / "CompanionMaple - Main.ba2").write_bytes(make_ba2(
        {rf"Sound\Voice\CompanionMaple.esm\_NPC_MAPLE\{0x800 + i:08X}_1.fuz": make_fuz(TONE)
         for i in range(len(SENTENCES))}))
    loose = mo2 / "mods" / "Heather" / "Sound" / "Voice" / "Heather.esp" / "HeatherVoice"
    loose.mkdir(parents=True)
    for i in range(len(SENTENCES)):
        (loose / f"{0x800 + i:08X}_1.fuz").write_bytes(make_fuz(TONE))
        (loose / f"{0x800 + i:08X}_1.lip").write_bytes(b"LIP")
    (mo2 / "mods" / "CaitLines" / "CaitLines - Main.ba2").write_bytes(make_ba2(
        {rf"Sound\Voice\CaitLines.esp\NPCFCait\{0x800:08X}_1.fuz": make_fuz(TONE)}))
    return game, mo2


class TestModCharacters:
    """A list's mods bring characters of their own (a companion like Heather, the characters of Interesting
    NPCs) in voices the game does not have. Unbuilt, every one of them spoke in a stand-in voice."""

    def test_the_button_builds_the_voices_a_lists_mods_bring(self, tmp_path, folder):
        import av  # noqa: F401  the decoding is done in this process
        game, mo2 = _list_with_mod_companions(tmp_path)
        state = _finish(game_voices.start(game, mod_folder=str(mo2 / "mods" / "MantellaMod")), seconds=180)
        assert state["state"] == "done", state
        assert {"_npc_maple", "heathervoice"} <= set(state["built"])
        assert gvr.wav_seconds(folder / "voices" / "_npc_maple.wav") > 9
        assert gvr.wav_seconds(folder / "voices" / "heathervoice.wav") > 9

    def test_a_voice_the_game_has_is_not_rebuilt_from_a_mods_few_lines(self, tmp_path):
        game, mo2 = _list_with_mod_companions(tmp_path)
        jobs = game_voices.plan(game / "Data", mod_folder=str(mo2 / "mods" / "MantellaMod"))
        cait = [job for job in jobs if job.voice == "npcfcait"]
        assert len(cait) == 1 and cait[0].plugin != "CaitLines.esp"

    def test_mantellas_own_voice_slots_are_not_characters(self, tmp_path):
        game, mo2 = _list_with_mod_companions(tmp_path)
        slots = mo2 / "mods" / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp" / "MantellaVoice00"
        slots.mkdir(parents=True)
        (slots / "00001ED2_1.fuz").write_bytes(make_fuz(TONE))
        (mo2 / "profiles" / "P" / "plugins.txt").write_text("*Mantella.esp\n*CompanionMaple.esm\n", encoding="utf-8")
        voices = {job.voice for job in game_voices.plan(game / "Data", mod_folder=str(mo2 / "mods" / "MantellaMod"))}
        assert "_npc_maple" in voices and "mantellavoice00" not in voices

    def test_without_a_mod_manager_the_plan_is_as_before(self, tmp_path):
        game = _game(tmp_path)
        assert game_voices.plan(game / "Data", mod_folder=str(tmp_path / "nowhere")) == game_voices.plan(game / "Data")


def _data_with(tmp_path, archives):
    """A Data folder whose voice archives hold one line for each of the voice types."""
    data = tmp_path / "Data"
    data.mkdir()
    for plugin, archive, names in archives:
        (data / archive).write_bytes(make_ba2(
            {rf"Sound\Voice\{plugin}\{n}\00001000_1.fuz": make_fuz(TONE) for n in names}))
    return data


class TestEveryoneWhoTalks:
    """Only voice types with NPC in the name were built. The game names its robots, its super mutants and nearly
    everyone in Far Harbor another way, and all of them spoke in a voice of the settler pool."""

    def test_the_radio_operators_voice_is_built(self, tmp_path):
        from src.radio_operator import OPERATOR_VOICE
        data = _data_with(tmp_path, [("Fallout4.esm", "Fallout4 - Voices.ba2", ["RobotMolly"])])
        assert OPERATOR_VOICE in {j.voice for j in game_voices.plan(data)}

    @pytest.mark.parametrize("voice", [
        "RobotMsNanny", "RobotProtectron", "RobotAssaultron", "RobotPAM", "RobotIronsides",
        "RobotWhitechapelCharlie", "CrSuperMutant", "CrSuperMutant02", "SynthGen1Male01", "GunnersFemale01",
        "InstituteCourserMaleVoice", "RailroadAgentMale01"])
    def test_the_base_games_robots_mutants_and_synths(self, tmp_path, voice):
        data = _data_with(tmp_path, [("Fallout4.esm", "Fallout4 - Voices.ba2", [voice])])
        assert voice.lower() in {j.voice for j in game_voices.plan(data)}

    @pytest.mark.parametrize("plugin,archive,voice", [
        ("DLCCoast.esm", "DLCCoast - Voices_en.ba2", "DLC03MaleDiMA"),
        ("DLCCoast.esm", "DLCCoast - Voices_en.ba2", "DLC03FemaleCaptainAvery"),
        ("DLCCoast.esm", "DLCCoast - Voices_en.ba2", "DLC03RobotPearl"),
        ("DLCCoast.esm", "DLCCoast - Voices_en.ba2", "DLC03SuperMutantErikson"),
        ("DLCCoast.esm", "DLCCoast - Voices_en.ba2", "DLC03TrapperMale01"),
        ("DLCRobot.esm", "DLCRobot - Voices_en.ba2", "DLC01RobotRobobrain"),
        ("DLCNukaWorld.esm", "DLCNukaWorld - Voices_en.ba2", "DLC04RobotNIRA"),
        ("DLCNukaWorld.esm", "DLCNukaWorld - Voices_en.ba2", "DLC04GangPackMale01"),
        ("DLCworkshop03.esm", "DLCworkshop03 - Voices_en.ba2", "DLC06FemaleOverseer"),
        ("DLCworkshop03.esm", "DLCworkshop03 - Voices_en.ba2", "DLC06MaleClem")])
    def test_the_people_of_the_expansions(self, tmp_path, plugin, archive, voice):
        job = [j for j in game_voices.plan(_data_with(tmp_path, [(plugin, archive, [voice])]))
               if j.voice == voice.lower()]
        assert [(j.plugin, j.archive) for j in job] == [(plugin, archive)]

    @pytest.mark.parametrize("voice", [
        "MaleChild", "FemaleChild", "PlayerVoiceMale01", "CrCat", "CrFeralGhoulVoice", "CrSwan", "MuseumVoice1",
        "RadioPoliceChief", "RelayTowerSuperMutantVoice", "HolotapeInstituteVoiceMale01", "RobotArcjetComputer",
        "MQ203MemoryA_KelloggChildVoice", "DLC01RobotCompanionBleepA", "DLC03MaleLevi_ChildHolotape",
        "TestTypeFemale_Voice", "Announcer_ElevatorVoice", "DLC03ComputerKyeBunker"])
    def test_children_animals_recordings_and_machines_that_only_announce_are_not(self, tmp_path, voice):
        data = _data_with(tmp_path, [("Fallout4.esm", "Fallout4 - Voices.ba2", [voice])])
        assert voice.lower() not in {j.voice for j in game_voices.plan(data)}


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
