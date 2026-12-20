"""'Look at this' must not produce silence.

Chain: the screenshot was fine (verified by eye), but the custom vision
model returned a whitespace transcription; the main LLM then saw no image
description, obeyed its standing instruction and replied bare 'Vision:',
which is suppressed - dead air. The 'Vision:' assistant turn then taught it
to do the same on the next exchange.

Fixes under test: an empty transcription is retried once and then replaced
with an explicit could-not-see line (the NPC SAYS something, never
silence), and the phrase list covers the wordings that actually failed.
"""
from unittest.mock import MagicMock

from src.llm.image_client import ImageClient


def _bare_client(transcriptions):
    c = object.__new__(ImageClient)
    c._ImageClient__custom_vision_model = True
    c._ImageClient__vision_prompt = "Describe the scene."
    c._ImageClient__detail = "high"
    c._ImageClient__end_of_sentence_chars = ['.', '?', '!']
    c._ImageClient__config = MagicMock()
    manager = MagicMock()
    manager.get_image.return_value = "base64image"
    c._ImageClient__image_manager = manager
    calls = iter(transcriptions)
    c.request_call = lambda msg: next(calls)
    return c


def _sent_text(messages):
    return messages[-1]["content"][0]["text"]


class TestEmptyTranscription:

    def test_whitespace_transcription_is_retried(self):
        c = _bare_client(["\n", "A dark vertibird in the rain."])
        out = c.add_image_to_messages([{"role": "user", "content": "Look at that."}], "")
        assert "vertibird" in _sent_text(out)

    def test_two_empties_fall_back_to_a_spoken_line(self):
        # The NPC must SAY something - silence was the bug.
        c = _bare_client(["", "  "])
        out = c.add_image_to_messages([{"role": "user", "content": "Look at that."}], "")
        assert "could not make" in _sent_text(out)

    def test_good_transcription_needs_no_retry(self):
        c = _bare_client(["A settlement at dusk."])
        out = c.add_image_to_messages([{"role": "user", "content": "Look."}], "")
        assert "settlement at dusk" in _sent_text(out)


class TestVisionPhrases:

    def test_the_wordings_that_failed_in_game_now_match(self):
        from src.conversation.conversation import Conversation
        phrases = Conversation._VISION_PHRASES
        for spoken in ("Tell me what you see and", "Check it out"):
            assert any(p in spoken.lower() for p in phrases), spoken

    def test_ordinary_speech_does_not_trigger_a_screenshot(self):
        # Substring matching is only safe with narrow phrases: bare
        # "what you see" matched "do what you see fit", "look here"
        # matched "now look here, pal".
        from src.conversation.conversation import Conversation
        phrases = Conversation._VISION_PHRASES
        for spoken in ("Do what you see fit.", "Now look here, pal.",
                       "You're not what you seem."):
            assert not any(p in spoken.lower() for p in phrases), spoken
