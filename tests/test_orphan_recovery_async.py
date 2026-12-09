"""Recovering an orphaned conversation must not hold up starting a new one."""
import time
from unittest.mock import MagicMock

from src.game_manager import GameStateManager


def _manager(rememberer):
    gm = object.__new__(GameStateManager)
    gm._GameStateManager__rememberer = rememberer
    return gm


class TestOrphanRecoveryIsBackgrounded:
    """A character never summarised before pulls their whole history — measured
    at 5,478 messages, taking 40 seconds of LLM time. Run inline at the start of
    a conversation that meant the game sat frozen waiting for it. The
    consolidation pass on the very next line is already backgrounded for exactly
    this reason.
    """

    def test_start_does_not_wait_for_recovery(self):
        started = []

        def slow_recovery(npcs, world_id, **kwargs):
            started.append(time.time())
            time.sleep(0.5)

        rememberer = MagicMock()
        rememberer.recover_orphaned_conversations = slow_recovery
        gm = _manager(rememberer)

        npcs = MagicMock()
        begin = time.time()
        gm._recover_orphans_in_background(npcs, "default")
        elapsed = time.time() - begin

        assert elapsed < 0.2, f"recovery blocked the caller for {elapsed:.2f}s"

        # It still has to actually run.
        deadline = time.time() + 3
        while not started and time.time() < deadline:
            time.sleep(0.01)
        assert started, "recovery never ran"

    def test_a_failing_recovery_cannot_break_the_conversation(self):
        """It is a background nicety; the conversation matters more."""
        rememberer = MagicMock()
        rememberer.recover_orphaned_conversations.side_effect = RuntimeError("db gone")
        gm = _manager(rememberer)

        gm._recover_orphans_in_background(MagicMock(), "default")
        time.sleep(0.2)  # let the thread run and fail
