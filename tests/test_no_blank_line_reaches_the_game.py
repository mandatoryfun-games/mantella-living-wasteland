"""No line without words reaches the game as speech.

In game a reply came back "Dottie: Oh, it's not a heap, it's a classic! [chuckle] Janice: If by classic you mean
...". The laugh between the two speakers was lifted out and left a line of nothing but spaces. It was not voiced, but
it went to the game all the same, as speech with no text and no length. The game handed the empty text to the
plugin that puts each line's words on the dialogue the game speaks, and that plugin failed on every line after it:
the game played old audio again in new mouths, and crashed four minutes later.

A line with no words, no voice and nothing to do is dropped before the game sees it. The end of a reply - a line
of exactly no text - is not such a line and still goes. And the game's script never hands blank text to the
plugin or speaks it, whatever the server sends.
"""
import asyncio
import pathlib
import re

import pytest

from src.characters_manager import Characters
from src.llm.message_thread import message_thread
from src.llm.sentence_queue import SentenceQueue
from src.output_manager import ChatManager
from tests.test_reply_behaviour import DEACON_REF, PIPER_REF, RecordingTTS, ScriptedLLM, chunkings, companion  # noqa: F401


@pytest.fixture
def raw_reply(default_config, tmp_path, monkeypatch, example_skyrim_player_character):
    """One reply through the real ChatManager: every sentence the conversation would be handed, unfiltered."""
    monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
    default_config.advanced_actions_enabled = False
    default_config.max_response_sentences_multi = 12
    default_config.speech_start_indicators = []
    default_config.speech_end_indicators = []
    party = Characters()
    party.add_or_update_character(example_skyrim_player_character)
    party.add_or_update_character(companion("Piper", PIPER_REF, "body:Red Leather Trench Coat",
                                            "apparel:Red Leather Trench Coat", "0x1"))
    party.add_or_update_character(companion("Deacon", DEACON_REF, "body:Black Vest and Slacks",
                                            "apparel:Black Vest and Slacks", "0x2"))

    def run(reply: str, how: str = "whole") -> list:
        manager = ChatManager(default_config, RecordingTTS(tmp_path), ScriptedLLM(chunkings(reply)[how]))
        speaker = next(c for c in party.get_all_characters() if c.name == "Piper")
        queue = SentenceQueue()
        asyncio.run(manager.process_response(speaker, queue, message_thread(default_config, None), party, [], None))
        out = []
        while True:
            s = queue.get_next_sentence()
            if s is None:
                break
            out.append(s)
        return out
    return run


def spoken_blank(sentences) -> list:
    """What the conversation would say aloud with no words in it: text that is there but blank, no voice, no action
    (conversation.py speaks any sentence whose text is not empty)."""
    return [s for s in sentences if len(s.text) > 0 and not s.text.strip() and not s.voice_file and not s.actions]


class TestALaughBetweenTwoSpeakers:

    @pytest.mark.parametrize("reply", [
        "Piper: Oh, it's not a heap, it's a classic! [chuckle] Deacon: If by classic you mean it's old, then sure.",
        "Piper: That's the plan. [laughter] Deacon: Sounds risky.",
        "[mood: amused] Piper: Oh, it's a classic! [chuckle]",
    ])
    @pytest.mark.parametrize("how", ["whole", "words", "3 chars", "1 char"])
    def test_leaves_no_blank_line_for_the_game(self, raw_reply, reply, how):
        # streamed as the model streams it: the laugh arrives as a chunk of its own
        sentences = raw_reply(reply, how)
        assert spoken_blank(sentences) == [], (how, [repr(s.text) for s in sentences])

    def test_the_lines_with_words_still_go(self, raw_reply):
        sentences = raw_reply("Piper: Oh, it's not a heap, it's a classic! [chuckle] Deacon: If by classic you mean "
                              "it's old, then sure.")
        said = [(s.speaker.name, s.text.strip()) for s in sentences if s.text.strip()]
        assert ("Piper", "Oh, it's not a heap, it's a classic!") in said
        assert any(who == "Deacon" and "classic" in text for who, text in said), said

    def test_the_end_of_the_reply_still_goes(self, raw_reply):
        sentences = raw_reply("Piper: That's the plan.")
        assert sentences and sentences[-1].text == "" and not sentences[-1].voice_file


class TestTheGameNeverSpeaksBlankText:
    """The game's scripts are not run here: what they say is read."""

    PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
    CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())

    def _speak(self) -> str:
        m = re.search(r"(?im)^\s*function\s+NpcSpeak\b.*?^\s*endfunction", self.CODE, re.S)
        assert m
        return m.group(0)

    def test_blank_text_returns_before_the_patcher_and_the_line(self):
        f = self._speak()
        guard = re.search(r'if\s+lineToSay\s*==\s*""\s*\|\|\s*lineToSay\s*==\s*" "\s*\|\|\s*lineToSay\s*==\s*"  "', f)
        assert guard, "no check for blank text"
        # not the patcher's whitespace helper: the scripts call it outside VR only
        assert "StringRemoveWhiteSpace(lineToSay)" not in f
        assert guard.start() < f.index("TopicInfoPatcher.PatchTopicInfo(")
        between = f[guard.start():f.index("TopicInfoPatcher.PatchTopicInfo(")]
        assert "return" in between and "_lineEndsAt" in between


class TestTheReplyQueue:
    """Every line of a reply passes this gate on its way to the conversation, however it was made."""

    def _queue(self):
        from src.output_manager import _ReplyQueue
        inner = SentenceQueue()
        return _ReplyQueue(inner, lambda: True), inner

    def _sentence(self, character, text, actions=None, voice_file=""):
        from src.llm.sentence import Sentence
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        return Sentence(SentenceContent(character, text, SentenceTypeEnum.SPEECH, True, list(actions or [])),
                        voice_file, 0)

    def test_a_line_of_spaces_alone_is_dropped(self, example_skyrim_npc_character):
        q, inner = self._queue()
        q.put(self._sentence(example_skyrim_npc_character, "  "))          # what a lifted-out laugh left
        q.put(self._sentence(example_skyrim_npc_character, ""))            # the end of the reply
        assert [s.text for s in iter(inner.get_next_sentence, None)] == [""]

    def test_spaces_with_an_action_keep_the_action(self, example_skyrim_npc_character):
        q, inner = self._queue()
        q.put(self._sentence(example_skyrim_npc_character, "  ", actions=[{"identifier": "mantella_npc_face:1"}]))
        q.put(self._sentence(example_skyrim_npc_character, ""))
        got = list(iter(inner.get_next_sentence, None))
        assert len(got) == 2 and got[0].actions


class TestTheLastCheckBeforeTheGame:
    """Every line the game is handed passes sentence_to_json. A blank one arriving there is a fault of whatever made
    it - the recap of past conversations checks only for an empty reply, not one of spaces: it is said loudly in the
    log, and the game is handed no text to speak (the game's script, v197, says nothing for blank text)."""

    def _line(self, character, text, actions=None):
        from src.llm.sentence import Sentence
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        return Sentence(SentenceContent(character, text, SentenceTypeEnum.SPEECH, False, list(actions or [])), "", 0)

    def test_a_blank_line_is_reported_and_handed_over_empty(self, default_game_manager, example_skyrim_npc_character,
                                                            caplog):
        import logging
        from src.http.communication_constants import communication_constants as cc
        caplog.set_level(logging.INFO, logger="Mantella")
        out = default_game_manager.sentence_to_json(self._line(example_skyrim_npc_character, "   "), 1)
        assert out[cc.KEY_ACTOR_LINETOSPEAK] == ""
        assert any(r.levelno >= logging.ERROR and "blank" in r.getMessage() for r in caplog.records)

    def test_a_line_with_words_is_handed_over_as_it_is(self, default_game_manager, example_skyrim_npc_character, caplog):
        import logging
        from src.http.communication_constants import communication_constants as cc
        caplog.set_level(logging.INFO, logger="Mantella")
        out = default_game_manager.sentence_to_json(self._line(example_skyrim_npc_character, "Evening."), 1)
        assert out[cc.KEY_ACTOR_LINETOSPEAK] == "Evening."
        assert not any(r.levelno >= logging.ERROR for r in caplog.records)

    def test_an_action_with_no_words_is_no_fault(self, default_game_manager, example_skyrim_npc_character, caplog):
        import logging
        caplog.set_level(logging.INFO, logger="Mantella")
        default_game_manager.sentence_to_json(
            self._line(example_skyrim_npc_character, "", actions=[{"identifier": "mantella_reload_conversation"}]), 1)
        assert not any(r.levelno >= logging.ERROR for r in caplog.records)
