"""Settlers chatting must not keep returning to the same few topics."""
import sqlite3
import time
from types import SimpleNamespace

from src.remember.recent_lines import recent_lines, section


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE messages (world_id TEXT, npc_name TEXT, role TEXT, content TEXT, created_at REAL, "
                 "is_system_generated INTEGER)")
    return SimpleNamespace(conn=conn)


def test_each_npcs_own_recent_lines_newest_first():
    db, now = _db(), time.time()
    rows = [("w", "Harriet Dunn", "assistant", "The purifier's been humming along real steady.", now - 600, 0),
            ("w", "Harriet Dunn", "assistant", "Kim: Weather's cleared. Harriet Dunn: Purifier's running smooth.", now - 300, 0),
            ("w", "Harriet Dunn", "assistant", "Too old to matter.", now - 10 * 3600, 0),
            ("w", "Harriet Dunn", "user", "What's up?", now - 200, 0)]
    db.conn.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?)", rows)
    got = recent_lines(db, "w", ["Harriet Dunn"], now=now)
    assert got[0] == ("Harriet Dunn", "Purifier's running smooth.")
    assert ("Harriet Dunn", "The purifier's been humming along real steady.") in got
    assert all("Too old" not in t for _, t in got)
    assert "ALREADY SAID LATELY" in section(got) and "something else" in section(got)


def test_nothing_said_nothing_added():
    assert section(recent_lines(_db(), "w", ["Nobody"])) == ""
