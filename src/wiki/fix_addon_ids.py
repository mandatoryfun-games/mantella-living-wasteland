"""Repair an existing wiki.db whose add-on rows still carry the raw
``{{DLC ID|...}}`` template as their form id.

The importer (dump_parser) stored that template text verbatim, so 85
quests and 197 characters - every add-on one - had no usable id and the
game was never asked about a single Far Harbor, Nuka-World or Automatron
quest. One pass here:

* adds a ``plugin`` column to ``quests`` and ``characters``;
* turns each template into a six-digit local id and names its plugin from
  the infobox ``games`` code (or the editor-id prefix for quests);
* gives base-game rows ``Fallout4.esm``;
* splits a field holding several ids into one row per id.

Run: ``python -m src.wiki.fix_addon_ids`` (backs the file up first).
"""
from __future__ import annotations

import re
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

from src.wiki.addon_plugins import (BASE_PLUGIN, parse_formid_field,
                                    plugin_from_edid, plugin_from_games)

_GAMES = re.compile(r"\|\s*games\s*=\s*([^\n|]+)")


def _has_column(cur: sqlite3.Cursor, table: str, column: str) -> bool:
    cur.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cur.fetchall())


def migrate(db_path: str | Path, backup: bool = True) -> dict[str, int]:
    """Repair the database in place. Returns counts of what changed."""
    db_path = Path(db_path)
    if backup:
        target = db_path.with_name(f"{db_path.name}.bak-{date.today():%Y%m%d}")
        if not target.exists():
            shutil.copy2(db_path, target)

    stats = {"base": 0, "addon": 0, "split_rows": 0, "unresolved_addon": 0, "left": 0}
    con = sqlite3.connect(db_path)
    cur = con.cursor()
    for table in ("quests", "characters"):
        if not _has_column(cur, table, "plugin"):
            cur.execute(f"ALTER TABLE {table} ADD COLUMN plugin TEXT DEFAULT ''")
        has_edid = _has_column(cur, table, "edid")
        cols = "id, formid, wiki_content" + (", edid" if has_edid else "")
        cur.execute(f"SELECT {cols} FROM {table}")
        rows = cur.fetchall()
        for row in rows:
            row_id, formid, content = row[0], row[1], row[2] or ""
            edid = row[3] if has_edid else ""
            ids = parse_formid_field(formid)
            if not ids:
                stats["left"] += 1
                continue
            m = _GAMES.search(content)
            plugin = plugin_from_games(m.group(1) if m else None) or plugin_from_edid(edid)
            first_hex, first_addon = ids[0]
            if first_addon:
                if not plugin:
                    stats["unresolved_addon"] += 1
                stats["addon"] += 1
            else:
                plugin = BASE_PLUGIN
                stats["base"] += 1
            cur.execute(f"UPDATE {table} SET formid = ?, plugin = ? WHERE id = ?",
                        (first_hex, plugin or "", row_id))
            # Further ids in the same field become their own rows.
            for hex_id, is_addon in ids[1:]:
                cur.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,))
                src = cur.fetchone()
                names = [d[0] for d in cur.description]
                values = dict(zip(names, src))
                values.pop("id")
                values["formid"] = hex_id
                values["plugin"] = (plugin or "") if is_addon else BASE_PLUGIN
                cur.execute(
                    f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                    tuple(values.values()))
                stats["split_rows"] += 1
    con.commit()
    con.close()
    return stats


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else str(Path("data") / "Fallout4" / "wiki.db")
    print(migrate(path))
