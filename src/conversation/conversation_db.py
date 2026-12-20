"""Crash-safe conversation storage using SQLite.

Stores messages with atomic writes so conversation data survives game crashes.
Summaries are decoupled by timestamp range (from_ts, to_ts).
"""
import logging
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    world_id TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    source TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    npc_name TEXT NOT NULL,
    npc_ref_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    is_system_generated INTEGER DEFAULT 0,
    created_at REAL NOT NULL,
    FOREIGN KEY (conversation_id) REFERENCES conversations(id)
);

CREATE TABLE IF NOT EXISTS summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    world_id TEXT NOT NULL,
    npc_name TEXT NOT NULL,
    npc_ref_id TEXT NOT NULL,
    content TEXT NOT NULL,
    from_ts REAL NOT NULL,
    to_ts REAL NOT NULL,
    created_at REAL NOT NULL,
    game_days REAL
);

CREATE TABLE IF NOT EXISTS diary_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    world_id TEXT NOT NULL,
    npc_name TEXT NOT NULL,
    npc_ref_id TEXT NOT NULL,
    content TEXT NOT NULL,
    game_days_from REAL NOT NULL,
    game_days_to REAL NOT NULL,
    summaries_from_ts REAL NOT NULL,
    summaries_to_ts REAL NOT NULL,
    created_at REAL NOT NULL,
    location TEXT
);

CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_msg_npc ON messages(world_id, npc_name, npc_ref_id, created_at);
CREATE INDEX IF NOT EXISTS idx_sum_npc ON summaries(world_id, npc_name, npc_ref_id, to_ts);
CREATE INDEX IF NOT EXISTS idx_diary_npc ON diary_entries(world_id, npc_name, npc_ref_id, game_days_to);

CREATE TABLE IF NOT EXISTS character_arcs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    world_id TEXT NOT NULL,
    npc_name TEXT NOT NULL,
    npc_ref_id TEXT NOT NULL,
    content TEXT NOT NULL,
    game_days_from REAL NOT NULL,
    game_days_to REAL NOT NULL,
    diary_from_ts REAL NOT NULL,
    diary_to_ts REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_arc_npc ON character_arcs(world_id, npc_name, npc_ref_id, game_days_to);

CREATE TABLE IF NOT EXISTS characters (
    npc_ref_id TEXT NOT NULL,
    world_id TEXT NOT NULL,
    npc_name TEXT NOT NULL,
    faction TEXT,
    first_seen_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    PRIMARY KEY (world_id, npc_ref_id)
);

CREATE INDEX IF NOT EXISTS idx_char_faction ON characters(world_id, faction);

CREATE TABLE IF NOT EXISTS faction_rumors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    world_id TEXT NOT NULL,
    faction TEXT NOT NULL,
    source_npc_name TEXT NOT NULL,
    source_npc_ref_id TEXT NOT NULL,
    content TEXT NOT NULL,
    game_days REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rumor_faction ON faction_rumors(world_id, faction, game_days);
"""


class ConversationDB:
    """SQLite-backed crash-safe conversation storage."""

    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self._conn: Optional[sqlite3.Connection] = None
        self._conn_lock = threading.Lock()
        # Ensure parent directory exists
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        # Touch the DB to create tables immediately
        _ = self.conn
        self._migrate_existing_files()
        self.backfill_game_days()

    @property
    def conn(self) -> sqlite3.Connection:
        # One connection, at least five threads (request, generation,
        # summariser, subtitle, orphan recovery) with check_same_thread
        # off. sqlite serialises statements internally, but the lazy
        # construction itself raced - two threads could each build a
        # connection and one leaked.
        with self._conn_lock:
            return self._conn_locked()

    def _conn_locked(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(_SCHEMA)
            self._migrate_schema()
        return self._conn

    # -- Conversations --

    def start_conversation(self, world_id: str, source: str | None = None,
                           started_at: float | None = None) -> str:
        """Starts a conversation.

        `source` records where a conversation came from when it was not held
        through Mantella itself, so those can be told apart later — and removed
        if whatever produced them turns out to have been wrong. Conversations
        Mantella held itself leave it unset.
        """
        conv_id = str(uuid.uuid4())
        self.conn.execute(
            "INSERT INTO conversations (id, world_id, started_at, source) VALUES (?, ?, ?, ?)",
            (conv_id, world_id,
             started_at if started_at is not None else time.time(), source),
        )
        self.conn.commit()
        return conv_id

    def end_conversation(self, conversation_id: str, game_days: float | None = None,
                         ended_at: float | None = None):
        self.conn.execute(
            "UPDATE conversations SET ended_at = ?, game_days = ? WHERE id = ?",
            (ended_at if ended_at is not None else time.time(), game_days, conversation_id),
        )
        self.conn.commit()

    def get_last_conversation_game_days(self, world_id: str, npc_name: str, npc_ref_id: str | None) -> float | None:
        """Get game_days of the most recent ended conversation with this NPC. npc_ref_id None: by name
        alone - a radio call's speaker is the relay, whose ref is not the contact's."""
        # Day 1.0 is no day at all: the backfill's floor and what an end with an unknown day stores. A
        # crashed conversation got it on restart, then crash recovery marked it ended NOW - the newest
        # by ended_at - and the NPC "last spoke to the player 239 days ago". Newest by start, known days.
        cur = self.conn.execute(
            """SELECT c.game_days FROM conversations c
               JOIN messages m ON m.conversation_id = c.id
               WHERE m.world_id = ? AND m.npc_name = ? AND (? IS NULL OR m.npc_ref_id = ?)
                 AND c.game_days IS NOT NULL AND c.game_days > 1
               ORDER BY c.started_at DESC LIMIT 1""",
            (world_id, npc_name, npc_ref_id, npc_ref_id),
        )
        row = cur.fetchone()
        return row[0] if row else None

    # -- Messages --

    def save_message(self, conversation_id: str, world_id: str, npc_name: str,
                     npc_ref_id: str, role: str, content: str,
                     is_system_generated: bool = False,
                     created_at: float | None = None) -> int:
        """`created_at` defaults to now, but must be given when a message is stored
        later than it was said — otherwise a backlog lands as one instant and the
        order everything downstream reads is wrong."""
        cur = self.conn.execute(
            """INSERT INTO messages
               (conversation_id, world_id, npc_name, npc_ref_id, role, content, is_system_generated, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (conversation_id, world_id, npc_name, npc_ref_id, role, content,
             1 if is_system_generated else 0,
             created_at if created_at is not None else time.time()),
        )
        self.conn.commit()
        return cur.lastrowid

    def update_message_content(self, message_id: int, content: str):
        """Refresh a persisted message whose content grew after the initial
        save (assistant replies are streamed sentence by sentence)."""
        self.conn.execute(
            "UPDATE messages SET content = ? WHERE id = ?",
            (content, message_id),
        )
        self.conn.commit()

    def mark_last_user_message_system_generated(self, conversation_id: str):
        """Mark the most recent user message in a conversation as system-generated."""
        self.conn.execute(
            """UPDATE messages SET is_system_generated = 1
               WHERE id = (SELECT id FROM messages WHERE conversation_id = ? AND role = 'user'
                           ORDER BY created_at DESC LIMIT 1)""",
            (conversation_id,),
        )
        self.conn.commit()

    def get_message_count(self, world_id: str, npc_name: str, npc_ref_id: str) -> int:
        cur = self.conn.execute(
            """SELECT COUNT(*) FROM messages
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
                 AND is_system_generated = 0""",
            (world_id, npc_name, npc_ref_id),
        )
        return cur.fetchone()[0]

    def get_shared_conversation_count(self, world_id: str, npc1_name: str, npc2_name: str) -> int:
        """Count conversations where both NPCs participated (excluding player messages)."""
        cur = self.conn.execute(
            """SELECT COUNT(DISTINCT m1.conversation_id)
               FROM messages m1
               JOIN messages m2 ON m1.conversation_id = m2.conversation_id
               WHERE m1.world_id = ? AND m1.npc_name = ? AND m2.npc_name = ?""",
            (world_id, npc1_name, npc2_name),
        )
        row = cur.fetchone()
        return row[0] if row else 0

    def get_recent_radiant_topics(self, world_id: str, npc_names: list[str], limit: int = 3,
                                  max_game_days: float | None = None) -> list[str]:
        """Get recent conversation summaries for NPC pairs (radiant topic avoidance).

        Returns summary content for conversations where any of the named NPCs participated together.
        max_game_days filters out summaries recorded at a later in-game time than
        the present (memories from a rolled-back save the player has since left).
        """
        if len(npc_names) < 2:
            return []
        # Find conversations that had at least 2 of the given NPCs (excluding player)
        placeholders = ",".join("?" * len(npc_names))
        game_days_filter = ""
        params: list = [world_id, *npc_names]
        if max_game_days is not None:
            game_days_filter = "AND (s.game_days IS NULL OR s.game_days <= ?)"
            params.append(max_game_days)
        params.append(limit)
        cur = self.conn.execute(
            f"""SELECT DISTINCT s.content FROM summaries s
                WHERE s.world_id = ? AND s.npc_name IN ({placeholders})
                {game_days_filter}
                ORDER BY s.to_ts DESC LIMIT ?""",
            params,
        )
        return [row[0] for row in cur.fetchall() if row[0]]

    def get_unsummarized_messages(self, world_id: str, npc_name: str, npc_ref_id: str) -> list[dict]:
        latest_to_ts = self.get_latest_summary_to_ts(world_id, npc_name, npc_ref_id)
        if latest_to_ts is not None:
            cur = self.conn.execute(
                """SELECT * FROM (
                       SELECT id, role, content, created_at, conversation_id FROM messages
                       WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
                         AND created_at > ? AND is_system_generated = 0
                       ORDER BY created_at DESC, id DESC LIMIT 1000)
                   ORDER BY created_at, id""",
                (world_id, npc_name, npc_ref_id, latest_to_ts),
            )
        else:
            cur = self.conn.execute(
                """SELECT * FROM (
                       SELECT id, role, content, created_at, conversation_id FROM messages
                       WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
                         AND is_system_generated = 0
                       ORDER BY created_at DESC, id DESC LIMIT 1000)
                   ORDER BY created_at, id""",
                (world_id, npc_name, npc_ref_id),
            )
        return [dict(row) for row in cur.fetchall()]

    # -- Orphan detection --

    def get_orphaned_conversation_ids(self, world_id: str, npc_name: str, npc_ref_id: str) -> list[str]:
        """Get conversation IDs that have messages but were never properly ended."""
        cur = self.conn.execute(
            """SELECT DISTINCT m.conversation_id FROM messages m
               JOIN conversations c ON m.conversation_id = c.id
               WHERE m.world_id = ? AND m.npc_name = ? AND m.npc_ref_id = ?
                 AND c.ended_at IS NULL""",
            (world_id, npc_name, npc_ref_id),
        )
        return [row[0] for row in cur.fetchall()]

    def last_talk_between(self, world_id: str, npc_names: list[str]) -> tuple[float | None, float] | None:
        """When at least two of the named NPCs were last in one conversation together: (its game day if
        known, when it ended in real time), or None. The conversation running now has not ended and does
        not count."""
        if len(npc_names) < 2:
            return None
        placeholders = ",".join("?" * len(npc_names))
        row = self.conn.execute(
            f"""SELECT c.game_days, COALESCE(c.ended_at, c.started_at) FROM conversations c
                WHERE c.world_id = ? AND c.ended_at IS NOT NULL
                  AND (SELECT COUNT(DISTINCT m.npc_name) FROM messages m
                       WHERE m.conversation_id = c.id AND m.npc_name IN ({placeholders})) >= 2
                ORDER BY c.started_at DESC LIMIT 1""", (world_id, *npc_names)).fetchone()
        return (row[0], row[1]) if row else None

    def day_of_conversations(self, conversation_ids: list[str], world_id: str) -> float | None:
        """The game day of these conversations, or of the last one before them with a known day (a crashed
        conversation has none of its own)."""
        if not conversation_ids:
            return None
        marks = ",".join("?" for _ in conversation_ids)
        known = self.conn.execute(
            f"SELECT MAX(game_days) FROM conversations WHERE id IN ({marks}) AND game_days > 1",
            tuple(conversation_ids)).fetchone()[0]
        if known is not None:
            return known
        latest = self.conn.execute(f"SELECT MAX(started_at) FROM conversations WHERE id IN ({marks})",
                                   tuple(conversation_ids)).fetchone()[0]
        if latest is None:
            return None
        row = self.conn.execute(
            "SELECT game_days FROM conversations WHERE world_id = ? AND game_days > 1 AND started_at <= ? "
            "ORDER BY started_at DESC LIMIT 1", (world_id, latest)).fetchone()
        return row[0] if row else None

    def get_conversation_messages(self, conversation_ids: list[str], world_id: str) -> list[dict]:
        """The spoken lines of these conversations, in order, whoever they were stored under."""
        if not conversation_ids:
            return []
        marks = ",".join("?" for _ in conversation_ids)
        cur = self.conn.execute(
            f"""SELECT id, conversation_id, npc_name, npc_ref_id, role, content, created_at FROM messages
                WHERE conversation_id IN ({marks}) AND world_id = ? AND is_system_generated = 0
                ORDER BY created_at, id""",
            (*conversation_ids, world_id),
        )
        return [dict(row) for row in cur.fetchall()]

    def mark_conversations_summarized(self, conversation_ids: list[str]):
        """Mark orphaned conversations as ended (sets ended_at) so they're no longer orphaned."""
        now = time.time()
        for conv_id in conversation_ids:
            self.conn.execute(
                "UPDATE conversations SET ended_at = ? WHERE id = ? AND ended_at IS NULL",
                (now, conv_id),
            )
        self.conn.commit()

    # -- Summaries --

    def save_summary(self, world_id: str, npc_name: str, npc_ref_id: str,
                     content: str, from_ts: float, to_ts: float,
                     game_days: float | None = None):
        from src.remember.clean import clean_memory_text
        content = clean_memory_text(content)
        self.conn.execute(
            """INSERT INTO summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at, game_days)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, time.time(), game_days),
        )
        self.conn.commit()

    def get_all_summaries(self, world_id: str, npc_name: str, npc_ref_id: str) -> list[dict]:
        cur = self.conn.execute(
            """SELECT content, from_ts, to_ts, created_at, game_days FROM summaries
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
               ORDER BY to_ts""",
            (world_id, npc_name, npc_ref_id),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_latest_summary_to_ts(self, world_id: str, npc_name: str, npc_ref_id: str) -> float | None:
        cur = self.conn.execute(
            """SELECT MAX(to_ts) FROM summaries
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?""",
            (world_id, npc_name, npc_ref_id),
        )
        row = cur.fetchone()
        return row[0] if row else None

    def replace_summaries(self, world_id: str, npc_name: str, npc_ref_id: str,
                          condensed_content: str):
        """Replace all summaries for an NPC with a single condensed summary.

        The new one goes in first and the old ones go by id after it: deleted first, a failed insert left
        the delete open on the shared connection, and the next commit from any thread lost every summary.
        The worst case now is the old ones kept beside the new one. The condensed summary keeps the
        newest day of those it replaces, so loading an earlier save still filters it."""
        cur = self.conn.execute(
            """SELECT MIN(from_ts), MAX(to_ts), MAX(game_days) FROM summaries
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?""",
            (world_id, npc_name, npc_ref_id),
        )
        row = cur.fetchone()
        from_ts = row[0] if row and row[0] is not None else 0.0
        to_ts = row[1] if row and row[1] is not None else time.time()
        day = row[2] if row else None
        old_ids = [r[0] for r in self.conn.execute(
            "SELECT id FROM summaries WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?",
            (world_id, npc_name, npc_ref_id)).fetchall()]
        try:
            self.conn.execute(
                """INSERT INTO summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at, game_days)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (world_id, npc_name, npc_ref_id, condensed_content, from_ts, to_ts, time.time(), day),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        if old_ids:
            marks = ",".join("?" for _ in old_ids)
            self.conn.execute(f"DELETE FROM summaries WHERE id IN ({marks})", tuple(old_ids))
            self.conn.commit()

    # -- Diary entries --

    def save_diary_entry(self, world_id: str, npc_name: str, npc_ref_id: str,
                         content: str, game_days_from: float, game_days_to: float,
                         summaries_from_ts: float, summaries_to_ts: float,
                         location: str = ""):
        from src.remember.clean import clean_memory_text
        content = clean_memory_text(content)
        self.conn.execute(
            """INSERT INTO diary_entries
               (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to,
                summaries_from_ts, summaries_to_ts, created_at, location)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to,
             summaries_from_ts, summaries_to_ts, time.time(), location or None),
        )
        self.conn.commit()

    def get_all_diary_entries(self, world_id: str, npc_name: str, npc_ref_id: str) -> list[dict]:
        cur = self.conn.execute(
            """SELECT content, game_days_from, game_days_to, summaries_from_ts, summaries_to_ts, created_at, location
               FROM diary_entries
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
               ORDER BY COALESCE(summaries_to_ts, 0), game_days_to""",
            # real-time order: a chunk with a wrong game day sorted out of
            # place, and the arc took diary_to_ts from a diary that was not the latest
            (world_id, npc_name, npc_ref_id),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_latest_diary_game_days(self, world_id: str, npc_name: str, npc_ref_id: str) -> float | None:
        cur = self.conn.execute(
            """SELECT MAX(game_days_to) FROM diary_entries
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?""",
            (world_id, npc_name, npc_ref_id),
        )
        row = cur.fetchone()
        return row[0] if row else None

    def delete_summaries_before_ts(self, world_id: str, npc_name: str, npc_ref_id: str, to_ts_threshold: float):
        """Delete summaries with to_ts <= threshold (already consolidated into diary)."""
        self.conn.execute(
            "DELETE FROM summaries WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ? AND to_ts <= ?",
            (world_id, npc_name, npc_ref_id, to_ts_threshold),
        )
        self.conn.commit()

    # -- Character arcs --

    def save_character_arc(self, world_id: str, npc_name: str, npc_ref_id: str,
                           content: str, game_days_from: float, game_days_to: float,
                           diary_from_ts: float, diary_to_ts: float):
        from src.remember.clean import clean_memory_text
        content = clean_memory_text(content)
        self.conn.execute(
            """INSERT INTO character_arcs
               (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to,
                diary_from_ts, diary_to_ts, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to,
             diary_from_ts, diary_to_ts, time.time()),
        )
        self.conn.commit()

    def get_all_character_arcs(self, world_id: str, npc_name: str, npc_ref_id: str) -> list[dict]:
        cur = self.conn.execute(
            """SELECT content, game_days_from, game_days_to, diary_from_ts, diary_to_ts, created_at
               FROM character_arcs
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?
               ORDER BY game_days_to""",
            (world_id, npc_name, npc_ref_id),
        )
        return [dict(row) for row in cur.fetchall()]

    def get_latest_arc_game_days(self, world_id: str, npc_name: str, npc_ref_id: str) -> float | None:
        cur = self.conn.execute(
            """SELECT MAX(game_days_to) FROM character_arcs
               WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ?""",
            (world_id, npc_name, npc_ref_id),
        )
        row = cur.fetchone()
        return row[0] if row else None

    def delete_diary_entries_before_ts(self, world_id: str, npc_name: str, npc_ref_id: str, to_ts_threshold: float):
        """Delete diary entries with summaries_to_ts <= threshold (already consolidated into arc)."""
        self.conn.execute(
            "DELETE FROM diary_entries WHERE world_id = ? AND npc_name = ? AND npc_ref_id = ? AND summaries_to_ts <= ?",
            (world_id, npc_name, npc_ref_id, to_ts_threshold),
        )
        self.conn.commit()

    # -- Characters --

    def upsert_character(self, world_id: str, npc_name: str, npc_ref_id: str,
                         faction: str | None = None):
        """Create or update a character record. Updates faction and last_seen_at on conflict."""
        now = time.time()
        # Normalize empty strings to None
        if not faction:
            faction = None
        self.conn.execute(
            """INSERT INTO characters (npc_ref_id, world_id, npc_name, faction, first_seen_at, last_seen_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(world_id, npc_ref_id) DO UPDATE SET
                   npc_name = excluded.npc_name,
                   faction = excluded.faction,
                   last_seen_at = excluded.last_seen_at""",
            (npc_ref_id, world_id, npc_name, faction, now, now),
        )
        self.conn.commit()

    def get_character(self, world_id: str, npc_ref_id: str) -> dict | None:
        cur = self.conn.execute(
            "SELECT * FROM characters WHERE world_id = ? AND npc_ref_id = ?",
            (world_id, npc_ref_id),
        )
        row = cur.fetchone()
        return dict(row) if row else None

    def get_faction_members(self, world_id: str, faction: str) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM characters WHERE world_id = ? AND faction = ?",
            (world_id, faction),
        )
        return [dict(row) for row in cur.fetchall()]

    # -- Faction rumors --

    def save_faction_rumor(self, world_id: str, faction: str, source_npc_name: str,
                           source_npc_ref_id: str, content: str, game_days: float):
        self.conn.execute(
            """INSERT INTO faction_rumors
               (world_id, faction, source_npc_name, source_npc_ref_id, content, game_days, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (world_id, faction, source_npc_name, source_npc_ref_id, content, game_days, time.time()),
        )
        self.conn.commit()

    def get_faction_rumors(self, world_id: str, faction: str,
                           exclude_ref_id: str | None = None) -> list[dict]:
        if exclude_ref_id:
            cur = self.conn.execute(
                """SELECT * FROM faction_rumors
                   WHERE world_id = ? AND faction = ? AND source_npc_ref_id != ?
                   ORDER BY game_days""",
                (world_id, faction, exclude_ref_id),
            )
        else:
            cur = self.conn.execute(
                """SELECT * FROM faction_rumors
                   WHERE world_id = ? AND faction = ?
                   ORDER BY game_days""",
                (world_id, faction),
            )
        return [dict(row) for row in cur.fetchall()]

    # -- Backfill --

    def backfill_game_days(self, timescale: int = 20, session_gap: float = 1800.0,
                           hours_per_break: float = 8.0) -> int:
        """Estimate and fill in game_days for conversations that lack it.

        Uses session-aware estimation: real time within play sessions is scaled
        by timescale, but gaps between sessions (player quit and came back later)
        are treated as a fixed amount of in-game time passing (sleep/travel).

        Args:
            timescale: Game timescale (default 20 = FO4 default)
            session_gap: Real seconds between conversations to count as a session
                break (default 1800 = 30 minutes)
            hours_per_break: Game hours to add per session break (default 8)

        Returns:
            Number of conversations updated.
        """
        # Only conversations from before game days were recorded. A later one without a day is a
        # conversation that crashed: it has no day, and an estimate counted from day 1 is wrong for it.
        first_known = self.conn.execute(
            "SELECT MIN(started_at) FROM conversations WHERE game_days IS NOT NULL AND game_days > 1"
        ).fetchone()[0]
        if first_known is None:
            rows = self.conn.execute(
                "SELECT id, started_at FROM conversations WHERE game_days IS NULL ORDER BY started_at"
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT id, started_at FROM conversations WHERE game_days IS NULL AND started_at < ? "
                "ORDER BY started_at", (first_known,)
            ).fetchall()
        if not rows:
            return 0

        # Build cumulative game-seconds for each conversation timestamp
        game_seconds = 0.0
        prev_ts = rows[0][1]
        count = 0

        for row in rows:
            gap = row[1] - prev_ts
            if gap > session_gap:
                # Session break: add fixed hours instead of scaling real time
                game_seconds += hours_per_break * 3600.0
            else:
                # Within session: scale real time by timescale
                game_seconds += gap * timescale
            prev_ts = row[1]

            game_days = 1.0 + game_seconds / 86400.0
            self.conn.execute(
                "UPDATE conversations SET game_days = ? WHERE id = ?",
                (game_days, row[0]),
            )
            count += 1
        self.conn.commit()

        if count > 0:
            last_game_days = 1.0 + game_seconds / 86400.0
            logger.info(f"Backfilled game_days for {count} conversations "
                        f"(range 1.0 to {last_game_days:.1f} game days)")
        return count

    # -- Migration --

    def _migrate_schema(self):
        """Add columns/tables that may not exist in older databases."""
        try:
            self._conn.execute("SELECT game_days FROM conversations LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.execute("ALTER TABLE conversations ADD COLUMN game_days REAL")

        try:
            self._conn.execute("SELECT source FROM conversations LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.execute("ALTER TABLE conversations ADD COLUMN source TEXT")
            self._conn.commit()
        try:
            self._conn.execute("SELECT game_days FROM summaries LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.execute("ALTER TABLE summaries ADD COLUMN game_days REAL")
            self._conn.commit()
        # diary_entries table is created by _SCHEMA for new DBs,
        # but older DBs need it added via migration
        try:
            self._conn.execute("SELECT id FROM diary_entries LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS diary_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    npc_name TEXT NOT NULL,
                    npc_ref_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    game_days_from REAL NOT NULL,
                    game_days_to REAL NOT NULL,
                    summaries_from_ts REAL NOT NULL,
                    summaries_to_ts REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_diary_npc ON diary_entries(world_id, npc_name, npc_ref_id, game_days_to);
            """)
            self._conn.commit()
        # Add location column to diary_entries if missing
        try:
            self._conn.execute("SELECT location FROM diary_entries LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.execute("ALTER TABLE diary_entries ADD COLUMN location TEXT")
            self._conn.commit()
        # character_arcs table migration for older DBs
        try:
            self._conn.execute("SELECT id FROM character_arcs LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS character_arcs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    npc_name TEXT NOT NULL,
                    npc_ref_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    game_days_from REAL NOT NULL,
                    game_days_to REAL NOT NULL,
                    diary_from_ts REAL NOT NULL,
                    diary_to_ts REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_arc_npc ON character_arcs(world_id, npc_name, npc_ref_id, game_days_to);
            """)
            self._conn.commit()
        # characters table migration for older DBs
        try:
            self._conn.execute("SELECT npc_ref_id FROM characters LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS characters (
                    npc_ref_id TEXT NOT NULL,
                    world_id TEXT NOT NULL,
                    npc_name TEXT NOT NULL,
                    faction TEXT,
                    first_seen_at REAL NOT NULL,
                    last_seen_at REAL NOT NULL,
                    PRIMARY KEY (world_id, npc_ref_id)
                );
                CREATE INDEX IF NOT EXISTS idx_char_faction ON characters(world_id, faction);
            """)
            self._conn.commit()
        # faction_rumors table migration for older DBs
        try:
            self._conn.execute("SELECT id FROM faction_rumors LIMIT 1")
        except sqlite3.OperationalError:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS faction_rumors (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    world_id TEXT NOT NULL,
                    faction TEXT NOT NULL,
                    source_npc_name TEXT NOT NULL,
                    source_npc_ref_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    game_days REAL NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_rumor_faction ON faction_rumors(world_id, faction, game_days);
            """)
            self._conn.commit()

    def _migrate_existing_files(self):
        """Import existing summary text files into DB on first run."""
        # Only migrate if the summaries table is empty
        cur = self.conn.execute("SELECT COUNT(*) FROM summaries")
        if cur.fetchone()[0] > 0:
            return

        # DB sits at {conversations_folder}/conversations.db
        conversations_folder = self.db_path.parent
        if not conversations_folder.exists():
            return

        summary_pattern = re.compile(r'^(.+)_summary_(\d+)\.txt$')
        migrated_count = 0

        for world_dir in conversations_folder.iterdir():
            if not world_dir.is_dir():
                continue
            world_id = world_dir.name

            for npc_dir in world_dir.iterdir():
                if not npc_dir.is_dir():
                    continue

                # Parse folder name: "Name - ref_id" or just "Name"
                folder_name = npc_dir.name
                if " - " in folder_name:
                    npc_name, npc_ref_id = folder_name.rsplit(" - ", 1)
                else:
                    npc_name = folder_name
                    npc_ref_id = ""

                # Find summary files, sorted by number
                summary_files = []
                for f in npc_dir.iterdir():
                    match = summary_pattern.match(f.name)
                    if match:
                        file_num = int(match.group(2))
                        summary_files.append((file_num, f))

                summary_files.sort(key=lambda x: x[0])

                for i, (file_num, summary_file) in enumerate(summary_files):
                    try:
                        content = summary_file.read_text(encoding="utf-8").strip()
                        if content:
                            # Synthetic timestamps: space them 1 hour apart
                            from_ts = float(i * 3600)
                            to_ts = float((i + 1) * 3600)
                            self.save_summary(world_id, npc_name, npc_ref_id, content, from_ts, to_ts)
                            migrated_count += 1
                    except Exception as e:
                        logger.warning(f"Failed to migrate {summary_file}: {e}")

        if migrated_count > 0:
            logger.info(f"Migrated {migrated_count} existing summary files to conversation DB")

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None
