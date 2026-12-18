"""A holotape playing is not the player talking.

The player played a holotape, then asked the companions
what was on it. They had no idea - but the capture HAD picked the tape up:

    Overheard: ['The player said: "It's done. The messages are posted.
                 I-I know it could mean my life, but the Children must know..."']

Holotapes, terminals and public-address audio carry the PLAYER's reference
id, because there is no actor speaking them. The overheard path attributed
anything with that id to "The player", so from the companions' side the
player stood there reciting a stranger's confession - and asking them about
"the holotape" made no sense, because as far as they knew there wasn't one.

The player really does have voiced dialogue, so player-attributed lines
cannot simply be dropped. What separates them is company: a dialogue-wheel
line lands within seconds of an NPC speaking, a holotape plays into silence.
"""
import pytest

from src.subtitle_feed import SubtitleCapture, RECORDING_WINDOW_SECONDS


def capture():
    cap = SubtitleCapture.__new__(SubtitleCapture)
    cap._SubtitleCapture__events = []
    cap._SubtitleCapture__events_lock = __import__("threading").Lock()
    cap._SubtitleCapture__poll_lock = __import__("threading").Lock()
    class FakeDb:
        def get_character(self, *a, **k):
            return None

    cap._SubtitleCapture__db = FakeDb()
    cap._SubtitleCapture__world_id = "default"
    cap._SubtitleCapture__resolve_name = lambda *a, **k: None
    cap._SubtitleCapture__last_other_speaker_t = 0.0
    cap._SubtitleCapture__last_player_t = 0.0
    cap._SubtitleCapture__held_unnamed = []
    cap._SubtitleCapture__pending_player = []
    return cap


def remember(cap, rec):
    """Feed one line and settle it, the way take_events does."""
    SubtitleCapture._SubtitleCapture__remember_event(cap, rec)
    # A player line is HELD until something answers it; take_events is what
    # decides an unanswered one was a recording.
    SubtitleCapture._SubtitleCapture__resolve_pending(cap, answered_at=None)
    return [line for _when, line in cap._SubtitleCapture__events]      # each kept with its game time


PLAYER = "0x00000014"


class TestARecordingIsNotThePlayer:

    def test_a_player_line_with_nobody_talking_is_a_recording(self):
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "t": 1000.0,
                             "text": "It is done. The messages are posted. I know it could mean my life, but the Children must know the truth of it."})
        assert out, "the line was dropped entirely"
        assert "The player said" not in out[0]

    def test_it_is_described_as_a_recording(self):
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "t": 1000.0,
                             "text": "It is done. The messages are posted. I know it could mean my life, but the Children must know the truth of it."})
        assert "recording" in out[0].lower() or "holotape" in out[0].lower()

    def test_the_words_are_kept(self):
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "t": 1000.0,
                             "text": "It is done. The messages are posted. I know it could mean my life, but the Children must know the truth of it."})
        assert "The messages are posted." in out[0]

    def test_it_says_nobody_present_spoke(self):
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "t": 1000.0,
                             "text": "It is done. The messages are posted. I know it could mean my life, but the Children must know the truth of it."})
        assert "nobody" in out[0].lower() or "not " in out[0].lower()


class TestRealPlayerDialogueStillCounts:

    def test_a_line_just_after_an_npc_spoke_is_the_player(self):
        cap = capture()
        cap._SubtitleCapture__last_other_speaker_t = 1000.0
        out = remember(cap, {"speaker": PLAYER, "t": 1002.0,
                             "text": "I need work."})
        assert out and out[0].startswith("The player said")

    def test_a_line_answered_shortly_after_is_the_player(self):
        # The player OPENING a conversation: nothing before it, a reply after.
        cap = capture()
        cap._SubtitleCapture__resolve_name = lambda *a, **k: "Piper"
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": PLAYER, "t": 100.0,
                  "text": "It is done. The messages are posted. I know it could "
                          "mean my life, but the Children must know the truth."})
        out = remember(cap, {"speaker": "0x00001234", "t": 101.0,
                             "text": "That is quite a claim."})
        assert out[0].startswith("The player said"), out

    def test_the_window_has_an_edge(self):
        cap = capture()
        cap._SubtitleCapture__last_other_speaker_t = 1000.0
        out = remember(cap, {"speaker": PLAYER,
                             "t": 1000.0 + RECORDING_WINDOW_SECONDS + 5,
                             "text": "It is done. The messages are posted. I know it could mean my life, but the Children must know the truth of it."})
        assert "recording" in out[0].lower()

    def test_an_npc_line_updates_the_window(self):
        cap = capture()
        cap._SubtitleCapture__resolve_name = lambda *a, **k: "Piper"
        remember(cap, {"speaker": "0x00001234", "t": 2000.0, "text": "Hi there."})
        assert cap._SubtitleCapture__last_other_speaker_t == 2000.0

    def test_an_npc_line_is_untouched(self):
        cap = capture()
        cap._SubtitleCapture__resolve_name = lambda *a, **k: "Piper"
        out = remember(cap, {"speaker": "0x00001234", "t": 2000.0,
                             "text": "Hi there."})
        assert out[-1].startswith("Piper said")


class TestNothingElseChanges:

    def test_an_unnamed_npc_is_still_dropped(self):
        cap = capture()
        out = remember(cap, {"speaker": "0x00009999", "t": 1.0, "text": "Hmph."})
        assert out == []

    def test_a_missing_timestamp_is_safe(self):
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "text": "Something."})
        assert out

    def test_a_short_unanswered_line_is_still_the_player(self):
        # "Hello?" into silence is a person, not a holotape. Length is half
        # the signal precisely so this stays as it was.
        cap = capture()
        out = remember(cap, {"speaker": PLAYER, "t": 5.0, "text": "Hello?"})
        assert out[0].startswith("The player said")


class TestPollingDoesNotDecideTooEarly:
    """take_events() runs on every context poll - sub-second - and resolved
    pending player lines with answered_at=None, so the 20-second window was
    unreachable on that path. Any long player dialogue-wheel line spoken
    during a live Mantella conversation was labelled a recording.

    A line is only settled once enough time has passed for an answer to have
    arrived. Until then it is held.
    """

    def test_a_fresh_player_line_is_not_settled_yet(self):
        from src.subtitle_feed import SubtitleCapture
        cap = capture()
        long_line = ("It is done. The messages are posted. I know it could mean "
                     "my life, but the Children must know the truth of it.")
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": PLAYER, "t": 1000.0, "text": long_line})
        # Polled immediately - nothing has had a chance to answer.
        out = SubtitleCapture.take_events(cap, now=1000.5)
        assert out == [], "decided before anything could answer"

    def test_it_settles_as_a_recording_once_the_window_passes(self):
        from src.subtitle_feed import SubtitleCapture, RECORDING_WINDOW_SECONDS
        cap = capture()
        long_line = ("It is done. The messages are posted. I know it could mean "
                     "my life, but the Children must know the truth of it.")
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": PLAYER, "t": 1000.0, "text": long_line})
        out = SubtitleCapture.take_events(cap, now=1000.0 + RECORDING_WINDOW_SECONDS + 1)
        assert out and "recording" in out[0].lower()

    def test_an_answered_line_is_released_immediately(self):
        from src.subtitle_feed import SubtitleCapture
        cap = capture()
        cap._SubtitleCapture__resolve_name = lambda *a, **k: "Piper"
        long_line = ("It is done. The messages are posted. I know it could mean "
                     "my life, but the Children must know the truth of it.")
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": PLAYER, "t": 1000.0, "text": long_line})
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": "0x00001234", "t": 1001.0, "text": "That is quite a claim."})
        out = SubtitleCapture.take_events(cap, now=1001.5)
        assert out and out[0].startswith("The player said")

    def test_a_short_line_is_never_held_long(self):
        from src.subtitle_feed import SubtitleCapture, RECORDING_WINDOW_SECONDS
        cap = capture()
        SubtitleCapture._SubtitleCapture__remember_event(
            cap, {"speaker": PLAYER, "t": 1000.0, "text": "Hello?"})
        out = SubtitleCapture.take_events(cap, now=1000.0 + RECORDING_WINDOW_SECONDS + 1)
        assert out and out[0].startswith("The player said")
