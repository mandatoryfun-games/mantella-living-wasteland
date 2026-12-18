"""Emotes are dropped whole; sound tags become sounds.

An emote like "*smirks*" must not be voiced as the word "smirks" (the
cleaner once removed only the asterisks). Rule: the whole *emote* goes, and
so does a (parenthesised action); a laugh or a sigh goes to OmniVoice as its own tag ([laughter], [sigh]),
which it performs, and the few sounds it has no tag for as a written sound.
"""
import pytest

from src.tts.omnivoice import Omnivoice


@pytest.fixture
def clean():
    # _clean_text needs no server; bypass __init__
    tts = Omnivoice.__new__(Omnivoice)
    return tts._clean_text


class TestEmotesAreDroppedWhole:

    def test_a_leading_emote_goes(self, clean):
        assert clean("*smirks* Aye, I'll be there.") == "Aye, I'll be there."

    def test_a_trailing_and_mid_emote_go(self, clean):
        assert clean("Fine. *shrugs* Your call. *walks off*") == "Fine. Your call."

    def test_a_parenthesised_action_goes(self, clean):
        assert clean("(leans against the wall) You've got that look.") == "You've got that look."

    def test_a_stray_single_asterisk_is_just_removed(self, clean):
        assert clean("Not *that* bad.") == "Not that bad."


class TestSoundEmotesBecomeSoundsToo:
    """The model may write a laugh as an emote rather than the [laugh] tag
    the table knows; it must not be voiced as the word "laugh". A sound is a sound
    whatever the wrapper: *laughs*, (laughs), [laughs] all become the laugh."""

    def test_asterisk_laugh_variants(self, clean):
        assert clean("*laughs* Not a chance.") == "[laughter] Not a chance."
        assert clean("*laugh* Not a chance.") == "[laughter] Not a chance."
        assert clean("*laughing* Not a chance.") == "[laughter] Not a chance."

    def test_parenthesised_and_plural_bracket_forms(self, clean):
        assert clean("(sighs) Fine.") == "[sigh] Fine."
        assert clean("[chuckles] Fine.") == "[laughter] Fine."

    def test_a_qualified_sound_still_counts(self, clean):
        assert clean("*laughs softly* Aye.") == "[laughter] Aye."
        assert clean("*clears her throat* Right.") == "Ahem. Right."

    def test_a_non_sound_emote_is_still_dropped(self, clean):
        assert clean("*smirks and laughs at the idea of it* Aye.") == "Aye."   # a described action, not a sound
        assert clean("*nods* Aye.") == "Aye."


class TestSoundTagsStillBecomeSounds:

    def test_laugh_and_sigh_are_omnivoices_own_tags(self, clean):
        assert clean("[laugh] You're joking. [sigh] Fine.") == "[laughter] You're joking. [sigh] Fine."

    def test_a_sound_it_has_no_tag_for_is_written(self, clean):
        assert clean("[cough] Fine.") == "Kh-khm. Fine."

    def test_an_unknown_tag_is_dropped(self, clean):
        assert clean("[sniff] Fine.") == "Fine."

    def test_an_emote_and_a_tag_together(self, clean):
        assert clean("*smirks* [chuckle] Not a chance.") == "[laughter] Not a chance."


class TestBareStageWordOpeners:
    """The model sometimes drops the brackets: "Laugh, don't be callin' me
    that", "Smirk, ah, respect". A stage word standing alone at the start of the line, cut off by a
    comma, is the emote without its brackets. A sound is voiced as the
    sound; anything else goes. A word that opens a real sentence is kept."""

    def test_a_bare_laugh_opener_becomes_the_sound(self, clean):
        out = clean("Laugh, don't be callin' me that either, Sebastian.")
        assert "Laugh," not in out and "laugh," not in out.lower()
        assert out.endswith("don't be callin' me that either, Sebastian.")
        assert out != "don't be callin' me that either, Sebastian."   # a sound was put in

    def test_a_bare_non_sound_opener_is_dropped(self, clean):
        assert clean("Smirk, ah, respect, love.") == "ah, respect, love."
        assert clean("Chuckles, fair enough.") != "Chuckles, fair enough."

    def test_a_qualified_opener_still_counts(self, clean):
        out = clean("Laughs softly, you're a strange one.")
        assert "softly" not in out and out.endswith("you're a strange one.")

    def test_a_real_sentence_that_starts_with_the_word_is_kept(self, clean):
        assert clean("Laugh all you want, it's true.") == "Laugh all you want, it's true."
        assert clean("Sigh if you must.") == "Sigh if you must."

    def test_mid_line_words_are_untouched(self, clean):
        assert clean("I had a good laugh, love.") == "I had a good laugh, love."


class TestHiggsSharesTheCleaner:

    def test_higgs_handles_the_bare_opener_too(self):
        from src.tts.higgs import Higgs
        h = Higgs.__new__(Higgs)
        assert "Laugh," not in h._clean_text("Laugh, don't be callin' me that.")

    def test_higgs_gets_the_written_sound_not_omnivoices_tag(self):
        from src.tts.higgs import Higgs
        h = Higgs.__new__(Higgs)
        assert h._clean_text("[laugh] You're joking. [sigh] Fine.") == "Ha ha ha! You're joking. Ahhh... Fine."
