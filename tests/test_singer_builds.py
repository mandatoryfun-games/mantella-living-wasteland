"""Pack builds asked for on a page: queued, written down as they go, never lost to a stop or a restart."""
import json

import pytest

from src import singer_builds as sb
from src import singer_maker as sm
from src import singer_packs
from tests.test_voice_library import clip


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "Mantella" / "singers"
    for name in ("Peggy Lee", "Nat King Cole"):
        pid, _ = sm.new_singer(root, name, "F" if "Peggy" in name else "M")
        for i, title in enumerate(("Fever", "Black Coffee", "Manana")):
            sm.add_song(root, pid, clip(seconds=5 + i + (0 if "Peggy" in name else 3)), f"{title}.wav")
    return root


class FakeTools:
    """Stands in for the minutes of work on one song (separating the vocal, lip-sync, encoding): a built song is
    one small file. fail: titles that cannot be built; stop_before / crash_before: a title the build ends at."""

    def __init__(self, fail=(), crash_before=None):
        self.fail, self.crash_before, self.built = set(fail), crash_before, []

    def song(self, src, built, tools, model_cache, log=print, used=None, backing_offset_ms=0):
        title = singer_packs.song_title(src.name)
        if title == self.crash_before:
            raise KeyboardInterrupt("the server was closed")
        if title in self.fail:
            log(f"    {src.name}: the vocal could not be separated - skipped")
            return None
        sid = singer_packs.unique_id(singer_packs.slug(title), used if used is not None else set())
        built.mkdir(parents=True, exist_ok=True)
        (built / f"{sid}.fuz").write_bytes(b"FUZE" + src.read_bytes()[:16])
        self.built.append(title)
        return {"id": sid, "title": title, "file": f"{sid}.fuz", "duration": 5.0, "lyrics": "la " * 20,
                "instrumental": False, "source": src.name, "mix": singer_packs.MIX, "backing": f"{sid}_backing.fuz",
                "backing_offset_ms": 0}


@pytest.fixture
def tools(monkeypatch, tmp_path):
    fake = FakeTools()
    monkeypatch.setattr(singer_packs, "build_song", lambda *a, **k: fake.song(*a, **k))
    monkeypatch.setattr(singer_packs, "build_voice", lambda pack, voices, log=print: None)
    monkeypatch.setattr(singer_packs, "add_backing", lambda *a, **k: None)
    return fake


def _build(tmp_path):
    def build(pack, before_song, after_song, log):
        return singer_packs.build_pack(pack, tmp_path / "voices", tmp_path / "tools", {}, log=log,
                                       before_song=before_song, after_song=after_song)
    return build


def _queue(root, tmp_path, **kw):
    return sb.Builds(root, build=_build(tmp_path), start_thread=False, sleep=lambda s: None, **kw)


def _listed(root, pid):
    return [s["title"] for s in json.loads((root / pid / "_built" / "songs.json").read_text(encoding="utf-8"))["songs"]]


class TestABuild:
    def test_a_pack_is_built_and_says_so(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        assert builds.request("peggylee") == ""
        assert builds.status("peggylee")["state"] == sb.QUEUED
        builds.run_queue()
        done = builds.status("peggylee")
        assert done["state"] == sb.DONE and done["built"] == 3 and done["songs"] == 3 and done["fault"] == ""
        assert sorted(_listed(root, "peggylee")) == ["Black Coffee", "Fever", "Manana"]

    def test_builds_run_one_after_the_other_in_the_order_asked(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        builds.request("natkingcole")
        builds.request("peggylee")
        builds.run_queue()
        assert [builds.status(p)["state"] for p in ("natkingcole", "peggylee")] == [sb.DONE, sb.DONE]
        assert builds.status("natkingcole")["started"] <= builds.status("peggylee")["started"]

    def test_asking_twice_or_for_nobody_is_refused(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        builds.request("peggylee")
        assert "under way already" in builds.request("peggylee")
        assert builds.request("nobody") == "There is no such singer."

    def test_a_song_that_cannot_be_built_is_named_and_the_rest_are_built(self, root, tmp_path, tools):
        tools.fail = {"Black Coffee"}
        builds = _queue(root, tmp_path)
        builds.request("peggylee")
        builds.run_queue()
        done = builds.status("peggylee")
        assert done["state"] == sb.DONE and done["built"] == 2 and done["skipped"] == ["Black Coffee.wav"]
        assert any("Black Coffee.wav" in line for line in done["log"])
        assert sorted(_listed(root, "peggylee")) == ["Fever", "Manana"]

    def test_a_build_that_cannot_start_says_why(self, root, tmp_path):
        def no_tools(pack, before_song, after_song, log):
            raise RuntimeError("Cannot build yet: FaceFXWrapper.exe: not in any known folder")
        builds = sb.Builds(root, build=no_tools, start_thread=False)
        builds.request("peggylee")
        builds.run_queue()
        failed = builds.status("peggylee")
        assert failed["state"] == sb.FAILED and "FaceFXWrapper.exe" in failed["fault"]
        assert builds.request("peggylee") == ""                    # and can be asked for again


class TestNothingIsLost:
    def test_a_build_closed_mid_way_keeps_what_it_built_and_goes_on_from_there(self, root, tmp_path, tools):
        """The list of built songs was written only at the end: closing the server during the third song
        threw the first two away."""
        tools.crash_before = "Manana"
        builds = _queue(root, tmp_path)
        builds.request("peggylee")
        with pytest.raises(KeyboardInterrupt):
            builds.run_queue()
        assert sorted(_listed(root, "peggylee")) == ["Black Coffee", "Fever"]
        assert json.loads((root / sb.STATE_FILE).read_text(encoding="utf-8"))["peggylee"]["state"] == sb.BUILDING

        tools.crash_before, tools.built = None, []
        after_restart = _queue(root, tmp_path)                     # the server starts again
        assert after_restart.resume_unfinished() == ["peggylee"]
        after_restart.run_queue()
        assert tools.built == ["Manana"]                           # nothing is built twice
        assert sorted(_listed(root, "peggylee")) == ["Black Coffee", "Fever", "Manana"]
        assert after_restart.status("peggylee")["state"] == sb.DONE

    def test_a_stopped_build_ends_after_its_song_and_keeps_it(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        real = tools.song

        def stop_after_first(*a, **k):
            song = real(*a, **k)
            builds.stop("peggylee")
            return song

        tools.song = stop_after_first
        builds.request("peggylee")
        builds.run_queue()
        assert builds.status("peggylee")["state"] == sb.STOPPED and len(_listed(root, "peggylee")) == 1
        tools.song = real
        builds.request("peggylee")
        builds.run_queue()
        assert len(_listed(root, "peggylee")) == 3 and builds.status("peggylee")["built"] == 2

    def test_a_queued_build_can_be_stopped_before_it_starts(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        builds.request("peggylee")
        assert builds.stop("peggylee") is True and builds.stop("peggylee") is False
        builds.run_queue()
        assert builds.status("peggylee")["state"] == sb.STOPPED and tools.built == []

    def test_the_list_before_a_build_is_kept_and_can_be_gone_back_to(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        builds.request("peggylee")
        builds.run_queue()
        sm.add_song(root, "peggylee", clip(seconds=11), "Why Dont You Do Right.wav")
        builds.request("peggylee")
        builds.run_queue()
        assert len(_listed(root, "peggylee")) == 4
        assert singer_packs.go_back(root / "peggylee") is True and len(_listed(root, "peggylee")) == 3
        assert singer_packs.go_back(root / "peggylee") is True and len(_listed(root, "peggylee")) == 4
        assert singer_packs.go_back(root / "natkingcole") is False                  # never built: nothing earlier

    def test_the_game_never_reads_half_a_list(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path)
        seen = []
        real = tools.song

        def look(*a, **k):
            listed = root / "peggylee" / "_built" / "songs.json"
            if listed.exists():
                seen.append(len(json.loads(listed.read_text(encoding="utf-8"))["songs"]))
            return real(*a, **k)

        tools.song = look
        builds.request("peggylee")
        builds.run_queue()
        assert seen == [1, 2] and not list((root / "peggylee" / "_built").glob("*.writing"))


class TestWhileAConversationRuns:
    def test_a_build_waits_and_goes_on_when_it_is_over(self, root, tmp_path, tools):
        talking = {"left": 3}
        states = []

        def busy():
            talking["left"] -= 1
            return talking["left"] >= 0

        builds = _queue(root, tmp_path, busy=busy)
        builds._sleep = lambda s: states.append(builds.status("peggylee")["state"])
        builds.request("peggylee")
        builds.run_queue()
        assert states and set(states) == {sb.WAITING}
        assert builds.status("peggylee")["state"] == sb.DONE and len(tools.built) == 3

    def test_closing_the_server_while_it_waits_leaves_it_queued_for_the_next_start(self, root, tmp_path, tools):
        builds = _queue(root, tmp_path, busy=lambda: True)
        builds._sleep = lambda s: builds.close()
        builds.request("peggylee")
        builds.run_queue()
        assert builds.status("peggylee")["state"] == sb.QUEUED and tools.built == []
        assert _queue(root, tmp_path).resume_unfinished() == ["peggylee"]
