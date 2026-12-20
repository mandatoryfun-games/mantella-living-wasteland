"""A brand-new save reports no milestones as the string "None".

On the first conversation of a fresh save, Papyrus sends its own
None as text - not the "NONE" the wire contract names - the server stored
it, and the next prompt died in int("None"). Every turn after that answered
"Internal error", so the conversation was over before it started.

Refused at ingest, dropped when the snapshot is loaded, ignored by the
facts builder: the value is already on disk in any save that hit it.
"""
import json

from src.world_facts import build_world_facts, get_milestone_formids_decimal


A_REAL_MILESTONE = str(get_milestone_formids_decimal()[0])


class TestTheFactsBuilderSurvivesIt:

    def test_the_exact_value_from_the_new_save(self):
        assert build_world_facts(["None"]) == ""

    def test_nothing_else_numeric_is_lost(self):
        facts = build_world_facts(["None", "", "  ", A_REAL_MILESTONE])
        assert facts, "the real milestone still produces its fact"

    def test_ints_and_digit_strings_both_work(self):
        assert build_world_facts([int(A_REAL_MILESTONE)]) == build_world_facts([A_REAL_MILESTONE])

    def test_an_empty_report_is_simply_no_facts(self):
        assert build_world_facts([]) == ""


class TestTheSnapshotHealsItself:

    def _snapshot(self, tmp_path, stored):
        p = tmp_path / "quest_snapshot.json"
        p.write_text(json.dumps({"running_quests": [], "completed_milestones": stored}),
                     encoding="utf-8")
        from src.quest_snapshot import QuestSnapshot
        return QuestSnapshot(str(p))

    def test_a_file_already_holding_none_loads_clean(self, tmp_path):
        snap = self._snapshot(tmp_path, ["None"])
        assert snap.get_completed_milestones() == set()
        # and the prompt path that used to crash now runs
        assert build_world_facts(snap.get_completed_milestones()) == ""

    def test_real_ids_beside_it_are_kept(self, tmp_path):
        snap = self._snapshot(tmp_path, ["None", A_REAL_MILESTONE])
        assert snap.get_completed_milestones() == {A_REAL_MILESTONE}


class TestItIsNeverStored:

    def test_ingest_drops_it(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager._process_milestone_result)
        assert "_is_formid(f)" in src
