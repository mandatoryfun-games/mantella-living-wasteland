"""Bar singers (src/bar_singers.py): a generic settler assigned to a Singing
Settler microphone gets a random free singer pack of their gender - voice,
stage name, bio; assigned to anything else, their own voice, name and bio come
back. Named NPCs and children never become singers. The one
voice folder Singing Settler's speaker plays from holds the songs of whoever is
live: a pack's for their gender's song lines, Singing Settler's own for the
rest. While a song plays they are singing()."""
import json
from types import SimpleNamespace
import random

import pytest

from src import bar_singers as bsm
from src.generic_npc_registry import GenericNPCRegistry
from src.bar_singers import BarSingers, VOICE_FOLDER, FALLBACK_FOLDER, line_file, describe_stage


@pytest.fixture(autouse=True)
def empty_stage():
    bsm._stage.clear()
    yield
    bsm._stage.clear()

POOL = {"male": ["rand_m01", "rand_m02"], "female": ["rand_f01", "rand_f02"], "male_child": [], "female_child": []}
SONGLINES = {"male": [0x1737, 0x359F, 0x44D8, 0x44DB, 0x44DE], "female": [0x5BB7, 0x5BB8, 0x5BB9]}


def make_pack(root, pid, gender, stage, songs):
    d = root / pid
    (d / "_built").mkdir(parents=True)
    (d / "singer.json").write_text(json.dumps({"id": pid, "stage_name": stage, "gender": gender}))
    entries = []
    for i, title in enumerate(songs):
        f = f"song{i}.fuz"
        (d / "_built" / f).write_bytes(f"{pid}-{title}".encode())
        entries.append({"id": f"s{i}", "title": title, "file": f, "duration": 120.0 + i, "instrumental": False})
    entries.append({"id": "inst", "title": "Instrumental", "file": "x.fuz", "duration": 100.0, "instrumental": True})
    (d / "_built" / "songs.json").write_text(json.dumps({"id": pid, "stage_name": stage, "gender": gender,
                                                         "voice": f"singer_{pid}", "songs": entries}))


def make_magnolia(tmp_path):
    """Singing Settler's own recordings, one per song line."""
    ss = tmp_path / "ss"
    (ss / FALLBACK_FOLDER).mkdir(parents=True)
    for line in SONGLINES["male"] + SONGLINES["female"]:
        (ss / FALLBACK_FOLDER / line_file(line)).write_bytes(b"magnolia")
    return ss


def setup(tmp_path, seed=1, extra_male=False):
    reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
    root = tmp_path / "singers"
    make_pack(root, "elvis", "M", "Elvis Presley", ["Blue Hawaii", "Love Me Tender", "I Want You"])
    make_pack(root, "peggylee", "F", "Peggy Lee", ["Fever"])
    if extra_male:
        make_pack(root, "dean", "M", "Dean Martin", ["Volare"])
    bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES,
                    rng=random.Random(seed), fallback_root=make_magnolia(tmp_path))
    return reg, bs


def folder_bytes(tmp_path) -> dict[str, bytes]:
    folder = tmp_path / "voice" / VOICE_FOLDER
    return {f.name: f.read_bytes() for f in folder.iterdir()}


class TestAssignment:

    def test_a_generic_settler_gets_a_pack_and_gives_it_back(self, tmp_path):
        reg, bs = setup(tmp_path)
        before = reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        own_name, own_bio = before.assigned_name, before.bio
        pack = bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        assert pack["id"] == "elvis"
        e = reg.lookup("1A2B3C")
        # their own name; the pack is an act
        assert (e.voice_model, e.assigned_name) == ("singer_elvis", own_name)
        assert e.bio.startswith(own_bio) and "Elvis Presley impersonator" in e.bio
        assert bs.unassigned("1A2B3C")
        e = reg.lookup("1A2B3C")
        assert (e.voice_model, e.assigned_name, e.bio) == (before.voice_model, own_name, own_bio)

    def test_a_singer_named_after_the_artist_gets_their_own_name_back(self, tmp_path):
        # Prudence was renamed "Peggy Lee" before the act; the next report fixes it
        reg, _bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        own = reg.lookup("02FB06")
        before = reg.swap_persona("02FB06", "singer_peggylee", "Peggy Lee", "old singer bio")
        (tmp_path / "singers_state.json").write_text(json.dumps({"02FB06": {"pack": "peggylee", "before": before}}))
        bs = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        e = reg.lookup("02FB06")
        assert e.assigned_name == own.assigned_name and "Peggy Lee impersonator" in e.bio
        assert e.bio.count("impersonator") == 1
        bs.assigned("02FB06", 1, "HumanRace", "Settler")        # again: the act is not added twice
        assert reg.lookup("02FB06").bio.count("impersonator") == 1

    def test_named_npcs_children_and_strangers_never_sing(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("000001", 0, "HumanRace", "Settler", POOL)
        assert bs.assigned("000001", 0, "HumanRace", "Preston Garvey") is None      # a named NPC
        reg.register("000002", 1, "HumanChildRace", "Settler", POOL)
        assert bs.assigned("000002", 1, "HumanChildRace", "Settler") is None        # a child
        assert bs.assigned("0000FF", 1, "HumanRace", "Settler") is None             # never registered

    def test_packs_are_not_shared(self, tmp_path):
        reg, bs = setup(tmp_path, extra_male=True)
        for r in ("0000A1", "0000A2", "0000A3"):
            reg.register(r, 0, "HumanRace", "Settler", POOL)
        a = bs.assigned("0000A1", 0, "HumanRace", "Settler")
        b = bs.assigned("0000A2", 0, "HumanRace", "Settler")
        assert {a["id"], b["id"]} == {"elvis", "dean"}
        assert bs.assigned("0000A3", 0, "HumanRace", "Settler") is None             # no male pack left
        bs.unassigned("0000A1")
        assert bs.assigned("0000A3", 0, "HumanRace", "Settler")["id"] == a["id"]    # the freed pack

    def test_reported_again_after_a_reload_keeps_the_pack(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("0000B1", 1, "HumanRace", "Settler", POOL)
        first = bs.assigned("0000B1", 1, "HumanRace", "Settler")
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES)
        assert again.assigned("0000B1", 1, "HumanRace", "Settler")["id"] == first["id"]
        assert reg.lookup("0000B1").voice_model == "singer_peggylee"

    def test_a_v4_state_file_with_slots_still_loads(self, tmp_path):
        reg, _bs = setup(tmp_path)
        (tmp_path / "singers_state.json").write_text(json.dumps(
            {"02FB06": {"pack": "peggylee", "slot": 1, "before": {"voice_model": "rand_f01", "assigned_name": "Prudence Farr", "bio": ""}}}))
        bs = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES)
        assert bs.pack_of("02FB06") == "peggylee"


class TestVoiceFolder:

    def test_a_pack_singer_live_fills_their_gender_lines_with_one_song_and_magnolia_the_rest(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        # the folder is filled at the assignment already; a singer met
        # again after a restart gets it from "live"
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice",
                           SONGLINES, fallback_root=tmp_path / "ss")
        assert again.live("1A2B3C") == len(SONGLINES["male"]) + len(SONGLINES["female"])
        files = folder_bytes(tmp_path)
        male = {files[line_file(x)] for x in SONGLINES["male"]}
        assert len(male) == 1 and male < {b"elvis-Blue Hawaii", b"elvis-Love Me Tender", b"elvis-I Want You"}
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"magnolia"}

    def test_each_song_end_puts_the_next_one_in_every_song_in_a_round(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        sung = []
        for _ in range(3):
            bs.song_started("1A2B3C")
            sung.append(folder_bytes(tmp_path)[line_file(SONGLINES["male"][0])])
            bs.song_ended("1A2B3C")
        assert set(sung) == {b"elvis-Blue Hawaii", b"elvis-Love Me Tender", b"elvis-I Want You"}

    def test_versions_of_one_song_share_its_turn_in_the_round(self, tmp_path):
        # three recordings of Love Me Tender + Blue Hawaii: a round is two titles,
        # never the same title twice running, and each Love Me Tender turn is
        # one of the three recordings, so a song does not always sound the same
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "elvis", "M", "Elvis Presley",
                  ["Love Me Tender", "Blue Hawaii", "Love Me Tender", "Love Me Tender"])
        d = root / "elvis" / "_built"
        entries = json.loads((d / "songs.json").read_text())
        for i in (2, 3):                       # distinct recordings of the same title
            (d / f"song{i}.fuz").write_bytes(f"elvis-Love Me Tender v{i}".encode())
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES,
                        rng=random.Random(3), fallback_root=make_magnolia(tmp_path))
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        titles, recordings = [], set()
        for _ in range(12):
            bs.song_started("1A2B3C")
            titles.append(bsm._stage["title"])
            recordings.add(folder_bytes(tmp_path)[line_file(SONGLINES["male"][0])])
            bs.song_ended("1A2B3C")
        assert titles.count("Blue Hawaii") == 6 and titles.count("Love Me Tender") == 6
        assert all(a != b for a, b in zip(titles, titles[1:]))
        assert len({r for r in recordings if b"Love Me Tender" in r}) >= 2

    def test_a_singer_without_a_pack_sings_singing_settlers_own_songs(self, tmp_path):
        reg, bs = setup(tmp_path)
        bs.live("0000C1")                                   # a named NPC on the mic
        assert set(folder_bytes(tmp_path).values()) == {b"magnolia"}

    def test_the_folder_follows_the_live_singer_and_is_not_copied_twice(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("0000E1", 0, "HumanRace", "Settler", POOL)
        reg.register("0000E2", 1, "HumanRace", "Settler", POOL)
        bs.assigned("0000E1", 0, "HumanRace", "Settler")
        bs.assigned("0000E2", 1, "HumanRace", "Settler")
        bs.live("0000E1")
        assert bs.live("0000E1") == 0                       # live already
        bs.live("0000E2")
        files = folder_bytes(tmp_path)
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"peggylee-Fever"}
        assert {files[line_file(x)] for x in SONGLINES["male"]} == {b"magnolia"}

    def test_a_live_singer_given_a_pack_gets_their_songs_at_once(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.live("02FB06")                                   # on stage before the pack
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        files = folder_bytes(tmp_path)
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"peggylee-Fever"}

    def test_a_settler_put_on_the_microphone_has_their_song_in_before_the_first_note(self, tmp_path):
        # "assigned", then "song_started" 1.5 s later, then "live" - the song
        # must not come from a folder nobody has filled yet (Singing Settler's
        # own recording).
        reg, bs = setup(tmp_path)
        reg.register("07A81D", 1, "HumanRace", "Settler", POOL)
        bs.assigned("07A81D", 1, "HumanRace", "Settler")
        files = folder_bytes(tmp_path)
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"peggylee-Fever"}
        bs.song_started("07A81D")                           # the game's order that evening
        assert '"Fever"' in describe_stage()                # and the title is known
        assert bs.live("07A81D") == 0                       # the late "live" changes nothing

    def test_an_assignment_does_not_take_the_folder_from_someone_mid_song(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        reg.register("07A81D", 1, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.song_started("1A2B3C")
        before = folder_bytes(tmp_path)
        bs.assigned("07A81D", 1, "HumanRace", "Settler")    # a second microphone, during the song
        assert folder_bytes(tmp_path) == before
        assert bsm._stage["ref_id"] == "1A2B3C"

    def test_the_speakers_lines_get_the_band_and_the_singers_the_voice(self, tmp_path):
        # plugin v6: the Active Speakers' lines have a slot of their own
        lines = dict(SONGLINES, speaker_male=[0x4C8F, 0x4C90], speaker_female=[0x4C75],
                     speaker_shared={str(0x4C8F): SONGLINES["male"][0], str(0x4C90): SONGLINES["male"][1],
                                     str(0x4C75): SONGLINES["female"][0]})
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "peggylee", "F", "Peggy Lee", ["Fever"])
        built = root / "peggylee" / "_built"
        songs = json.loads((built / "songs.json").read_text())
        songs["songs"][0]["backing"] = "fever_backing.fuz"
        (built / "songs.json").write_text(json.dumps(songs))
        (built / "fever_backing.fuz").write_bytes(b"peggylee-Fever-band")
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", lines,
                        rng=random.Random(3), fallback_root=make_magnolia(tmp_path))
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        files = folder_bytes(tmp_path)
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"peggylee-Fever"}        # she sings the voice
        assert files[line_file(0x4C75)] == b"peggylee-Fever-band"                                 # the speakers play the band
        # the other gender's speaker lines: Singing Settler's own recording of the line they were linked to
        assert files[line_file(0x4C8F)] == b"magnolia" and files[line_file(0x4C90)] == b"magnolia"

    def test_a_pack_without_a_backing_yet_has_the_speakers_repeat_the_voice(self, tmp_path):
        lines = dict(SONGLINES, speaker_male=[], speaker_female=[0x4C75], speaker_shared={str(0x4C75): SONGLINES["female"][0]})
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "peggylee", "F", "Peggy Lee", ["Fever"])
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", lines,
                        rng=random.Random(3), fallback_root=make_magnolia(tmp_path))
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        assert folder_bytes(tmp_path)[line_file(0x4C75)] == b"peggylee-Fever"                    # as before v6

    def test_a_singer_without_an_act_keeps_singing_settlers_speakers(self, tmp_path):
        lines = dict(SONGLINES, speaker_male=[0x4C8F], speaker_female=[0x4C75],
                     speaker_shared={str(0x4C8F): SONGLINES["male"][0], str(0x4C75): SONGLINES["female"][0]})
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        bs = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", lines,
                        fallback_root=make_magnolia(tmp_path))
        bs.live("0000C1")
        files = folder_bytes(tmp_path)
        assert files[line_file(0x4C8F)] == b"magnolia" and files[line_file(0x4C75)] == b"magnolia"

    def test_no_singer_mod_found_writes_nothing(self, tmp_path):
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "peggylee", "F", "Peggy Lee", ["Fever"])
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        blind = BarSingers(reg, root, tmp_path / "state.json", None, None)
        assert blind.assigned("02FB06", 1, "HumanRace", "Settler")["id"] == "peggylee"
        assert blind.live("02FB06") == 0


class TestStage:

    def test_conversations_know_who_is_singing_what(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        bs.live("02FB06")
        assert describe_stage() == ""                       # on the mic's settlement, not singing
        bs.song_started("02FB06")
        line = describe_stage()
        own = reg.lookup("02FB06").assigned_name
        assert line.startswith(own) and "her Peggy Lee act" in line and '"Fever"' in line and "right now" in line
        bs.song_ended("02FB06")
        assert "just finished singing \"Fever\"" in describe_stage()
        assert describe_stage(now=bsm._stage["ended_at"] + bsm.JUST_SANG_SECONDS + 1) == ""

    def test_the_title_is_the_song_that_starts_not_the_one_just_sung(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        titles = {b"elvis-Blue Hawaii": "Blue Hawaii", b"elvis-Love Me Tender": "Love Me Tender",
                  b"elvis-I Want You": "I Want You"}
        for _ in range(4):
            bs.song_started("1A2B3C")
            playing = titles[folder_bytes(tmp_path)[line_file(SONGLINES["male"][0])]]
            assert f'"{playing}"' in describe_stage()
            bs.song_ended("1A2B3C")

    def test_a_singer_without_a_pack_is_described_without_a_title(self, tmp_path):
        _reg, bs = setup(tmp_path)
        bs.live("0000C1")
        bs.song_started("0000C1")
        assert "old pre-war songs" in describe_stage()

    def test_after_a_server_restart_a_song_message_puts_the_singer_back_on_stage(self, tmp_path):
        # the game says "live" once per load; a restarted server heard only song_ended
        # and never put the next song in
        reg, bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        restarted = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice",
                               SONGLINES, fallback_root=tmp_path / "ss")
        bsm._stage.clear()
        restarted.song_ended("02FB06")
        files = folder_bytes(tmp_path)
        assert {files[line_file(x)] for x in SONGLINES["female"]} == {b"peggylee-Fever"}
        restarted.song_started("02FB06")
        assert '"Fever"' in describe_stage()

    def test_a_song_start_heard_first_after_a_restart_says_who_without_a_title(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        bsm._stage.clear()
        bs._live = None
        bs.song_started("02FB06")
        assert "Peggy Lee" in describe_stage() and "pre-war songs" in describe_stage()

    def test_unassigned_leaves_the_stage_empty(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("02FB06", 1, "HumanRace", "Settler", POOL)
        bs.assigned("02FB06", 1, "HumanRace", "Settler")
        bs.live("02FB06")
        bs.song_started("02FB06")
        bs.unassigned("02FB06")
        assert describe_stage() == ""


class TestSinging:

    def test_singing_between_start_and_end(self, tmp_path):
        _reg, bs = setup(tmp_path)
        assert not bs.singing("0000D1")
        bs.song_started("0000D1")
        assert bs.singing("0000D1") and bs.singing_ids() == {"0000D1"}
        bs.song_ended("0000D1")
        assert not bs.singing("0000D1")


class TestVoicePick:

    def test_a_singer_voice_wins_over_the_in_game_voice_type(self):
        # OmniVoice tried the settler's in-game voice type (femaleboston) before the
        # registry's voice unless that was a rand_ voice; a singer's pack is chosen too
        from src.tts.omnivoice import Omnivoice
        tts = Omnivoice.__new__(Omnivoice)
        tts._manifest = {"singer_peggylee", "femaleboston", "rand_f01"}
        assert tts._resolve_reference("singer_peggylee", "FemaleBoston", None, None, gender=1) == "singer_peggylee"
        assert tts._resolve_reference("rand_f01", "FemaleBoston", None, None, gender=1) == "rand_f01"


class TestServerOffAndBack:
    """With the server off nobody switches the folder, so every singer would sing
    whatever it held last (one act singing another act's song left from another
    settlement). A server going down puts Singing Settler's own
    recordings back; one starting up puts the last singer's next song back in."""

    def folder_bytes(self, tmp_path):
        folder = tmp_path / "voice" / VOICE_FOLDER
        return {line: (folder / line_file(line)).read_bytes() for line in SONGLINES["male"] + SONGLINES["female"]}

    def elvis_on_stage(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.live("03B37F")
        return reg, bs

    def test_shutdown_puts_the_stock_songs_back(self, tmp_path):
        _reg, bs = self.elvis_on_stage(tmp_path)
        assert all(self.folder_bytes(tmp_path)[l].startswith(b"elvis-") for l in SONGLINES["male"])
        written = bs.reset_to_stock()
        assert written == len(SONGLINES["male"]) + len(SONGLINES["female"])
        assert set(self.folder_bytes(tmp_path).values()) == {b"magnolia"}
        assert bs.last_on_stage() == "03B37F"            # still known for the next start
        assert bs.reset_to_stock() == 0                  # atexit and the console handler may both call it

    def test_start_puts_the_last_singers_song_back(self, tmp_path):
        _reg, bs = self.elvis_on_stage(tmp_path)
        bs.reset_to_stock()
        bsm._stage.clear()
        # a new server: made before the game has said anything, no registry yet
        again = BarSingers(None, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice",
                           SONGLINES, rng=random.Random(2), fallback_root=tmp_path / "ss")
        assert again.restore_stage() > 0
        now = self.folder_bytes(tmp_path)
        assert all(now[l].startswith(b"elvis-") for l in SONGLINES["male"])
        assert all(now[l] == b"magnolia" for l in SONGLINES["female"])
        assert bsm._stage.get("ref_id") == "03B37F" and bsm._stage.get("stage_name") == "Elvis Presley"
        assert again.name_of("03B37F")                   # their own name, from the state file
        # the game says "live" for the same singer later: nothing is copied again
        assert again.live("03B37F") == 0
        # a song message from them is taken as "already on stage"
        again.song_started("03B37F")
        assert "singing" in describe_stage()

    def test_start_with_nobody_noted_leaves_the_folder_alone(self, tmp_path):
        _reg, bs = setup(tmp_path)
        assert bs.restore_stage() == 0
        assert not (tmp_path / "voice" / VOICE_FOLDER).exists()

    def test_a_singer_who_left_the_microphone_is_not_restored(self, tmp_path):
        _reg, bs = self.elvis_on_stage(tmp_path)
        bs.unassigned("03B37F")
        assert bs.last_on_stage() == ""
        bs.reset_to_stock()
        again = BarSingers(None, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice",
                           SONGLINES, rng=random.Random(2), fallback_root=tmp_path / "ss")
        assert again.restore_stage() == 0
        assert set(self.folder_bytes(tmp_path).values()) == {b"magnolia"}

    def test_a_song_message_after_a_restart_notes_who_is_on_stage(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.song_ended("03B37F")                          # no "live" was ever said
        assert bs.last_on_stage() == "03B37F"

    def test_no_reset_without_singing_settlers_recordings(self, tmp_path):
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "elvis", "M", "Elvis Presley", ["Blue Hawaii"])
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES,
                        rng=random.Random(1), fallback_root=None)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.live("03B37F")
        assert bs.reset_to_stock() == 0                  # nothing to put back: the folder stays

    def test_the_game_takes_over_the_object_made_at_start(self, tmp_path, monkeypatch):
        from src.games.fallout4 import Fallout4
        _reg, bs = self.elvis_on_stage(tmp_path)
        monkeypatch.setattr(bsm, "_startup_instance", bs)
        game = Fallout4.__new__(Fallout4)
        game._generic_npc_registry = GenericNPCRegistry(str(tmp_path / "registry2.json"))
        assert game.bar_singers() is bs
        assert bs._registry is game._generic_npc_registry


class TestEdgeCases:
    """Edge cases: a dead singer kept their act for
    good, a new singer took the folder from the one on stage, leaving mid-song left the
    singer 'singing' for ten minutes, a restart forgot the song order, one broken
    singer.json stopped every singer, a deleted act left a voice nobody speaks in, and
    a quote in a name broke every message."""

    def two(self, tmp_path):
        reg, bs = setup(tmp_path, extra_male=True)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        reg.register("0A3BB5", 0, "HumanRace", "Settler", POOL)
        return reg, bs

    def test_the_roster_gives_back_acts_of_settlers_not_singing_in_this_save(self, tmp_path):
        reg, bs = self.two(tmp_path)
        a = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        b = bs.assigned("0A3BB5", 0, "HumanRace", "Settler")
        assert bs.roster(["0A3BB5"]) == ["03B37F"]
        assert bs.pack_of("03B37F") is None and bs.pack_of("0A3BB5") == b["id"]
        assert reg.lookup("03B37F").voice_model != a["voice"]          # own voice back
        assert bs.roster(["0A3BB5"]) == []                              # nothing more to give back

    def test_a_dead_singers_unassigned_frees_the_act_for_the_next_settler(self, tmp_path):
        reg, bs = self.two(tmp_path)
        reg.register("0000C1", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.assigned("0A3BB5", 0, "HumanRace", "Settler")
        assert bs.assigned("0000C1", 0, "HumanRace", "Settler") is None  # both male acts taken
        assert bs.unassigned("03B37F")                                    # the v9 script reports the death
        assert bs.assigned("0000C1", 0, "HumanRace", "Settler") is not None

    def test_a_new_singer_does_not_take_the_folder_from_the_one_on_stage(self, tmp_path):
        reg, bs = self.two(tmp_path)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        before = folder_bytes(tmp_path)
        bs.assigned("0A3BB5", 0, "HumanRace", "Settler", take_stage=False)  # between songs, another mic
        assert folder_bytes(tmp_path) == before
        assert bsm._stage["ref_id"] == "03B37F"

    def test_with_nobody_else_loaded_the_first_song_still_goes_in_at_once(self, tmp_path):
        reg, bs = self.two(tmp_path)
        pack = bs.assigned("03B37F", 0, "HumanRace", "Settler", take_stage=True)
        files = folder_bytes(tmp_path)
        assert all(files[line_file(x)].startswith(pack["id"].encode()) for x in SONGLINES["male"])

    def test_leaving_mid_song_stops_the_singing_and_the_song_plays_again_on_return(self, tmp_path):
        reg, bs = self.two(tmp_path)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.song_started("03B37F")
        title = bsm._stage["title"]
        folder = folder_bytes(tmp_path)
        bs.song_away("03B37F")
        assert describe_stage() == "" and not bs.singing("03B37F")
        assert folder_bytes(tmp_path) == folder                        # not counted as sung
        bs.song_started("03B37F")                                       # back, the song starts again
        assert bsm._stage["title"] == title and bs.singing("03B37F")

    def test_the_song_order_survives_a_restart(self, tmp_path):
        reg, bs = setup(tmp_path, seed=3)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        sung = [bsm._stage["title"]]
        bs.song_started("03B37F"); bs.song_ended("03B37F")
        sung.append(bsm._stage["next_title"])
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice",
                           SONGLINES, rng=random.Random(99), fallback_root=tmp_path / "ss")
        bsm._stage.clear()
        again.live("03B37F")
        # the song queued before the restart is the one in the folder again, not skipped
        assert bsm._stage["title"] == sung[-1]
        again.song_started("03B37F"); again.song_ended("03B37F")
        sung.append(bsm._stage["next_title"])
        assert sorted(sung) == sorted(["Blue Hawaii", "Love Me Tender", "I Want You"])   # the round goes on

    def test_a_released_singer_does_not_keep_the_old_act_s_round(self, tmp_path):
        reg, bs = setup(tmp_path, seed=3)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        reg.register("0A0001", 0, "HumanRace", "Settler", POOL)
        bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.live("0A0001")                                    # someone else on stage last
        bs.unassigned("03B37F")
        import json as _json
        saved = _json.loads(bs._stage_path.read_text(encoding="utf-8"))
        assert "03B37F" not in saved["order"] and "03B37F" not in saved["current"]

    def test_one_broken_singer_json_does_not_stop_the_other_singers(self, tmp_path):
        reg, bs = setup(tmp_path)
        (tmp_path / "singers" / "elvis" / "singer.json").write_text('{"act": "broken', encoding="utf-8")
        packs = bs.packs()
        assert set(packs) == {"elvis", "peggylee"} and packs["elvis"]["act"] == ""
        reg.register("07A81D", 1, "HumanRace", "Settler", POOL)
        assert bs.assigned("07A81D", 1, "HumanRace", "Settler")["id"] == "peggylee"

    def test_a_deleted_act_gives_the_settler_a_new_one(self, tmp_path):
        reg, bs = self.two(tmp_path)
        first = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        import shutil
        shutil.rmtree(tmp_path / "singers" / first["id"])
        second = bs.assigned("03B37F", 0, "HumanRace", "Settler")       # reported again on a reload
        assert second is not None and second["id"] != first["id"]
        assert reg.lookup("03B37F").voice_model == second["voice"]

    def test_a_name_with_a_quote_is_repaired(self):
        name = 'Big "Mac" O' + chr(92) + 'Neil'
        body = ('{"event": "assigned", "ref_id": -16534657, "name": "' + name + '", "race": "[Race <HumanRace (00013746)>]", "gender": 0, "take_stage": true}').encode()
        got = bsm.repair_singer_json(body)
        assert got["name"] == name and got["take_stage"] is True and got["ref_id"] == -16534657
        assert bsm.repair_singer_json(b"rubbish") is None


class TestSingerEventRouting:

    def test_roster_away_and_take_stage_reach_the_singers(self):
        from unittest.mock import MagicMock
        from src.game_manager import GameStateManager
        gm = object.__new__(GameStateManager)
        game = MagicMock()
        singers = game.bar_singers.return_value
        singers.roster.return_value = ["03B37F"]
        gm._GameStateManager__game = game
        gm._tell_game_world("default", load_check=True)     # the save is known: its roster is taken at once
        assert gm.singer_event({"event": "roster", "ref_id": 0, "ref_ids": [-16534657]}) == {"ok": True, "released": ["03B37F"]}
        singers.roster.assert_called_once()
        gm.singer_event({"event": "song_away", "ref_id": -16534657})
        singers.song_away.assert_called_once()
        gm.singer_event({"event": "assigned", "ref_id": -16534657, "name": "Settler", "race": "", "gender": 0, "take_stage": False})
        assert singers.assigned.call_args.kwargs["take_stage"] is False
        gm.singer_event({"event": "assigned", "ref_id": -16534657, "name": "Settler", "race": "", "gender": 0})
        assert singers.assigned.call_args.kwargs["take_stage"] is True      # an older plugin: as before


class TestTheActEditedOnThePage:
    """Stage name and act line edited on /singers reach the holder's bio."""

    def test_a_changed_singer_json_rewrites_the_holder_s_bio_and_stage_name(self, tmp_path):
        import os, time as _time
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        assert "Elvis Presley impersonator" in reg.lookup("1A2B3C").bio
        meta = tmp_path / "singers" / "elvis" / "singer.json"
        m = json.loads(meta.read_text())
        m.update(stage_name="The King", act="{name} does {stage} at the bar, and {she} never stops.")
        meta.write_text(json.dumps(m))
        st = meta.stat()
        os.utime(meta, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
        packs = bs.packs()
        assert packs["elvis"]["stage_name"] == "The King"
        bio = reg.lookup("1A2B3C").bio
        assert "does The King at the bar, and he never stops." in bio and "Elvis Presley impersonator" not in bio

    def test_the_conversation_start_checks_for_it(self):
        import inspect
        from src import game_manager
        assert "_singers.packs()" in inspect.getsource(game_manager.GameStateManager.start_conversation)


class TestTheEmptyRosterAndTheActThatComesBack:
    """The game can send a roster with nobody in it (after a load) while singers are on stage;
    giving every act back made the re-deal hand settlers different acts."""

    def two(self, tmp_path):
        reg, bs = setup(tmp_path, extra_male=True)
        reg.register("03B37F", 0, "HumanRace", "Settler", POOL)
        reg.register("0A3BB5", 0, "HumanRace", "Settler", POOL)
        reg.register("0000C1", 0, "HumanRace", "Settler", POOL)
        return reg, bs

    def test_a_roster_of_nobody_keeps_the_acts(self, tmp_path):
        reg, bs = self.two(tmp_path)
        a = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        b = bs.assigned("0A3BB5", 0, "HumanRace", "Settler")
        assert bs.roster([]) == []
        assert bs.pack_of("03B37F") == a["id"] and bs.pack_of("0A3BB5") == b["id"]
        # reported again after the load: the same acts
        assert bs.assigned("03B37F", 0, "HumanRace", "Settler")["id"] == a["id"]
        assert bs.assigned("0A3BB5", 0, "HumanRace", "Settler")["id"] == b["id"]
        # a real roster later still gives back what it leaves out
        assert bs.roster(["0A3BB5"]) == ["03B37F"]

    def test_a_newcomer_may_take_an_unconfirmed_act(self, tmp_path):
        reg, bs = self.two(tmp_path)
        a = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        b = bs.assigned("0A3BB5", 0, "HumanRace", "Settler")       # both male acts taken
        bs.roster([])
        bs.assigned("0A3BB5", 0, "HumanRace", "Settler")           # one of them reports back
        c = bs.assigned("0000C1", 0, "HumanRace", "Settler")       # the newcomer gets the other's act
        assert c is not None and c["id"] == a["id"] and bs.pack_of("03B37F") is None
        assert bs.pack_of("0A3BB5") == b["id"]

    def test_a_settler_given_back_gets_the_same_act_again(self, tmp_path):
        reg, bs = self.two(tmp_path)
        a = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.assigned("0A3BB5", 0, "HumanRace", "Settler")
        assert bs.roster(["0A3BB5"]) == ["03B37F"]                 # a real roster without the first singer
        # both acts free again, re-dealt: the first singer gets their act back whatever the dice say
        bs.unassigned("0A3BB5")
        for seed in range(6):
            bs._rng = random.Random(seed)
            assert bs.assigned("03B37F", 0, "HumanRace", "Settler")["id"] == a["id"], seed
            bs.unassigned("03B37F")

    def test_the_previous_act_survives_a_restart(self, tmp_path):
        reg, bs = self.two(tmp_path)
        a = bs.assigned("03B37F", 0, "HumanRace", "Settler")
        bs.unassigned("03B37F")
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES,
                           rng=random.Random(5), fallback_root=tmp_path / "ss")
        assert again.assigned("03B37F", 0, "HumanRace", "Settler")["id"] == a["id"]




class TestTwoSetsOfLineFiles:
    """(MantellaBarSingers v12) One song's vocal played over the previous song's band: the game caches
    voice audio by file name. Consecutive songs go into alternate sets of line files."""

    def _singers(self, tmp_path, twins=True):
        from src.bar_singers import BarSingers
        voice_root = tmp_path / "mod" / "Sound" / "Voice" / "AkaSinger.esp"
        fallback = tmp_path / "ss" / "Sound" / "Voice" / "AkaSinger.esp"
        (fallback / "NPCFMagnolia").mkdir(parents=True)
        for line in (0x1737, 0x4C75):
            (fallback / "NPCFMagnolia" / f"{line:08X}_1.fuz").write_bytes(b"stock")
        lines = {"male": [], "female": [0x1737], "speaker_male": [], "speaker_female": [0x4C75],
                 "speaker_shared": {str(0x4C75): 0x1737}}
        if twins:
            lines["twins"] = {str(0x1737): 0x900, str(0x4C75): 0x930}
        return BarSingers(None, tmp_path / "packs", tmp_path / "state.json", voice_root=voice_root,
                          songlines=lines, fallback_root=fallback), voice_root

    def test_set_one_writes_the_twins_under_the_plugin_folder(self, tmp_path):
        singers, voice_root = self._singers(tmp_path)
        singers.use_set(1)
        assert singers.fill(None) == 2
        twins = voice_root.parent / "MantellaBarSingers.esp" / "MantellaSingerVoice"
        assert sorted(p.name for p in twins.iterdir()) == ["00000900_1.fuz", "00000930_1.fuz"]
        assert not (voice_root / "MantellaSingerVoice").exists()

    def test_set_zero_is_the_originals(self, tmp_path):
        singers, voice_root = self._singers(tmp_path)
        singers.use_set(0)
        assert singers.fill(None) == 2
        assert sorted(p.name for p in (voice_root / "MantellaSingerVoice").iterdir()) == ["00001737_1.fuz", "00004C75_1.fuz"]

    def test_an_older_plugin_without_twins_stays_on_set_zero(self, tmp_path):
        singers, voice_root = self._singers(tmp_path, twins=False)
        singers.use_set(1)
        singers.fill(None)
        assert (voice_root / "MantellaSingerVoice" / "00001737_1.fuz").exists()

    def test_going_down_puts_stock_in_both_sets(self, tmp_path):
        singers, voice_root = self._singers(tmp_path)
        assert singers.reset_to_stock() == 4

    def test_the_game_message_sets_it(self, tmp_path):
        singers, _ = self._singers(tmp_path)
        for bad in ("x", None, 7):
            singers.use_set(bad)
        assert singers._set == 0
        singers.use_set("1")
        assert singers._set == 1


    def test_a_flipped_set_is_filled_again_for_the_same_singer(self, tmp_path):
        """(review) a reload re-sends "live" for the singer already on stage with a flipped set: the new set
        must be written, not left holding the song from two songs ago."""
        singers, voice_root = self._singers(tmp_path)
        singers._live = ("123", "")
        singers.use_set(1)
        assert singers._live is None
        singers.use_set(1)
        assert singers._live is None


class TestTheSetIsUnknownAfterARestart:
    """After a server restart the game's set is not known until it says: a singer put on
    stage before then had the song in set 0 only, while the game may be on set 1."""

    def _singers(self, tmp_path):
        return TestTwoSetsOfLineFiles()._singers(tmp_path)

    def test_both_sets_until_the_game_says(self, tmp_path):
        singers, voice_root = self._singers(tmp_path)
        assert singers.live("0000C1") == 4                     # two lines, in both sets
        twins = voice_root.parent / "MantellaBarSingers.esp" / "MantellaSingerVoice"
        assert (voice_root / "MantellaSingerVoice").exists() and twins.exists()

    def test_one_set_once_the_game_has_said(self, tmp_path):
        singers, voice_root = self._singers(tmp_path)
        singers.use_set(0)
        assert singers.live("0000C1") == 2
        assert not (voice_root.parent / "MantellaBarSingers.esp" / "MantellaSingerVoice").exists()


class TestASaveThatMeetsAnOpenFile:
    """Windows refuses the swap while another thread reads the state file (the /singers page, the news).
    The act must still be saved, and the assignment must still finish."""

    def test_the_act_survives_a_restart(self, tmp_path, monkeypatch):
        import src.bar_singers as bars
        reg, bs = setup(tmp_path)
        reg.register("0000C1", 1, "HumanRace", "Settler", POOL)
        real, refused = bars.os.replace, []

        def busy(src, dst):
            if str(dst).endswith("singers_state.json") and len(refused) < 3:
                refused.append(dst)
                raise PermissionError(13, "The process cannot access the file")
            return real(src, dst)

        monkeypatch.setattr(bars.os, "replace", busy)
        pack = bs.assigned("0000C1", 1, "HumanRace", "Settler")
        assert pack is not None and refused
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES)
        assert again.pack_of("0000C1") == pack["id"]

    def test_a_file_held_for_long_is_written_with_the_next_change(self, tmp_path, monkeypatch):
        import src.bar_singers as bars
        reg, bs = setup(tmp_path, extra_male=True)
        bs.SAVE_TRIES = 2
        for r in ("0000D1", "0000D2"):
            reg.register(r, 0, "HumanRace", "Settler", POOL)
        real = bars.os.replace
        held = {"on": True}
        monkeypatch.setattr(bars.os, "replace", lambda s, d: (_ for _ in ()).throw(PermissionError(13, "busy"))
                            if held["on"] and str(d).endswith("singers_state.json") else real(s, d))
        first = bs.assigned("0000D1", 0, "HumanRace", "Settler")          # not saved, no error
        held["on"] = False
        second = bs.assigned("0000D2", 0, "HumanRace", "Settler")
        again = BarSingers(reg, tmp_path / "singers", tmp_path / "singers_state.json", tmp_path / "voice", SONGLINES)
        assert again.pack_of("0000D1") == first["id"] and again.pack_of("0000D2") == second["id"]


class TestTheSingerFixesOfTheReview:

    def _act(self, tmp_path):
        singers, voice_root = TestTwoSetsOfLineFiles()._singers(tmp_path)
        make_pack(tmp_path / "packs", "peggylee", "F", "Peggy Lee", ["Fever", "Is That All There Is"])
        singers._state["0000C1"] = {"pack": "peggylee", "before": {"assigned_name": "Corinne Ramsey"}}
        return singers, voice_root

    def test_a_song_ended_before_the_game_named_its_set_fills_both(self, tmp_path):
        singers, voice_root = self._act(tmp_path)
        singers.song_ended("0000C1")
        twins = voice_root.parent / "MantellaBarSingers.esp" / "MantellaSingerVoice"
        one = (voice_root / "MantellaSingerVoice" / "00001737_1.fuz").read_bytes()
        assert one.startswith(b"peggylee") and (twins / "00000900_1.fuz").read_bytes() == one

    def test_a_singer_who_just_left_is_not_put_back_on_stage(self, tmp_path):
        import src.bar_singers as bars
        singers, _ = self._act(tmp_path)
        singers._registry = SimpleNamespace(swap_persona=lambda *a, **k: None, lookup=lambda r: None)
        singers._state["0000C1"]["before"].update(voice_model="rand_f01", bio="A farmer.")
        singers.unassigned("0000C1")
        bars._stage.clear()
        singers.song_ended("0000C1")                    # the message that was still on its way
        assert bars._stage.get("ref_id") != "0000C1"

    def test_a_singer_put_back_on_the_microphone_is_on_stage_at_their_next_song(self, tmp_path):
        """Put back within two minutes while another singer held the stage (no "live" for them): their
        songs were taken for stragglers from when they left, and the stage did not show them."""
        import src.bar_singers as bars
        singers, _ = self._act(tmp_path)
        entry = SimpleNamespace(race="HumanRace", assigned_name="Corinne Ramsey", bio="A farmer.")
        singers._registry = SimpleNamespace(swap_persona=lambda *a, **k: None, lookup=lambda r: entry)
        singers._state["0000C1"]["before"].update(voice_model="rand_f01", bio="A farmer.")
        singers._persona = lambda ref, pack, before: dict(before)
        singers._prepare_voice = lambda *a, **k: None
        singers._voices_dir = None
        singers.unassigned("0000C1")
        assert singers.assigned("0000C1", 1, "HumanRace", "Settler", take_stage=False) is not None
        bars._stage.clear()
        singers.song_started("0000C1")
        assert bars._stage.get("ref_id") == "0000C1"

    def test_an_act_edit_reaches_the_stage_line(self, tmp_path):
        import src.bar_singers as bars
        singers, _ = self._act(tmp_path)
        singers._persona = lambda *a, **k: {}
        singers.packs()                                 # the edit is noticed against what was seen
        bars._stage.clear()
        bars._stage.update({"ref_id": "0000C1", "name": "Corinne Ramsey", "stage_name": "Peggy Lee",
                            "gender": "F", "title": "", "singing": True, "since": 0.0})
        meta = tmp_path / "packs" / "peggylee" / "singer.json"
        import os, time as _t
        meta.write_text(json.dumps({"id": "peggylee", "stage_name": "Miss Peggy", "gender": "F"}))
        os.utime(meta, (_t.time() + 5, _t.time() + 5))
        singers.packs()
        assert bars._stage["stage_name"] == "Miss Peggy"

    def test_a_held_song_file_goes_in_once_it_is_free(self, tmp_path, monkeypatch):
        import src.bar_singers as bars
        singers, voice_root = self._act(tmp_path)
        singers.use_set(0)
        singers.RETRY_DELAY = 0.05
        real, held = bars.os.replace, {"on": True}

        def busy(src, dst):
            if held["on"] and str(dst).endswith("00001737_1.fuz"):
                raise PermissionError(13, "in use")
            return real(src, dst)

        monkeypatch.setattr(bars.os, "replace", busy)
        singers.fill(singers.packs()["peggylee"], singers.packs()["peggylee"]["songs"][1])
        held["on"] = False
        import time as _t
        target = voice_root / "MantellaSingerVoice" / "00001737_1.fuz"
        for _ in range(60):
            if target.exists() and target.read_bytes().endswith(b"Is That All There Is"):
                break
            _t.sleep(0.05)
        assert target.read_bytes().endswith(b"Is That All There Is")


class TestInsideAModManager:
    """A list's singer mod sits in Mod Organizer's mods folder. The songs were written into it, so a player's own
    singer packs ended up in the mod - and in whatever was built from that folder. They go to Mod Organizer's
    overwrite folder instead; the mod is never written to."""

    def _list(self, tmp_path):
        mo2 = tmp_path / "list"
        (mo2 / "overwrite").mkdir(parents=True)
        (mo2 / "ModOrganizer.ini").write_text("[General]\n", encoding="utf-8")
        mod_voice = mo2 / "mods" / "MantellaBarSingers_v" / "Sound" / "Voice" / "AkaSinger.esp"
        (mod_voice / VOICE_FOLDER).mkdir(parents=True)
        for line in SONGLINES["male"] + SONGLINES["female"]:
            (mod_voice / VOICE_FOLDER / line_file(line)).write_bytes(b"shipped")
        ss = mo2 / "mods" / "Singing Settler" / "Sound" / "Voice" / "AkaSinger.esp"
        (ss / FALLBACK_FOLDER).mkdir(parents=True)
        for line in SONGLINES["male"] + SONGLINES["female"]:
            (ss / FALLBACK_FOLDER / line_file(line)).write_bytes(b"magnolia")
        reg = GenericNPCRegistry(str(tmp_path / "registry.json"))
        root = tmp_path / "singers"
        make_pack(root, "elvis", "M", "Elvis Presley", ["Blue Hawaii"])
        bs = BarSingers(reg, root, tmp_path / "singers_state.json", mod_voice, SONGLINES,
                        rng=random.Random(1), fallback_root=ss)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        overlay = mo2 / "overwrite" / "Sound" / "Voice" / "AkaSinger.esp" / VOICE_FOLDER
        return bs, mod_voice / VOICE_FOLDER, overlay

    def _shipped(self, folder):
        return {f.name: f.read_bytes() for f in folder.iterdir()}

    def test_a_song_goes_to_the_overwrite_folder_and_the_mod_is_left_alone(self, tmp_path):
        bs, mod, overlay = self._list(tmp_path)
        before = self._shipped(mod)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        assert self._shipped(mod) == before
        assert overlay.joinpath(line_file(SONGLINES["male"][0])).read_bytes().startswith(b"elvis")

    def test_the_server_going_down_leaves_the_mod_alone(self, tmp_path):
        bs, mod, overlay = self._list(tmp_path)
        before = self._shipped(mod)
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        bs.reset_to_stock()
        assert self._shipped(mod) == before
        assert overlay.joinpath(line_file(SONGLINES["male"][0])).read_bytes() == b"magnolia"

    def test_every_line_file_is_in_the_overwrite_folder_before_the_game_starts(self, tmp_path):
        """Mod Organizer shows the game only the files there when it launches: a song written to a new file in
        the overwrite folder later would not be heard."""
        bs, mod, overlay = self._list(tmp_path)
        made = bs.prepare_overlay()
        assert made == len(SONGLINES["male"]) + len(SONGLINES["female"])
        assert sorted(p.name for p in overlay.iterdir()) == sorted(p.name for p in mod.iterdir())
        assert bs.prepare_overlay() == 0          # once there, they are left alone

    def test_outside_a_mod_manager_the_songs_go_where_they_always_went(self, tmp_path):
        reg, bs = setup(tmp_path)
        reg.register("1A2B3C", 0, "HumanRace", "Settler", POOL)
        assert bs.prepare_overlay() == 0
        bs.assigned("1A2B3C", 0, "HumanRace", "Settler")
        bs.live("1A2B3C")
        assert (tmp_path / "voice" / VOICE_FOLDER / line_file(SONGLINES["male"][0])).read_bytes().startswith(b"elvis")
