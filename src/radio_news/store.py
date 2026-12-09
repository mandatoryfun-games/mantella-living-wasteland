"""WRVR's own database (wrvr.db in the save folder): the attacks kept for the news, and the station's memory.

The radio's only writes go here. Mantella's own stores (conversations.db, memory_graph.db, its JSON files) are
read by the radio and never written. Each playthrough (world) has its own rows; deleting the file resets the
station.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

DB_FILE = "wrvr.db"

SCHEMA = """
create table if not exists attacks (
    id integer primary key,
    world text not null,
    settlement text not null,
    names text not null,          -- json list of attacker names
    peak integer not null,
    started_day real not null,
    ended_day real not null,
    cleared integer               -- 1: the all-clear was seen; 0: SKK moved on to another attack first
);
create index if not exists attacks_by_day on attacks (world, started_day);
create table if not exists aired (
    world text not null,
    key text not null,
    stretch integer not null,
    primary key (world, key)
);
create table if not exists station (
    world text primary key,
    stretch integer not null default 0,
    debuted integer not null default 0,
    last_rescue integer,
    said text not null default '[]',
    songs text not null default '[]',
    quotes text not null default '[]'
);
"""


def connect(path: Path | str) -> sqlite3.Connection:
    con = sqlite3.connect(str(path), timeout=10)
    con.executescript(SCHEMA)
    # a database from before "cleared": its rows say nothing either way (null)
    if "cleared" not in {row[1] for row in con.execute("pragma table_info(attacks)")}:
        con.execute("alter table attacks add column cleared integer")
    return con


def read_only(path: Path | str) -> sqlite3.Connection | None:
    """For readers: None when the database does not exist yet (nothing has aired or been recorded)."""
    if not Path(path).exists():
        return None
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def loads(text, default):
    try:
        value = json.loads(text) if text else default
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default
