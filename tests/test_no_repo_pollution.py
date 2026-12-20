"""The test suite must not write into the repository.

The failure: 90 directories of MagicMock/... and
mock.save_folder/... in the repo root, growing with every run. Cause:
GameStateManager.__init__ calls prepare_radio_audio(config.save_folder),
and any test constructing one with a MagicMock config turns the mock's
repr into a literal relative path - which pathlib happily mkdir()s under
the current working directory, and ensure_beep then fills with real wavs.

prepare_radio_audio now refuses a folder that does not already exist as a
directory: every real save_folder does (Mantella wrote config.ini there),
and a mock's repr never does.
"""
import pathlib

from src.dial_tone import prepare_radio_audio


class TestAMockNeverBecomesADirectory:

    def test_a_nonexistent_folder_is_refused_not_created(self, tmp_path):
        ghost = tmp_path / "MagicMock" / "id-12345"
        prepare_radio_audio(str(ghost))
        assert not ghost.exists(), "created a directory for a fake folder"

    def test_a_real_folder_still_gets_its_audio(self, tmp_path):
        prepare_radio_audio(str(tmp_path))
        assert list(tmp_path.glob("*.wav")), "a genuine save folder got nothing"

    def test_junk_never_raises(self):
        prepare_radio_audio(None)
        prepare_radio_audio("")
        prepare_radio_audio(12345)


class TestTheRepoIsCleanAfterTheSuite:

    def test_no_mock_directories_in_the_repo_root(self):
        # Guards the symptom directly: if any test regresses into writing
        # mock paths, this fails on the next full run.
        repo = pathlib.Path(__file__).resolve().parent.parent
        offenders = [p.name for p in repo.iterdir()
                     if p.is_dir() and ("MagicMock" in p.name or "mock." in p.name)]
        assert offenders == [], offenders
