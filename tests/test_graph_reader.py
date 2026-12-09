"""The companion memory graph, phase 3: what an NPC remembers, in the prompt.
Design: https://claude.ai/artifact/U8sBWREu1GE2AeZrSjbxcr
"""
import time

import pytest

from src.remember.graph import MemoryGraph
from src.remember.graph_reader import ago, memory_note, render

WORLD = "w1"


@pytest.fixture
def g(tmp_path):
    g = MemoryGraph(tmp_path / "memory_graph.db")
    ids = {}
    for kind, name, role, mem, aliases in [
            ("person", "Cait", "companion", True, {"Cait"}), ("person", "Piper Wright", "companion", True, {"Piper"}),
            ("person", "Jack Cabot", "named", True, {"Jack Cabot", "Jack", "Cabot"}),
            ("person", "Preston Garvey", "companion", True, {"Preston Garvey", "Preston"}),
            ("place", "Sanctuary Hills", "", False, {"Sanctuary Hills", "Sanctuary"}),
            ("place", "The Castle", "", False, {"The Castle", "Castle"}), ("person", "Sebastian", "", False, {"Sebastian"})]:
        ids[name] = g.add_entity(kind, name, role=role, has_memory=mem, source="test", aliases=aliases)

    def fact(s, p, o, day, to=None, known=("Cait",), how="witnessed", value=None, imp=3):
        fid = g._conn.execute("INSERT INTO fact(world_id, subject_id, predicate, object_id, value, valid_from_day, "
                              "valid_to_day, recorded_at, importance) VALUES (?,?,?,?,?,?,?,?,?)",
                              (WORLD, ids[s], p, ids.get(o), value, day, to, time.time(), imp)).lastrowid
        for k in known:
            g._conn.execute("INSERT INTO known_by(fact_id, entity_id, how, since_day) VALUES (?,?,?,?)", (fid, ids[k], how, day))
        return fid

    fact("Sebastian", "worked_for", "Jack Cabot", 610.0)
    fact("Cait", "feels_about", "Jack Cabot", 640.0, value="distrusts him")
    fact("Sebastian", "met", "Jack Cabot", 600.0, known=("Piper Wright",))         # the first companion was not there
    fact("Preston Garvey", "lives_at", "Sanctuary Hills", 100.0, to=500.0, known=("Cait",))
    fact("Preston Garvey", "lives_at", "The Castle", 500.0, known=("Cait",))
    fact("Sebastian", "killed", "Jack Cabot", 700.0)                               # a later save's future
    g._conn.commit()
    g._ids = ids
    yield g
    g.close()


class TestWhatIsRemembered:

    def test_only_what_she_knows_on_what_is_named(self, g):
        note = memory_note(g, WORLD, ["Cait"], "Sebastian", "what about Jack Cabot", "Bunker Hill", 664.0)
        assert "Cait remembers:" in note and "worked for Jack Cabot" in note and "distrusts him" in note
        assert "met Jack" not in note                    # the other companion's memory, not hers
        assert "killed" not in note                      # day 700 has not happened on a day-664 save

    def test_an_older_save_brings_back_what_was_true_then(self, g):
        now = memory_note(g, WORLD, ["Cait"], "Sebastian", "where is Preston", "Diamond City", 664.0)
        assert "lives at The Castle" in now and "Sanctuary" not in now
        then = memory_note(g, WORLD, ["Cait"], "Sebastian", "where is Preston", "Diamond City", 300.0)
        assert "lives at Sanctuary Hills" in then and "Castle" not in then

    def test_once_per_conversation_and_nothing_when_nothing_is_known(self, g):
        seen = set()
        assert memory_note(g, WORLD, ["Cait"], "Sebastian", "what about Jack Cabot", None, 664.0, already=seen)
        assert memory_note(g, WORLD, ["Cait"], "Sebastian", "and Jack Cabot again", None, 664.0, already=seen) == ""
        assert memory_note(g, WORLD, ["Cait"], "Sebastian", "nice weather", None, 664.0) == ""

    def test_each_npc_gets_their_own(self, g):
        note = memory_note(g, WORLD, ["Cait", "Piper Wright"], "Sebastian", "what about Jack Cabot", None, 664.0)
        assert "Cait remembers:" in note and "Piper Wright remembers:" in note and "met Jack Cabot" in note

    def test_wording(self):
        assert ago(650.0, 664.0) == "14 days ago" or ago(650.0, 664.0) == "2 weeks ago"
        assert ago(663.5, 664.0) == "today" and ago(None, 664.0) == "some time ago"
        assert render("Sebastian", "other", "Dogmeat", "plans to track Kellogg with him", 0) == \
            "Sebastian: plans to track Kellogg with him (about Dogmeat)"
        assert render("Cait", "feels_about", "Jack Cabot", None, -2) == "Cait hates Jack Cabot"


class TestTheSwitch:

    def test_only_with_write_and_use(self):
        import inspect
        from src.conversation import conversation
        src = inspect.getsource(conversation)
        assert 'graph_mode(self.__context.config) != "use"' in src
        assert "self.__graph_memories(player_text, player_character.name)" in src


class TestFocus:
    """A turn that names someone brings only facts about what is named, not unrelated facts about others."""

    def test_a_named_turn_brings_only_facts_about_what_is_named(self, g):
        import time as _t
        ids = g._ids
        fid = g._conn.execute("INSERT INTO fact(world_id, subject_id, predicate, object_id, value, valid_from_day, "
                              "recorded_at, importance) VALUES (?,?,?,?,?,?,?,?)",
                              (WORLD, ids["Piper Wright"], "other", None, "sang at the bar opening", 600.0, _t.time(), 5)).lastrowid
        g._conn.execute("INSERT INTO known_by(fact_id, entity_id, how, since_day) VALUES (?,?,?,?)", (fid, ids["Cait"], "witnessed", 600.0))
        g._conn.commit()
        named = memory_note(g, WORLD, ["Cait", "Piper Wright"], "Sebastian", "what about Jack Cabot", None, 664.0)
        assert "sang" not in named and "Jack Cabot" in named
        unnamed = memory_note(g, WORLD, ["Cait", "Piper Wright"], "Sebastian", "nice day", None, 664.0)
        assert "sang" in unnamed                         # nothing named: a little about the people here
