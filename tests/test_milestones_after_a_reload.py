"""Reloading before a milestone takes it back.

The game scans every milestone once per conversation, so its report is the truth of the save that is loaded. NPCs
are told the completed milestones as common knowledge: kept for good, they went on calling the player General after
a reload to before it happened.
"""
from types import SimpleNamespace

import pytest

from src import quest_snapshot
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as comm_consts


@pytest.fixture
def snapshot(tmp_path):
    made = quest_snapshot.init_quest_snapshot(str(tmp_path))
    yield made
    quest_snapshot.reset_quest_snapshot()


@pytest.fixture
def server():
    gm = GameStateManager.__new__(GameStateManager)
    gm._GameStateManager__talk = SimpleNamespace(context=SimpleNamespace(game_context_changed=False))
    return gm


def _report(gm, raw):
    gm._process_milestone_result({comm_consts.KEY_CONTEXT_MILESTONES: raw})


def _changed(gm):
    return gm._GameStateManager__talk.context.game_context_changed


class TestAfterAReload:
    def test_a_milestone_the_loaded_save_has_not_reached_is_forgotten(self, server, snapshot):
        _report(server, "100|200")
        _report(server, "100")
        assert snapshot.get_completed_milestones() == {"100"}

    def test_a_save_with_none_done_clears_them(self, server, snapshot):
        _report(server, "100|200")
        _report(server, "NONE")
        assert snapshot.get_completed_milestones() == set()

    def test_a_new_save_reporting_papyrus_none_clears_them(self, server, snapshot):
        _report(server, "100")
        _report(server, "None")
        assert snapshot.get_completed_milestones() == set()

    def test_the_prompt_is_rebuilt_when_one_is_taken_back(self, server, snapshot):
        _report(server, "100|200")
        server._GameStateManager__talk.context.game_context_changed = False
        _report(server, "100")
        assert _changed(server) is True

    def test_the_same_report_does_not_rebuild_the_prompt(self, server, snapshot):
        _report(server, "100|200")
        server._GameStateManager__talk.context.game_context_changed = False
        _report(server, "200|100")
        assert _changed(server) is False

    def test_a_turn_with_no_report_changes_nothing(self, server, snapshot):
        _report(server, "100")
        server._process_milestone_result({})
        _report(server, "")
        assert snapshot.get_completed_milestones() == {"100"}

    def test_a_garbled_report_changes_nothing(self, server, snapshot):
        _report(server, "100")
        _report(server, "garbled|text")
        assert snapshot.get_completed_milestones() == {"100"}

