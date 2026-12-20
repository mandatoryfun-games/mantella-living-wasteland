from src.setup import MantellaSetup
import pytest
import os
import sys
import logging
import configparser
from pathlib import Path
from unittest.mock import patch
from pytest import MonkeyPatch
from pytest import LogCaptureFixture
import pandas as pd

@pytest.fixture
def mantella_setup() -> MantellaSetup:
    return MantellaSetup()

@pytest.fixture
def languages_csv_file(tmp_path: Path) -> str:
    data = {
        'alpha2': ['en', 'fr'],
        'name': ['English', 'French']
    }
    df = pd.DataFrame(data)
    file_path = tmp_path / "languages.csv"
    df.to_csv(file_path, index=False)
    return str(file_path)


def test_init(mantella_setup: MantellaSetup):
    assert mantella_setup.save_folder == ""
    assert mantella_setup.config is None
    assert mantella_setup.language_info == {}


@patch('os.chdir')
def test_set_cwd_to_exe_dir(mock_chdir, mantella_setup: MantellaSetup, monkeypatch: MonkeyPatch):
    # Test when not frozen (regular Python script)
    mantella_setup._set_cwd_to_exe_dir()
    mock_chdir.assert_not_called()
    
    # Test when frozen (executable)
    original_getattr = getattr
    def mock_getattr(obj, name, default=None):
        if obj is sys and name == 'frozen':
            return True
        return original_getattr(obj, name, default)
    
    # Mock the executable path
    mock_executable = '/mock/path/executable'
    monkeypatch.setattr(sys, 'executable', mock_executable)
    
    # Replace the built-in getattr with mock version
    monkeypatch.setattr('builtins.getattr', mock_getattr)
    
    mantella_setup._set_cwd_to_exe_dir()
    mock_chdir.assert_called_once_with(os.path.dirname(sys.executable))


def test_the_data_folder_is_the_one_in_documents_whatever_old_files_say(mantella_setup: MantellaSetup, tmp_path: Path, monkeypatch: MonkeyPatch):
    '''profiles.ini and custom_user_folder.ini named another folder once; left over from an older install, they are not read.'''
    monkeypatch.chdir(tmp_path)
    elsewhere = tmp_path / 'elsewhere'
    (tmp_path / 'custom_user_folder.ini').write_text(f'[UserFolder]\ncustom_user_folder = {elsewhere}\n', encoding='utf-8')
    (tmp_path / 'profiles.ini').write_text(f'[Profiles]\nTest = {elsewhere}\n\n[Selected]\nprofile = Test\n', encoding='utf-8')
    from src import utils
    assert mantella_setup._data_folder() == utils.get_my_games_directory()
    assert not elsewhere.exists()


def test_setup_logging(mantella_setup: MantellaSetup, tmp_path: Path):
    log_file = tmp_path / "test_log.log"

    # _setup_logging configures the named "Mantella" logger, not the root logger
    from src import utils
    mantella_logger = utils.get_logger()
    mantella_logger.handlers = []  # Clear any existing handlers

    # Test with advanced_logs=False
    mantella_setup._setup_logging(str(log_file), advanced_logs=False)

    # Verify logger configuration
    assert mantella_logger.level == logging.INFO
    assert len(mantella_logger.handlers) == 2  # Console and file handler

    # Test with advanced_logs=True
    mantella_logger.handlers = []  # Clear handlers
    mantella_setup._setup_logging(str(log_file), advanced_logs=True)

    # Verify logger configuration
    assert mantella_logger.level == logging.DEBUG
    assert len(mantella_logger.handlers) == 2

    # Cleanup: remove handlers and reset propagate to avoid polluting other tests
    mantella_logger.handlers = []
    mantella_logger.propagate = True
    mantella_logger.setLevel(logging.NOTSET)


def _fresh_logger():
    from src import utils
    lg = utils.get_logger()
    lg.handlers = []
    return lg


def _reset(lg):
    for h in lg.handlers:
        h.close()
    lg.handlers = []
    lg.propagate = True
    lg.setLevel(logging.NOTSET)


def test_a_big_log_is_set_aside_at_start(mantella_setup: MantellaSetup, tmp_path: Path, monkeypatch):
    """logging.log used to be appended to for good - hundreds of MB on a player's disk after a few
    weeks. At each start a log past the cap becomes logging.log.1 (the old .1 becomes .2, the old .2 goes)."""
    import src.setup as setup_module
    monkeypatch.setattr(setup_module, "LOG_MAX_BYTES", 2000, raising=False)
    monkeypatch.setattr(setup_module, "LOG_BACKUPS", 2, raising=False)
    log_file = tmp_path / "logging.log"
    log_file.write_text("current " * 1000, encoding="utf-8")
    (tmp_path / "logging.log.1").write_text("older", encoding="utf-8")
    (tmp_path / "logging.log.2").write_text("oldest", encoding="utf-8")
    lg = _fresh_logger()
    try:
        mantella_setup._setup_logging(str(log_file), advanced_logs=False)
        lg.info("first line of this session")
        for h in lg.handlers:
            h.flush()
        assert "first line of this session" in log_file.read_text(encoding="utf-8")
        assert "current" not in log_file.read_text(encoding="utf-8")
        assert (tmp_path / "logging.log.1").read_text(encoding="utf-8").startswith("current")
        assert (tmp_path / "logging.log.2").read_text(encoding="utf-8") == "older"
        assert not (tmp_path / "logging.log.3").exists()
    finally:
        _reset(lg)


def test_a_small_log_is_kept_and_appended_to(mantella_setup: MantellaSetup, tmp_path: Path):
    log_file = tmp_path / "logging.log"
    log_file.write_text("earlier session" + chr(10), encoding="utf-8")
    lg = _fresh_logger()
    try:
        mantella_setup._setup_logging(str(log_file), advanced_logs=False)
        lg.info("this session")
        for h in lg.handlers:
            h.flush()
        text = log_file.read_text(encoding="utf-8")
        assert "earlier session" in text and "this session" in text
        assert not (tmp_path / "logging.log.1").exists()
    finally:
        _reset(lg)


def test_logging_goes_on_when_the_log_cannot_be_renamed(mantella_setup: MantellaSetup, tmp_path: Path, monkeypatch):
    """On Windows a log held open by anything else (a watcher, a report tool) cannot be renamed. Rotating
    mid-session then lost every line after the failed rename; nothing may be lost."""
    import os
    import src.setup as setup_module
    monkeypatch.setattr(setup_module, "LOG_MAX_BYTES", 2000, raising=False)
    log_file = tmp_path / "logging.log"
    log_file.write_text("x" * 5000, encoding="utf-8")

    def refuse(*a, **k):
        raise PermissionError("the file is open in another program")
    monkeypatch.setattr(os, "replace", refuse)
    monkeypatch.setattr(os, "rename", refuse)
    lg = _fresh_logger()
    try:
        mantella_setup._setup_logging(str(log_file), advanced_logs=False)
        for i in range(200):
            lg.info(f"line {i:03d} " + "y" * 60)
        for h in lg.handlers:
            h.flush()
        assert "line 199" in log_file.read_text(encoding="utf-8")
    finally:
        _reset(lg)
