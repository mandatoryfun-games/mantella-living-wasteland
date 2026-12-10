"""Three crash paths from a code audit, pinned before fixing.

P3  stt.py set_temporary_pause called self._create_vad_iterator(), a method
    that exists nowhere - AttributeError on any Listen while audio is
    running. The whole temporary-pause mechanism is vestigial: the override
    is written and cleared but never read (the VAD path was skipped when
    moonshine was).

P4  output_manager did int(npc_max) on a CSV-supplied per-character value
    BEFORE its try block. "2-3" or "three" in an override killed the
    generation thread without the finally that clears is_more_to_come -
    thirty seconds of dead air and prompt regeneration deferred forever.

P5  context.set_vision_hints and _parse_npc_role ran unguarded float()/
    int() on wire strings, in the same class that already hardened
    _parse_settlement_context with a local safe_int for exactly this.
"""
import types

import pytest


class TestP3TemporaryPauseNeverCrashes:

    def _transcriber(self):
        from src.stt import Transcriber
        t = Transcriber.__new__(Transcriber)
        import threading
        t._lock = threading.Lock()
        t._temporary_pause_override = None
        t._running = True
        t._speech_detected = False
        return t

    def test_while_listening_it_does_not_raise(self):
        # The exact crash: _running and not _speech_detected reached the
        # call to the nonexistent method.
        self._transcriber().set_temporary_pause(2.0)

    def test_idle_is_fine_too(self):
        t = self._transcriber()
        t._running = False
        t.set_temporary_pause(2.0)


class TestP5WireNumbersNeverCrash:

    def _context(self):
        from src.conversation.context import Context
        return Context.__new__(Context)

    def test_an_empty_distance_array_is_survivable(self):
        # "[]" split on "," gives [""] - float("") was the crash.
        ctx = self._context()
        from src.conversation.context import Context
        Context.set_vision_hints(ctx, "[]", "[]")

    def test_mismatched_junk_is_survivable(self):
        ctx = self._context()
        from src.conversation.context import Context
        Context.set_vision_hints(ctx, "[Piper,Nick]", "[100,abc]")
        Context.set_vision_hints(ctx, "[Piper]", "[]")

    def test_good_input_still_produces_hints(self):
        ctx = self._context()
        from src.conversation.context import Context
        Context.set_vision_hints(ctx, "[Piper,Nick]", "[100,600]")
        assert "Piper" in ctx._Context__vision_hints

    def test_a_bad_relationship_rank_is_ignored(self):
        ctx = self._context()
        from src.conversation.context import Context
        out = Context._parse_npc_role(ctx, "companion|relationship:abc|essential")
        assert isinstance(out, str)
