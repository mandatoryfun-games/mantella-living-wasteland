"""Where the settings are kept: settings.db in the Mantella folder, one row per setting.

Settings were a config.ini the player edited by hand. They are set on the pages now and stored here; a config.ini
found on the first start with no settings stored is read in once and then set aside under another name
(src/config/config_loader.py).
"""
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

DB_NAME = "settings.db"
RETIRED_SUFFIX = ".imported"        # config.ini.imported: the file the settings were read in from, kept


def path_for(save_folder) -> Path:
    return Path(save_folder) / DB_NAME


def _connect(save_folder) -> sqlite3.Connection:
    con = sqlite3.connect(str(path_for(save_folder)), timeout=10)
    con.execute("CREATE TABLE IF NOT EXISTS settings ("
                "identifier TEXT PRIMARY KEY, value TEXT NOT NULL, changed REAL NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS documents ("
                "name TEXT PRIMARY KEY, body TEXT NOT NULL, changed REAL NOT NULL)")
    return con


def text_of(value) -> str:
    """A setting's value as stored: the text its own parse() reads back."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def read_all(save_folder) -> dict[str, str] | None:
    """Every stored setting; None when nothing has been stored yet (no file, or an empty one)."""
    if not path_for(save_folder).is_file():
        return None
    try:
        with closing(sqlite3.connect(f"file:{path_for(save_folder).as_posix()}?mode=ro", uri=True, timeout=10)) as con:
            rows = con.execute("SELECT identifier, value FROM settings").fetchall()
    except sqlite3.Error:
        return None
    return dict(rows) if rows else None


def write_all(save_folder, values: dict) -> None:
    """Stores these settings in one step; a row whose value is unchanged keeps its time."""
    os.makedirs(str(save_folder), exist_ok=True)
    now = time.time()
    with closing(_connect(save_folder)) as con:
        with con:
            con.executemany(
                "INSERT INTO settings (identifier, value, changed) VALUES (?, ?, ?) "
                "ON CONFLICT(identifier) DO UPDATE SET value = excluded.value, changed = excluded.changed "
                "WHERE settings.value IS NOT excluded.value",
                [(str(k), text_of(v), now) for k, v in values.items()])


def read_document(save_folder, name: str) -> tuple[str, float] | None:
    """A stored text that is more than one setting (the model table): (the text, when it last changed);
    None when there is none."""
    if not path_for(save_folder).is_file():
        return None
    try:
        with closing(sqlite3.connect(f"file:{path_for(save_folder).as_posix()}?mode=ro", uri=True, timeout=10)) as con:
            row = con.execute("SELECT body, changed FROM documents WHERE name = ?", (name,)).fetchone()
    except sqlite3.Error:
        return None
    return (row[0], row[1]) if row else None


def write_document(save_folder, name: str, body: str) -> None:
    os.makedirs(str(save_folder), exist_ok=True)
    with closing(_connect(save_folder)) as con:
        with con:
            con.execute("INSERT INTO documents (name, body, changed) VALUES (?, ?, ?) "
                        "ON CONFLICT(name) DO UPDATE SET body = excluded.body, changed = excluded.changed",
                        (name, body, time.time()))


def delete_document(save_folder, name: str) -> None:
    if not path_for(save_folder).is_file():
        return
    with closing(_connect(save_folder)) as con:
        with con:
            con.execute("DELETE FROM documents WHERE name = ?", (name,))


def read_value(save_folder, identifier: str, default: str = "") -> str:
    """One setting, for a tool that runs without the server. A folder that still has only its config.ini
    (the server has not started since) is read from that."""
    stored = read_all(save_folder)
    if stored is not None:
        return stored.get(identifier, default)
    import configparser
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        ini.read(Path(save_folder) / "config.ini", encoding="utf-8")
    except (OSError, configparser.Error):
        return default
    for section in ini.sections():
        if ini.has_option(section, identifier):
            return ini.get(section, identifier).strip()
    return default
