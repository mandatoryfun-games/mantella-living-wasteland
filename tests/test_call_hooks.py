"""A check-in caller rings about something real from the save: an attack this week, a deed word of has got
around, a rumour, who is travelling with the player, the hour - not a made-up reason, and not the same joke
every time."""
import sqlite3
from types import SimpleNamespace

import pytest

from src import call_hooks
from src.incoming_calls import checkin_text
from src.radio_news.attack_log import AttackLog

W = "w1"


@pytest.fixture
def save(tmp_path):
    conv_dir = tmp_path / "conversations"
    conv_dir.mkdir()
    con = sqlite3.connect(conv_dir / "memory_graph.db")
    con.executescript("""
        create table entity (id integer primary key, world_id text, kind text, name text, norm text, role text,
                             description text);
        create table fact (id integer primary key, world_id text, subject_id integer, predicate text,
                           object_id integer, value text, valid_from_day real, importance real);""")
    con.executemany("insert into entity (id, world_id, kind, name, norm, role) values (?,?,?,?,?,?)", [
        (1, W, "person", "Sebastian", "sebastian", ""),
        (2, W, "place", "Combat Zone", "combat zone", ""),
        (3, W, "person", "Cait", "cait", "companion"),
    ])
    con.commit()
    con.close()
    con = sqlite3.connect(conv_dir / "conversations.db")
    con.executescript("""
        create table conversations (id text primary key, world_id text, started_at real, ended_at real,
                                    game_days real, source text);
        create table faction_rumors (id integer primary key, world_id text, faction text, source_npc_name text,
                                     source_npc_ref_id text, content text, game_days real, created_at real);""")
    con.commit()
    con.close()
    return SimpleNamespace(conv_dir=conv_dir, radio_db=tmp_path / "wrvr.db")


def _deed(save, text, day, predicate="fought", place=2):
    con = sqlite3.connect(save.conv_dir / "memory_graph.db")
    con.execute("insert into fact (world_id, subject_id, predicate, object_id, value, valid_from_day, importance) "
                "values (?,?,?,?,?,?,?)", (W, 1, predicate, place, text, day, 8))
    con.commit()
    con.close()


class TestWhatThereIsToRingAbout:

    def test_a_damaged_memory_graph_is_said_so_in_the_log_and_the_call_still_goes(self, save, monkeypatch):
        (save.conv_dir / "memory_graph.db").write_bytes(b"not a database at all")
        warned = []
        monkeypatch.setattr(call_hooks.logger, "warning", lambda msg, *a, **k: warned.append(str(msg)))
        hooks = call_hooks.hooks(save.conv_dir, save.radio_db, W, 102.5, followers=("Curie",), caller="Deacon")
        assert any("Ask after Curie" in h for h in hooks)
        # the logger is shared: a background thread left by another test (a singer's voice being sent to a
        # TTS that is not running) can warn at the same moment - only this module's warnings count
        mine = [w for w in warned if w.startswith("Call hooks:")]
        assert len(mine) == 1 and "memory graph" in mine[0], warned

    def test_an_attack_this_week(self, save):
        log = AttackLog(save.radio_db)
        log.observe("attack|Sanctuary Hills|Gunner Conscript|6", 100.1, W)
        log.observe("", 100.2, W)
        [hook] = [h for h in call_hooks.hooks(save.conv_dir, save.radio_db, W, 102.5) if "Gunners" in h]
        assert "attacked Sanctuary Hills" in hook and "2 days ago" in hook and "everyone came through" in hook

    def test_a_deed_word_of_has_got_around_with_the_names_in_it(self, save):
        _deed(save, "with Cait and MacCready", 101.0)
        [hook] = [h for h in call_hooks.hooks(save.conv_dir, save.radio_db, W, 101.5) if "Word reached you" in h]
        assert "Sebastian fought" in hook and "Cait" in hook and "Combat Zone" in hook and "today" in hook

    def test_who_is_with_them_and_the_hour(self, save):
        hooks = call_hooks.hooks(save.conv_dir, save.radio_db, W, 100.95, followers=("Curie",), caller="Deacon")
        assert any("Ask after Curie" in h for h in hooks)
        assert any("middle of the night" in h for h in hooks)
        assert not any("Ask after Deacon" in h for h in call_hooks.hooks(save.conv_dir, save.radio_db, W, 100.5,
                                                                            followers=("Deacon",), caller="Deacon"))

    def test_old_news_is_not_a_reason(self, save):
        _deed(save, "with Cait", 80.0)
        assert call_hooks.hooks(save.conv_dir, save.radio_db, W, 100.5) == []

    def test_a_save_with_nothing_gives_nothing(self, tmp_path):
        assert call_hooks.hooks(tmp_path / "none", tmp_path / "none.db", W, 100.5) == []


class TestTheCallersReason:

    def test_a_real_reason_is_preferred(self):
        hooks = ["You heard that raiders attacked Sanctuary Hills yesterday: ask whether they were there."]
        text = checkin_text("Piper", 14, SimpleNamespace(random=lambda: 0.2), hooks)
        assert hooks[0] in text and "Do not open with how long it has been" in text

    def test_now_and_then_a_general_one_even_so(self):
        hooks = ["You heard that raiders attacked Sanctuary Hills yesterday: ask whether they were there."]
        text = checkin_text("Piper", 14, SimpleNamespace(random=lambda: 0.9), hooks)
        assert hooks[0] not in text

    def test_without_one_the_general_angles_serve(self):
        text = checkin_text("Piper", 14, SimpleNamespace(random=lambda: 0.2), [])
        assert "You have not seen or talked to them for 14 days." in text


class TestACallerWhoWasThere:
    """Settlers and companions who fought off an attack rang to ask the player about it as news - "I heard synths hit
    Sanctuary, were you around for that?" - though they live there. A caller last seen at the settlement that was
    attacked was there: they talk about it as someone who lived through it, never as news."""

    @staticmethod
    def _attack(save, place="Sanctuary"):
        log = AttackLog(save.radio_db)
        log.observe(f"attack|{place}|Synth Trooper|40", 100.1, W)
        log.observe("", 100.2, W)

    @staticmethod
    def _hook(save, **kw):
        [hook] = [h for h in call_hooks.hooks(save.conv_dir, save.radio_db, W, 102.5, **kw) if "attacked" in h]
        return hook

    def test_one_who_lives_there_talks_as_one_who_was_there(self, save):
        self._attack(save)
        hook = self._hook(save, caller="Deacon", caller_seen_at="Sanctuary")
        assert "you were there" in hook.lower()
        assert "ask whether they were there" not in hook and "You heard" not in hook

    def test_one_from_elsewhere_still_heard_it_and_asks(self, save):
        self._attack(save)
        hook = self._hook(save, caller="Cait", caller_seen_at="Spectacle Island")
        assert hook.startswith("You heard that") and "ask whether they were there" in hook

    def test_the_place_named_a_little_differently_still_counts(self, save):
        self._attack(save, place="Sanctuary Hills")
        assert "you were there" in self._hook(save, caller="Deacon", caller_seen_at="Sanctuary").lower()

    def test_nowhere_known_is_heard_as_news(self, save):
        self._attack(save)
        assert self._hook(save, caller="Deacon").startswith("You heard that")
