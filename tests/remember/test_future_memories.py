"""Tests for filtering memories recorded at a later in-game time than the present
(the player loaded an older save, abandoning that future)."""
import inspect

from src.remember.summaries import Summaries


class TestIsFutureMemory:
    def test_is_a_true_staticmethod(self):
        # Regression: a decorator above @staticmethod turns instance calls
        # (self._is_future_memory(a, b)) into 3-arg calls that crash at runtime
        assert isinstance(inspect.getattr_static(Summaries, "_is_future_memory"), staticmethod)

    def test_callable_via_instance_binding(self):
        # Simulates the production call path self._is_future_memory(a, b):
        # instance attribute lookup goes through the class-dict descriptor
        descriptor = inspect.getattr_static(Summaries, "_is_future_memory")
        bound = descriptor.__get__(object(), Summaries)
        assert bound(358.0, 100.0) is True
    def test_future_memory_is_filtered(self):
        assert Summaries._is_future_memory(358.0, 100.0) is True

    def test_past_memory_is_kept(self):
        assert Summaries._is_future_memory(50.0, 100.0) is False

    def test_same_day_grace_window(self):
        # Memories within the small grace window are kept (same-day timestamps flap)
        assert Summaries._is_future_memory(100.2, 100.0) is False

    def test_missing_game_days_is_kept(self):
        # Legacy rows without a recorded game time can't be proven to be future
        assert Summaries._is_future_memory(None, 100.0) is False

    def test_missing_current_time_keeps_everything(self):
        assert Summaries._is_future_memory(358.0, None) is False

    def test_invalid_current_time_keeps_everything(self):
        # game_days <= 1 means the game never reported a real timestamp
        assert Summaries._is_future_memory(358.0, 1.0) is False
