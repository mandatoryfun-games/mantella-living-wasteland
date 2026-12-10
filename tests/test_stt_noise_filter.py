"""Open-mic input turns room noise into player turns.

During a scene the mic picked up grunts and burps, Whisper rendered them as
speech, and every one became a turn the NPC answered - which read as the NPC
spamming. Two clear signatures are worth dropping: a single token repeated
(Whisper's stock hallucination on non-speech audio) and purely non-lexical
noise. Genuine short replies must survive."""
from src.stt import Transcriber


class TestRepeatedTokenHallucination:

    def test_repeated_name_is_noise(self):
        assert Transcriber.is_noise_transcription("Piper, Piper, Piper, Piper, Piper, Piper,")

    def test_repeated_word_without_punctuation(self):
        assert Transcriber.is_noise_transcription("no no no no no no")

    def test_two_repeats_are_not_enough(self):
        assert not Transcriber.is_noise_transcription("no no")

    def test_a_real_sentence_survives(self):
        assert not Transcriber.is_noise_transcription("Piper, can you hear the radio?")


class TestNonLexicalNoise:

    def test_growl_is_noise(self):
        for s in ("Grrrr", "grrr", "Mmmmm", "Ahhh", "ugh", "Hmmmm"):
            assert Transcriber.is_noise_transcription(s), s

    def test_real_short_replies_survive(self):
        for s in ("Yes.", "No", "Yeah", "Stop", "Wait", "Huh?", "Okay"):
            assert not Transcriber.is_noise_transcription(s), s

    def test_empty_and_whitespace(self):
        assert Transcriber.is_noise_transcription("")
        assert Transcriber.is_noise_transcription("   ")


class TestSafety:

    def test_none_is_handled(self):
        assert Transcriber.is_noise_transcription(None)

    def test_long_speech_never_filtered(self):
        s = "I think we should head back to Sanctuary before the storm hits us out here."
        assert not Transcriber.is_noise_transcription(s)
