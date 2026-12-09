"""The same phrase in the same voice while the last take is still open: the new take is saved under a
name of its own instead of the synthesis failing (which ended the conversation)."""
import os

from src.tts.synthesization_options import SynthesizationOptions
from tests.test_conversation_flows import StubTTS


def _say(tts, text):
    return tts.synthesize("piper", text, "NPCFPiper", "NPCFPiper", "en", SynthesizationOptions(False, False))


def test_a_repeat_while_the_old_take_is_open(default_config):
    tts = StubTTS(default_config)
    first = _say(tts, "Keep your head down.")
    with open(first, "rb"):                        # still playing / being copied
        second = _say(tts, "Keep your head down.")
    assert os.path.exists(first) and os.path.exists(second) and first != second


def test_a_repeat_otherwise_replaces_the_old_take(default_config):
    tts = StubTTS(default_config)
    first = _say(tts, "Keep moving.")
    second = _say(tts, "Keep moving.")
    assert first == second and os.path.exists(second)
