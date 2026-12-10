"""Building singers' packs in the background: asked for on a page, done one at a time, never lost.

A build turns a pack's recordings into what the game plays (src/singer_packs.py). It takes minutes a song, so
it runs on a thread of its own, and what it is doing is written down as it goes (singers/_builds.json):

  * a build asked for is queued; one runs at a time;
  * it waits while a conversation is running - the two would fight over the graphics card - and goes on after;
  * each song is listed the moment it is built, so a build that is stopped, or a server that is closed, costs
    at most the song that was being worked on;
  * builds that were queued or running when the server closed are taken up again at its next start.
"""
import json
import os
import threading
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

STATE_FILE = "_builds.json"
QUEUED, WAITING, BUILDING, DONE, FAILED, STOPPED = "queued", "waiting", "building", "done", "failed", "stopped"
UNFINISHED = (QUEUED, WAITING, BUILDING)
LOG_LINES = 40


class Stop(Exception):
    """Raised inside a build to end it: the player stopped it, or the server is closing."""


def _default_build(pack: Path, before_song, after_song, log) -> dict:
    """The real build of one pack, with the tools this PC has (src/singer_packs.py)."""
    from src import singer_packs
    root = pack.parent
    paths = singer_packs.resolve_build_paths(root)
    if not paths["voices"]:
        # where a singer's speaking voice is kept when no voice server folder was ever named: beside the
        # player's own voices, from where it is sent to the voice server with a line
        paths["voices"] = str(root.parent / "voices")
        Path(paths["voices"]).mkdir(parents=True, exist_ok=True)
    problems = singer_packs.missing_tools(paths)
    if problems:
        raise RuntimeError("Cannot build yet: " + " | ".join(problems))
    saved = singer_packs.load_settings(root)
    offset = int(saved.get("backing_offset_ms", 0) or 0)
    singer_packs.save_settings(root, {**saved, **paths, "backing_offset_ms": offset})
    singer_packs.DEMUCS_PYTHON = paths["demucs_python"]
    out = singer_packs.build_pack(pack, Path(paths["voices"]), Path(paths["tools"]), {}, log=log,
                                  backing_offset_ms=offset, before_song=before_song, after_song=after_song)
    if out.get("voice"):
        singer_packs.add_to_manifest([out["voice"]])
    return out


class Builds:
    """The queue of pack builds for one singers folder."""

    def __init__(self, root, build=None, busy=None, sleep=time.sleep, start_thread: bool = True):
        self.root = Path(root)
        self._build = build or _default_build
        self._busy = busy or (lambda: False)
        self._sleep = sleep
        self._start_thread = start_thread
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop_asked: set[str] = set()
        self._closing = False
        self._thread: threading.Thread | None = None
        self._state: dict = self._read()

    # --- what is written down ----------------------------------------------------------------
    def _read(self) -> dict:
        try:
            data = json.loads((self.root / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        fresh = self.root / (STATE_FILE + ".writing")
        fresh.write_text(json.dumps(self._state, indent=1), encoding="utf-8")
        os.replace(fresh, self.root / STATE_FILE)

    def _set(self, pid: str, **changes) -> None:
        with self._lock:
            entry = self._state.setdefault(pid, {})
            entry.update(changes)
            self._save()

    def _log(self, pid: str, line) -> None:
        with self._lock:
            entry = self._state.setdefault(pid, {})
            entry["log"] = (entry.get("log", []) + [str(line).strip()])[-LOG_LINES:]
            self._save()

    def status(self, pid: str | None = None):
        """One pack's build as it stands ({} when none was ever asked for), or every pack's."""
        with self._lock:
            copy = json.loads(json.dumps(self._state))
        return copy.get(pid, {}) if pid is not None else copy

    # --- asking -------------------------------------------------------------------------------
    def request(self, pid: str) -> str:
        """Queues a build of this pack. The reason it was not queued, or ""."""
        if not (self.root / pid / "singer.json").is_file():
            return "There is no such singer."
        with self._lock:
            if self._state.get(pid, {}).get("state") in UNFINISHED:
                return "Their build is under way already."
            self._stop_asked.discard(pid)
            self._set(pid, state=QUEUED, asked=time.time(), started=None, finished=None, fault="", song="",
                      built=0, log=[])
        self._kick()
        return ""

    def stop(self, pid: str) -> bool:
        """Ends this pack's build after the song it is on. What is built stays built."""
        with self._lock:
            state = self._state.get(pid, {}).get("state")
            if state not in UNFINISHED:
                return False
            if state == QUEUED:
                self._set(pid, state=STOPPED, finished=time.time())
            else:
                self._stop_asked.add(pid)
        self._wake.set()
        return True

    def resume_unfinished(self) -> list[str]:
        """At the server's start: builds that were queued or running when it closed are queued again. The build
        itself skips every song that was finished."""
        with self._lock:
            again = [pid for pid, entry in self._state.items() if entry.get("state") in UNFINISHED]
            for pid in again:
                self._set(pid, state=QUEUED, song="")
        if again:
            logger.log(23, f"Bar singers: taking up the build of {', '.join(again)} again")
            self._kick()
        return again

    def close(self) -> None:
        """The server is closing: the running build ends after its song and stays written down as unfinished."""
        self._closing = True
        self._wake.set()

    # --- the work -----------------------------------------------------------------------------
    def _kick(self) -> None:
        self._wake.set()
        if not self._start_thread:
            return
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self.run_queue, name="singer-builds", daemon=True)
                self._thread.start()

    def _next(self) -> str | None:
        with self._lock:
            queued = [(entry.get("asked") or 0, pid) for pid, entry in self._state.items() if entry.get("state") == QUEUED]
        return min(queued)[1] if queued else None

    def run_queue(self) -> None:
        """Builds what is queued, oldest first, until nothing is. The thread's body; a test calls it directly."""
        while not self._closing:
            pid = self._next()
            if pid is None:
                return
            self._run_one(pid)

    def _wait_while_busy(self, pid: str) -> None:
        waited = False
        while self._busy():
            if self._closing or pid in self._stop_asked:
                raise Stop()
            if not waited:
                self._set(pid, state=WAITING)
                waited = True
            self._sleep(2.0)
        if self._closing or pid in self._stop_asked:
            raise Stop()
        if waited:
            self._set(pid, state=BUILDING)

    def _run_one(self, pid: str) -> None:
        pack = self.root / pid

        def before_song(name: str) -> None:
            self._wait_while_busy(pid)
            self._set(pid, song=name)

        def after_song(name: str, song) -> None:
            with self._lock:
                entry = self._state.setdefault(pid, {})
                if song:
                    entry["built"] = int(entry.get("built", 0)) + 1
                else:
                    entry.setdefault("skipped", []).append(name)
                entry["song"] = ""
                self._save()

        self._set(pid, state=BUILDING, started=time.time(), skipped=[])
        try:
            self._wait_while_busy(pid)
            out = self._build(pack, before_song, after_song, lambda line="", *rest: self._log(pid, line))
            songs = out.get("songs", []) if isinstance(out, dict) else []
            self._set(pid, state=DONE, finished=time.time(), song="",
                      songs=len([s for s in songs if not s.get("instrumental")]))
        except Stop:
            if self._closing and pid not in self._stop_asked:
                self._set(pid, state=QUEUED, song="")            # taken up again at the next start
            else:
                self._set(pid, state=STOPPED, finished=time.time(), song="")
        except Exception as e:
            logger.warning(f"Bar singers: the build of {pid} failed: {e}")
            self._set(pid, state=FAILED, finished=time.time(), song="", fault=str(e)[:600])
        finally:
            self._stop_asked.discard(pid)


_shared: dict[str, Builds] = {}
_busy_check = None


def set_busy(check) -> None:
    """How the builds know a conversation is running (the game side sets it): they wait while it says so."""
    global _busy_check
    _busy_check = check


def builds_for(root) -> Builds:
    """The one queue of a singers folder in this server."""
    key = str(Path(root).resolve())
    if key not in _shared:
        _shared[key] = Builds(root, busy=lambda: bool(_busy_check and _busy_check()))
    return _shared[key]
