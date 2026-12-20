"""Behaviour tests for a reply: the stream in, what reaches the game out.

The shape tests - "the source contains this line" - kept passing while real replies
misbehaved (one companion's armour order went to another; the hacking board was read
aloud). These drive the real ChatManager pipeline with a scripted stream, at several
chunkings, and assert on what the game would receive: the outfit and item orders, the
sentences, the synthesis options. A chunking that changes the outcome is a bug.
"""
import asyncio
import logging
import os
import re
from unittest.mock import MagicMock

import pytest

from src import outfit_orders
from src.character_manager import Character
from src.characters_manager import Characters
from src.http.communication_constants import communication_constants as cc
from src.llm.message_thread import message_thread
from src.llm.sentence_queue import SentenceQueue
from src.output_manager import ChatManager
from src.radio_contacts import FULL_REF_ID_KEY
from tests.conftest import FakeTTS

PIPER_REF, DEACON_REF, HEATHER_REF = "00002F1F", "00045AC9", "0A001E80"


def chunkings(text: str) -> dict[str, list[str]]:
    """The same reply as one chunk, by word, by three characters and by one."""
    return {
        "whole": [text],
        "words": [w + " " for w in text.split(" ")],
        "3 chars": [text[i:i + 3] for i in range(0, len(text), 3)],
        "1 char": list(text),
    }


class ScriptedLLM:
    """Stands in for the LLM client: yields the reply in the chunks it is given."""

    def __init__(self, chunks: list[str]):
        self.chunks = list(chunks)
        self.vision_wanted = False
        self.model_name = "scripted"

    async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
        for c in self.chunks:
            yield ("content", c)
            await asyncio.sleep(0)

    def get_count_tokens(self, text):
        return len(str(text).split())

    def is_too_long(self, messages, token_limit_percent):
        return False

    def enable_vision_for_next_call(self):
        self.vision_wanted = True


class RecordingTTS(FakeTTS):
    """FakeTTS that also keeps the synthesis options of every line."""

    def __init__(self, tmp_dir):
        super().__init__(tmp_dir)
        self.options = []

    def synthesize(self, voice, voiceline, in_game_voice, csv_in_game_voice, voice_accent, synth_options,
                   advanced_voice_model=None, voice_language=None):
        self.options.append(synth_options)
        return super().synthesize(voice, voiceline, in_game_voice, csv_in_game_voice, voice_accent, synth_options,
                                  advanced_voice_model, voice_language)


def companion(name: str, ref: str, worn: str, inventory: str, base_id: str) -> Character:
    c = Character(base_id=base_id, ref_id=base_id, name=name, gender=1, race="Human", is_player_character=False,
                  bio=f"You are {name}.", is_in_combat=False, is_enemy=False, relationship_rank=3, is_generic_npc=False,
                  ingame_voice_model="FemaleBoston", tts_voice_model="FemaleBoston", csv_in_game_voice_model="FemaleBoston",
                  advanced_voice_model="FemaleBoston", voice_accent="en", voice_language=None, equipment=None,
                  custom_character_values={FULL_REF_ID_KEY: ref, cc.KEY_ACTOR_WORN: worn, cc.KEY_ACTOR_INVENTORY: inventory})
    return c


@pytest.fixture
def party(example_skyrim_player_character) -> Characters:
    """The player with three companions (the second one's armour already off)."""
    chars = Characters()
    chars.add_or_update_character(example_skyrim_player_character)
    chars.add_or_update_character(companion(
        "Piper", PIPER_REF, "body:Red Leather Trench Coat|armor:Combat Armor Chest Piece,Combat Armor Left Arm|head:Combat Armor Helmet",
        "apparel:Red Leather Trench Coat,Combat Armor Chest Piece,Combat Armor Left Arm,Combat Armor Helmet,Press Cap", "0x1"))
    chars.add_or_update_character(companion(
        "Deacon", DEACON_REF, "body:Black Vest and Slacks|head:Worn Fedora",
        "apparel:Black Vest and Slacks,Worn Fedora,Combat Armor Chest Piece", "0x2"))
    chars.add_or_update_character(companion(
        "Heather", HEATHER_REF, "body:Mechanic Shorts w/out Sash|armor:Combat Armor Chest Piece,Combat Armor Left Arm,Combat Armor Right Leg|head:Combat Armor Helmet",
        "apparel:Mechanic Shorts w/out Sash,Combat Armor Chest Piece,Combat Armor Left Arm,Combat Armor Right Leg,Combat Armor Helmet", "0x3"))
    return chars


@pytest.fixture
def pipeline(default_config, tmp_path, monkeypatch):
    """Runs one reply through the real ChatManager; returns what came out."""
    outfit_orders.reset_for_tests()
    outfit_orders.set_supported(True)
    outfit_orders.set_items_supported(True)
    monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
    default_config.advanced_actions_enabled = False
    default_config.max_response_sentences_multi = 12
    default_config.max_response_sentences_single = 12
    # as the shipped config.ini: no speech indicators, so a quoted word ("fancy")
    # inside a line is not taken for the only speech in it
    default_config.speech_start_indicators = []
    default_config.speech_end_indicators = []

    def run(chunks: list[str], characters: Characters, speaker_name: str, sneaking: bool = False, actions=None):
        tts = RecordingTTS(tmp_path)
        tts.synthesize_calls = []
        manager = ChatManager(default_config, tts, ScriptedLLM(chunks))
        manager.set_player_sneaking(sneaking)
        speaker = next(c for c in characters.get_all_characters() if c.name == speaker_name)
        queue = SentenceQueue()
        asyncio.run(manager.process_response(speaker, queue, message_thread(default_config, None), characters, list(actions or []), None))
        spoken = []
        while True:
            s = queue.get_next_sentence()
            if s is None:
                break
            if not s.text.strip() and not s.voice_file and not s.actions:
                continue        # the end-of-reply marker, not a line
            spoken.append((getattr(s.speaker, "name", "?"), s.text.strip(), [a.get("identifier") if isinstance(a, dict) else a for a in (s.actions or [])]))
        return {"orders": outfit_orders.take_orders(), "notes": outfit_orders.take_notes(), "spoken": spoken, "tts": tts}

    yield run
    outfit_orders.reset_for_tests()


def by_ref(orders: list[tuple[int, str]]) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for ref, ident in orders:
        out.setdefault(ref, []).append(ident)
    return out


def ref(hex_id: str) -> int:
    return outfit_orders.signed_ref(hex_id)


class TestWhoseOrderItIs:
    """An outfit or item token belongs to the character whose "Name:" it was written under."""

    HEATHER_REPLY = ("Piper: Finally. I can't wait to get out of this clanking tin can. [remove: armour] Deacon: I'm already "
                     "in my \"fancy\" clothes. I think I'm the only one here who actually knows how to dress for a night out. "
                     "Heather: Give it a rest, Deacon. I'm getting this gear off the second we're safe. [remove: armour]")

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_heathers_armour_comes_off_whatever_the_chunking(self, pipeline, party, how):
        # a real one-line group reply: the first speaker's token went to the second and the third's
        # to the first, so the wrong companion undressed and the right one kept their armour on
        out = pipeline(chunkings(self.HEATHER_REPLY)[how], party, "Piper")
        orders = by_ref(out["orders"])
        assert cc.ACTION_NPC_UNEQUIP_PREFIX + "armour" in orders.get(ref(PIPER_REF), []), (how, out["orders"], out["notes"])
        assert cc.ACTION_NPC_UNEQUIP_PREFIX + "armour" in orders.get(ref(HEATHER_REF), []), (how, out["orders"], out["notes"])
        assert ref(DEACON_REF) not in orders, (how, out["orders"])
        assert not any("Deacon" in n and "armour is off already" in n for n in out["notes"]), out["notes"]
        # (short sentences are joined, so the first speaker's two make one line)
        assert [s[0] for s in out["spoken"]] == ["Piper", "Deacon", "Deacon", "Heather", "Heather"], out["spoken"]
        assert all("[" not in s[1] for s in out["spoken"]), out["spoken"]

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_an_item_at_the_end_of_a_group_reply_goes_to_its_writer(self, pipeline, party, how):
        # "A: Here. [give: Stimpak]\nB: Hm." used to ask B to give it
        reply = "Piper: Here, take this. [give: Stimpak] Deacon: Don't say I never gave you anything."
        out = pipeline(chunkings(reply)[how], party, "Piper")
        orders = by_ref(out["orders"])
        assert orders.get(ref(PIPER_REF)) == [cc.ACTION_NPC_GIVE_PREFIX + "Stimpak"], (how, out["orders"])
        assert ref(DEACON_REF) not in orders

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_trailing_token_rides_with_its_speaker_not_the_next(self, pipeline, party, how):
        # a token after the last full stop of the speaker's turn, before the next name
        reply = "Heather: Fine, I'll suit up [wear: armour] Piper: About time."
        out = pipeline(chunkings(reply)[how], party, "Heather")
        orders = by_ref(out["orders"])
        assert ref(HEATHER_REF) in orders and ref(PIPER_REF) not in orders, (how, out["orders"], out["notes"])

    def test_a_token_already_satisfied_is_answered_with_a_note_not_an_order(self, pipeline, party):
        out = pipeline(["Deacon: Fine. [remove: armour]"], party, "Deacon")
        assert out["orders"] == []
        assert any("Deacon: your armour is off already" in n for n in out["notes"]), out["notes"]

    def test_the_note_says_asked_for_not_done(self, pipeline, party):
        # a companion was told "done - you have put on ..." again and again while the change failed
        out = pipeline(["Heather: Alright. [remove: armour]"], party, "Heather")
        assert out["orders"], out["notes"]
        note = next(n for n in out["notes"] if n.startswith("Heather:"))
        assert "asked for" in note and "done -" not in note


class TestDecimalNumbers:
    """"We're about 2.5 kilometers out" was spoken as two lines,
    "We're about 2." and "5 kilometers out ..." - the stream broke right after the decimal point."""

    REPLY = "Deacon: We're about 2.5 kilometers out from Sanctuary, looking good so far. Hang on."

    @pytest.mark.parametrize("how", list(chunkings("x")) + ["after the point"])
    def test_a_decimal_number_stays_in_one_line(self, pipeline, party, how):
        cut = self.REPLY.index("2.") + 2
        chunks = [self.REPLY[:cut], self.REPLY[cut:]] if how == "after the point" else chunkings(self.REPLY)[how]
        out = pipeline(chunks, party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "2.5 kilometers" in said, (how, out["spoken"])
        assert not any(re.search(r"\d\.$", t) for _, t, _ in out["spoken"]), (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_number_ending_a_sentence_still_ends_it(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: I counted 12. Then the rest ran off into the ruins.")[how], party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "I counted 12." in said and "Then the rest ran off into the ruins." in said, (how, out["spoken"])


class TestNothingToSay:
    """The voice is speech: a line with no words is never sent to it. A reply of "..." reached the voice
    server as the text "..." (500, then 403); one in four was voiced as "Hmm..." instead. The model is now
    asked for [pass] when it has nothing to say, and stray dots are dropped the same way."""

    @pytest.mark.parametrize("reply", ["...", "Deacon: ...", "Piper: [mood: neutral] ...", "Deacon: ... ",
                                       "[pass]", "Deacon: [pass]", "Piper: [mood: neutral] [pass]"])
    def test_nothing_is_voiced(self, pipeline, party, reply):
        out = pipeline([reply], party, "Deacon")
        assert out["tts"].synthesized == [], (reply, out["tts"].synthesized)
        assert [t for _, t, _ in out["spoken"] if t.strip()] == [], (reply, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_the_marker_at_every_chunking(self, pipeline, party, how):
        for reply in ("Deacon: ...", "Deacon: [pass]"):
            out = pipeline(chunkings(reply)[how], party, "Deacon")
            assert out["tts"].synthesized == [], (reply, how, out["tts"].synthesized)

    def test_a_real_line_after_a_mood_tag_is_spoken_once(self, pipeline, party):
        out = pipeline(["Deacon: [mood: amused] Nice."], party, "Deacon")
        assert [t.strip() for t in out["tts"].synthesized] == ["Nice."], out["tts"].synthesized


class TestHush:
    """The player sneaking: every line of the reply is synthesised hushed, decided once per reply."""

    def test_sneaking_hushes_every_line_of_the_reply(self, pipeline, party):
        out = pipeline(["Piper: Keep it down. There's someone ahead. Deacon: Got it."], party, "Piper", sneaking=True)
        assert len(out["tts"].options) == 3
        assert all(o.hush for o in out["tts"].options)

    def test_standing_never_hushes(self, pipeline, party):
        out = pipeline(["Piper: Keep it down. There's someone ahead."], party, "Piper", sneaking=False)
        assert len(out["tts"].options) == 2
        assert not any(o.hush for o in out["tts"].options)

    def test_the_file_is_hushed_before_a_prefix_is_put_in_front(self, default_config, tmp_path, monkeypatch):
        # a loud prefix must not be hushed with the line, and the line must come out quieter
        import numpy as np
        import soundfile as sf
        from src.tts.synthesization_options import SynthesizationOptions
        from src.tts.ttsable import TTSable

        class Saw(TTSable):
            def change_voice(self, *a, **k):
                pass

            def tts_synthesize(self, voiceline, final_voiceline_file, synth_options):
                t = np.arange(24000) / 24000
                sf.write(final_voiceline_file, (2 * ((t * 180) % 1.0) - 1.0) * 0.4, 24000, subtype="PCM_16")

        # the prefix is an 8 kHz tone: hushed (low-passed at 3 kHz) it would lose its treble
        prefix = tmp_path / "prefix.wav"
        t = np.arange(12000) / 24000
        sf.write(str(prefix), (np.sin(2 * np.pi * 8000 * t) * 0.9).astype(np.float32), 24000, subtype="PCM_16")
        tts = Saw(default_config)
        tts._voiceline_folder = str(tmp_path)
        tts._lip_generation_enabled = "disabled"
        monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
        opts = SynthesizationOptions(aggro=False, is_first_line_of_response=True, prefix_audio=str(prefix), hush=True)
        tts.synthesize("v", "Quiet now.", "v", "v", "en", opts)
        y, sr = sf.read(str(tmp_path / "out.wav"))
        assert len(y) > 24000 + 12000, "the prefix was not put in front"
        rms = lambda v: float(np.sqrt(np.mean(np.square(v))))
        line = y[-24000:]
        ref = 0.4 / np.sqrt(3)                      # the saw's RMS before hushing
        assert 0.2 * ref < rms(line) < 0.3 * ref, "the line was not hushed"       # -12 dB since v155
        head = y[:12000]
        spec = np.abs(np.fft.rfft(head))
        f = np.fft.rfftfreq(len(head), 1 / sr)
        assert spec[f > 6000].sum() > 5 * spec[(f > 100) & (f < 3000)].sum(), "the prefix was hushed too"


class TestAMoveGoesToItsWriter:
    """(scripts v104) [enter power armour] / [exit power armour] / [sit] are orders
    to the one who wrote them, stripped from what is said, whatever the chunking."""

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_companion_suits_up(self, pipeline, party, how):
        reply = "Fine, I'll suit up. [enter power armour] Give me a second."
        out = pipeline(chunkings(reply)[how], party, "Piper")
        orders = by_ref(out["orders"])
        assert orders.get(ref(PIPER_REF)) == [cc.ACTION_NPC_MOVE_PREFIX + "enter_power_armor"], (how, out["orders"])
        assert all("[" not in s[1] and "power" not in s[1].lower() for s in out["spoken"]), out["spoken"]
        assert any("suit up" in s[1] for s in out["spoken"]), out["spoken"]

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_in_a_group_the_seat_is_the_writers(self, pipeline, party, how):
        reply = "Piper: You two go ahead. Deacon: Not a chance. Heather: I'm done walking. [sit]"
        out = pipeline(chunkings(reply)[how], party, "Piper")
        orders = by_ref(out["orders"])
        assert orders.get(ref(HEATHER_REF)) == [cc.ACTION_NPC_MOVE_PREFIX + "sit"], (how, out["orders"])
        assert ref(PIPER_REF) not in orders and ref(DEACON_REF) not in orders, (how, out["orders"])
        assert all("[" not in s[1] for s in out["spoken"]), out["spoken"]

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_the_way_out_at_the_end_of_a_reply(self, pipeline, party, how):
        reply = "Alright, alright. I'm getting out of this thing. [exit power armour]"
        out = pipeline(chunkings(reply)[how], party, "Heather")
        orders = by_ref(out["orders"])
        assert orders.get(ref(HEATHER_REF)) == [cc.ACTION_NPC_MOVE_PREFIX + "exit_power_armor"], (how, out["orders"])
        assert all("[" not in s[1] for s in out["spoken"]), out["spoken"]

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_settler_asked_along(self, pipeline, party, how):
        reply = "Deacon: Sure, I could use a walk. [follow] Lead on."
        out = pipeline(chunkings(reply)[how], party, "Deacon")
        orders = by_ref(out["orders"])
        assert orders.get(ref(DEACON_REF)) == [cc.ACTION_NPC_MOVE_PREFIX + "follow"], (how, out["orders"])
        assert all("[" not in s[1] for s in out["spoken"]), out["spoken"]


class TestTheTailOfAReply:
    """What the stream ends on without a sentence end is spoken - when it is words."""

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_closing_quote_after_the_full_stop_is_not_a_line(self, pipeline, party, how):
        # the sentence ends at the full stop inside the quotes; the quote mark after it was sent to the
        # game as the line '".' - a silent beat with a subtitle
        reply = 'Piper: Only a fool pays that much. All to be told they\'re "distinguished."'
        out = pipeline(chunkings(reply)[how], party, "Piper")
        texts = [s[1] for s in out["spoken"]]
        assert all(any(ch.isalnum() for ch in t) for t in texts), (how, texts)
        assert any("fool" in t for t in texts) and any("distinguished" in t for t in texts), (how, texts)

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_words_left_without_a_full_stop_are_still_spoken(self, pipeline, party, how):
        reply = "Piper: Only a fool pays that much. All to be told they're distinguished"
        out = pipeline(chunkings(reply)[how], party, "Piper")
        texts = [s[1] for s in out["spoken"]]
        assert any("distinguished" in t for t in texts), (how, texts)

class TestAnActionAtTheEndOfAReply:
    """The model closes with the action keyword on its own: "Take care out there. EndConversation:".
    The keyword sentence is blanked and held as too short; it must still reach the game with its
    action, whatever the nothing-to-say roll says. Dropped as silence, the conversation did not
    end three times in four (the hum roll kept it the fourth time)."""

    @staticmethod
    def _end_action():
        from src.conversation.action import Action
        return Action(identifier=cc.ACTION_ENDCONVERSATION, name="EndConversation", keyword="EndConversation",
                      description="", prompt_text="", requires_response=False, is_interrupting=True,
                      one_on_one=True, multi_npc=True, radiant=True)

    @pytest.mark.parametrize("how", ["whole", "words", "3 chars", "1 char"])
    def test_the_end_action_reaches_the_game(self, pipeline, party, how):
        out = pipeline(chunkings("Take care of yourself out there. EndConversation:")[how], party, "Piper",
                       actions=[self._end_action()])
        actions = [a for _, _, acts in out["spoken"] for a in acts]
        assert cc.ACTION_ENDCONVERSATION in actions, (how, out["spoken"])
        texts = [t for _, t, _ in out["spoken"] if t]
        assert texts == ["Take care of yourself out there."], (how, out["spoken"])

    @pytest.mark.parametrize("reply, action", [("Piper: [mood: tired] ...", "mantella_npc_face"),
                                               ("Piper: ...[mood: tired]", "mantella_npc_face"),
                                               ("Piper: Follow: ...", "mantella_npc_follow")])
    @pytest.mark.parametrize("how", ["whole", "words", "3 chars", "1 char"])
    def test_dots_with_an_action_are_the_action_and_nothing_voiced(self, pipeline, party, how, reply, action):
        """A "..." carrying an action (a face mood, an order) was sent to the voice, which refused it; the error
        ended the conversation with the error tone."""
        from src.conversation.action import Action
        follow = Action(identifier="mantella_npc_follow", name="Follow", keyword="Follow", description="",
                        prompt_text="", requires_response=False, is_interrupting=False, one_on_one=True,
                        multi_npc=True, radiant=False)
        out = pipeline(chunkings(reply)[how], party, "Piper", actions=[follow])
        assert out["tts"].synthesized == [], (reply, how, out["tts"].synthesized)
        actions = [a for _, _, acts in out["spoken"] for a in acts]
        assert any(a.startswith(action) for a in actions), (reply, how, out["spoken"])

    @pytest.mark.parametrize("how", ["whole", "words", "3 chars", "1 char"])
    def test_a_follow_order_as_the_last_word_is_kept_and_not_spoken(self, pipeline, party, monkeypatch, how):
        """A single-word keyword has no bare form: "Follow:" at the very end used to lose its colon to the
        full stop the tail gets, and Piper said "Follow." out loud while nobody followed."""
        from src.conversation.action import Action
        follow = Action(identifier="mantella_npc_follow", name="Follow", keyword="Follow", description="",
                        prompt_text="", requires_response=False, is_interrupting=False, one_on_one=True,
                        multi_npc=True, radiant=False)
        out = pipeline(chunkings("Right behind you, Blue. Follow:")[how], party, "Piper", actions=[follow])
        assert any("mantella_npc_follow" in acts for _, _, acts in out["spoken"]), (how, out["spoken"])
        assert [t for _, t, _ in out["spoken"] if t] == ["Right behind you, Blue."], (how, out["spoken"])


class TestAPauseIsNotAnEnding:
    """An ellipsis inside a streamed line: one line, at every chunking (it was three)."""

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_one_line_with_its_pauses(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: I don't know... maybe... the roads aren't safe.")[how], party, "Deacon")
        texts = [t for _, t, _ in out["spoken"]]
        assert len(texts) == 1 and "maybe" in texts[0] and texts[0].endswith("safe."), (how, texts)

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_pause_before_another_speaker_still_hands_over(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: Well... Piper: Spit it out.")[how], party, "Deacon")
        assert [(n, t) for n, t, _ in out["spoken"]] == [("Deacon", "Well..."), ("Piper", "Spit it out.")], \
            (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_reply_trailing_off_unfinished_is_one_line(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: Funny thing is... nobody came back")[how], party, "Deacon")
        texts = [t for _, t, _ in out["spoken"]]
        assert len(texts) == 1 and "nobody came back" in texts[0], (how, texts)


class _CutOffLLM(ScriptedLLM):
    """The model ran out of tokens: the stream ends with the truncated flag."""

    async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
        for c in self.chunks:
            yield ("content", c)
            await asyncio.sleep(0)
        yield ("truncated", True)


class TestACutOffReply:

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_should_i_go_on_comes_last(self, pipeline, party, how, monkeypatch):
        reply = "Deacon: We found the bunker. Inside there were crates and"
        monkeypatch.setattr("tests.test_reply_behaviour.ScriptedLLM", _CutOffLLM)
        out = pipeline(chunkings(reply)[how], party, "Deacon")
        texts = [t for _, t, _ in out["spoken"]]
        assert texts[-1] == "should I go on?", (how, texts)
        assert any("crates" in t for t in texts[:-1]), (how, texts)


class _TwoReplies:
    """The model's stream, one reply per call."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.vision_wanted = False
        self.model_name = "scripted"

    async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
        yield ("content", self.replies.pop(0))

    def get_count_tokens(self, text):
        return len(str(text).split())

    def is_too_long(self, messages, token_limit_percent):
        return False

    def enable_vision_for_next_call(self):
        self.vision_wanted = True


class _SlowFirstLine(FakeTTS):
    """The first reply's line takes longer than a stop waits (the TTS may take two minutes)."""

    def __init__(self, tmp_dir):
        super().__init__(tmp_dir)
        import threading
        self.started = threading.Event()
        self.release = threading.Event()

    def synthesize(self, voice, voiceline, *a, **k):
        if "first" in voiceline:
            self.started.set()
            self.release.wait(10)
        return super().synthesize(voice, voiceline, *a, **k)


class TestAReplyAbandonedByAForcedStop:
    """The stop waits so long, then resets and lets the next reply start. The old reply, still voicing
    a line, must not put it into the next reply's queue nor close that queue."""

    def test_its_line_never_reaches_the_next_reply(self, default_config, tmp_path, party, monkeypatch):
        import threading
        monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
        default_config.advanced_actions_enabled = False
        tts = _SlowFirstLine(tmp_path)
        tts.synthesize_calls = []
        manager = ChatManager(default_config, tts, _TwoReplies("Deacon: The first thing I saw.", "Deacon: Second, then."))
        manager.STOP_DEADLINE_SECONDS = 0.2
        deacon = next(c for c in party.get_all_characters() if c.name == "Deacon")
        queue = SentenceQueue()

        def reply():
            manager.generate_response(message_thread(default_config, None), party, queue, [], None)

        first = threading.Thread(target=reply)
        first.start()
        assert tts.started.wait(5)
        manager.stop_generation()                  # gives up waiting and resets
        queue.clear()
        queue.is_more_to_come = True
        second = threading.Thread(target=reply)
        second.start()
        second.join(0.5)                           # the voice is busy with the abandoned line
        tts.release.set()                          # which finishes voicing now
        first.join(10)
        second.join(10)
        spoken = []
        while True:
            s = queue.get_next_sentence()
            if s is None:
                break
            if s.text.strip():
                spoken.append(s.text.strip())
        assert spoken == ["Second, then."], spoken


class TestAColonIsNotAlwaysASpeaker:

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_someone_talked_about_keeps_the_line_with_its_speaker(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: Piper was right: we should go before dark.")[how], party, "Deacon")
        assert [n for n, _, _ in out["spoken"]] == ["Deacon"] * len(out["spoken"]), (how, out["spoken"])
        assert "before dark" in " ".join(t for _, t, _ in out["spoken"])

    @pytest.mark.parametrize("line", ["Caps: 50 and it's yours.", "Diamond City: that's where you'll find him."])
    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_thing_or_a_place_before_a_colon_is_said_in_full(self, pipeline, party, how, line):
        out = pipeline(chunkings(f"Deacon: {line}")[how], party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert line.split(":")[1].strip().rstrip(".") in said, (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_someone_who_is_not_here_is_still_not_voiced(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: Sure. Pilot Hayes: Wheels up in five.")[how], party, "Deacon")
        assert not any("Wheels" in t for _, t, _ in out["spoken"]), (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_full_name_of_someone_here_still_hands_over(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: Sure. Piper Wright: On it.")[how], party, "Deacon")
        assert ("Piper", "On it.") in [(n, t) for n, t, _ in out["spoken"]], (how, out["spoken"])


class TestALineThatIsNotVoiced:

    def test_a_word_too_short_to_voice_is_still_said(self, default_config, tmp_path, party):
        manager = ChatManager(default_config, RecordingTTS(tmp_path), ScriptedLLM([]))
        deacon = next(c for c in party.get_all_characters() if c.name == "Deacon")
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = manager.generate_sentence(SentenceContent(deacon, "K.", SentenceTypeEnum.SPEECH, False))
        assert s.voice_file == "" and s.text.strip() == "K."
        assert not s.is_system_generated_sentence              # it goes into the thread: the NPC said it

    def test_an_action_alone_stays_the_systems(self, default_config, tmp_path, party):
        manager = ChatManager(default_config, RecordingTTS(tmp_path), ScriptedLLM([]))
        deacon = next(c for c in party.get_all_characters() if c.name == "Deacon")
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = manager.generate_sentence(SentenceContent(deacon, "", SentenceTypeEnum.SPEECH, False,
                                                      [{"identifier": "mantella_npc_follow"}]))
        assert s.is_system_generated_sentence and s.actions

    def test_a_failed_voice_keeps_the_words_and_the_order(self, default_config, tmp_path, party, monkeypatch):
        class _Broken(RecordingTTS):
            def synthesize(self, *a, **k):
                raise RuntimeError("voice server gone")
        monkeypatch.setattr("src.utils.play_error_sound", lambda *a, **k: None)
        manager = ChatManager(default_config, _Broken(tmp_path), ScriptedLLM([]))
        deacon = next(c for c in party.get_all_characters() if c.name == "Deacon")
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = manager.generate_sentence(SentenceContent(deacon, "Right behind you.", SentenceTypeEnum.SPEECH, False,
                                                      [{"identifier": "mantella_npc_follow"}]))
        assert s.error_message and s.text.strip() == "Right behind you."
        assert s.actions == [{"identifier": "mantella_npc_follow"}]
        assert not s.is_system_generated_sentence


class TestAStopMidReply:
    """After a stop nothing more of the reply is voiced - not the sentences already cut, not the "..." it
    was holding (one time in four that came out as a hum after the player had cut in)."""

    def test_nothing_after_the_stop(self, default_config, tmp_path, party, monkeypatch):
        monkeypatch.setattr("src.utils.get_audio_duration", lambda *a, **k: 1.0)
        default_config.advanced_actions_enabled = False
        manager = None

        class _StoppedPartWay(ScriptedLLM):
            async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
                yield ("content", "Deacon: The road north is clear for now, I checked it twice. Okay. Then")
                await asyncio.sleep(0)
                manager.stop_generation()              # the player cut in
                yield ("content", " more. ...")

        tts = RecordingTTS(tmp_path)
        tts.synthesize_calls = []
        manager = ChatManager(default_config, tts, _StoppedPartWay([]))
        deacon = next(c for c in party.get_all_characters() if c.name == "Deacon")
        queue = SentenceQueue()
        asyncio.run(manager.process_response(deacon, queue, message_thread(default_config, None), party, [], None))
        assert [t.strip() for t in tts.synthesized] == ["The road north is clear for now, I checked it twice."], tts.synthesized


class TestAStrayBracket:
    """An "[" that never closes: the words are spoken, at once, and not cut as narration."""

    REPLY = ("Deacon: I keep thinking [about the old days, before all this, when the worst thing on the road "
             "was traffic and a flat tire. Anyway, we should move.")

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_the_words_are_said(self, pipeline, party, how, default_config):
        from src.config.definitions.llm_definitions import NarrationHandlingEnum
        default_config.narration_handling = NarrationHandlingEnum.CUT_NARRATIONS
        out = pipeline(chunkings(self.REPLY)[how], party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "old days" in said and "should move" in said, (how, out["spoken"])
        assert "[" not in said and "(" not in said

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_sound_tag_still_comes_whole(self, pipeline, party, how):
        out = pipeline(chunkings("Deacon: [laugh] That's a good one.")[how], party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "good one" in said and "laugh" not in said.replace("[laugh]", ""), (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_a_long_outfit_token_is_still_lifted(self, pipeline, party, how):
        reply = ("Piper: Time to get comfortable. [wear: Red Leather Trench Coat, Press Cap, Combat Armor Left Arm, "
                 "Combat Armor Chest Piece] There.")
        out = pipeline(chunkings(reply)[how], party, "Piper")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "wear" not in said and "Trench" not in said, (how, out["spoken"])


class TestACalibre:

    @pytest.mark.parametrize("how", list(chunkings("x")) + ["after the point"])
    def test_a_calibre_is_no_sentence_end(self, pipeline, party, how):
        reply = "Deacon: Got plenty of .308, but 10mm's drying up."
        chunks = [reply[:reply.index(".") + 1], reply[reply.index(".") + 1:]] if how == "after the point" else chunkings(reply)[how]
        out = pipeline(chunks, party, "Deacon")
        assert [t for _, t, _ in out["spoken"]] == ["Got plenty of .308, but 10mm's drying up."], (how, out["spoken"])


class TestTheReplyEndsWhereItShould:
    """Sentences that arrived in one chunk went on past the sentence cap, and past the model starting to
    write the player's own line."""

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_the_sentence_cap_holds(self, pipeline, party, how, default_config):
        default_config.max_response_sentences_multi = 2
        default_config.max_response_sentences_single = 2
        reply = ("Deacon: The first thing you should know is the road is mined. The second is that the bridge "
                 "is out past the river. The third is that I lied about the first. The fourth is a secret.")
        out = pipeline(chunkings(reply)[how], party, "Deacon")
        assert len(out["spoken"]) <= 2, (how, out["spoken"])

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_the_players_line_is_never_voiced(self, pipeline, party, how, example_skyrim_player_character):
        player = example_skyrim_player_character.name
        reply = f"Piper: We should go before it gets dark out there. {player}: Fine, lead the way then."
        out = pipeline(chunkings(reply)[how], party, "Piper")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "lead the way" not in said, (how, out["spoken"])


class TestAStreamThatBreaksOff:

    def test_the_reply_ends_on_what_arrived(self, pipeline, party, monkeypatch):
        monkeypatch.setattr("src.utils.play_error_sound", lambda *a, **k: None)
        monkeypatch.setattr("src.output_manager.time.sleep", lambda s: None)

        class _BreaksOff(ScriptedLLM):
            async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
                yield ("content", "Deacon: The road north is clear for now, I checked it twice. Let me")
                raise ConnectionError("connection reset")

        monkeypatch.setattr("tests.test_reply_behaviour.ScriptedLLM", _BreaksOff)
        out = pipeline([], party, "Deacon")
        said = [t for _, t, _ in out["spoken"]]
        assert said[0] == "The road north is clear for now, I checked it twice.", said
        assert not any("right words" in t for t in said), said

    def test_nothing_arrived_still_apologises(self, pipeline, party, monkeypatch):
        monkeypatch.setattr("src.utils.play_error_sound", lambda *a, **k: None)
        monkeypatch.setattr("src.output_manager.time.sleep", lambda s: None)

        class _Down(ScriptedLLM):
            async def streaming_call(self, messages=None, is_multi_npc=False, tools=None, model_override=None):
                raise ConnectionError("connection refused")
                yield ("content", "")

        monkeypatch.setattr("tests.test_reply_behaviour.ScriptedLLM", _Down)
        out = pipeline([], party, "Deacon")
        assert any("right words" in t for _, t, _ in out["spoken"]), out["spoken"]


class TestAsAKid:

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_an_ordinary_as_a_is_kept(self, pipeline, party, how):
        out = pipeline(chunkings("As a kid, I lived in Diamond City.")[how], party, "Deacon")
        assert [t for _, t, _ in out["spoken"]] == ["As a kid, I lived in Diamond City."], (how, out["spoken"])

    def test_an_ai_disclaimer_still_goes(self, pipeline, party):
        out = pipeline(["As an AI language model, I can't say. Ask Piper."], party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "AI" not in said and "Ask Piper" in said, out["spoken"]


class TestAStageDirection:

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_it_is_cut_not_read_aloud(self, pipeline, party, how, default_config):
        from src.config.definitions.llm_definitions import NarrationHandlingEnum
        default_config.narration_handling = NarrationHandlingEnum.CUT_NARRATIONS
        out = pipeline(chunkings("Deacon: [glances toward the door, lowering his voice] We should go.")[how],
                       party, "Deacon")
        said = " ".join(t for _, t, _ in out["spoken"])
        assert "glances" not in said and "We should go." in said, (how, out["spoken"])
