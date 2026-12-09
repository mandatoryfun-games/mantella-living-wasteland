"""The wait before an NPC speaks unprompted should not be the same every time."""
import pytest

from src.conversation.conversation import jittered_silence_timeout
from src.conversation.conversation import GAME_REPLY_DEADLINE


class TestJitteredSilenceTimeout:
    """A fixed 120s wait made the NPCs feel clockwork: the same pause, then the
    same kind of unprompted line, over and over. Varying it removes the rhythm
    without ever producing a silence long enough to look like a crash."""

    def test_stays_within_the_jitter_range(self):
        for _ in range(200):
            value = jittered_silence_timeout(120.0, 0.5)
            assert 60.0 <= value <= 180.0

    def test_actually_varies(self):
        values = {jittered_silence_timeout(120.0, 0.5) for _ in range(50)}
        assert len(values) > 1

    def test_no_jitter_returns_the_timeout_unchanged(self):
        """0 keeps the old fixed behaviour for anyone who wants it.

        Uses a value under GAME_REPLY_DEADLINE: a longer fixed wait is now capped,
        because the game stops waiting for a reply before it elapses and the line is
        generated for nobody.
        """
        assert jittered_silence_timeout(60.0, 0.0) == 60.0

    def test_disabled_timeout_stays_disabled(self):
        """0 means 'do not use a silence timeout' and must not become a wait."""
        assert jittered_silence_timeout(0, 0.5) == 0

    def test_never_returns_a_nonsensically_short_wait(self):
        """Even at extreme jitter, a couple of seconds of quiet is not a prompt."""
        for _ in range(200):
            assert jittered_silence_timeout(20.0, 1.0) >= 5.0


class TestGameDeadline:
    def test_a_fixed_wait_longer_than_the_deadline_is_capped(self):
        """Waiting past the game's own timeout means replying to nobody."""
        assert jittered_silence_timeout(300.0, 0.0) == GAME_REPLY_DEADLINE
