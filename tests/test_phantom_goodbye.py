"""A lone "Bye." Whisper doubts was speech is dropped: one second of near-silence can become "Bye." and
end a conversation although the player said nothing."""
from types import SimpleNamespace

import numpy as np

from src.stt import Transcriber


def _transcriber(text, no_speech, logprob):
    t = Transcriber.__new__(Transcriber)
    seg = SimpleNamespace(text=text, no_speech_prob=no_speech, avg_logprob=logprob)
    model = SimpleNamespace(transcribe=lambda audio, **kw: ([seg], SimpleNamespace(language="en", language_probability=1.0)))
    t.transcribe_model = model
    t.task, t.language, t.loglevel = "transcribe", "en", 20
    t._Transcriber__ignore_list = ['', 'thank you']
    return t


AUDIO = np.zeros(16000, dtype=np.float32)


def test_a_doubtful_bye_is_dropped():
    assert Transcriber.whisper_transcribe(_transcriber(" Bye.", 0.6, -0.5), AUDIO, "") == ""
    assert Transcriber.whisper_transcribe(_transcriber(" Bye.", 0.1, -1.4), AUDIO, "") == ""


def test_a_clear_bye_still_ends_the_conversation():
    assert Transcriber.whisper_transcribe(_transcriber(" Bye.", 0.05, -0.3), AUDIO, "").strip() == "Bye."


def test_other_doubtful_lines_are_untouched():
    assert Transcriber.whisper_transcribe(_transcriber(" Let's go.", 0.6, -1.2), AUDIO, "").strip() == "Let's go."
