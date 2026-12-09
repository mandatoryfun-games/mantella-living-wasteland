"""Actions that would otherwise be dropped ride along with the next spoken line.

Fallout 4 discards action-only replies (game_manager checks base_game == FALLOUT4 and
skips), so an action only reaches Papyrus attached to a sentence the NPC speaks. An
action raised with no line - a bare keyword from the LLM, or a player command - was
simply lost.
"""
import pytest

from src.pending_actions import queue_action, take_pending_actions, has_pending_actions


@pytest.fixture(autouse=True)
def _clear():
    take_pending_actions()
    yield
    take_pending_actions()


class TestQueue:
    def test_nothing_pending_by_default(self):
        assert has_pending_actions() is False
        assert take_pending_actions() == []

    def test_a_queued_action_is_returned(self):
        queue_action("mantella_npc_take_a_bow")
        assert take_pending_actions() == [{"identifier": "mantella_npc_take_a_bow"}]

    def test_taking_clears_the_queue(self):
        queue_action("mantella_npc_take_a_bow")
        take_pending_actions()
        assert take_pending_actions() == []

    def test_duplicates_are_not_queued_twice(self):
        """Two requests before a line is spoken should still fire once."""
        queue_action("mantella_npc_take_a_bow")
        queue_action("mantella_npc_take_a_bow")
        assert len(take_pending_actions()) == 1

    def test_order_is_preserved(self):
        queue_action("a"); queue_action("b")
        assert [x["identifier"] for x in take_pending_actions()] == ["a", "b"]

    def test_blank_identifiers_ignored(self):
        queue_action("")
        assert take_pending_actions() == []
