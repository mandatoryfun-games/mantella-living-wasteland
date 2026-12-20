"""Mantella closes once the game has connected.

For the VR game a watcher reads the file the game's scripts write requests to. It starts with the game's first
request and loops for as long as the server runs. Python waits for every such loop before it exits, and this one
never ends: after a play session Ctrl+C (and stop.bat) left the window hanging for good, and the clean-up that runs
on exit (Singing Settler's own songs back in their folder) never ran.
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

PROGRAM = r'''
import atexit, pathlib, sys
sys.path.insert(0, sys.argv[1])
from src.http.file_communication_compatibility import file_communication_compatibility
note = pathlib.Path(sys.argv[2]) / "cleaned_up.txt"
atexit.register(lambda: note.write_text("yes"))
file_communication_compatibility(sys.argv[2], 59999)     # what the game's first request sets up
# the server has stopped: the program ends here
'''


def test_the_program_ends_and_its_clean_up_runs(tmp_path):
    program = tmp_path / "server.py"
    program.write_text(PROGRAM, encoding="utf-8")
    try:
        subprocess.run([sys.executable, str(program), str(REPO), str(tmp_path)], timeout=20,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise AssertionError("the program did not end: the file watcher kept it open") from None
    assert (tmp_path / "cleaned_up.txt").read_text() == "yes"
