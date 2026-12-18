"""Bar singer packs (src/singer_packs.py): a real artist's voice and songs for
one generic settler.

Nothing here runs ffmpeg, Whisper or FaceFX: the tool calls them through
`_run` / `transcribe`, which the tests replace. What is pinned down: how a
flat folder of downloads becomes packs, how titles are read and repeats
dropped, instrumentals, and that a pack's voice reference ends up named
singer_<id> in OmniVoice's folder and manifest.
"""
import json
import pathlib
import struct
import wave

import pytest

from src import singer_packs as sp


def make_wav(path, seconds=1.0, rate=44100):
    n = int(seconds * rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * n)


class TestNames:

    @pytest.mark.parametrize("name, title", [
        ("Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3", "Love Me Tender"),
        ("Elvis_Presley_-_Love_Me_Tender_(mp3.pm) (1).mp3", "Love Me Tender"),
        ("Peggy_Lee_-_Why_Don_t_You_Do_Right_(mp3.pm).mp3", "Why Don t You Do Right"),
        ("Plain Song.mp3", "Plain Song"),
    ])
    def test_titles(self, name, title):
        assert sp.song_title(name) == title

    def test_artist_and_repeats(self):
        assert sp.artist_of("Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3") == "elvis presley"
        assert sp.artist_of("elvisvoice.mp3") == ""
        assert sp.song_key("Love Me Tender") == sp.song_key("Love me tender")


class TestImport:

    def test_a_flat_folder_becomes_one_pack_per_singer(self, tmp_path):
        src = tmp_path / "flat"
        src.mkdir()
        for f in ("elvisvoice.mp3", "Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3", "peggyleevoice.mp3",
                  "Peggy_Lee_-_Why_Don_t_You_Do_Right_(mp3.pm).mp3", "notes.txt"):
            (src / f).write_bytes(b"x")
        root = tmp_path / "singers"
        sp.import_flat(src, root, {"elvis": ("M", "Elvis Presley"), "peggylee": ("F", "Peggy Lee")}, log=lambda *_: None)
        assert (root / "elvis" / "voice.mp3").exists() and (root / "peggylee" / "voice.mp3").exists()
        assert [f.name for f in (root / "elvis" / "songs").iterdir()] == ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"]
        assert [f.name for f in (root / "peggylee" / "songs").iterdir()] == ["Peggy_Lee_-_Why_Don_t_You_Do_Right_(mp3.pm).mp3"]
        meta = json.loads((root / "peggylee" / "singer.json").read_text())
        assert meta == {"id": "peggylee", "stage_name": "Peggy Lee", "gender": "F"}

    def test_the_pack_mirrors_the_folder_and_skips_instrumentals(self, tmp_path):
        src = tmp_path / "flat"
        src.mkdir()
        for f in ("elvisvoice.mp3", "Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3",
                  "Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3",
                  "Elvis_Presley_-_Can_t_Help_Falling_In_Love_Instrumental_(mp3.pm).mp3"):
            (src / f).write_bytes(b"x")
        root = tmp_path / "singers"
        sp.import_flat(src, root, {"elvis": ("M", "Elvis Presley")}, log=lambda *_: None)
        (src / "Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3").unlink()     # deleted by the user
        sp.import_flat(src, root, {"elvis": ("M", "Elvis Presley")}, log=lambda *_: None)
        assert [f.name for f in (root / "elvis" / "songs").iterdir()] == ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"]


class TestBuild:

    def _fake_tools(self, monkeypatch, lyrics):
        """A conversion writes a wav, FaceFX a lip, xWMAEncode an xwm, fuz_extractor the fuz. A conversion is
        noted in self.ran in the shape of the command line it used to be: [..., "-af", the filter chain, ...]."""
        self.ran = []
        import sys
        monkeypatch.setattr(sp, "DEMUCS_PYTHON", sys.executable)        # the vocal can be taken out here

        def fake_convert(source, target, rate, channels=1, filters="", max_seconds=None):
            self.ran.append(["convert", str(source)] + (["-af", filters] if filters else []) + [str(rate), str(target)])
            make_wav(target, 3.0, rate)
            return True
        monkeypatch.setattr(sp, "_convert", fake_convert)

        def fake_run(cmd, **kw):
            exe = pathlib.Path(cmd[0]).name.lower()
            self.ran.append([str(c) for c in cmd])
            if "demucs" in cmd:
                out = pathlib.Path(cmd[cmd.index("-o") + 1]) / "htdemucs" / "stereo"
                out.mkdir(parents=True, exist_ok=True)
                make_wav(out / "vocals.wav", 3.0)
                make_wav(out / "no_vocals.wav", 3.0)
            elif exe == "facefxwrapper.exe":
                pathlib.Path(cmd[6]).write_bytes(b"LIP")
            elif exe == "xwmaencode.exe":
                pathlib.Path(cmd[2]).write_bytes(b"XWM")
            elif exe == "fuz_extractor.exe":
                pathlib.Path(cmd[2]).write_bytes(b"FUZE")
            return None
        monkeypatch.setattr(sp, "_run", fake_run)
        monkeypatch.setattr(sp, "transcribe", lambda wav, cache: lyrics.pop(0))

    def _pack(self, tmp_path, songs):
        pack = tmp_path / "singers" / "elvis"
        (pack / "songs").mkdir(parents=True)
        (pack / "singer.json").write_text(json.dumps({"id": "elvis", "stage_name": "Elvis Presley", "gender": "M"}))
        (pack / "voice.mp3").write_bytes(b"x")
        for s in songs:
            (pack / "songs" / s).write_bytes(s.encode())       # each file its own recording
        return pack

    def test_voice_songs_repeats_and_instrumentals(self, tmp_path, monkeypatch):
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3",
                                     "Elvis_Presley_-_Love_Me_Tender_(mp3.pm) (1).mp3",
                                     "Elvis_Presley_-_Can_t_Help_Falling_In_Love_Instrumental_(mp3.pm).mp3"])
        # the (1) copy is the same download twice: identical bytes
        (pack / "songs" / "Elvis_Presley_-_Love_Me_Tender_(mp3.pm) (1).mp3").write_bytes(
            (pack / "songs" / "Elvis_Presley_-_Love_Me_Tender_(mp3.pm).mp3").read_bytes())
        # sorted order: the instrumental first, then the two Love Me Tenders (the second is a repeat)
        self._fake_tools(monkeypatch, ["", "love me tender love me sweet never let me go you have made my life complete"])
        voices = tmp_path / "voices"
        out = sp.build_pack(pack, voices, tmp_path / "tools", {}, log=lambda *_: None)
        assert out["voice"] == "singer_elvis" and (voices / "singer_elvis.wav").exists()
        titles = {s["title"]: s for s in out["songs"]}
        assert set(titles) == {"Can t Help Falling In Love Instrumental", "Love Me Tender"}
        assert titles["Can t Help Falling In Love Instrumental"]["instrumental"]
        assert not titles["Love Me Tender"]["instrumental"] and titles["Love Me Tender"]["duration"] == 3.0
        assert (pack / "_built" / titles["Love Me Tender"]["file"]).exists()
        assert titles["Love Me Tender"]["mix"] == "vocals"
        saved = json.loads((pack / "_built" / "songs.json").read_text())
        assert saved["gender"] == "M" and len(saved["songs"]) == 2

    def test_a_built_song_is_not_rebuilt(self, tmp_path, monkeypatch):
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"])
        self._fake_tools(monkeypatch, ["night and you and blue hawaii the night is heavenly and you are heaven to me"])
        sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        # no lyrics left to hand out: a rebuild that transcribed again would fail
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        assert [s["title"] for s in out["songs"]] == ["Blue Hawaii"]

    def test_the_band_is_kept_as_a_second_file(self, tmp_path, monkeypatch):
        # plugin v6: Singing Settler's Active Speakers play the backing while the
        # singer sings the vocal; without the speakers there are only vocals
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"])
        self._fake_tools(monkeypatch, ["night and you and blue hawaii the night is heavenly and you are heaven to me"])
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        song = out["songs"][0]
        assert song["backing"] == "bluehawaii_backing.fuz" and song["backing_offset_ms"] == 0
        assert (pack / "_built" / "bluehawaii_backing.fuz").exists()
        assert (pack / "_built" / "bluehawaii_backing.flac").exists()        # kept: a new offset needs no new split
        assert song["file"] == "bluehawaii.fuz"                              # the vocal, as before

    def test_a_pack_built_before_gets_its_backing_without_being_redone(self, tmp_path, monkeypatch):
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"])
        self._fake_tools(monkeypatch, ["night and you and blue hawaii the night is heavenly and you are heaven to me"])
        sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        built = pack / "_built"
        old = json.loads((built / "songs.json").read_text())
        for key in ("backing", "backing_offset_ms"):                         # as a pack built before backings looks
            old["songs"][0].pop(key)
        (built / "songs.json").write_text(json.dumps(old))
        (built / "bluehawaii_backing.fuz").unlink()
        (built / "bluehawaii_backing.flac").unlink()
        vocal_before = (built / "bluehawaii.fuz").stat().st_mtime_ns
        # no lyrics left: a rebuild of the song itself would fail on transcribe
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        assert out["songs"][0]["backing"] == "bluehawaii_backing.fuz"
        assert (built / "bluehawaii_backing.fuz").exists()
        assert (built / "bluehawaii.fuz").stat().st_mtime_ns == vocal_before

    def test_a_new_offset_redoes_only_the_backing_and_needs_no_new_split(self, tmp_path, monkeypatch):
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Blue_Hawaii_(mp3.pm).mp3"])
        self._fake_tools(monkeypatch, ["night and you and blue hawaii the night is heavenly and you are heaven to me"])
        sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        self.ran.clear()
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None,
                            backing_offset_ms=150)
        assert out["songs"][0]["backing_offset_ms"] == 150
        assert not any("demucs" in c for c in self.ran)                      # from the kept copy
        later = next(c for c in self.ran if "-af" in c and "loudnorm=I=-21" in c[c.index("-af") + 1])
        assert "adelay=150" in later[later.index("-af") + 1]
        self.ran.clear()
        sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None, backing_offset_ms=-80)
        earlier = next(c for c in self.ran if "-af" in c and "loudnorm=I=-21" in c[c.index("-af") + 1])
        assert earlier[earlier.index("-af") + 1].startswith("atrim=start=0.080")
        self.ran.clear()
        sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None, backing_offset_ms=-80)
        assert not any("loudnorm=I=-21" in " ".join(c) for c in self.ran)    # same offset again: nothing to do

    def test_manifest_gets_each_name_once(self, tmp_path):
        m = tmp_path / "manifest.txt"
        m.write_text("rand_f01\n")
        assert sp.add_to_manifest(["singer_elvis"], m) == ["singer_elvis"]
        assert sp.add_to_manifest(["singer_elvis"], m) == []
        assert m.read_text().split() == ["rand_f01", "singer_elvis"]

    def test_two_recordings_of_one_title_are_both_built(self, tmp_path, monkeypatch):
        # the same title from two different downloads (a "(1)" name, different bytes)
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Love_Me_Tender.mp3", "Elvis_Presley_-_Love_Me_Tender (1).mp3"])
        self._fake_tools(monkeypatch, ["love me tender love me sweet never let me go you have made my life complete"] * 2)
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        assert [s["title"] for s in out["songs"]] == ["Love Me Tender", "Love Me Tender"]
        assert sorted(s["file"] for s in out["songs"]) == ["lovemetender.fuz", "lovemetender2.fuz"]
        assert len({s["sha1"] for s in out["songs"]}) == 2

    def test_titles_that_slug_alike_get_their_own_files(self, tmp_path, monkeypatch):
        pack = self._pack(tmp_path, ["Elvis_Presley_-_Love_Me_Tender.mp3", "Elvis_Presley_-_Loveme_Tender.mp3"])
        self._fake_tools(monkeypatch, ["love me tender love me sweet never let me go you have made my life complete"] * 2)
        out = sp.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=lambda *_: None)
        files = sorted(s["file"] for s in out["songs"])
        assert files == ["lovemetender.fuz", "lovemetender2.fuz"]

    def test_unique_id(self):
        assert sp.unique_id("abc", set()) == "abc"
        assert sp.unique_id("abc", {"abc", "abc2"}) == "abc3"


def test_singer_arg_needs_m_or_f(tmp_path, capsys):
    assert sp.parse_singer_arg('elvis:M:"Elvis Presley"') == ("elvis", "M", "Elvis Presley")
    assert sp.parse_singer_arg("peggy:f:Peggy Lee") == ("peggy", "F", "Peggy Lee")
    assert sp.parse_singer_arg("tinytim:M") == ("tinytim", "M", "tinytim")
    with pytest.raises(ValueError, match='jimmydurante:M:"Jimmy Durante"'):
        sp.parse_singer_arg('jimmydurante:"Jimmy Durante"')
    with pytest.raises(ValueError, match="letters and digits"):
        sp.parse_singer_arg('jimmy durante:M:"Jimmy Durante"')
    # main() stops before touching any folder
    rc = sp.main(["import", "--from", str(tmp_path / "none"), "--root", str(tmp_path / "packs"),
                  "--singer", 'jimmydurante:"Jimmy Durante"'])
    assert rc == 2
    assert "must be M or F" in capsys.readouterr().out
    assert not (tmp_path / "packs").exists()
