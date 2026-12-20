"""Whisper gets stuck on a short unclear sound and writes one word (or a short phrase) down dozens of times,
often cut off in the middle of the last one. The run was joined to the sentence said just before it, and the
character asked why the player kept chanting their name. No one can say that many words in that time: that is
how the run is told from a player who really does say a word again and again."""
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from src.stt import Transcriber

RATE = Transcriber.SAMPLING_RATE


def transcriber(heard: str, unread: str = "") -> Transcriber:
    t = Transcriber.__new__(Transcriber)
    t.loglevel = 27
    t.stt_service = "whisper"
    t.prompt = "Piper, Sanctuary. mirelurk, deathclaw, raider"
    t.transcription_times = []
    t.proactive_mic_mode = False
    t.min_refresh_secs = 0.3
    t._consecutive_empty_count = 0
    t._current_transcription = unread
    t._transcription_ready = threading.Event()
    t._sentence_from = t._sentence_until = 0.0
    t._apply_name_corrections = lambda text: text
    t.whisper_transcribe = lambda audio, prompt: heard
    return t


def hear(heard: str, seconds: float, unread: str = "") -> str:
    """What the conversation is given to read once this sound has been written down."""
    t = transcriber(heard, unread)
    t._finish_sentence(t._transcribe(np.zeros(int(RATE * seconds), dtype=np.float32)))
    return t._current_transcription


SENTENCE = "Now we've got some guard posts coming up around the perimeter"


def test_a_stuck_word_cut_off_at_the_end_is_not_added_to_the_sentence_before_it():
    assert hear("Piper, " * 74 + "P", 1.3, unread=SENTENCE) == SENTENCE


def test_a_stuck_word_alone_is_nothing_said():
    assert hear("Piper, " * 74 + "P", 1.3) == ""


def test_words_said_before_the_stuck_word_in_the_same_sound_are_kept():
    assert hear("Guard posts are up. " + "Piper, " * 60 + "Pip", 2.5) == "Guard posts are up."


def test_words_said_after_it_are_kept_too():
    assert hear("Piper, " * 60 + "look at that wall", 2.5) == "look at that wall"


def test_a_stuck_phrase_goes_the_same_way():
    assert hear("Let's go. " + "Thank you, Piper. " * 30 + "Thank", 2.0) == "Let's go."


@pytest.mark.parametrize("heard, seconds", [
    ("Piper, Piper, Piper, Piper, Piper, right? Piper Pee Pee Pee Pee Pee Pee", 5.0),
    ("I'm sorry, I'm sorry, I'm sorry, I'm sorry, please", 3.0),
    ("Go go go go go go, they're behind us", 2.6),
    ("No, no, no, no, not that one", 1.6),
    ("It's a very very very long way", 1.5),
])
def test_a_player_who_really_repeats_a_word_is_heard(heard, seconds):
    assert hear(heard, seconds) == heard
