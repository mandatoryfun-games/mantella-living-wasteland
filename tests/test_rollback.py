"""A save loaded from before the server's last known moment: the memories dated after it are counted, the player
is asked, and "delete" removes exactly those - conversations with their lines (a crashed, undated one too),
summaries, diary and arc entries that began after the save, rumours, graph facts and episodes, attacks - after
a backup of each database. Nothing of the save's own stretch is touched, nothing of another playthrough, and a
fact closed after the save is open again."""
import sqlite3
from types import SimpleNamespace

import pytest

from src.conversation.conversation_db import ConversationDB
from src.http.communication_constants import communication_constants as cc
from src.radio_news.attack_log import AttackLog
from src.remember import rollback
from src.remember.graph import MemoryGraph

W = "w1"
SAVE_DAY = 744.13           # the loaded save: 3 am on day 744
MINUTE = 1.0 / 1440.0


@pytest.fixture
def world(tmp_path):
    conv_dir = tmp_path / "conversations"
    conv_dir.mkdir()
    db = ConversationDB(conv_dir / "conversations.db")
    before = db.start_conversation(W, started_at=1000.0)
    db.save_message(before, W, "Curie", "1", "assistant", "Curie: Good morning.", created_at=1001.0)
    db.end_conversation(before, game_days=743.9, ended_at=1002.0)
    near = db.start_conversation(W, started_at=1500.0)          # a minute after the save: the save itself
    db.save_message(near, W, "Curie", "1", "assistant", "Curie: Ready?", created_at=1501.0)
    db.end_conversation(near, game_days=SAVE_DAY + MINUTE, ended_at=1502.0)
    after = db.start_conversation(W, started_at=2000.0)
    db.save_message(after, W, "Curie", "1", "assistant", "Curie: That grenade...", created_at=2001.0)
    db.save_message(after, W, "Deacon", "2", "assistant", "Deacon: Ouch.", created_at=2002.0)
    db.end_conversation(after, game_days=744.2, ended_at=2003.0)
    crashed = db.start_conversation(W, started_at=2500.0)       # the game crashed in it: no day, no end
    db.save_message(crashed, W, "Curie", "1", "assistant", "Curie: Look out!", created_at=2501.0)
    other = db.start_conversation("w2", started_at=2000.0)      # another playthrough: never touched
    db.save_message(other, "w2", "Cait", "3", "assistant", "Cait: Hm.", created_at=2001.0)
    db.end_conversation(other, game_days=744.5, ended_at=2003.0)
    con = db.conn
    con.execute("insert into summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at, game_days) "
                "values (?,?,?,?,?,?,?,?)", (W, "Curie", "1", "A quiet morning.", 1000.0, 1002.0, 1003.0, 743.9))
    con.execute("insert into summaries (world_id, npc_name, npc_ref_id, content, from_ts, to_ts, created_at, game_days) "
                "values (?,?,?,?,?,?,?,?)", (W, "Curie", "1", "The grenade.", 2000.0, 2003.0, 2004.0, 744.2))
    con.execute("insert into diary_entries (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to, "
                "summaries_from_ts, summaries_to_ts, created_at) values (?,?,?,?,?,?,?,?,?)",
                (W, "Curie", "1", "Dear diary, a blast.", 744.15, 744.2, 2000.0, 2004.0, 2005.0))
    con.execute("insert into character_arcs (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to, "
                "diary_from_ts, diary_to_ts, created_at) values (?,?,?,?,?,?,?,?,?)",
                (W, "Curie", "1", "Her arc.", 740.0, 744.2, 1000.0, 2005.0, 2005.0))
    con.execute("insert into faction_rumors (world_id, faction, source_npc_name, source_npc_ref_id, content, game_days, created_at) "
                "values (?,?,?,?,?,?,?)", (W, "Settler", "x", "9", "The General got blown up.", 744.18, 2006.0))
    con.commit()
    g = MemoryGraph(conv_dir / "memory_graph.db")
    gc = g._conn
    for eid, world, kind, name in ((1, W, "person", "Sebastian"), (2, W, "place", "Kingsport"), (3, "w2", "person", "Cait")):
        gc.execute("insert into entity (id, world_id, kind, name, norm, source, created_at) values (?,?,?,?,?,'conversation',1.0)",
                   (eid, world, kind, name, name.lower()))
    facts = [  # id, world, predicate, valid_from, valid_to, closed_at, closed_by
        (10, W, "visited", 743.8, None, None, None),
        (11, W, "fought", 744.15, None, None, None),            # of the dead stretch
        (12, W, "lives_at", 740.0, 744.19, 2006.0, 11),         # closed after the save: open again
        (13, W, "hid_at", 744.16, 744.19, 2006.0, 11),          # begun and closed after the save: goes
        (14, "w2", "fought", 744.3, None, None, None),          # another playthrough
        (15, W, "owes", None, None, None, None),                # undated, told only in the crashed conversation
        (16, W, "knows", 743.5, None, None, None),              # told before and again in the dead stretch
    ]
    for fid, world, pred, vf, vt, ca, cb in facts:
        gc.execute("insert into fact (id, world_id, subject_id, predicate, object_id, value, valid_from_day, valid_to_day, "
                   "recorded_at, closed_at, closed_by) values (?,?,?,?,?,'',?,?,900.0,?,?)",
                   (fid, world, 3 if world == "w2" else 1, pred, 3 if world == "w2" else 2, vf, vt, ca, cb))
    gc.executemany("insert into fact_source (fact_id, conversation_id, message_id) values (?,?,?)",
                   [(11, after, 5), (15, crashed, 7), (16, before, 1), (16, after, 6)])
    gc.execute("insert into known_by (fact_id, entity_id, how, since_day) values (11, 1, 'saw', 744.15)")
    gc.execute("insert into known_by (fact_id, entity_id, how, since_day) values (16, 1, 'told', 743.5)")
    for eid, world, cid, d_from, d_to in ((20, W, before, 743.85, 743.9), (21, W, after, 744.16, 744.2),
                                          (22, W, crashed, None, None), (23, "w2", other, 744.3, 744.5)):
        gc.execute("insert into episode (id, world_id, conversation_id, game_day_from, game_day_to) values (?,?,?,?,?)",
                   (eid, world, cid, d_from, d_to))
    gc.execute("insert into episode_party (episode_id, entity_id, role) values (21, 1, 'present')")
    gc.execute("insert into episode_party (episode_id, entity_id, role) values (22, 1, 'present')")
    gc.commit()
    radio = tmp_path / "wrvr.db"
    log = AttackLog(radio)
    log.observe("attack|Greentop Nursery|Gunner|6", 721.5, W)
    log.observe("", 721.6, W)
    log.observe("attack|Kingsport Lighthouse|Synth|34", 744.0, W)      # began before the save...
    log.observe("", 744.2, W)                                            # ...recorded at its end, after it
    log.observe("attack|Finch Farm|Deathclaw|2", 744.3, W)
    log.observe("", 744.31, W)
    log.observe("attack|Croup Manor|Ghoul|3", 744.35, "w2")
    log.observe("", 744.4, "w2")
    return SimpleNamespace(conv_dir=conv_dir, radio=radio, before=before, near=near, after=after, crashed=crashed,
                           other=other, log=log)


EXPECTED = {"conversations": 2, "messages": 3, "summaries": 1, "diary_entries": 1, "character_arcs": 0,
            "faction_rumors": 1, "facts": 3, "episodes": 2, "attacks": 2}            # 15 in all


class TestWhatTheServerSees:

    def test_the_latest_day_is_the_newest_stamp_of_this_world(self, world):
        assert rollback.latest_day(world.conv_dir, world.radio, W) == pytest.approx(744.31)
        assert rollback.latest_day(world.conv_dir, world.radio, "w2") == pytest.approx(744.5)
        assert rollback.latest_day(world.conv_dir, world.radio, "nobody") is None

    def test_a_save_just_behind_the_latest_is_not_a_rollback(self):
        assert not rollback.behind(744.2, 744.2 - 2 * MINUTE)       # two game minutes: the save itself
        assert rollback.behind(744.2, 744.13)
        assert not rollback.behind(None, 744.13)

    def test_what_a_rollback_would_remove_is_counted_by_kind(self, world):
        assert rollback.count_after(world.conv_dir, world.radio, W, SAVE_DAY) == EXPECTED


class TestDelete:

    def test_only_the_dead_stretch_of_this_world_goes(self, world):
        removed = rollback.delete_after(world.conv_dir, world.radio, W, SAVE_DAY)
        assert {k: v for k, v in removed.items() if k in EXPECTED} == EXPECTED and removed["errors"] == []
        con = sqlite3.connect(world.conv_dir / "conversations.db")
        assert {r[0] for r in con.execute("select id from conversations")} == {world.before, world.near, world.other}
        assert con.execute("select count(*) from messages").fetchone()[0] == 3        # morning, ready, Cait
        assert [r[0] for r in con.execute("select content from summaries")] == ["A quiet morning."]
        assert con.execute("select count(*) from diary_entries").fetchone()[0] == 0
        assert con.execute("select count(*) from character_arcs").fetchone()[0] == 1   # began before the save: kept
        assert con.execute("select count(*) from faction_rumors").fetchone()[0] == 0
        g = sqlite3.connect(world.conv_dir / "memory_graph.db")
        assert {r[0] for r in g.execute("select id from fact")} == {10, 12, 14, 16}
        assert [r[0] for r in g.execute("select conversation_id from fact_source")] == [world.before]   # 16's dead citation dropped
        assert {r[0] for r in g.execute("select fact_id from known_by")} == {16}
        assert {r[0] for r in g.execute("select id from episode")} == {20, 23}
        assert g.execute("select count(*) from episode_party").fetchone()[0] == 0
        r = sqlite3.connect(world.radio)
        assert sorted(row[0] for row in r.execute("select settlement from attacks")) == ["Croup Manor", "Greentop Nursery"]

    def test_a_fact_closed_after_the_save_is_open_again_one_begun_after_it_is_not_resurrected(self, world):
        removed = rollback.delete_after(world.conv_dir, world.radio, W, SAVE_DAY)
        assert removed["facts_reopened"] == 1
        g = sqlite3.connect(world.conv_dir / "memory_graph.db")
        assert g.execute("select valid_to_day, closed_at, closed_by from fact where id=12").fetchone() == (None, None, None)
        assert g.execute("select count(*) from fact where id=13").fetchone()[0] == 0

    def test_each_database_is_backed_up_first(self, world):
        rollback.delete_after(world.conv_dir, world.radio, W, SAVE_DAY)
        copies = list(world.conv_dir.glob("*.rollback-*.db")) + list(world.radio.parent.glob("wrvr.rollback-*.db"))
        assert len(copies) == 3, copies
        backup = next(world.conv_dir.glob("conversations.rollback-*.db"))
        assert sqlite3.connect(backup).execute("select count(*) from conversations").fetchone()[0] == 5

    def test_a_second_pass_finds_nothing(self, world):
        rollback.delete_after(world.conv_dir, world.radio, W, SAVE_DAY)
        assert sum(rollback.count_after(world.conv_dir, world.radio, W, SAVE_DAY).values()) == 0
        assert not rollback.behind(rollback.latest_day(world.conv_dir, world.radio, W), SAVE_DAY)

    def test_an_attack_still_open_in_memory_is_forgotten_too(self, world):
        world.log.observe("attack|Somerville Place|Raider|5", 744.33, W)     # began in the dead stretch, no all-clear yet
        assert world.log.forget_after(W, rollback.cut_day(SAVE_DAY)) == 1
        world.log.observe("", 744.34, W)                                     # the all-clear writes nothing now
        r = sqlite3.connect(world.radio)
        assert r.execute("select count(*) from attacks where settlement='Somerville Place'").fetchone()[0] == 0
        world.log.observe("attack|Oberland Station|Raider|5", 743.0, W)      # one begun before the save stays
        assert world.log.forget_after(W, rollback.cut_day(SAVE_DAY)) == 0


def _manager(world):
    from src.game_manager import GameStateManager
    gm = GameStateManager.__new__(GameStateManager)
    gm._GameStateManager__game = SimpleNamespace(conversation_folder_path=world.conv_dir)
    gm._GameStateManager__config = SimpleNamespace(save_folder=str(world.radio.parent))
    gm._GameStateManager__last_world_id = ""
    gm._GameStateManager__world_known = False
    gm._GameStateManager__attack_log = world.log
    gm._GameStateManager__talk = None               # no conversation running when the save is loaded
    return gm


def _check(world_id, day):
    return {cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_LOADCHECK, cc.KEY_STARTCONVERSATION_WORLDID: world_id,
            "mantella_game_days": day}


class TestThroughTheGame:
    """The game sends the loaded save's day on load; the reply carries what the message box shows and echoes the
    day; the player's button comes back as a second request."""

    def test_the_load_check_counts_and_the_delete_answer_removes(self, world):
        gm = _manager(world)
        check = gm.load_check(_check(W, SAVE_DAY))
        assert check[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_LOADCHECK
        assert check[cc.KEY_ROLLBACK_COUNT] == 15 and check[cc.KEY_ROLLBACK_HOURS] == pytest.approx(4.3, abs=0.1)
        assert check["mantella_game_days"] == SAVE_DAY
        done = gm.rollback({**_check(W, SAVE_DAY), cc.KEY_REQUESTTYPE: cc.KEY_REQUESTTYPE_ROLLBACK, cc.KEY_ROLLBACK_CHOICE: "delete"})
        assert done[cc.KEY_REPLYTYPE] == cc.KEY_REPLYTYPE_ROLLBACKDONE and done[cc.KEY_ROLLBACK_COUNT] == 15
        assert done["mantella_game_days"] == SAVE_DAY
        assert gm.load_check(_check(W, SAVE_DAY))[cc.KEY_ROLLBACK_COUNT] == 0

    def test_keep_changes_nothing(self, world):
        gm = _manager(world)
        done = gm.rollback({**_check(W, SAVE_DAY), cc.KEY_ROLLBACK_CHOICE: "keep"})
        assert done[cc.KEY_ROLLBACK_COUNT] == 0
        assert sum(rollback.count_after(world.conv_dir, world.radio, W, SAVE_DAY).values()) == 15
        assert not list(world.conv_dir.glob("*.rollback-*.db"))

    def test_a_save_at_the_latest_moment_asks_nothing(self, world):
        assert _manager(world).load_check(_check(W, 744.31))[cc.KEY_ROLLBACK_COUNT] == 0

    def test_the_loaded_world_is_the_one_asked_about(self, world):
        gm = _manager(world)
        check = gm.load_check(_check("w2", 744.0))
        assert check[cc.KEY_ROLLBACK_COUNT] == 5          # Cait's talk and line, her fact, episode and attack
        assert gm._GameStateManager__last_world_id == "w2"

    @pytest.mark.parametrize("day", ["744.13", None, 0, True])
    def test_a_day_that_is_not_a_number_does_nothing(self, world, day):
        gm = _manager(world)
        assert gm.load_check(_check(W, day))[cc.KEY_ROLLBACK_COUNT] == 0
        done = gm.rollback({**_check(W, day), cc.KEY_ROLLBACK_CHOICE: "delete"})
        assert done[cc.KEY_ROLLBACK_COUNT] == 0
        assert sum(rollback.count_after(world.conv_dir, world.radio, W, SAVE_DAY).values()) == 15
