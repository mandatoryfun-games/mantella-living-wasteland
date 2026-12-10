"""A spoken recap has to be synthesised in pieces, like every other line."""
from src.conversation.conversation import split_for_speech


class TestSplitForSpeech:
    """The recap was handed to text-to-speech as one request. Measured at 681
    characters against 30-80 for a normal line, it exceeded the 30 second read
    timeout every single time, so the recap was generated and then never spoken.
    """

    def test_splits_on_sentence_ends(self):
        out = split_for_speech("First bit. Second bit! Third bit?")
        assert out == ["First bit.", "Second bit!", "Third bit?"]

    def test_keeps_a_single_sentence_whole(self):
        assert split_for_speech("Just the one thing.") == ["Just the one thing."]

    def test_empty_text_yields_nothing(self):
        assert split_for_speech("   ") == []

    def test_no_piece_exceeds_the_cap(self):
        """A sentence can still be long on its own; it gets broken up too."""
        long_one = "and so on " * 60  # 600 chars, no sentence end
        for piece in split_for_speech(long_one, max_chars=200):
            assert len(piece) <= 200

    def test_nothing_is_lost(self):
        text = "Ah, where do I start? We were on the Prydwen. Piper was going on about patrols."
        joined = " ".join(split_for_speech(text))
        for word in ("Prydwen", "Piper", "patrols"):
            assert word in joined

    def test_decimal_points_do_not_split(self):
        """Abbreviations and numbers should not shatter into fragments."""
        out = split_for_speech("It cost 3.5 caps. That is all.")
        assert out == ["It cost 3.5 caps.", "That is all."]
