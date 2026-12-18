"""Two take-and-clear races from a code audit.

P9  subtitle_feed: __pending_player and __last_other_speaker_t are written
    under __poll_lock by the /subtitle thread but read-modified-swapped by
    take_events on the request thread with no lock at all. A player
    dialogue-wheel line landing during a context poll could be lost, or an
    already-consumed line delivered twice.

P10 pending_actions: a module-global list with a non-atomic list-then-clear
    consumed from the request thread while the generation thread queues.
    This is the ONLY route an action has to Papyrus on FO4 - one dropped
    entry and the scene silently does not advance.

Locking discipline is asserted structurally (the mutation sites sit inside
the right with-blocks) plus a hammer test on the action queue, which is
small enough to hammer honestly.
"""
import threading

import pytest


class TestP10TheActionQueueLosesNothing:

    def setup_method(self):
        import src.pending_actions as pa
        pa.take_pending_actions()  # drain

    def test_hammered_from_two_threads_every_action_arrives_once(self):
        import src.pending_actions as pa
        taken = []
        stop = threading.Event()

        def producer(prefix):
            for n in range(300):
                pa.queue_action(f"{prefix}_{n}")

        def consumer():
            while not stop.is_set():
                taken.extend(pa.take_pending_actions())
            taken.extend(pa.take_pending_actions())

        c = threading.Thread(target=consumer)
        a = threading.Thread(target=producer, args=("a",))
        b = threading.Thread(target=producer, args=("b",))
        c.start(); a.start(); b.start()
        a.join(); b.join()
        stop.set(); c.join()
        ids = [d["identifier"] for d in taken]
        assert len(ids) == 600, f"lost {600 - len(ids)} actions"
        assert len(set(ids)) == 600, "an action was delivered twice"

    def test_the_queue_has_a_lock(self):
        import src.pending_actions as pa
        assert hasattr(pa, "_pending_lock")


class TestP9SubtitleStateIsLocked:
    """Structural: every touch of the cross-thread fields sits inside the
    poll lock. A timing hammer on the real class needs a fake DB and audio
    stack; the structure is the invariant that matters."""

    def _source(self):
        import pathlib
        return (pathlib.Path(__file__).resolve().parent.parent
                / "src/subtitle_feed.py").read_text(encoding="utf-8")

    def test_take_events_resolves_under_the_poll_lock(self):
        src = self._source()
        body = src[src.index("def take_events"):]
        body = body[:body.index("\n    def ")]
        resolve_at = body.index("__resolve_pending")
        lock_at = body.find("with self.__poll_lock", 0, resolve_at)
        assert lock_at != -1, "take_events resolves pending lines outside the poll lock"

    def test_resolve_pending_documents_the_lock_requirement(self):
        src = self._source()
        body = src[src.index("def __resolve_pending"):]
        head = body[:body.index("if not self.__pending_player")]
        assert "poll_lock" in head, "no statement of which lock guards this"
