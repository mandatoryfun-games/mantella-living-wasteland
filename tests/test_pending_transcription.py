"""A finished sentence must stay visible until something reads it."""
import threading


class _FakeTranscriber:
    """Stands in for Transcriber's flag state without the audio machinery."""

    def __init__(self):
        self._transcription_ready = threading.Event()
        self._current_transcription = ""
        self._running = True                # listening: a closed mic holds nothing for anyone


def _has_pending(t):
    from src.stt import Transcriber
    return Transcriber.has_pending_transcription.fget(t)


class TestHasPendingTranscription:
    """has_player_spoken is true only WHILE speech is in progress — the moment a
    sentence ends, _reset_state clears it, even though the words are sitting in
    _current_transcription waiting to be read. Anything polling for "the player
    said something" needs a signal that survives the end of the sentence, or it
    only ever catches speech mid-flow.
    """

    def test_nothing_waiting(self):
        assert _has_pending(_FakeTranscriber()) is False

    def test_a_finished_sentence_is_pending(self):
        t = _FakeTranscriber()
        t._current_transcription = "What are you two on about?"
        t._transcription_ready.set()
        assert _has_pending(t) is True

    def test_a_spurious_empty_event_is_not_pending(self):
        """The event fires on background noise too; empty is not something said."""
        t = _FakeTranscriber()
        t._current_transcription = "   "
        t._transcription_ready.set()
        assert _has_pending(t) is False

    def test_event_without_text_is_not_pending(self):
        t = _FakeTranscriber()
        t._transcription_ready.set()
        assert _has_pending(t) is False
