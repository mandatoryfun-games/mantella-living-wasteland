"""A sentence the recogniser wrote twice is one sentence.

On a clip with a tail of quiet Whisper writes its last segment again: a sentence reaches the NPC twice over
as the player's line, now and then five times, or once whole and then again without its first words. A segment
that says what the one before it said - all of it, or its end - is dropped. Short ones are left: "No. No." is the
player's own.
"""
from types import SimpleNamespace

import numpy as np
import pytest

from tests.test_stt_capture import mic  # noqa: F401  (the capture harness)


class FakeWhisper:
    def __init__(self, segments):
        self.segments = segments

    def transcribe(self, audio, **kwargs):
        return ([SimpleNamespace(text=t, no_speech_prob=0.0, avg_logprob=-0.1) for t in self.segments],
                SimpleNamespace(language="en", language_probability=1.0))


def heard(mic, *segments) -> str:
    mic.transcribe_model = FakeWhisper(list(segments))
    mic.task, mic.language, mic.prompt = "transcribe", "en", ""
    mic._Transcriber__ignore_list = []
    return " ".join(mic.whisper_transcribe(np.zeros(16000 * 5, dtype=np.float32), "").split())


class TestASegmentWrittenAgain:

    def test_twice_is_once(self, mic):
        assert heard(mic, " Hey Settlers, how's the farm going here?", " Hey Settlers, how's the farm going here?") \
            == "Hey Settlers, how's the farm going here?"

    def test_five_times_is_once(self, mic):
        assert heard(mic, *[" Oakes, you're out of Ember"] * 5) == "Oakes, you're out of Ember"

    def test_the_end_of_the_one_before_written_again(self, mic):
        assert heard(mic, " Hey Piper, we need to help defend our checkpoint", " We need to help defend our checkpoint",
                     " We need to help defend our checkpoint") == "Hey Piper, we need to help defend our checkpoint"

    def test_written_a_little_differently(self, mic):
        assert heard(mic, " Yes, and you were also here.", " yes and you were also here") == "Yes, and you were also here."


class TestWhatThePlayerSaidStays:

    def test_two_sentences(self, mic):
        assert heard(mic, " I'll take that.", " How much is it?") == "I'll take that. How much is it?"

    @pytest.mark.parametrize("segments", [(" No.", " No."), (" Come on.", " Come on."), (" Hey!", " Hey!")])
    def test_a_word_or_two_said_twice(self, mic, segments):
        assert heard(mic, *segments) == " ".join(s.strip() for s in segments)

    def test_said_again_later_in_the_line(self, mic):
        assert heard(mic, " We need to go now.", " Grab your things.", " We need to go now.") \
            == "We need to go now. Grab your things. We need to go now."

    def test_a_sentence_that_only_ends_alike(self, mic):
        assert heard(mic, " I told you we should go to the bar", " Let's go to the bar") \
            == "I told you we should go to the bar Let's go to the bar"
