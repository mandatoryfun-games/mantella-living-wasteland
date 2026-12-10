"""A player's server runs on the python.org NuGet package: the full Python, without tkinter. tkinter was imported
when the settings loaded, for a folder-browse dialog, so the server could not start there at all."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# what the server loads on its way up: the settings, the start-up, the pages
STARTUP = ("src.config.config_loader", "src.setup", "src.ui.start_ui", "src.ui.settings_ui_constructor")


def test_the_server_loads_on_a_python_without_tkinter():
    code = ("import sys; sys.modules['tkinter'] = None; sys.modules['_tkinter'] = None\n"
            + "".join(f"import {m}\n" for m in STARTUP) + "print('loaded')\n")
    run = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert run.returncode == 0 and "loaded" in run.stdout, run.stderr[-2000:]


def test_the_folder_browse_says_it_is_not_there_instead_of_failing(monkeypatch):
    from src.config.types.config_value_path import ConfigValuePath
    monkeypatch.setitem(sys.modules, "tkinter", None)
    path = ConfigValuePath("game_folder", "Game folder", "", "C:\\Games", None)
    assert path.show_file_or_path_picker_dialog() is None
