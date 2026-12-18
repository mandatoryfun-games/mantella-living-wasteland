"""Running quests the player has never been given, and quests reported twice.

The game scans every quest id the wiki knows and reports each one that is
running with a stage above zero. Two things that list could contain were
not jobs the player was working on:

- Feeding the Troops at stage 10. The Brotherhood radiant system starts it
  in the background and picks a farm the moment the player is a member; the
  wiki's stage table starts at 30, the stage Teagan sets when the player
  accepts. Companions were told about a job nobody had offered.
- Getting Technical three times: the wiki holds three pages for one form id,
  so the id list sent to the game carried it three times.
"""
from src.quest_trigger import (enrich_quests_with_metadata, first_displayed_stage,
                               offered_quests, parse_running_quests)

FEEDING = """{{Infobox quest |edid =BoSR05}} ==Quest stages== {{Quest stage table FO4
 |stage1 = 30 |desc1 = Secure settlement crops at (location) |log1 = Proctor Teagan...
 |stage2 = 40 |desc2 = Report to Proctor Teagan
 |stage3 = 50 |desc3 = Quest complete |status3 = finish
 |stage4 = 355 |desc4 = Quest failed |status4 = fail }} ==Notes== * something"""

GUN_RUN = """==Quest stages== {{Quest stage table |stage1 = 0 |desc1 = Quest started
 |stage2 = 5 |desc2 = Kill the Mirelurks |stage3 = 90 |desc3 = Quest complete |status3 = finish }}"""


class _Db:
    is_available = True

    def __init__(self, rows):
        self.rows = rows

    def get_quest_by_formid(self, formid_hex):
        return self.rows.get(formid_hex)


class TestTheStageTable:

    def test_first_listed_stage(self):
        assert first_displayed_stage(FEEDING) == 30
        assert first_displayed_stage(GUN_RUN) == 0

    def test_no_table_means_no_opinion(self):
        assert first_displayed_stage("==Notes== nothing here") is None
        assert first_displayed_stage("") is None
        assert first_displayed_stage(None) is None


class TestOffered:

    def _quests(self):
        # 859826 = 0x000D1EB2, 1197014 = 0x001243D6, 120615 = 0x0001D727
        raw = "859826:Feeding the Troops:10|1197014:Gun Run:1|120615:Painting the Town:30"
        return parse_running_quests(raw)

    def test_a_quest_below_its_first_stage_is_not_offered(self):
        quests = self._quests()
        enrich_quests_with_metadata(quests, _Db({
            "000D1EB2": {"title": "Feeding the Troops", "quest_type": "bos rad",
                         "location": "The Prydwen", "wiki_content": FEEDING},
            "001243D6": {"title": "Gun Run", "quest_type": "misc",
                         "location": "Salem", "wiki_content": GUN_RUN},
        }))
        by_name = {q['name']: q for q in quests}
        assert by_name["Feeding the Troops"]['offered'] is False
        assert by_name["Gun Run"]['offered'] is True
        # No wiki row at all: never dropped.
        assert by_name["Painting the Town"]['offered'] is True
        assert [q['name'] for q in offered_quests(quests)] == ["Gun Run", "Painting the Town"]

    def test_at_or_above_the_first_stage_is_offered(self):
        quests = parse_running_quests("859826:Feeding the Troops:30|859827:Feeding the Troops:40")
        db = _Db({"000D1EB2": {"title": "Feeding the Troops", "quest_type": "bos rad",
                               "location": "", "wiki_content": FEEDING},
                  "000D1EB3": {"title": "Feeding the Troops", "quest_type": "bos rad",
                               "location": "", "wiki_content": FEEDING}})
        enrich_quests_with_metadata(quests, db)
        assert all(q['offered'] for q in quests)

    def test_without_a_database_nothing_is_dropped(self):
        quests = self._quests()
        enrich_quests_with_metadata(quests, None)
        assert offered_quests(quests) == quests


class TestParsing:

    def test_a_colon_in_the_name_does_not_eat_the_stage(self):
        quests = parse_running_quests("179686:Treasure Hunt: Raider hunting for Caps:30")
        assert quests == [{'formid_decimal': '179686',
                           'name': 'Treasure Hunt: Raider hunting for Caps', 'stage': '30'}]

    def test_the_same_quest_is_reported_once(self):
        raw = "1780488:Getting Technical:30|1780488:Getting Technical:30|1780488:Getting Technical:30|120615:Painting the Town:30"
        names = [q['name'] for q in parse_running_quests(raw)]
        assert names == ["Getting Technical", "Painting the Town"]

    def test_malformed_entries_are_still_skipped(self):
        assert parse_running_quests("junk|:Name:1|123:NoStage") == []


class TestTheGameManagerUsesIt:

    def test_unoffered_quests_never_reach_the_snapshot_or_the_prompt(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("enrich_quests_with_metadata(quests, db)")
        block = src[i:i + 1500]
        assert block.index("quests = offered_quests(quests)") < block.index("snapshot.update_running_quests(quests)")
        assert block.index("quests = offered_quests(quests)") < block.index("build_quest_context_for_llm(quests)")


class TestTheIdListIsDistinct:

    def test_get_all_quest_formids_decimal_has_no_repeats(self, tmp_path):
        import sqlite3
        from src.wiki.wiki_db import WikiDB
        db_path = tmp_path / "wiki.db"
        con = sqlite3.connect(db_path)
        con.execute("CREATE TABLE quests (formid TEXT, title TEXT)")
        con.executemany("INSERT INTO quests VALUES (?, ?)", [
            ("001B2B08", "Getting Technical"), ("001B2B08", "Getting Technical (part)"),
            ("001B2B08", "Getting Technical (other)"), ("0001D727", "Painting the Town"),
            ("zz", "bad"), ("", "blank")])
        con.commit()
        con.close()
        ids = WikiDB(db_path).get_all_quest_formids_decimal()
        assert ids == [0x001B2B08, 0x0001D727]
