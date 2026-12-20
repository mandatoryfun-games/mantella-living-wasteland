"""Persistent snapshot of overall game quest state.

Stores the last known running-quest scan results and completed milestone
quests in the save folder, so every conversation can inject world-state
context without re-scanning in Papyrus.
"""
from __future__ import annotations
import json
import logging
import os
import threading

logger = logging.getLogger(__name__)


class QuestSnapshot:
    def __init__(self, path: str):
        self._base_path = path
        self._path = path
        self._running_quests: list[dict] = []
        self._completed_milestones: set[str] = set()
        self._lock = threading.Lock()
        self._load()

    def set_world(self, world_id: str | None) -> None:
        """The playthrough now loaded. Its own file: the milestones are told to every NPC as common
        knowledge, so another save's would have a new game's settlers talk of events yet to happen."""
        from src import worlds
        path = worlds.scoped_path(self._base_path, world_id)
        with self._lock:
            if path == self._path:
                return
            self._path = path
            self._running_quests = []
            self._completed_milestones = set()
            self._load()

    def _load(self):
        if not os.path.exists(self._path):
            return
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            self._running_quests = raw.get("running_quests", [])
            # Drop anything that is not a FormID: a save that hit an old
            # bug has the string "None" written into it, and it would keep
            # breaking every prompt until the file was edited by hand.
            from src.world_facts import _is_formid
            stored = raw.get("completed_milestones", []) or []
            self._completed_milestones = {str(i).strip() for i in stored if _is_formid(i)}
            if len(self._completed_milestones) != len(stored):
                logger.warning(f"Dropped {len(stored) - len(self._completed_milestones)} milestone id(s) that are not FormIDs from {self._path}.")
        except (json.JSONDecodeError, TypeError, OSError) as e:
            logger.error(f"Corrupted quest snapshot {self._path}: {e}. Starting fresh.")
            self._running_quests = []
            self._completed_milestones = set()

    def get_running_quests(self) -> list[dict]:
        return self._running_quests

    def update_running_quests(self, quests: list[dict]):
        with self._lock:
            self._running_quests = quests
            self._save_locked()

    def get_completed_milestones(self) -> set[str]:
        with self._lock:
            return set(self._completed_milestones)

    def report_completed_milestones(self, formids: list[str]) -> bool:
        """The game's scan of every milestone in the loaded save, which is the whole truth of it: a save from
        before one finished no longer has it. True when that changed anything; no disk write when it did not."""
        reported = set(formids)
        with self._lock:
            if reported == self._completed_milestones:
                return False
            self._completed_milestones = reported
            self._save_locked()
            return True

    def _save_locked(self):
        """Write snapshot to disk. Caller must hold self._lock."""
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._as_dict(), f, indent=2)
        os.replace(tmp, self._path)

    def _as_dict(self) -> dict:
        return {
            "running_quests": self._running_quests,
            "completed_milestones": sorted(self._completed_milestones),
        }


# Singleton — initialized once with the save folder (games/fallout4.py),
# then read from anywhere (game_manager, conversation context).
_snapshot: QuestSnapshot | None = None


def init_quest_snapshot(save_folder: str) -> QuestSnapshot:
    global _snapshot
    _snapshot = QuestSnapshot(os.path.join(save_folder, "quest_snapshot.json"))
    return _snapshot


def get_quest_snapshot() -> QuestSnapshot | None:
    return _snapshot


def reset_quest_snapshot():
    """Test helper."""
    global _snapshot
    _snapshot = None
