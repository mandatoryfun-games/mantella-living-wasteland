"""
Fast wiki lookups from SQLite database.

Tables:
  - characters: name, formid, race, gender, role, location, affiliation, wiki_content
  - quests: formid, edid, title, quest_type, location, wiki_content
  - pages: title, wiki_content

Usage:
    from src.wiki.wiki_db import WikiDB
    
    db = WikiDB()
    char = db.get_character("<character name>")
    quest = db.get_quest_by_title("When Freedom Calls")
"""
import logging
import re
import sqlite3
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class WikiDB:
    """Fast O(1) lookups for wiki content from SQLite database."""
    
    DEFAULT_DB_PATH = Path("data/Fallout4/wiki.db")
    
    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or self.DEFAULT_DB_PATH
        self._conn: Optional[sqlite3.Connection] = None
    
    @property
    def is_available(self) -> bool:
        """Check if the database file exists."""
        return self.db_path.exists()
    
    @property
    def conn(self) -> sqlite3.Connection:
        """Lazy connection to database."""
        if self._conn is None:
            if not self.db_path.exists():
                raise FileNotFoundError(f"Wiki database not found: {self.db_path}")
            self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        return self._conn
    
    # -------------------------------------------------------------------------
    # Character lookups
    # -------------------------------------------------------------------------
    
    def get_character(self, name: str) -> Optional[dict]:
        """Lookup character by name (case-insensitive)."""
        cur = self.conn.cursor()
        cur.execute('SELECT * FROM characters WHERE name = ? COLLATE NOCASE', (name,))
        row = cur.fetchone()
        return dict(row) if row else None
    
    def get_character_by_formid(self, formid: str) -> Optional[dict]:
        """Lookup character by FormID."""
        formid = formid.upper().strip()
        cur = self.conn.cursor()
        cur.execute('SELECT * FROM characters WHERE formid = ?', (formid,))
        row = cur.fetchone()
        return dict(row) if row else None
    
    def search_characters(self, partial_name: str, limit: int = 10) -> list[dict]:
        """Search characters by partial name match."""
        cur = self.conn.cursor()
        cur.execute(
            'SELECT * FROM characters WHERE name LIKE ? LIMIT ?',
            (f'%{partial_name}%', limit)
        )
        return [dict(row) for row in cur.fetchall()]
    
    # -------------------------------------------------------------------------
    # Quest lookups
    # -------------------------------------------------------------------------
    
    def _has_plugin_column(self) -> bool:
        """The plugin column exists once fix_addon_ids has run (or the DB was
        regenerated). Older files still work, base game only."""
        cached = getattr(self, "_plugin_column", None)
        if cached is None:
            cur = self.conn.cursor()
            cur.execute("PRAGMA table_info(quests)")
            cached = any(r[1] == "plugin" for r in cur.fetchall())
            self._plugin_column = cached
        return cached

    def get_quest_by_formid(self, formid: str, plugin: Optional[str] = None) -> Optional[dict]:
        """Lookup quest by FormID (e.g., '000EDCEF'), or by six-digit local id
        plus plugin for an add-on quest ('027704', 'DLCNukaWorld.esm')."""
        formid = formid.upper().strip()
        cur = self.conn.cursor()
        if plugin and self._has_plugin_column():
            cur.execute('SELECT * FROM quests WHERE formid = ? AND plugin = ?', (formid, plugin))
        else:
            cur.execute('SELECT * FROM quests WHERE formid = ?', (formid,))
        row = cur.fetchone()
        return dict(row) if row else None

    def get_all_quest_ids_with_plugins(self) -> tuple[list[int], list[str]]:
        """Every usable quest id as (decimal, plugin) in two parallel lists,
        for Papyrus. Base-game ids resolve with Game.GetForm; add-on ids only
        with Game.GetFormFromFile(id, plugin), so an add-on row without a
        known plugin is left out rather than sent as a wrong base id."""
        from src.wiki.addon_plugins import BASE_PLUGIN
        has_plugin = self._has_plugin_column()
        cur = self.conn.cursor()
        cur.execute('SELECT formid' + (', plugin' if has_plugin else '')
                    + ' FROM quests WHERE formid IS NOT NULL AND formid != ""')
        ids: list[int] = []
        plugins: list[str] = []
        seen: set[tuple[int, str]] = set()
        for row in cur.fetchall():
            fid = (row[0] or '').strip()
            plugin = ((row[1] if has_plugin else '') or '').strip()
            if not re.fullmatch(r'[0-9A-Fa-f]{6,8}', fid):
                continue
            if len(fid) == 6 and (not plugin or plugin == BASE_PLUGIN):
                continue
            plugin = plugin or BASE_PLUGIN
            value = int(fid, 16)
            if (value, plugin) in seen:
                continue
            seen.add((value, plugin))
            ids.append(value)
            plugins.append(plugin)
        return ids, plugins

    def get_all_quest_formids_decimal(self) -> list[int]:
        """Base-game quest FormIDs as decimal integers for Papyrus. Add-on ids
        need their plugin: see get_all_quest_ids_with_plugins."""
        if self._has_plugin_column():
            ids, plugins = self.get_all_quest_ids_with_plugins()
            return [i for i, p in zip(ids, plugins) if p == "Fallout4.esm"]
        cur = self.conn.cursor()
        cur.execute('SELECT formid FROM quests WHERE formid IS NOT NULL AND formid != ""')
        # Distinct: several wiki pages can share one form id (Getting
        # Technical has three), and the game reported the quest once per
        # copy.
        result = []
        seen = set()
        for row in cur.fetchall():
            try:
                value = int(row[0], 16)
            except (ValueError, TypeError):
                continue
            if value not in seen:
                seen.add(value)
                result.append(value)
        return result
    
    def get_quest_by_edid(self, edid: str) -> Optional[dict]:
        """Lookup quest by EditorID (e.g., 'MQ102')."""
        cur = self.conn.cursor()
        cur.execute('SELECT * FROM quests WHERE edid = ? COLLATE NOCASE', (edid,))
        row = cur.fetchone()
        return dict(row) if row else None
    
    def get_quest_by_title(self, title: str) -> Optional[dict]:
        """Lookup quest by title (e.g., 'Reunions')."""
        cur = self.conn.cursor()
        cur.execute('SELECT * FROM quests WHERE title = ? COLLATE NOCASE', (title,))
        row = cur.fetchone()
        return dict(row) if row else None
    
    def search_quests(self, partial_title: str, limit: int = 10) -> list[dict]:
        """Search quests by partial title match."""
        cur = self.conn.cursor()
        cur.execute(
            'SELECT * FROM quests WHERE title LIKE ? LIMIT ?',
            (f'%{partial_title}%', limit)
        )
        return [dict(row) for row in cur.fetchall()]
    
    def get_quests_by_titles(self, titles: list[str]) -> list[dict]:
        """Get multiple quests by their titles."""
        if not titles:
            return []
        
        cur = self.conn.cursor()
        placeholders = ','.join(['?' for _ in titles])
        cur.execute(
            f'SELECT * FROM quests WHERE title IN ({placeholders}) COLLATE NOCASE',
            titles
        )
        return [dict(row) for row in cur.fetchall()]
    
    # -------------------------------------------------------------------------
    # General page lookups
    # -------------------------------------------------------------------------
    
    def get_page(self, title: str) -> Optional[dict]:
        """Lookup any wiki page by title."""
        cur = self.conn.cursor()
        cur.execute('SELECT * FROM pages WHERE title = ? COLLATE NOCASE', (title,))
        row = cur.fetchone()
        return dict(row) if row else None
    
    def search_pages(self, partial_title: str, limit: int = 10) -> list[dict]:
        """Search pages by partial title match."""
        cur = self.conn.cursor()
        cur.execute(
            'SELECT * FROM pages WHERE title LIKE ? LIMIT ?',
            (f'%{partial_title}%', limit)
        )
        return [dict(row) for row in cur.fetchall()]
    
    # -------------------------------------------------------------------------
    # Special pages
    # -------------------------------------------------------------------------
    
    def get_quests_overview_page(self) -> Optional[str]:
        """Get the 'Fallout 4 quests' overview page content.
        
        This page has complete tables of all quests with quest givers (NPCs).
        """
        page = self.get_page("Fallout 4 quests")
        if page:
            return page.get('wiki_content', '')
        return None
    
    # -------------------------------------------------------------------------
    # Stats
    # -------------------------------------------------------------------------
    
    def get_stats(self) -> dict:
        """Get database statistics."""
        cur = self.conn.cursor()
        
        cur.execute("SELECT COUNT(*) FROM characters")
        char_count = cur.fetchone()[0]
        
        cur.execute("SELECT COUNT(*) FROM quests")
        quest_count = cur.fetchone()[0]
        
        cur.execute("SELECT COUNT(*) FROM pages")
        page_count = cur.fetchone()[0]
        
        return {
            'characters': char_count,
            'quests': quest_count,
            'pages': page_count,
        }
    
    def close(self):
        """Close database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None


# Quick test
if __name__ == "__main__":
    db = WikiDB()
    
    if not db.is_available:
        print(f"Database not found: {db.db_path}")
        print("Run: python -m src.wiki.dump_parser --full")
        exit(1)
    
    print("WikiDB Test")
    print("=" * 50)
    
    stats = db.get_stats()
    print(f"Characters: {stats['characters']}")
    print(f"Quests: {stats['quests']}")
    print(f"Pages: {stats['pages']}")
    
    print("\n" + "-" * 50)
    print("Character lookup: Preston Garvey")
    char = db.get_character("Preston Garvey")
    if char:
        print(f"  Name: {char['name']}")
        print(f"  Role: {char['role']}")
        print(f"  Location: {char['location']}")
        print(f"  Wiki content: {len(char['wiki_content'])} chars")
    
    print("\n" + "-" * 50)
    print("Quest lookup: When Freedom Calls")
    quest = db.get_quest_by_title("When Freedom Calls")
    if quest:
        print(f"  Title: {quest['title']}")
        print(f"  FormID: {quest['formid']}")
        print(f"  EditorID: {quest['edid']}")
        print(f"  Wiki content: {len(quest['wiki_content'])} chars")
    
    db.close()
