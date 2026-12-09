"""A singer is made, built and changed on the Bar Singers page: no folder, file or command is touched by hand."""
import json

import pytest

from src import singer_builds, singer_maker, singer_packs, singer_tools
from src.ui.singers_page import build_singers_html
from tests.test_voice_library import clip


@pytest.fixture
def site(default_config, tmp_path, monkeypatch):
    """The page's routes over a singers folder of their own, with the build tools stood in for."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from src.ui.start_ui import StartUI
    root = tmp_path / "Mantella" / "singers"
    root.mkdir(parents=True)
    monkeypatch.setattr(singer_packs, "default_root", lambda: root)
    builds = singer_builds.Builds(root, build=lambda pack, before, after, log: {"songs": []}, start_thread=False)
    monkeypatch.setattr(singer_builds, "builds_for", lambda r: builds)
    installed = {"yes": True}
    monkeypatch.setattr(singer_tools, "separator_python", lambda save, r: "python.exe" if installed["yes"] else "")
    installer = singer_tools.Installer(default_config.save_folder, root, install_fn=lambda *a, **k: "", start_thread=False)
    monkeypatch.setattr(singer_tools, "installer_for", lambda save, r: installer)
    app = FastAPI()
    StartUI(default_config).add_route_to_server(app)
    return TestClient(app), root, builds, installed


def _new(client, name="Peggy Lee", gender="F", voice=None, songs=None):
    files = []
    if voice is not False:
        files.append(("voice", ("talking.wav", voice or clip(seconds=7), "audio/wav")))
    for i, song in enumerate(songs if songs is not None else [clip(seconds=6), clip(seconds=8)]):
        files.append(("songs", (["Fever.wav", "Black Coffee.wav", "Manana.wav"][i], song, "audio/wav")))
    return client.post("/singers/new", data={"stage_name": name, "gender": gender}, files=files)


class TestMakingASinger:
    def test_one_form_makes_the_singer_and_starts_their_build(self, site):
        client, root, builds, _ = site
        reply = _new(client)
        assert reply.status_code == 200 and "Peggy Lee is made. Their songs are being built now." in reply.text
        assert json.loads((root / "peggylee" / "singer.json").read_text())["stage_name"] == "Peggy Lee"
        assert (root / "peggylee" / "voice.wav").is_file()
        assert sorted(p.name for p in (root / "peggylee" / "songs").iterdir()) == ["Black Coffee.wav", "Fever.wav"]
        assert builds.status("peggylee")["state"] == singer_builds.QUEUED
        assert "id='singer-peggylee'" in reply.text

    def test_without_the_tools_the_singer_is_made_and_the_page_says_what_is_next(self, site):
        client, root, builds, installed = site
        installed["yes"] = False
        reply = _new(client)
        assert "Install the singer tools at the top of the page" in reply.text
        assert builds.status("peggylee") == {} and (root / "peggylee" / "singer.json").is_file()

    @pytest.mark.parametrize("kw, said", [({"name": ""}, "Give the singer a name"), ({"gender": ""}, "male or female"),
                                          ({"voice": False}, "recording of them talking"), ({"songs": []}, "at least one song"),
                                          ({"voice": clip(seconds=2)}, "at least 5 seconds")])
    def test_a_form_that_cannot_make_a_singer_leaves_none_and_says_why(self, site, kw, said):
        client, root, _, _ = site
        reply = _new(client, **kw)
        assert reply.status_code == 400 and said in reply.text
        assert [p.name for p in root.iterdir() if p.is_dir()] == []
        if kw.get("name") != "":
            assert "value='Peggy Lee'" in reply.text               # what was typed is still there

    def test_a_file_that_is_not_a_song_is_named_and_the_rest_are_used(self, site):
        client, root, _, _ = site
        reply = _new(client, songs=[clip(seconds=6), b"these are words"])
        assert "Peggy Lee is made." in reply.text and "Not used:" in reply.text and "Black Coffee.wav" in reply.text
        assert [p.name for p in (root / "peggylee" / "songs").iterdir()] == ["Fever.wav"]


class TestChangingASinger:
    def test_songs_are_added_taken_out_and_put_back(self, site):
        client, root, _, _ = site
        _new(client, songs=[clip(seconds=6)])
        added = client.post("/singers/songs", data={"folder": "peggylee"},
                            files=[("songs", ("Manana.wav", clip(seconds=9), "audio/wav"))])
        assert "1 song added" in added.text and (root / "peggylee" / "songs" / "Manana.wav").is_file()
        gone = client.post("/singers/song/remove", data={"folder": "peggylee", "file": "Manana.wav"})
        assert "Manana.wav is taken out" in gone.text and not (root / "peggylee" / "songs" / "Manana.wav").exists()
        kept = singer_maker.removed(root)[0]["kept_as"]
        back = client.post("/singers/putback", data={"kept_as": kept})
        assert "Put back." in back.text and (root / "peggylee" / "songs" / "Manana.wav").is_file()

    def test_a_build_is_asked_for_and_stopped_from_the_page(self, site):
        client, root, builds, _ = site
        _new(client)
        builds.stop("peggylee")
        assert "The build has started." in client.post("/singers/build", data={"folder": "peggylee"}).text
        assert builds.status("peggylee")["state"] == singer_builds.QUEUED
        client.post("/singers/stop", data={"folder": "peggylee"})
        assert builds.status("peggylee")["state"] == singer_builds.STOPPED

    def test_a_removed_singer_is_gone_from_the_page_and_listed_to_put_back(self, site):
        client, root, _, _ = site
        _new(client)
        reply = client.post("/singers/remove", data={"folder": "peggylee"})
        assert "The singer is removed" in reply.text and "id='singer-peggylee'" not in reply.text
        assert "id='removed'" in reply.text and not (root / "peggylee").exists()

    def test_the_page_tells_how_a_build_is_going(self, site):
        client, _, builds, _ = site
        _new(client)
        now = client.get("/singers/status").json()
        assert now["builds"]["peggylee"]["state"] == singer_builds.QUEUED and now["tools"]["installed"] is True


class TestThePage:
    def test_nothing_on_it_asks_for_a_file_a_folder_or_a_command(self, tmp_path):
        """The page told a player to make folders, write a JSON file and run a command with flags."""
        root = tmp_path / "singers"
        singer_maker.new_singer(root, "Peggy Lee", "F")
        page = build_singers_html(root, tmp_path / "none.json")
        for word in ("singer.json", "songs.json", ".bat", "--demucs", "--voices", "ffmpeg", "pip install", "config.ini", "folder in <code>"):
            assert word not in page, word
        assert "action='/singers/new'" in page and "name='songs'" in page and "multiple" in page

    def test_tools_that_are_not_installed_are_offered_first_and_building_waits_for_them(self, tmp_path):
        root = tmp_path / "singers"
        singer_maker.new_singer(root, "Peggy Lee", "F")
        singer_maker.add_song(root, "peggylee", clip(seconds=6), "Fever.wav")
        page = build_singers_html(root, tmp_path / "none.json", tools={"installed": False})
        assert page.index("id='tools'") < page.index("id='new'") and "action='/singers/tools/install'" in page
        assert "action='/singers/build'" not in page and "Install the singer tools (top of the page)" in page
        ready = build_singers_html(root, tmp_path / "none.json", tools={"installed": True})
        assert "id='tools'" not in ready and "Build 1 new song" in ready

    def test_a_build_under_way_is_shown_with_its_song_and_a_way_to_stop_it(self, tmp_path):
        root = tmp_path / "singers"
        singer_maker.new_singer(root, "Peggy Lee", "F")
        page = build_singers_html(root, tmp_path / "none.json",
                                  builds={"peggylee": {"state": "building", "song": "Fever.wav"}})
        assert "Being built: Fever.wav" in page and "action='/singers/stop'" in page and "data-live='build'" in page
        failed = build_singers_html(root, tmp_path / "none.json",
                                    builds={"peggylee": {"state": "failed", "fault": "the lip tool <b>stopped</b>"}})
        assert "The build stopped: the lip tool &lt;b&gt;stopped&lt;/b&gt;" in failed
