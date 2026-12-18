"""The server's private Python lives outside the list's folder (%LOCALAPPDATA%\\Mantella\\python), so an update of the
list, which deletes every file in its folder that the list does not hold, no longer deletes it. Because it now
outlives updates, start.bat installs the server's packages again when an update changed them.

Each test runs the real setup.bat and start.bat in a folder of their own. The Python is a copy of the one running the
tests; the server's requirements name no package, so pip has nothing to download and the test needs no network."""
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NO_PACKAGES = "# no packages: a test of the batch files\n"
MAIN = "import pathlib\npathlib.Path('server_ran.txt').write_text('ran', encoding='utf-8')\n"


def _python_into(folder: pathlib.Path) -> None:
    """A Python that runs on its own from `folder`: a copy of the venv's launcher with its pyvenv.cfg, which also
    sees the base install's packages (pip among them)."""
    cfg = pathlib.Path(sys.prefix) / "pyvenv.cfg"
    if not cfg.is_file():
        pytest.skip("needs the tests to run in a virtual environment")
    folder.mkdir(parents=True)
    shutil.copy2(sys.executable, folder / "python.exe")
    text = cfg.read_text(encoding="utf-8").replace("include-system-site-packages = false",
                                                    "include-system-site-packages = true")
    (folder / "pyvenv.cfg").write_text(text, encoding="utf-8")


@pytest.fixture
def install(tmp_path):
    """A list's server folder (the real batch files, a stand-in main.py, no packages) and a player's AppData."""
    server = tmp_path / "list" / "mods" / "MantellaServer"
    server.mkdir(parents=True)
    for name in ("setup.bat", "start.bat"):
        shutil.copy2(ROOT / name, server / name)
    (server / "main.py").write_text(MAIN, encoding="utf-8")
    for name in ("requirements.txt", "constraints.txt"):
        (server / name).write_text(NO_PACKAGES, encoding="utf-8")
    appdata = tmp_path / "AppData" / "Local"
    appdata.mkdir(parents=True)
    return server, appdata


def _run(bat: pathlib.Path, appdata: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "MANTELLA_PYTHON"}
    env["LOCALAPPDATA"] = str(appdata)
    return subprocess.run(["cmd", "/c", str(bat), *args], cwd=bat.parent, env=env, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=300)


def _python_dir(appdata):
    return appdata / "Mantella" / "python"


def test_setup_keeps_python_in_appdata_and_nothing_in_the_lists_folder(install):
    server, appdata = install
    _python_into(_python_dir(appdata))          # as if downloaded: setup goes on to the packages
    done = _run(server / "setup.bat", appdata, "/nostart")
    assert done.returncode == 0, done.stdout + done.stderr
    assert not (server / "python").exists()
    assert not (server / "server_ran.txt").exists()     # /nostart


def test_after_an_update_deleted_the_lists_files_the_server_starts_without_setup(install):
    server, appdata = install
    _python_into(_python_dir(appdata))
    assert _run(server / "setup.bat", appdata, "/nostart").returncode == 0
    # the update: Wabbajack writes the list's folder again from scratch
    keep = {n: (server / n).read_bytes() for n in ("setup.bat", "start.bat", "main.py", "requirements.txt",
                                                    "constraints.txt")}
    shutil.rmtree(server)
    server.mkdir(parents=True)
    for n, data in keep.items():
        (server / n).write_bytes(data)
    started = _run(server / "start.bat", appdata)
    assert started.returncode == 0, started.stdout + started.stderr
    assert (server / "server_ran.txt").read_text(encoding="utf-8") == "ran"
    assert "packages" not in started.stdout.lower()     # nothing to install: the packages are as setup left them


def test_an_update_that_changes_the_packages_installs_them_before_the_server_starts(install):
    server, appdata = install
    _python_into(_python_dir(appdata))
    assert _run(server / "setup.bat", appdata, "/nostart").returncode == 0
    (server / "requirements.txt").write_text(NO_PACKAGES + "# a later version of the list\n", encoding="utf-8")
    started = _run(server / "start.bat", appdata)
    assert started.returncode == 0, started.stdout + started.stderr
    assert "installing the server's packages" in started.stdout.lower()
    assert (server / "server_ran.txt").exists()
    again = _run(server / "start.bat", appdata)          # done once: the next start goes straight in
    assert "packages" not in again.stdout.lower()


def test_start_without_setup_says_to_run_setup_and_starts_nothing(install):
    server, appdata = install
    started = _run(server / "start.bat", appdata)
    assert started.returncode == 1
    assert "setup.bat" in started.stdout
    assert not (server / "server_ran.txt").exists()
