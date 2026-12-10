"""A singer's pack made from a page ends up exactly as one made by hand, and nothing done to it is lost."""
import json

import pytest

from src import singer_maker as sm
from src import singer_packs
from tests.test_voice_library import clip


@pytest.fixture
def root(tmp_path):
    return tmp_path / "Mantella" / "singers"


def _files(folder):
    return sorted(str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file())


class TestANewSinger:
    def test_the_pack_is_what_the_builder_and_the_game_read(self, root):
        pid, fault = sm.new_singer(root, "  Peggy   Lee ", "female")
        assert (pid, fault) == ("peggylee", "")
        assert json.loads((root / "peggylee" / "singer.json").read_text(encoding="utf-8")) == {
            "id": "peggylee", "stage_name": "Peggy Lee", "gender": "F"}
        assert (root / "peggylee" / "songs").is_dir()

    def test_it_is_the_state_the_hand_made_import_leaves(self, root, tmp_path):
        """The command-line import of a folder of downloads and the page make the same pack."""
        downloads = tmp_path / "downloads"
        downloads.mkdir()
        song, voice = clip(seconds=6), clip(seconds=7, level=0.3)
        (downloads / "Peggy_Lee_-_Fever.wav").write_bytes(song)
        (downloads / "peggy lee voice.wav").write_bytes(voice)
        by_hand = tmp_path / "by_hand"
        singer_packs.import_flat(downloads, by_hand, {"peggylee": ("F", "Peggy Lee")}, log=lambda *_: None)
        sm.new_singer(root, "Peggy Lee", "female")
        assert sm.set_voice(root, "peggylee", voice, "whatever it was called.wav") == ""
        assert sm.add_song(root, "peggylee", song, "Peggy_Lee_-_Fever.wav") == ("Fever.wav", "")
        made, hand = root / "peggylee", by_hand / "peggylee"
        assert json.loads((made / "singer.json").read_text()) == json.loads((hand / "singer.json").read_text())
        assert (made / "voice.wav").read_bytes() == (hand / "voice.wav").read_bytes()
        assert [singer_packs.song_title(f.name) for f in (made / "songs").iterdir()] == \
               [singer_packs.song_title(f.name) for f in (hand / "songs").iterdir()] == ["Fever"]
        assert (made / "songs" / "Fever.wav").read_bytes() == (hand / "songs" / "Peggy_Lee_-_Fever.wav").read_bytes()

    @pytest.mark.parametrize("name, gender, said", [("", "female", "Give the singer a name"), ("?!", "male", "Give the singer a name"),
                                                    ("Peggy Lee", "", "male or female")])
    def test_no_name_or_no_gender_makes_nothing(self, root, name, gender, said):
        pid, fault = sm.new_singer(root, name, gender)
        assert pid == "" and said in fault and not root.exists()

    def test_the_same_name_twice_is_refused_and_a_clash_of_ids_gets_its_own(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        assert "already" in sm.new_singer(root, "peggy lee", "F")[1]
        assert sm.new_singer(root, "Peggy-Lee!", "F") == ("peggylee2", "")


class TestTheirVoice:
    def test_a_second_recording_moves_the_first_aside(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        first, second = clip(seconds=6), clip(seconds=8)
        assert sm.set_voice(root, "peggylee", first, "a.wav") == "" and sm.set_voice(root, "peggylee", second, "b.wav") == ""
        assert [f.name for f in (root / "peggylee").iterdir() if f.stem == "voice"] == ["voice.wav"]
        assert (root / "peggylee" / "voice.wav").read_bytes() == second
        kept = [p for p in sm.removed_folder(root).rglob("voice.wav")]
        assert len(kept) == 1 and kept[0].read_bytes() == first

    @pytest.mark.parametrize("what, name, said", [("short", "a.wav", "at least 5 seconds"), ("text", "a.wav", "could not be read as sound"),
                                                  ("clip", "a.txt", "kinds of file"), ("nothing", "a.wav", "Choose a recording")])
    def test_what_cannot_be_a_voice_is_refused_and_nothing_is_stored(self, root, what, name, said):
        sm.new_singer(root, "Peggy Lee", "F")
        data = {"short": clip(seconds=2), "text": b"words, not sound", "clip": clip(), "nothing": b""}[what]
        assert said in sm.set_voice(root, "peggylee", data, name)
        assert _files(root / "peggylee") == ["singer.json"]

    def test_a_singer_who_does_not_exist(self, root):
        assert sm.set_voice(root, "nobody", clip(), "a.wav") == "There is no such singer."
        assert sm.set_voice(root, "../peggylee", clip(), "a.wav") == "There is no such singer."


class TestTheirSongs:
    def test_a_song_is_named_for_its_title(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        assert sm.add_song(root, "peggylee", clip(seconds=6), "Peggy_Lee_-_Fever_(mp3.pm).wav") == ("Fever.wav", "")
        assert sm.add_song(root, "peggylee", clip(seconds=7), "anything.wav", title='Is That All There Is?') == \
            ("Is That All There Is.wav", "")
        assert [s["title"] for s in sm.songs(root, "peggylee")][-1] == "Is That All There Is"

    def test_the_same_recording_twice_is_one_song(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        song = clip(seconds=6)
        sm.add_song(root, "peggylee", song, "Fever.wav")
        name, fault = sm.add_song(root, "peggylee", song, "Fever again.wav")
        assert name == "" and "in the pack already, as Fever" in fault
        assert len(sm.songs(root, "peggylee")) == 1

    def test_another_recording_of_a_title_is_a_second_version_and_overwrites_nothing(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        one, two = clip(seconds=6), clip(seconds=9)
        sm.add_song(root, "peggylee", one, "Fever.wav")
        assert sm.add_song(root, "peggylee", two, "Fever.wav") == ("Fever (2).wav", "")
        folder = root / "peggylee" / "songs"
        assert (folder / "Fever.wav").read_bytes() == one and (folder / "Fever (2).wav").read_bytes() == two
        assert [s["title"] for s in sm.songs(root, "peggylee")] == ["Fever", "Fever"]     # two versions of one title

    def test_what_is_not_a_song_is_refused_by_its_name(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        assert "notes.txt" in sm.add_song(root, "peggylee", b"words", "notes.txt")[1]
        assert "could not be read as sound" in sm.add_song(root, "peggylee", b"words", "fake.mp3")[1]
        assert sm.songs(root, "peggylee") == []

    def test_a_title_cannot_leave_the_songs_folder(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        name, fault = sm.add_song(root, "peggylee", clip(seconds=6), "x.wav", title="..\\..\\singer")
        assert fault == "" and (root / "peggylee" / "songs" / name).is_file()
        assert json.loads((root / "peggylee" / "singer.json").read_text())["stage_name"] == "Peggy Lee"


class TestNothingIsLost:
    def test_a_removed_song_is_moved_aside_and_can_be_put_back(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        song = clip(seconds=6)
        sm.add_song(root, "peggylee", song, "Fever.wav")
        assert sm.remove_song(root, "peggylee", "Fever.wav") is True and sm.songs(root, "peggylee") == []
        [gone] = sm.removed(root)
        assert gone["what"] == "song removed" and gone["file"] == "Fever.wav"
        assert sm.put_back(root, gone["kept_as"]) == ""
        assert (root / "peggylee" / "songs" / "Fever.wav").read_bytes() == song and sm.removed(root) == []

    def test_a_removed_singer_goes_with_their_built_songs_and_comes_back_whole(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        sm.add_song(root, "peggylee", clip(seconds=6), "Fever.wav")
        (root / "peggylee" / "_built").mkdir()
        (root / "peggylee" / "_built" / "songs.json").write_text('{"songs": []}', encoding="utf-8")
        before = _files(root / "peggylee")
        assert sm.remove_singer(root, "peggylee") is True and not (root / "peggylee").exists()
        assert sm.new_singer(root, "Someone Else", "M")[1] == ""           # the rest goes on
        [gone] = sm.removed(root)
        assert sm.put_back(root, gone["kept_as"]) == "" and _files(root / "peggylee") == before

    def test_nothing_removed_is_read_as_a_pack(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        sm.remove_singer(root, "peggylee")
        assert [p.name for p in root.iterdir() if p.is_dir()] == []
        assert sm.removed_folder(root).parent == root.parent

    def test_putting_back_over_something_that_is_there_is_refused(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        sm.remove_singer(root, "peggylee")
        sm.new_singer(root, "Peggy Lee", "F")
        assert "again already" in sm.put_back(root, sm.removed(root)[0]["kept_as"])
        assert sm.put_back(root, "..\\..\\anything") == "That is not something that was removed."

    def test_everything_done_is_in_the_journal_with_a_fingerprint(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        song = clip(seconds=6)
        sm.set_voice(root, "peggylee", clip(seconds=7), "v.wav")
        sm.add_song(root, "peggylee", song, "Fever.wav")
        sm.remove_song(root, "peggylee", "Fever.wav")
        done = sm.journal(root)
        assert [e["action"] for e in done] == ["new singer", "voice", "song added", "song removed"]
        assert done[2]["sha1"] == sm.fingerprint(song) and all(e["at"] > 0 for e in done)

    def test_a_refused_upload_leaves_no_half_written_file(self, root):
        sm.new_singer(root, "Peggy Lee", "F")
        sm.add_song(root, "peggylee", b"words", "fake.mp3")
        assert not list(root.rglob("*.writing")) and _files(root / "peggylee") == ["singer.json"]
