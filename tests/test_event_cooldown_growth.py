"""The cooldown store must not grow without limit.

Every distinct event text becomes a key and is never removed, so a long session -
many locations, many NPC names - leaks slowly. Nothing dramatic, but it is a
process that runs for hours."""
from src.event_cooldown import should_report, reset_event_cooldowns, _last_seen, MAX_TRACKED


class TestBounded:

    def setup_method(self):
        reset_event_cooldowns()

    def test_store_is_capped(self):
        for i in range(MAX_TRACKED * 3):
            should_report(f"Unique event number {i}.", now=float(i))
        assert len(_last_seen) <= MAX_TRACKED

    def test_recent_entries_survive_the_prune(self):
        for i in range(MAX_TRACKED * 2):
            should_report(f"Event {i}.", now=float(i))
        # the most recent one must still be remembered, i.e. still suppressed
        last = MAX_TRACKED * 2 - 1
        assert not should_report(f"Event {last}.", now=float(last) + 1)
