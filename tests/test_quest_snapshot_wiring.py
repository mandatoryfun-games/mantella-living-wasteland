"""Tests that game_manager persists quest scan results to the QuestSnapshot."""
import json
from unittest.mock import MagicMock

import pytest

from src.http.communication_constants import communication_constants as comm_consts


@pytest.fixture
def bare_game_manager():
    """GameStateManager with mocked collaborators — enough for methods that
    don't touch game/TTS/LLM."""
    from src.game_manager import GameStateManager
    gm = GameStateManager.__new__(GameStateManager)
    gm._GameStateManager__talk = None
    return gm


class TestScanResultPersistence:

    def test_running_quest_scan_result_is_persisted(self, bare_game_manager, tmp_path):
        import src.quest_snapshot as qs
        qs.reset_quest_snapshot()
        qs.init_quest_snapshot(str(tmp_path))
        try:
            bare_game_manager._process_active_quest_result(
                {comm_consts.KEY_CONTEXT_ACTIVE_QUEST: "736898:Concierge:100"}
            )
            saved = json.loads((tmp_path / "quest_snapshot.json").read_text(encoding="utf-8"))
            names = [q["name"] for q in saved["running_quests"]]
            assert "Concierge" in names
        finally:
            qs.reset_quest_snapshot()


class TestFallout4QuestPayload:

    def test_payload_includes_milestone_ids(self, bare_game_manager):
        payload = bare_game_manager._fallout4_quest_payload()
        from src.world_facts import get_milestone_formids_decimal
        assert payload[comm_consts.KEY_MILESTONE_IDS] == get_milestone_formids_decimal()


class TestMilestoneResultPersistence:

    def test_completed_milestones_from_papyrus_are_persisted(self, bare_game_manager, tmp_path):
        import src.quest_snapshot as qs
        qs.reset_quest_snapshot()
        qs.init_quest_snapshot(str(tmp_path))
        try:
            bare_game_manager._process_milestone_result(
                {comm_consts.KEY_CONTEXT_MILESTONES: "180001|1703964"}
            )
            assert qs.get_quest_snapshot().get_completed_milestones() == {"180001", "1703964"}
        finally:
            qs.reset_quest_snapshot()

    def test_new_milestones_trigger_prompt_regeneration(self, bare_game_manager, tmp_path):
        import src.quest_snapshot as qs
        qs.reset_quest_snapshot()
        qs.init_quest_snapshot(str(tmp_path))
        talk = MagicMock()
        talk.context.game_context_changed = False
        bare_game_manager._GameStateManager__talk = talk
        try:
            bare_game_manager._process_milestone_result(
                {comm_consts.KEY_CONTEXT_MILESTONES: "180001"})
            assert talk.context.game_context_changed is True

            # Same ids again (next conversation) — no pointless regeneration
            talk.context.game_context_changed = False
            bare_game_manager._process_milestone_result(
                {comm_consts.KEY_CONTEXT_MILESTONES: "180001"})
            assert talk.context.game_context_changed is False
        finally:
            qs.reset_quest_snapshot()

    def test_none_and_empty_milestone_data_ignored(self, bare_game_manager, tmp_path):
        import src.quest_snapshot as qs
        qs.reset_quest_snapshot()
        qs.init_quest_snapshot(str(tmp_path))
        try:
            bare_game_manager._process_milestone_result({comm_consts.KEY_CONTEXT_MILESTONES: "NONE"})
            bare_game_manager._process_milestone_result({})
            bare_game_manager._process_milestone_result(None)
            assert qs.get_quest_snapshot().get_completed_milestones() == set()
        finally:
            qs.reset_quest_snapshot()
