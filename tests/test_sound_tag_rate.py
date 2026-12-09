"""A character laughs out loud at most once in every few of their replies.

The model wrote [chuckle] in 44 of 102 replies of one session; performed every time, it was far too much laughing.
A sound is performed on a character's reply only when their last performed one was SOUND_EVERY_REPLIES of their
replies ago or more; otherwise it is cut, as it always was, and the words are said as usual.
"""
import asyncio
import re

import pytest

from src.characters_manager import Characters
from src.llm.message_thread import message_thread
from src.output_manager import ChatManager, SOUND_EVERY_REPLIES
from src.llm.sentence_queue import SentenceQueue
from tests.test_omnivoice_sound_tags import OmniVoiceTTS
from tests.test_reply_behaviour import HEATHER_REF, PIPER_REF, ScriptedLLM, companion


@pytest.fixture
def two(example_skyrim_player_character) -> Characters:
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(companion("Heather", HEATHER_REF, "body:Mechanic Shorts w/out Sash", "", "0x3"))
    chars.add_or_update_character(companion("Piper", PIPER_REF, "body:Piper's Outfit", "", "0x4"))
    return chars


@pytest.fixture
def talk(default_config, tmp_path, monkeypatch, two):
    monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
    default_config.advanced_actions_enabled = False
    default_config.narration_start_indicators = ["*", "(", "[", "<"]
    default_config.narration_end_indicators = ["*", ")", "]", ">"]
    default_config.speech_start_indicators = []
    default_config.speech_end_indicators = []
    tts = OmniVoiceTTS(tmp_path)
    llm = ScriptedLLM([])
    manager = ChatManager(default_config, tts, llm)

    def reply(who: str, text: str) -> tuple[list[str], list[str]]:
        """One reply by `who`: what the voice was given, and what the player reads."""
        llm.chunks = [w + " " for w in text.split(" ")]
        before = len(tts.synthesized)
        queue = SentenceQueue()
        speaker = next(c for c in two.get_all_characters() if c.name == who)
        asyncio.run(manager.process_response(speaker, queue, message_thread(default_config, None), two, [], None))
        shown = []
        while (s := queue.get_next_sentence()) is not None:
            if s.text.strip():
                shown.append(s.text.strip())
        return tts.synthesized[before:], shown
    return reply


def _laughs(voiced: list[str]) -> int:
    return sum(len(re.findall(r"\[laughter\]", v)) for v in voiced)


def test_one_laugh_in_every_few_replies(talk):
    performed = []
    for n in range(2 * SOUND_EVERY_REPLIES):
        voiced, shown = talk("Heather", f"[chuckle] Reply number {n}, and that's the truth.")
        performed.append(_laughs(voiced))
        assert f"Reply number {n}" in " ".join(voiced) and f"Reply number {n}" in " ".join(shown)
        assert "chuckle" not in " ".join(voiced) and "[" not in " ".join(shown)
    assert performed == ([1] + [0] * (SOUND_EVERY_REPLIES - 1)) * 2, performed


def test_each_character_has_their_own_count(talk):
    assert _laughs(talk("Heather", "[chuckle] Fair enough.")[0]) == 1
    assert _laughs(talk("Piper", "[chuckle] You don't say.")[0]) == 1
    assert _laughs(talk("Heather", "[chuckle] Still funny.")[0]) == 0


def test_one_reply_laughs_once(talk):
    voiced, _ = talk("Heather", "[chuckle] Fair enough. [laughs] You really did that? [chuckle] Wow.")
    assert _laughs(voiced) == 1, voiced


def test_a_laugh_not_performed_at_the_end_leaves_no_empty_line(talk):
    """The cut laugh left a line that was only its full stop: the game said it as a silent line and replayed
    the character's previous line with no lip movement."""
    talk("Heather", "[chuckle] Fair enough.")
    voiced, shown = talk("Heather", "Careful, don't let it go to her head. [chuckle]")
    assert shown == ["Careful, don't let it go to her head."], shown
    assert all(re.search(r"\w", v) for v in voiced), voiced


def test_a_reply_without_a_laugh_still_counts(talk):
    assert _laughs(talk("Heather", "[chuckle] Fair enough.")[0]) == 1
    for _ in range(SOUND_EVERY_REPLIES - 1):
        talk("Heather", "Nothing funny here.")
    assert _laughs(talk("Heather", "[chuckle] Now that is funny.")[0]) == 1
