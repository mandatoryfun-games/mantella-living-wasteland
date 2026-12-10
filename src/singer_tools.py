"""Installing the vocal separator a singer's songs need, from a page.

A song is split into its vocal (the singer sings it) and its band (the speakers play it) by Demucs, which
must run in a Python environment of its own - its libraries are large and must never mix with the server's.
That was a manual job: make an environment, pip install, find its python.exe, pass it to the builder. This
does it in one step, in <Mantella folder>/singer_tools:

  * the environment counts as installed only once every step has passed, the last being a real split of a
    two-second sound - a marker file is written then, and nothing reads the folder before it exists;
  * an install that failed or was cut off leaves no marker: the next one starts from an empty folder;
  * the versions are pinned, so two PCs end up with the same tools;
  * what it is doing is written down as it goes (singers/_tools.json), for the page.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

FOLDER = "singer_tools"
MARKER = "installed.json"
STATE_FILE = "_tools.json"
# the versions a pack was last built and listened to with
PINS = {"torch": "2.11.0", "torchaudio": "2.11.0", "demucs": "4.1.0", "soundfile": "0.14.0"}
GPU_INDEX = "https://download.pytorch.org/whl/cu128"         # torch built for NVIDIA cards
IDLE, INSTALLING, DONE, FAILED = "", "installing", "done", "failed"
LOG_LINES = 30
STEP_TIMEOUT = 3600


def folder_for(save_folder) -> Path:
    return Path(save_folder) / FOLDER


def python_of(save_folder) -> Path:
    return folder_for(save_folder) / "Scripts" / "python.exe"


def installed(save_folder) -> bool:
    """Whether the separator this module installs is there, whole."""
    return (folder_for(save_folder) / MARKER).is_file() and python_of(save_folder).is_file()


def separator_python(save_folder, singers_root) -> str:
    """The python.exe the builder runs Demucs with: one named by hand for this singers folder (an install of the
    player's own), else the one installed here; "" when there is neither."""
    from src import singer_packs
    named = singer_packs.load_settings(Path(singers_root)).get("demucs_python") or ""
    if named and Path(named).is_file():
        return named
    return str(python_of(save_folder)) if installed(save_folder) else ""


def has_nvidia_card() -> bool:
    return shutil.which("nvidia-smi") is not None


def _run(cmd: list, timeout: int = STEP_TIMEOUT) -> tuple[int, str]:
    done = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def steps(save_folder, gpu: bool, base_python: str = "") -> list[tuple[str, list]]:
    """What an install runs, in order: (what the page says it is doing, the command)."""
    folder, python = folder_for(save_folder), python_of(save_folder)
    torch = [python, "-m", "pip", "install", "--no-input", f"torch=={PINS['torch']}", f"torchaudio=={PINS['torchaudio']}"]
    if gpu:
        torch += ["--index-url", GPU_INDEX]
    return [
        ("Making a Python environment for the separator", [base_python or sys.executable, "-m", "venv", folder]),
        ("Downloading the sound libraries (the large part: up to 3 GB)", torch),
        ("Downloading the separator", [python, "-m", "pip", "install", "--no-input", f"demucs=={PINS['demucs']}",
                                       f"soundfile=={PINS['soundfile']}"]),
    ]


def _try_a_split(save_folder, run) -> str:
    """Splits two seconds of sound, as a build does. The fault, or "" when a vocal came out."""
    work = folder_for(save_folder) / "first_split"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    sample = work / "sample.wav"
    with wave.open(str(sample), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00\x01" * (44100 * 2 * 2))
    code, output = run([python_of(save_folder), "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", work / "out",
                        sample])
    vocal = work / "out" / "htdemucs" / "sample" / "vocals.wav"
    ok = vocal.is_file()
    shutil.rmtree(work, ignore_errors=True)
    if ok:
        return ""
    return "the separator was installed but could not split a sound: " + (output.strip().splitlines() or ["no output"])[-1][:300]


def install(save_folder, singers_root=None, run=None, gpu: bool | None = None, log=lambda line: None,
            base_python: str = "") -> str:
    """Installs the separator. The fault, or "" when it is installed and has split a sound. Safe to call again:
    a folder without its marker is emptied first."""
    run = run or _run
    folder = folder_for(save_folder)
    if installed(save_folder):
        return ""
    gpu = has_nvidia_card() if gpu is None else gpu
    try:
        if folder.exists():
            log("Clearing an install that was not finished")
            shutil.rmtree(folder)
        folder.parent.mkdir(parents=True, exist_ok=True)
        for what, cmd in steps(save_folder, gpu, base_python):
            log(what)
            code, output = run(cmd)
            if code != 0:
                last = (output.strip().splitlines() or ["no output"])[-1][:300]
                return f"{what}: failed ({last})"
        log("Trying it on a two-second sound (the first time fetches the separator's model)")
        fault = _try_a_split(save_folder, run)
        if fault:
            return fault
        fresh = folder / (MARKER + ".writing")
        fresh.write_text(json.dumps({"installed": round(time.time()), "versions": PINS, "gpu": bool(gpu)}, indent=1),
                         encoding="utf-8")
        os.replace(fresh, folder / MARKER)
    except subprocess.TimeoutExpired:
        return "the install took over an hour and was stopped - is the internet connection up?"
    except OSError as e:
        return f"the install could not write to {folder}: {e.strerror or e}"
    if singers_root is not None:
        # the builder's remembered path, unless the player named a separator of their own
        from src import singer_packs
        saved = singer_packs.load_settings(Path(singers_root))
        if not (saved.get("demucs_python") and Path(saved["demucs_python"]).is_file()):
            singer_packs.save_settings(Path(singers_root), {**saved, "demucs_python": str(python_of(save_folder))})
    log("Installed.")
    return ""


class Installer:
    """One install at a time, on a thread of its own, written down for the page as it goes."""

    def __init__(self, save_folder, singers_root, install_fn=None, start_thread: bool = True):
        self.save_folder, self.root = Path(save_folder), Path(singers_root)
        self._install = install_fn or install
        self._start_thread = start_thread
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._state = self._read()
        if self._state.get("state") == INSTALLING:
            # the server closed during an install: nothing is running now, and nothing half-made counts
            self._put(state=FAILED, fault="The install was cut off when the server closed. Start it again.")

    def _read(self) -> dict:
        try:
            data = json.loads((self.root / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _put(self, **changes) -> None:
        with self._lock:
            self._state.update(changes)
            self.root.mkdir(parents=True, exist_ok=True)
            fresh = self.root / (STATE_FILE + ".writing")
            fresh.write_text(json.dumps(self._state, indent=1), encoding="utf-8")
            os.replace(fresh, self.root / STATE_FILE)

    def status(self) -> dict:
        with self._lock:
            out = dict(self._state)
        out["installed"] = bool(separator_python(self.save_folder, self.root))
        return out

    def start(self) -> str:
        """Begins an install. The reason it did not begin, or ""."""
        with self._lock:
            if separator_python(self.save_folder, self.root):
                return "The singer tools are installed already."
            if self._state.get("state") == INSTALLING:
                return "The install is under way."
            self._put(state=INSTALLING, started=time.time(), finished=None, fault="", step="", log=[])
        if self._start_thread:
            self._thread = threading.Thread(target=self.run, name="singer-tools", daemon=True)
            self._thread.start()
        return ""

    def run(self) -> None:
        def log(line: str) -> None:
            with self._lock:
                self._put(step=str(line), log=(self._state.get("log", []) + [str(line)])[-LOG_LINES:])
        try:
            fault = self._install(self.save_folder, self.root, log=log)
        except Exception as e:
            fault = f"the install stopped: {e}"
        if fault:
            logger.warning(f"Singer tools: {fault}")
        self._put(state=FAILED if fault else DONE, finished=time.time(), fault=fault, step="")


_shared: dict[str, Installer] = {}


def installer_for(save_folder, singers_root) -> Installer:
    key = str(Path(save_folder).resolve())
    if key not in _shared:
        _shared[key] = Installer(save_folder, singers_root)
    return _shared[key]
