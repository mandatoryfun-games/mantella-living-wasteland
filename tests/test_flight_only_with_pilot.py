"""Flights only through the pilot, and never on a negated "go".

On the ground, talking with a companion, no pilot in the conversation: noise
was transcribed as a place name (Whisper on 0.7 s of sound, a word from its
own hint list), held as a flight request, and "Yeah, you don't have to go"
confirmed it - the vertibird flew off with nobody aboard. Rules: requests only
when the pilot is in the conversation; a negated sentence is no "go"; a lone
hint word from under a second of sound is dropped."""
import inspect

from src.flight_command import is_ready, is_cancel
from src.stt import Transcriber

PROMPT = ("Cait, Sanctuary. Vault-Tec, Nuka-Cola, Commonwealth, Diamond City, Old Longfellow, "
          "Prydwen, Vertibird, Cait, MacCready")


class TestNegatedGo:

    def test_a_sentence_ending_in_go_is_not_a_go(self):
        assert not is_ready("Yeah, you don't have to go")

    def test_other_negations(self):
        for s in ("Don't go", "No, don't take off", "We're not ready", "Never mind, don't go",
                  "Wait, not yet", "I can't go now", "Hold on, don't go", "you don’t have to go"):
            assert not is_ready(s), s

    def test_plain_confirmations_still_fly(self):
        for s in ("Go", "Let's go", "Ready", "Take off", "Yeah, go ahead", "Okay, let's go", "Punch it"):
            assert is_ready(s), s

    def test_cancel_words_still_cancel(self):
        assert is_cancel("No") and is_cancel("Wait") and is_cancel("Never mind")


class TestLoneHintWord:

    def test_a_lone_hint_word_is_dropped(self):
        assert Transcriber.is_lone_hint_word("Prydwen.", PROMPT, 0.7)

    def test_a_multiword_hint_entry_too(self):
        assert Transcriber.is_lone_hint_word("Old Longfellow.", PROMPT, 0.8)

    def test_the_people_here_can_still_be_called(self):
        assert not Transcriber.is_lone_hint_word("Cait.", PROMPT, 0.5)

    def test_a_second_or_more_of_speech_stays(self):
        assert not Transcriber.is_lone_hint_word("Prydwen.", PROMPT, 1.2)

    def test_a_sentence_with_the_word_stays(self):
        assert not Transcriber.is_lone_hint_word("Fly to the Prydwen", PROMPT, 0.9)
        assert not Transcriber.is_lone_hint_word("Yes.", PROMPT, 0.4)

    def test_the_transcriber_uses_it(self):
        src = inspect.getsource(Transcriber._transcribe)
        assert "is_lone_hint_word(transcription, self.prompt, len(audio) / self.SAMPLING_RATE)" in src


class TestOnlyThePilotTakesACourse:

    def test_requests_and_confirmations_are_gated_on_the_pilot(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("Only the pilot takes a course")
        block = src[i:i + 4000]
        assert "if not pilot_here:" in block
        assert "destination = None" in block
        assert "the pilot is not in the conversation" in block      # a held request is dropped
        assert "elif pilot_here and self.__vb_settlements and is_ready(text):" in src
        # the request event is only ever the pilot's own read-back now
        assert "request_event(destination, pilot_present=True" in src
