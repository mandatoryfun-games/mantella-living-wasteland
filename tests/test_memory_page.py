"""The /memory page: the memory graph, view only, every name a link.

Built on a small graph made with the real schema (src/remember/graph.py)."""
import sqlite3
import time

from src.remember.graph import SCHEMA
from src.ui.memory_page import build_memory_index, build_memory_entity, find_graph


def _graph(tmp_path):
    folder = tmp_path / "data" / "Fallout4" / "conversations"
    folder.mkdir(parents=True)
    g = folder / "memory_graph.db"
    c = sqlite3.connect(g)
    c.executescript(SCHEMA)
    now = time.time()
    ents = [(1, "person", "Cait", "companion", 1), (2, "person", "Jack Cabot", "named", 1),
            (3, "place", "Cabot House", "", 0), (4, "person", "Sebastian", "", 0)]
    for i, kind, name, role, mem in ents:
        c.execute("INSERT INTO entity (id, world_id, kind, name, norm, role, has_memory, source, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?,?)", (i, "default", kind, name, name.lower(), role, mem, "test", now))
        c.execute("INSERT INTO alias VALUES (?,?,?)", (i, name, name.lower()))
    c.execute("INSERT INTO alias VALUES (2, 'Cabot', 'cabot')")
    facts = [(1, 2, "lives_at", 3, None, 609.0, None, 2, 0), (2, 1, "feels_about", 2, "distrusts him", 624.0, None, 3, -2),
             (3, 4, "met", 3, None, 600.0, None, 1, 0)]
    for fid, s, p, o, v, d0, d1, imp, feel in facts:
        c.execute("INSERT INTO fact (id, world_id, subject_id, predicate, object_id, value, valid_from_day, valid_to_day, "
                  "recorded_at, importance, feeling) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (fid, "default", s, p, o, v, d0, d1, now, imp, feel))
    c.executemany("INSERT INTO known_by VALUES (?,?,?,?)", [(1, 2, "witnessed", 609.0), (2, 1, "witnessed", 624.0),
                                                              (2, 2, "told", 624.0), (3, 1, "witnessed", 600.0)])
    c.execute("INSERT INTO fact_source VALUES (2, 'conv1', 7)")
    c.commit()
    c.close()
    conv = sqlite3.connect(folder / "conversations.db")
    conv.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, npc_name TEXT, role TEXT, content TEXT)")
    conv.execute("INSERT INTO messages VALUES (7, 'Cait', 'assistant', 'That Cabot played us, I tell ya.')")
    conv.commit()
    conv.close()
    return tmp_path


class TestMemoryPage:

    def test_finds_the_graph_under_the_save_folder(self, tmp_path):
        save = _graph(tmp_path)
        g, cv = find_graph(save)
        assert g.name == "memory_graph.db" and cv.name == "conversations.db"

    def test_index_lists_who_remembers_and_links(self, tmp_path):
        g, _ = find_graph(_graph(tmp_path))
        h = build_memory_index(g)
        assert "3 facts" in h
        assert 'href="/memory/e/1">Cait</a>' in h and 'href="/memory/e/2">Jack Cabot</a>' in h
        assert 'href="/memory/e/3">Cabot House</a>' in h

    def test_search_by_alias(self, tmp_path):
        g, _ = find_graph(_graph(tmp_path))
        h = build_memory_index(g, q="cabot")
        found = h.split("Found for")[1].split("</section>")[0]
        assert "Jack Cabot" in found and "Cabot House" in found and "Cait" not in found

    def test_entity_page_links_facts_and_lines(self, tmp_path):
        g, cv = find_graph(_graph(tmp_path))
        h = build_memory_entity(g, cv, 2)
        assert "<h1>Jack Cabot</h1>" in h and "also: Cabot" in h
        assert "Linked to" in h and 'href="/memory/e/3">Cabot House</a>' in h and 'href="/memory/e/1">Cait</a>' in h
        assert "distrusts him" in h and "hated" in h
        assert "(told)" in h                                   # Jack only heard about it
        assert "That Cabot played us" in h                     # the line the fact came from
        assert "Jack Cabot remembers" in h

    def test_what_someone_remembers_beyond_themselves(self, tmp_path):
        g, cv = find_graph(_graph(tmp_path))
        h = build_memory_entity(g, cv, 1)
        mine = h.split("Cait remembers")[1]
        assert "Sebastian" in mine and "met" in mine

    def test_no_graph_and_unknown_id(self, tmp_path):
        assert "No memory graph yet" in build_memory_index(None, save_folder=tmp_path)
        g, cv = find_graph(_graph(tmp_path))
        assert "No entry 99" in build_memory_entity(g, cv, 99)

    def test_names_are_escaped(self, tmp_path):
        g, cv = find_graph(_graph(tmp_path))
        c = sqlite3.connect(g)
        c.execute("UPDATE entity SET name='<b>x</b>' WHERE id=3")
        c.commit()
        c.close()
        assert "<b>x</b>" not in build_memory_entity(g, cv, 2)
