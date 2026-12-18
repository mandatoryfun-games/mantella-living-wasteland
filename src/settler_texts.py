"""A settler's editable text - the generated profile and an optional rewritten bio.

Kept in conversations.db, not the JSON registry: the settings UI runs as its own process, and two
processes rewriting one JSON file is why voice edits from /roster go through an overrides file.
SQLite takes writes from both. The registry keeps identity (name, voice, where last seen).

Every call opens its own short connection - safe from the game process, the UI process and the
profile writer's thread alike.
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

_SCHEMA = """CREATE TABLE IF NOT EXISTS settler_texts (
    ref_id TEXT PRIMARY KEY,
    profile TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    updated_at REAL,
    updated_by TEXT
)"""


def db_path_for(save_folder: str, game_folder: str = "Fallout4") -> str:
    return str(Path(save_folder) / "data" / game_folder / "conversations" / "conversations.db")


def _connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.execute(_SCHEMA)
    return conn


def get(db_path: str | None, ref_id: str) -> dict:
    """{'profile': str, 'bio': str} - empty strings when nothing is stored (or no db)."""
    if not db_path or not ref_id:
        return {"profile": "", "bio": ""}
    try:
        conn = _connect(db_path)
        try:
            row = conn.execute("SELECT profile, bio FROM settler_texts WHERE ref_id = ?", (ref_id,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return {"profile": "", "bio": ""}
    return {"profile": row[0] or "", "bio": row[1] or ""} if row else {"profile": "", "bio": ""}


def _upsert(db_path: str, ref_id: str, field: str, text: str, by: str, only_if_empty: bool = False) -> bool:
    assert field in ("profile", "bio")
    conn = _connect(db_path)
    try:
        with conn:
            if only_if_empty:
                row = conn.execute(f"SELECT {field} FROM settler_texts WHERE ref_id = ?", (ref_id,)).fetchone()
                if row and row[0]:
                    return False
            conn.execute(
                f"INSERT INTO settler_texts (ref_id, {field}, updated_at, updated_by) VALUES (?, ?, ?, ?) "
                f"ON CONFLICT(ref_id) DO UPDATE SET {field} = excluded.{field}, updated_at = excluded.updated_at, "
                f"updated_by = excluded.updated_by",
                (ref_id, text, time.time(), by))
        return True
    finally:
        conn.close()


def set_profile(db_path: str, ref_id: str, text: str, by: str = "model", only_if_empty: bool = False) -> bool:
    return _upsert(db_path, ref_id, "profile", text.strip(), by, only_if_empty)


def set_bio(db_path: str, ref_id: str, text: str, by: str = "ui") -> bool:
    """A rewritten bio; empty text = back to the registry's template bio."""
    return _upsert(db_path, ref_id, "bio", text.strip(), by)


def full_bio(template_bio: str, texts: dict) -> str:
    """What the settler gets in conversation: the rewritten bio (or the template), then the profile."""
    bio = (texts.get("bio") or "").strip() or (template_bio or "").strip()
    profile = (texts.get("profile") or "").strip()
    return f"{bio} {profile}".strip() if profile else bio
