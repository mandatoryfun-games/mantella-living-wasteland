"""Overheard vanilla dialogue must read as BACKGROUND, not as interruption.

A nearby NPC's ambient chatter injected as "Overheard nearby: ..." during a
conversation was read as someone butting in; the speaker told them to shut
it, that landed in the summaries, and it kept reinforcing itself in later
conversations.

The lines are worth having (characters reacting to what was actually said
nearby is the whole point of the capture), so the fix is framing, not
removal - plus: a radio callee is not in the room and must never receive
the player's local chatter at all.
"""
from src.subtitle_feed import frame_overheard


class TestFraming:

    def test_says_it_is_background_not_addressed_to_them(self):
        framed = frame_overheard(["Piper: Let me carry that, Blue."]).lower()
        assert "background" in framed or "not speaking to you" in framed
        assert "piper: let me carry that, blue." in framed

    def test_tells_them_not_to_answer_it(self):
        framed = frame_overheard(["Piper: Let me carry that, Blue."]).lower()
        assert "do not" in framed or "don't" in framed

    def test_all_lines_are_kept_in_one_event(self):
        framed = frame_overheard(["A: one.", "B: two.", "C: three."])
        for line in ("one.", "two.", "three."):
            assert line in framed
        assert framed.count("Nearby") <= 1

    def test_empty_input_produces_nothing(self):
        assert frame_overheard([]) == ""
        assert frame_overheard(None) == ""
