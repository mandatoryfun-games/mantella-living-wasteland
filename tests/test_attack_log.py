"""Settlement attacks kept for the radio news: one record per attack, from SKK's state as the game sends it.

The beacon value: "" no attack, "warning|<place>", "attack|<place>|<names>|<alive>"; missing = an older script.
"""
import json
import sqlite3

import pytest

from src.radio_news.attack_log import AttackLog, attack_facts

W = "w1"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "wrvr.db"


def done(path, world=W):
    if not path.exists():
        return []
    con = sqlite3.connect(path)
    rows = con.execute("select settlement, names, peak, started_day, ended_day from attacks where world = ? "
                       "order by id", (world,)).fetchall()
    con.close()
    return [{"settlement": r[0], "names": json.loads(r[1]), "peak": r[2], "started_day": r[3], "ended_day": r[4]}
            for r in rows]


class TestOneRecordPerAttack:

    def test_an_attack_is_kept_from_start_to_all_clear(self, path):
        log = AttackLog(path)
        log.observe("warning|Sanctuary", 100.0, W)
        log.observe("attack|Sanctuary|Raider Psycho,Raider Scum|6", 100.1, W)
        log.observe("attack|Sanctuary|Raider Psycho,Raider Waster|3", 100.2, W)
        log.observe("", 100.3, W)
        [rec] = done(path)
        assert rec["settlement"] == "Sanctuary" and rec["started_day"] == 100.1 and rec["ended_day"] == 100.3
        assert rec["peak"] == 6 and rec["names"] == ["Raider Psycho", "Raider Scum", "Raider Waster"]

    def test_readings_during_one_attack_do_not_make_more_records(self, path):
        log = AttackLog(path)
        for _ in range(5):
            log.observe("attack|Sanctuary|Feral Ghoul|20", 100.1, W)
        log.observe("", 100.2, W)
        log.observe("", 100.3, W)
        assert len(done(path)) == 1

    def test_a_warning_alone_is_not_an_attack(self, path):
        log = AttackLog(path)
        log.observe("warning|Sanctuary", 100.0, W)
        log.observe("", 100.1, W)
        assert done(path) == []

    def test_an_older_game_script_changes_nothing(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, W)
        log.observe(None, 100.2, W)              # no value at all: not an all-clear
        log.observe("", 100.3, W)
        assert done(path)[0]["ended_day"] == 100.3

    def test_an_attack_without_a_game_day_is_not_kept(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 0, W)
        log.observe("", 0, W)
        assert done(path) == []

    def test_each_world_keeps_its_own(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, "a")
        log.observe("", 100.2, "a")
        assert done(path, "a") and done(path, "b") == []

    def test_finished_attacks_survive_a_restart(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, W)
        log.observe("", 100.2, W)
        again = AttackLog(path)
        again.observe("attack|Abernathy Farm|Gunner|4", 101.0, W)
        again.observe("", 101.1, W)
        assert [r["settlement"] for r in done(path)] == ["Sanctuary", "Abernathy Farm"]


class TestWritesOncePerAttack:

    def test_nothing_is_written_while_the_attack_goes_on(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider Psycho|6", 100.1, W)
        log.observe("attack|Sanctuary|Raider Scum|4", 100.2, W)
        assert not path.exists()
        log.observe("", 100.3, W)
        assert path.exists() and len(done(path)) == 1

    def test_only_the_all_clear_writes(self, path, monkeypatch):
        log = AttackLog(path)
        writes = []
        real = log._write
        monkeypatch.setattr(log, "_write", lambda *a: (writes.append(1), real(*a)))
        for i in range(10):
            log.observe(f"attack|Sanctuary|Raider {i}|{i}", 100.1, W)
        log.observe("", 100.3, W)
        log.observe("", 100.4, W)
        assert len(writes) == 1


class TestAsNews:

    def test_a_finished_attack_in_the_window_is_news(self, path):
        log = AttackLog(path)
        log.observe("attack|Somerville Place|Feral Ghoul,Glowing One|45", 100.1, W)
        log.observe("", 100.2, W)
        [fact] = attack_facts(path, W, 100, 101)
        assert fact.place == "Somerville Place" and "feral ghouls" in fact.text and "45" in fact.text

    def test_an_attack_still_going_is_not_news_yet(self, path):
        AttackLog(path).observe("attack|Sanctuary|Raider|3", 100.1, W)
        assert attack_facts(path, W, 100, 101) == []

    def test_outside_the_window_is_not_news(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 90.0, W)
        log.observe("", 90.1, W)
        assert attack_facts(path, W, 100, 101) == []

    def test_the_news_claims_no_outcome_the_data_does_not_have(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, W)
        log.observe("", 100.2, W)
        text = attack_facts(path, W, 100, 101)[0].text.lower()
        for claim in ("defended", "repelled", "fought off", "beaten", "lost", "destroyed", "won"):
            assert claim not in text

    def test_no_file_means_no_attacks(self, tmp_path):
        assert attack_facts(tmp_path / "none.db", W, 0, 999) == []


class TestTheAllClearOnlyWhenSeen:
    """Every attack item said "the all-clear was called afterwards" - also an attack whose end was never seen,
    because SKK's value moved on to an attack elsewhere first."""

    def test_an_attack_ended_by_another_one_claims_no_all_clear(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, W)
        log.observe("attack|Red Rocket|Gunner|5", 100.4, W)
        log.observe("", 100.45, W)
        sanctuary, red_rocket = attack_facts(path, W, 100, 101)
        assert "all-clear" not in sanctuary.text
        assert "the all-clear came" in red_rocket.text

    def test_a_database_from_before_says_nothing_either_way(self, path):
        con = sqlite3.connect(path)
        con.execute("create table attacks (id integer primary key, world text not null, settlement text not null, "
                    "names text not null, peak integer not null, started_day real not null, ended_day real not null)")
        con.execute("insert into attacks (world, settlement, names, peak, started_day, ended_day) "
                    "values (?, 'Sanctuary', '[\"Raider\"]', 3, 100.1, 100.2)", (W,))
        con.commit()
        con.close()
        [fact] = attack_facts(path, W, 100, 101)
        assert "all-clear" not in fact.text
        # the old file takes new rows too
        AttackLog(path)._write(W, [{"settlement": "Abernathy Farm", "names": ["Gunner"], "peak": 4,
                                    "started_day": 100.3, "ended_day": 100.4, "cleared": 1}])
        assert "the all-clear came" in attack_facts(path, W, 100, 101)[1].text


class TestNotGenericNews:
    """The settlement by name and what the record holds that makes this attack this one."""

    def test_the_settlement_who_how_many_and_how_long(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary Hills|Gunner Conscript,Gunner Lieutenant|7", 100.10, W)
        log.observe("", 100.20, W)                    # 2.4 hours later
        [fact] = attack_facts(path, W, 100, 101)
        assert fact.text == ("Gunners attacked Sanctuary Hills; about 7 of them at once; "
                             "the all-clear came after a couple of hours")

    def test_a_repeat_attack_says_so(self, path):
        log = AttackLog(path)
        for start in (97.0, 100.0):
            log.observe("attack|Abernathy Farm|Raider|3", start, W)
            log.observe("", start + 0.01, W)
        later = attack_facts(path, W, 99, 101)[0]
        assert "the second attack there in three days" in later.text

    def test_the_place_carries_its_description(self, path):
        log = AttackLog(path)
        log.observe("attack|Abernathy Farm|Raider|3", 100.1, W)
        log.observe("", 100.2, W)
        [fact] = attack_facts(path, W, 100, 101, describe=lambda name: "a family farm south of Sanctuary")
        assert fact.place == "Abernathy Farm, a family farm south of Sanctuary"
        assert "Abernathy Farm" in fact.text


class TestOneStateAtATime:
    """The game value holds one SKK state; the save's world is known only once a conversation has started."""

    def test_an_attack_somewhere_else_ends_the_one_before(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, W)
        log.observe("attack|Red Rocket|Gunner|5", 100.4, W)
        log.observe("", 100.6, W)
        first, second = done(path)
        assert (first["settlement"], first["ended_day"]) == ("Sanctuary", 100.4)
        assert (second["settlement"], second["started_day"], second["ended_day"]) == ("Red Rocket", 100.4, 100.6)

    def test_an_attack_before_the_first_conversation_is_written_once_the_world_is_known(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, "")
        log.observe("", 100.2, "")
        assert done(path, "") == [] and done(path) == []
        log.observe("", 100.5, W)                     # the next reading after a conversation started
        [rec] = done(path)
        assert (rec["settlement"], rec["started_day"], rec["ended_day"]) == ("Sanctuary", 100.1, 100.2)

    def test_an_attack_going_when_the_world_becomes_known_belongs_to_it(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, "")
        log.observe("", 100.3, W)
        assert done(path)[0]["settlement"] == "Sanctuary"

    def test_a_playthrough_whose_world_is_called_default_keeps_its_attacks(self, path):
        log = AttackLog(path)
        log.observe("attack|Somerville Place|Triggerman|5", 100.1, "default")
        log.observe("", 100.2, "default")
        [rec] = done(path, "default")
        assert rec["settlement"] == "Somerville Place"
        assert attack_facts(path, "default", 100, 101)

    def test_an_attack_from_another_save_is_dropped(self, path):
        log = AttackLog(path)
        log.observe("attack|Sanctuary|Raider|3", 100.1, "a")
        log.observe("", 50.2, "b")                    # another save loaded before the all-clear
        assert done(path, "a") == [] and done(path, "b") == []


class TestTheServerFeedsIt:

    def gm(self, attack_log, world=W, known=True):
        from src.game_manager import GameStateManager
        gm = object.__new__(GameStateManager)
        gm._GameStateManager__attack_log = attack_log
        gm._GameStateManager__last_world_id = world
        gm._GameStateManager__world_known = known
        return gm

    def test_a_reading_reaches_the_log(self, path):
        gm = self.gm(AttackLog(path))
        gm._note_attack("attack|Sanctuary|Gunner|4", 100.1)
        gm._note_attack("", 100.2)
        assert done(path)[0]["settlement"] == "Sanctuary"

    def test_the_default_world_is_written_once_a_conversation_named_it(self, path):
        gm = self.gm(AttackLog(path), world="default")
        gm._note_attack("attack|Sanctuary|Gunner|4", 100.1)
        gm._note_attack("", 100.2)
        assert done(path, "default")[0]["settlement"] == "Sanctuary"

    def test_before_any_conversation_the_attack_waits_for_the_world(self, path):
        log = AttackLog(path)
        gm = self.gm(log, world="default", known=False)
        gm._note_attack("attack|Sanctuary|Gunner|4", 100.1)
        gm._note_attack("", 100.2)
        assert done(path, "default") == []
        gm._GameStateManager__world_known = True       # the session's first conversation
        gm._note_attack("", 100.3)
        assert done(path, "default")[0]["settlement"] == "Sanctuary"

    def test_a_broken_log_never_breaks_the_request(self):
        class Broken:
            def observe(self, *a):
                raise RuntimeError("disk full")
        self.gm(Broken())._note_attack("attack|Sanctuary|Gunner|4", 100.1)

    def test_no_log_is_fine(self):
        self.gm(None)._note_attack("attack|Sanctuary|Gunner|4", 100.1)
