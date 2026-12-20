"""The vocal separator is installed from a page: whole or not at all, the same on every PC."""
import json
from pathlib import Path

import pytest

from src import singer_packs, singer_tools as st


class FakeRunner:
    """Stands in for the minutes of downloading: a command makes what the real one would. fail_at: the step
    (0-based) whose command fails; no_vocal: the trial split gives nothing."""

    def __init__(self, save, fail_at=None, no_vocal=False):
        self.save, self.fail_at, self.no_vocal, self.ran = Path(save), fail_at, no_vocal, []

    def __call__(self, cmd):
        cmd = [str(c) for c in cmd]
        self.ran.append(cmd)
        if self.fail_at is not None and len(self.ran) - 1 == self.fail_at:
            return 1, "collecting...\nERROR: Could not find a version that satisfies the requirement"
        if cmd[1:3] == ["-m", "venv"]:
            scripts = Path(cmd[3]) / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").write_bytes(b"MZ")
        if "demucs" in cmd and "-o" in cmd and not self.no_vocal:
            out = Path(cmd[cmd.index("-o") + 1]) / "htdemucs" / "sample"
            out.mkdir(parents=True)
            (out / "vocals.wav").write_bytes(b"RIFF")
        return 0, "ok"


@pytest.fixture
def save(tmp_path):
    (tmp_path / "Mantella" / "singers").mkdir(parents=True)
    return tmp_path / "Mantella"


class TestInstalling:
    def test_it_ends_with_a_separator_that_has_split_a_sound(self, save):
        run = FakeRunner(save)
        said = []
        assert st.install(save, save / "singers", run=run, gpu=False, log=said.append, base_python="python") == ""
        assert st.installed(save) and st.separator_python(save, save / "singers") == str(st.python_of(save))
        assert [c[1:3] for c in run.ran] == [["-m", "venv"], ["-m", "pip"], ["-m", "pip"], ["-m", "demucs"]]
        marker = json.loads((st.folder_for(save) / st.MARKER).read_text(encoding="utf-8"))
        assert marker["versions"] == st.PINS and marker["gpu"] is False
        assert said[-1] == "Installed." and not (st.folder_for(save) / "first_split").exists()
        # the builder now finds it for this singers folder
        assert singer_packs.resolve_build_paths(save / "singers")["demucs_python"] == str(st.python_of(save))

    def test_the_versions_are_the_pinned_ones_and_a_graphics_card_gets_its_build(self, save):
        plain, card = st.steps(save, gpu=False, base_python="python"), st.steps(save, gpu=True, base_python="python")
        assert "torch==2.11.0" in plain[1][1] and "--index-url" not in plain[1][1]
        assert card[1][1][-2:] == ["--index-url", st.GPU_INDEX]
        assert "demucs==4.1.0" in plain[2][1]

    @pytest.mark.parametrize("fail_at", [0, 1, 2])
    def test_a_step_that_fails_leaves_nothing_that_counts_as_installed(self, save, fail_at):
        fault = st.install(save, save / "singers", run=FakeRunner(save, fail_at=fail_at), gpu=False, base_python="python")
        assert "failed (ERROR: Could not find a version" in fault
        assert not st.installed(save) and st.separator_python(save, save / "singers") == ""
        assert "demucs_python" not in singer_packs.load_settings(save / "singers")

    def test_a_separator_that_cannot_split_is_not_installed(self, save):
        fault = st.install(save, save / "singers", run=FakeRunner(save, no_vocal=True), gpu=False, base_python="python")
        assert "could not split a sound" in fault and not st.installed(save)

    def test_trying_again_starts_from_an_empty_folder(self, save):
        st.install(save, save / "singers", run=FakeRunner(save, fail_at=2), gpu=False, base_python="python")
        (st.folder_for(save) / "left_over.txt").write_text("from the failed try")
        again = FakeRunner(save)
        assert st.install(save, save / "singers", run=again, gpu=False, base_python="python") == ""
        assert st.installed(save) and not (st.folder_for(save) / "left_over.txt").exists()

    def test_once_installed_nothing_is_run_again(self, save):
        st.install(save, save / "singers", run=FakeRunner(save), gpu=False, base_python="python")
        again = FakeRunner(save)
        assert st.install(save, save / "singers", run=again, gpu=False, base_python="python") == "" and again.ran == []

    def test_a_separator_the_player_named_themselves_is_left_in_charge(self, save, tmp_path):
        own = tmp_path / "my_env" / "python.exe"
        own.parent.mkdir()
        own.write_bytes(b"MZ")
        singer_packs.save_settings(save / "singers", {"demucs_python": str(own)})
        assert st.separator_python(save, save / "singers") == str(own)
        st.install(save, save / "singers", run=FakeRunner(save), gpu=False, base_python="python")
        assert singer_packs.load_settings(save / "singers")["demucs_python"] == str(own)


class TestFromThePage:
    def _installer(self, save, runner):
        def install(save_folder, singers_root, log=lambda line: None):
            return st.install(save_folder, singers_root, run=runner, gpu=False, log=log, base_python="python")
        return st.Installer(save, save / "singers", install_fn=install, start_thread=False)

    def test_an_install_is_written_down_as_it_goes_and_ends_done(self, save):
        installer = self._installer(save, FakeRunner(save))
        assert installer.status()["installed"] is False and installer.start() == ""
        assert installer.status()["state"] == st.INSTALLING
        installer.run()
        done = installer.status()
        assert done["state"] == st.DONE and done["installed"] is True and done["fault"] == ""
        assert "Making a Python environment for the separator" in done["log"] and done["log"][-1] == "Installed."

    def test_a_failed_install_says_why_and_can_be_started_again(self, save):
        installer = self._installer(save, FakeRunner(save, fail_at=1))
        installer.start()
        installer.run()
        failed = installer.status()
        assert failed["state"] == st.FAILED and "Downloading the sound libraries" in failed["fault"]
        assert installer.start() == ""

    def test_starting_twice_or_when_installed_is_refused(self, save):
        installer = self._installer(save, FakeRunner(save))
        installer.start()
        assert installer.start() == "The install is under way."
        installer.run()
        assert installer.start() == "The singer tools are installed already."

    def test_an_install_cut_off_by_the_server_closing_is_said_to_be(self, save):
        installer = self._installer(save, FakeRunner(save))
        installer.start()                                   # ... and the server closes
        after = st.Installer(save, save / "singers", start_thread=False)
        assert after.status()["state"] == st.FAILED and "cut off" in after.status()["fault"]
        assert after.status()["installed"] is False


class TestTheBuildNeedsIt:
    def test_a_build_does_not_start_without_the_separator_and_says_where_to_get_it(self, save, monkeypatch):
        from src import singer_builds, singer_maker
        from tests.test_voice_library import clip
        monkeypatch.setattr(singer_packs, "mod_tools_folder", lambda config_ini=None: None)
        singer_maker.new_singer(save / "singers", "Peggy Lee", "F")
        singer_maker.add_song(save / "singers", "peggylee", clip(seconds=6), "Fever.wav")
        builds = singer_builds.Builds(save / "singers", start_thread=False)
        builds.request("peggylee")
        builds.run_queue()
        failed = builds.status("peggylee")
        assert failed["state"] == singer_builds.FAILED and "vocal separator is not installed" in failed["fault"]
        assert "Bar Singers page" in failed["fault"]
