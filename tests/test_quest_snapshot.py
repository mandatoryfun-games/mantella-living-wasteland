"""Tests for the persistent quest snapshot (running quests + completed milestones)."""
import json
import pytest


class TestQuestSnapshotPersistence:

    def test_fresh_snapshot_is_empty(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        snap = QuestSnapshot(str(tmp_path / "quest_snapshot.json"))
        assert snap.get_running_quests() == []

    def test_running_quests_persist_across_instances(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        path = str(tmp_path / "quest_snapshot.json")
        quests = [
            {'formid_decimal': '736898', 'name': 'Concierge', 'stage': '100',
             'faction': 'Other', 'location': 'Vault 111'},
        ]
        QuestSnapshot(path).update_running_quests(quests)
        reloaded = QuestSnapshot(path)
        assert reloaded.get_running_quests() == quests

    def test_a_report_is_the_whole_truth_of_the_loaded_save(self, tmp_path):
        """The game scans every milestone each time, so a save from before one finished no longer has it."""
        from src.quest_snapshot import QuestSnapshot
        path = str(tmp_path / "quest_snapshot.json")
        snap = QuestSnapshot(path)
        snap.report_completed_milestones(["123", "456"])
        snap.report_completed_milestones(["123"])
        assert QuestSnapshot(path).get_completed_milestones() == {"123"}

    def test_get_completed_milestones_returns_copy(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        snap = QuestSnapshot(str(tmp_path / "quest_snapshot.json"))
        snap.report_completed_milestones(["123"])
        returned = snap.get_completed_milestones()
        returned.add("999")
        assert snap.get_completed_milestones() == {"123"}

    def test_a_report_says_whether_anything_changed(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        snap = QuestSnapshot(str(tmp_path / "quest_snapshot.json"))
        assert snap.report_completed_milestones(["123", "456"]) is True
        assert snap.report_completed_milestones(["456", "123"]) is False
        assert snap.report_completed_milestones(["123"]) is True
        assert snap.report_completed_milestones([]) is True
        assert snap.get_completed_milestones() == set()

    def test_singleton_initialized_with_save_folder_then_reused(self, tmp_path):
        import src.quest_snapshot as qs
        qs.reset_quest_snapshot()  # isolate from other tests
        assert qs.get_quest_snapshot() is None
        snap = qs.init_quest_snapshot(str(tmp_path))
        assert snap is qs.get_quest_snapshot()
        qs.reset_quest_snapshot()

    def test_corrupted_file_starts_fresh(self, tmp_path):
        from src.quest_snapshot import QuestSnapshot
        path = tmp_path / "quest_snapshot.json"
        path.write_text("{not valid json", encoding="utf-8")
        snap = QuestSnapshot(str(path))
        assert snap.get_running_quests() == []
        assert snap.get_completed_milestones() == set()
