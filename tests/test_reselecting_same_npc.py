"""Selecting the NPC you are already talking to should continue, not restart."""
from unittest.mock import MagicMock

from src.game_manager import GameStateManager


def _manager(last_actors):
    gm = object.__new__(GameStateManager)
    gm._GameStateManager__last_start_actors = last_actors
    return gm


class TestIsSameConversation:
    """A conversation was discarded whenever the player went quiet for a while
    and then picked the same character again. Silence is not a fault: the request
    that waits for the player to speak is held open for up to three minutes, so a
    natural pause read as inactivity, the staleness check tore the conversation
    down, and it also wiped the record of who it was with — which defeated the
    debounce that existed to reuse it. The player saw the conversation end
    abruptly with someone they were still standing in front of.
    """

    def test_same_npc_is_the_same_conversation(self):
        assert _manager({7})._is_same_conversation({7}) is True

    def test_a_different_npc_is_not(self):
        assert _manager({7})._is_same_conversation({99}) is False

    def test_the_same_group_counts(self):
        assert _manager({7, 12})._is_same_conversation({12, 7}) is True

    def test_a_changed_group_does_not(self):
        assert _manager({7, 12})._is_same_conversation({7}) is False

    def test_nothing_recorded_is_not_a_match(self):
        """The original guard: the game dropped the ball and left nothing behind,
        so there is no conversation worth continuing."""
        assert _manager(set())._is_same_conversation({7}) is False

    def test_an_empty_selection_is_not_a_match(self):
        assert _manager({7})._is_same_conversation(set()) is False
