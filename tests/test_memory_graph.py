"""The companion memory graph, phase 1: people, places, factions and missions from
game data, the names they go by, and the name lookup linked to them.
Design: https://claude.ai/artifact/U8sBWREu1GE2AeZrSjbxcr
"""
import csv
import json
import sqlite3

import pytest

from src.conversation.conversation_db import ConversationDB
from src.remember import recollect
from src.remember.graph import MemoryGraph, is_type_name, norm, person_aliases, place_aliases, unjoin

WORLD = "w1"


def make_wiki(path):
    w = sqlite3.connect(path)
    w.executescript("""
        CREATE TABLE characters (id INTEGER PRIMARY KEY, name TEXT, formid TEXT, race TEXT, gender TEXT, role TEXT,
                                 location TEXT, affiliation TEXT, wiki_content TEXT, plugin TEXT);
        CREATE TABLE quests (id INTEGER PRIMARY KEY, formid TEXT, edid TEXT, title TEXT, quest_type TEXT, location TEXT,
                             wiki_content TEXT, plugin TEXT);
        CREATE TABLE pages (id INTEGER PRIMARY KEY, title TEXT UNIQUE, wiki_content TEXT);
    """)
    w.executemany("INSERT INTO characters(name, formid, role, location, affiliation) VALUES (?,?,?,?,?)", [
        ("Jack Cabot", "00047EB7", "Scientist", "Cabot House", "Cabot family"),
        ("Lorenzo Cabot", "47ec5", "Scientist", "Parsons State Insane Asylum", "Cabot family"),
        ("Jack Rockford", "", "", "Mass Fusion building", "Mass Fusion"),
        ("Danse", "", "Companion", "Cambridge Police Station", "Brotherhood of SteelRecon Squad Gladius"),
        ("Piper Wright", "", "Companion", "Diamond City", "Publick Occurrences"),
        ("Brotherhood soldier", "", "Soldier", "The Prydwen", "Brotherhood of Steel"),
    ])
    w.executemany("INSERT INTO quests(title, location) VALUES (?,?)", [("The Secret of Cabot House", "Cabot House")])
    w.executemany("INSERT INTO pages(title, wiki_content) VALUES (?,?)", [
        ("Parsons State Insane Asylum", "{{Infobox location\n|games =FO4\n|part of =[[The Commonwealth]]\n}}"),
        ("The Third Rail", "{{Infobox location\n|games =FO4\n|part of =[[Goodneighbor]]\n}}"),
        ("Brotherhood of Steel", "{{Infobox faction\n|games =FO1FO3FO4\n}}"),
        ("Megaton", "{{Infobox location\n|games =FO3\n}}"),
    ])
    w.commit()
    w.close()


def make_csv(path):
    with open(path, "w", encoding="utf-8", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=["name", "base_id", "ref_id"])
        wr.writeheader()
        wr.writerows([{"name": "Paladin Danse", "base_id": "", "ref_id": ""},
                      {"name": "Preston Garvey Impersonator", "base_id": "", "ref_id": ""},
                      {"name": "Settler", "base_id": "", "ref_id": ""}])


@pytest.fixture
def graph(tmp_path):
    make_wiki(tmp_path / "wiki.db")
    make_csv(tmp_path / "chars.csv")
    conv = ConversationDB(tmp_path / "conversations.db")
    c = conv.start_conversation(WORLD)
    for i in range(6):
        conv.save_message(c, WORLD, "Pilot Reyes", "FF00A1", "assistant", f"line {i}", created_at=1.0 + i)
        conv.save_message(c, WORLD, "Piper", "002F1F", "assistant", f"line {i}", created_at=10.0 + i)
    conv.close()
    (tmp_path / "registry.json").write_text(json.dumps({
        "002DE2": {"assigned_name": "Felicia Bright"}, "FF00A1": {"assigned_name": "Pilot Reyes"}}), encoding="utf-8")
    g = MemoryGraph(tmp_path / "memory_graph.db")
    g.seed(wiki_db=tmp_path / "wiki.db", characters_csv=tmp_path / "chars.csv",
           conversations_db=tmp_path / "conversations.db", registry_json=tmp_path / "registry.json")
    yield g
    g.close()


def names(g, term):
    return sorted(e["name"] for e in g.entities_for(term))


class TestNames:

    def test_aliases(self):
        assert {"Jack Cabot", "Jack", "Cabot", "Cabots", "the Cabots"} <= person_aliases("Jack Cabot")
        assert "Longfellow" in person_aliases("Old Longfellow") and "Reyes" in person_aliases("Pilot Reyes")
        assert {"Parsons", "Third Rail"} <= place_aliases("Parsons State Insane Asylum") | place_aliases("The Third Rail")
        assert norm("Parson's  Insane-Asylum") == "parsons insane asylum"

    def test_kinds_of_people_are_not_people(self):
        assert is_type_name("Brotherhood soldier") and is_type_name("Preston Garvey Impersonator")
        assert is_type_name("Institute Patrol 1") and not is_type_name("Jack Cabot") and not is_type_name("Brotherhood of Steel")

    def test_unjoin(self):
        assert unjoin("AcadiaThe Institute (formerly)") == "Acadia; The Institute (formerly)"
        assert unjoin("MacCready") == "MacCready"


class TestSeed:

    def test_one_name_many_people_and_one_person_many_names(self, graph):
        assert names(graph, "Cabot") == ["Jack Cabot", "Lorenzo Cabot"]
        assert names(graph, "Jack") == ["Jack Cabot", "Jack Rockford"]
        assert names(graph, "Lorenzo") == ["Lorenzo Cabot"]
        assert names(graph, "Parsons") == ["Parsons State Insane Asylum"]
        assert names(graph, "Third Rail") == ["The Third Rail"]
        assert names(graph, "Brotherhood") == ["Brotherhood of Steel"]
        assert names(graph, "Megaton") == []                         # not a Fallout 4 place

    def test_titles_and_first_names_join_the_same_person(self, graph):
        assert names(graph, "Paladin Danse") == names(graph, "Danse") == ["Danse"]
        assert names(graph, "Piper") == ["Piper Wright"]

    def test_roles_decide_who_has_a_memory(self, graph):
        by = {e["name"]: e for t in ("Danse", "Reyes", "Felicia Bright", "Jack Cabot", "Brotherhood soldier")
              for e in graph.entities_for(t)}
        assert by["Danse"]["role"] == "companion" and by["Danse"]["has_memory"]
        assert by["Pilot Reyes"]["role"] == "pilot" and by["Pilot Reyes"]["has_memory"]
        assert by["Jack Cabot"]["role"] == "named" and by["Jack Cabot"]["has_memory"]
        assert by["Felicia Bright"]["role"] == "generic" and not by["Felicia Bright"]["has_memory"]
        assert by["Brotherhood soldier"]["role"] == "generic"
        assert names(graph, "Impersonator") == []                     # a type gets no short names

    def test_seeding_again_changes_nothing(self, graph, tmp_path):
        before = graph._conn.execute("SELECT COUNT(*) FROM entity").fetchone()[0]
        graph.seed(wiki_db=tmp_path / "wiki.db", characters_csv=tmp_path / "chars.csv",
                   conversations_db=tmp_path / "conversations.db", registry_json=tmp_path / "registry.json")
        assert graph._conn.execute("SELECT COUNT(*) FROM entity").fetchone()[0] == before
        assert graph.seeded()

    def test_own_names_leave_out_shared_ones(self, graph):
        jack = graph.entities_for("Jack Cabot")[0]
        assert graph.names_of(jack["id"]) == ["Jack Cabot"]           # "Jack" and "Cabot" are shared


class TestLookupThroughTheGraph:

    def test_a_first_name_finds_lines_with_the_full_name_and_says_who(self, graph, tmp_path):
        db = ConversationDB(tmp_path / "conv2.db")
        c = db.start_conversation(WORLD)
        db.end_conversation(c, game_days=623.0)
        db.save_message(c, WORLD, "Cait", "079305", "assistant", "Lorenzo Cabot was a right piece of work.", created_at=1.0)
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Lorenzo", graph=graph)
        assert "Lorenzo Cabot (Cabot family)" in note and "right piece of work" in note
        # an ambiguous name searches the word alone, as before
        db.save_message(c, WORLD, "Cait", "079305", "assistant", "Jack owes us.", created_at=2.0)
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "and Jack", graph=graph)
        assert "mention Jack 1 time" in note
        db.close()

    def test_without_the_graph_nothing_changes(self, tmp_path):
        db = ConversationDB(tmp_path / "conv3.db")
        c = db.start_conversation(WORLD)
        db.save_message(c, WORLD, "Cait", "079305", "assistant", "Lorenzo was mad.", created_at=1.0)
        note = recollect.recollection_note(db, WORLD, ["Cait"], "Sebastian", "what about Lorenzo")
        assert "mention Lorenzo 1 time" in note
        db.close()

    def test_the_conversation_uses_it_once_seeded(self):
        import inspect
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        assert "open_graph(self.__conversation_db.db_path)" in src and "g.seeded()" in src
