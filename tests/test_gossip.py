"""Gossip from the memory graph: the player's real deeds by word of mouth.
Built on a small graph with the real schema."""
import inspect
import sqlite3
import threading
import time
from types import SimpleNamespace

from src.remember.graph import SCHEMA
from src.remember.gossip import Gossip


class _Graph:
    """Enough of MemoryGraph for gossip: entities_for, _conn, _lock."""

    def __init__(self, path):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.executescript(SCHEMA)
        self._lock = threading.Lock()

    def entities_for(self, term):
        rows = self._conn.execute("SELECT id, name, kind FROM entity WHERE lower(name)=lower(?)", (term,)).fetchall()
        return [{"id": i, "name": n, "kind": k} for i, n, k in rows]


def _graph(tmp_path):
    g = _Graph(str(tmp_path / "memory_graph.db"))
    now = time.time()
    for i, kind, name in [(1, "person", "Sebastian"), (2, "person", "Kellogg"), (3, "mission", "Cabot Mission"),
                          (4, "person", "Cait"), (5, "person", "Piper")]:
        g._conn.execute("INSERT INTO entity (id, world_id, kind, name, norm, source, created_at) VALUES (?,?,?,?,?,?,?)",
                        (i, "default", kind, name, name.lower(), "test", now))
    facts = [  # id, subject, predicate, object, value, day, importance
        (1, 1, "killed", 2, "revenge for his son", 600.0, 5),
        (2, 1, "finished_mission", 3, None, 605.0, 4),
        (3, 1, "feels_about", 4, "fond of her", 606.0, 5),     # a feeling: never gossip
        (4, 1, "killed", 5, None, 500.0, 5),                    # too old for the window
        (5, 4, "killed", 2, None, 604.0, 5),                    # not the player's deed
        (6, 1, "helped", 4, "carried her home", 607.0, 3),      # small: settlers' talk only
    ]
    for fid, s, p, o, v, d, imp in facts:
        g._conn.execute("INSERT INTO fact (id, world_id, subject_id, predicate, object_id, value, valid_from_day, "
                        "recorded_at, importance) VALUES (?,?,?,?,?,?,?,?,?)", (fid, "default", s, p, o, v, d, now, imp))
    g._conn.execute("INSERT INTO known_by VALUES (1, 4, 'witnessed', 600)")
    g._conn.commit()
    return g


def _gossip(tmp_path, chance=0.0):
    gs = Gossip(str(tmp_path))
    gs._rng = SimpleNamespace(random=lambda: chance, choice=lambda xs: sorted(xs)[0])
    return gs


class TestHeard:

    def test_a_stranger_has_heard_the_biggest_recent_deed(self, tmp_path):
        g, gs = _graph(tmp_path), _gossip(tmp_path)
        line = gs.observe(object(), g, "default", "Sebastian", 610, [("00ABCD", "Marcy Long")], True)
        assert line.startswith("Word has reached Marcy Long: Sebastian killed Kellogg")
        assert "hearsay" in line and "10 days ago" in line

    def test_once_per_conversation_and_per_day_and_never_twice(self, tmp_path):
        g, gs = _graph(tmp_path), _gossip(tmp_path)
        conv = object()
        assert gs.observe(conv, g, "default", "Sebastian", 610, [("A", "Marcy")], True)
        assert gs.observe(conv, g, "default", "Sebastian", 610, [("A", "Marcy")], True) == ""   # same conversation
        assert gs.observe(object(), g, "default", "Sebastian", 610.5, [("A", "Marcy")], True) == ""  # same day
        nxt = gs.observe(object(), g, "default", "Sebastian", 611, [("A", "Marcy")], True)
        assert "finished the job Cabot Mission" in nxt                                            # the next deed
        assert gs.observe(object(), g, "default", "Sebastian", 612, [("A", "Marcy")], True) == ""  # nothing else big

    def test_never_feelings_old_deeds_or_other_peoples(self, tmp_path):
        g, gs = _graph(tmp_path), _gossip(tmp_path)
        seen = []
        for d in range(610, 616):
            seen.append(gs.observe(object(), g, "default", "Sebastian", d, [("A", "Marcy")], True))
        text = " ".join(seen)
        assert "fond of her" not in text and "Piper" not in text and "Cait killed" not in text

    def test_state_survives_a_restart(self, tmp_path):
        g = _graph(tmp_path)
        _gossip(tmp_path).observe(object(), g, "default", "Sebastian", 610, [("A", "Marcy")], True)
        line = _gossip(tmp_path).observe(object(), g, "default", "Sebastian", 611, [("A", "Marcy")], True)
        assert "Kellogg" not in line and "Cabot" in line


class TestTalkAroundHere:

    def test_settlers_chew_over_a_deed_sometimes(self, tmp_path):
        g = _graph(tmp_path)
        assert _gossip(tmp_path, chance=0.9).observe(object(), g, "default", "Sebastian", 610,
                                                     [("A", "Marcy"), ("B", "Jun")], False, "Sanctuary") == ""
        line = _gossip(tmp_path, chance=0.0).observe(object(), g, "default", "Sebastian", 610,
                                                     [("A", "Marcy"), ("B", "Jun")], False, "Sanctuary")
        assert line.startswith("Talk around here lately: Sebastian") and "Marcy and Jun" in line

    def test_a_few_topics_per_place_per_day(self, tmp_path):
        g, gs = _graph(tmp_path), _gossip(tmp_path)
        lines = [gs.observe(object(), g, "default", "Sebastian", 610, [("A", "M"), ("B", "J")], False, "Sanctuary")
                 for _ in range(6)]
        assert sum(1 for x in lines if x) == 3          # killed, finished the job, helped - then nothing new


def test_wired_with_companions_left_out():
    from src import game_manager
    src = inspect.getsource(game_manager.GameStateManager._gossip_line)
    assert 'graph_mode(self.__config) != "use"' in src
    assert "self.__radio_contacts.get(c.name) is None" in src


class TestTheSameNameInTwoPlaythroughs:

    def test_the_second_world_hears_its_own_news(self, tmp_path):
        g = _graph(tmp_path)
        now = time.time()
        # a second playthrough, same player name: its own entities, made later (higher ids)
        for i, kind, name in [(11, "person", "Sebastian"), (12, "person", "Swan")]:
            g._conn.execute("INSERT INTO entity (id, world_id, kind, name, norm, source, created_at) VALUES "
                            "(?,?,?,?,?,?,?)", (i, "second", kind, name, name.lower(), "test", now))
        g._conn.execute("INSERT INTO fact (id, world_id, subject_id, predicate, object_id, value, valid_from_day, "
                        "recorded_at, importance) VALUES (?,?,?,?,?,?,?,?,?)",
                        (21, "second", 11, "killed", 12, None, 40.0, now, 5))
        g._conn.commit()
        line = _gossip(tmp_path).observe(object(), g, "second", "Sebastian", 45, [("00ABCD", "Marcy Long")], True)
        assert line and "Swan" in line, line
