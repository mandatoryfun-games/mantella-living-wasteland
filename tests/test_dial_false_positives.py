"""Ordinary speech must not dial somebody.

Against a realistic contact book, phonetic matching alone let most normal
phrases connect a call ("wait, hang on", "the papers said so", "already
done that" each reached a contact).

Raising the phonetic threshold cannot fix this. A real hail run together by
speech recognition (the fixture's "Colcate") scores exactly 0.750, and so
does "wait"; "let's go to canada" scores a perfect 1.000 against a short
contact name buried in it. The
score carries no information that separates them.

What separates them is the SHAPE of the utterance. The switchboard has just
asked "who are you calling?", so a hail is either a short answer to that
question, or a sentence containing an explicit dialling verb. A running
sentence with neither is conversation, and conversation must never dial.
"""
import pathlib
import tempfile

import pytest

from src.radio_contacts import RadioContacts

BOOK = ["Cait", "Piper", "Strong", "Ada", "MacCready", "Curie", "Deacon",
        "Pilot Kessler"]


@pytest.fixture
def contacts():
    book = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
    for name in BOOK:
        book.observe(name, True, name == "Pilot Kessler", "voice", 0, "0001")
    return book


def dialled(book, phrase):
    hit = book.match(phrase)
    return hit["name"] if hit else None


class TestOrdinarySpeechDialsNobody:
    """Every one of these connected a call before the shape rule."""

    @pytest.mark.parametrize("phrase", [
        "wait, hang on",
        "anything else?",
        "already done that",
        "I'm curious about the reactor",
        "the papers said so",
        "cast off",
        "let's go to canada",
        "no jokes please",
        "that's a strong point",
        "I need a coat",
        "hold on a second",
        "what's the plan",
        "okay",
        "yeah that sounds about right",
        "there's a deacon at the church in the old north end",
        "the water is strong enough to carry it",
    ])
    def test_it_does_not_dial(self, contacts, phrase):
        assert dialled(contacts, phrase) is None


class TestRealHailsStillConnect:
    """The whole point is still to connect a call."""

    @pytest.mark.parametrize("phrase, expected", [
        # Bare answers to "who are you calling?"
        ("Cait", "Cait"),
        ("cait", "Cait"),
        ("Piper", "Piper"),
        ("Pilot Kessler", "Pilot Kessler"),
        ("Kessler", "Pilot Kessler"),
        ("Strong", "Strong"),
        ("MacCready please", "MacCready"),
        # Explicit requests
        ("call Cait", "Cait"),
        ("get me Piper", "Piper"),
        ("come in Deacon", "Deacon"),
        ("put me through to Curie", "Curie"),
        ("patch me through to MacCready", "MacCready"),
        ("I want to talk to Cait", "Cait"),
        ("can you connect me to Ada", "Ada"),
        ("raise Pilot Kessler for me", "Pilot Kessler"),
    ])
    def test_it_connects(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected


class TestMisheardHailsStillConnect:
    """Speech recognition mangles exactly the short names this depends on;
    that is why the phonetic fallback exists and must survive."""

    @pytest.mark.parametrize("phrase, expected", [
        ("Colcate", "Cait"),              # "call" + the name, run together
        ("call kate", "Cait"),
        ("mccreedy", "MacCready"),
        ("call mccreedy", "MacCready"),
        ("kurie", "Curie"),
    ])
    def test_a_mangled_hail_still_reaches_them(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected


class TestTheShapeRule:

    def test_a_name_inside_a_longer_sentence_is_not_a_hail(self, contacts):
        # Without a dialling verb, length alone means conversation.
        assert dialled(contacts, "I saw Cait over by the water pump earlier") is None

    def test_but_a_dialling_verb_rescues_it(self, contacts):
        assert dialled(contacts, "I saw her earlier, anyway get me Cait") == "Cait"

    def test_a_name_that_is_an_ordinary_word_needs_the_shape_too(self, contacts):
        assert dialled(contacts, "that is a strong argument against it") is None
        assert dialled(contacts, "Strong") == "Strong"

    def test_a_name_buried_in_another_word_never_counts(self, contacts):
        # "canada" contains "ada"; word boundaries are required.
        for phrase in ("let's go to canada", "canada", "the armada sailed"):
            assert dialled(contacts, phrase) is None

    def test_the_phonetic_fallback_needs_one_word_or_a_verb(self, contacts):
        # Two loose words are not enough for a FUZZY match, or "cast off"
        # reaches a contact at the same 0.750 that "Colcate" does.
        assert dialled(contacts, "cast off") is None
        assert dialled(contacts, "call cast") == "Cait"

    def test_empty_and_junk_are_safe(self, contacts):
        for phrase in ("", "   ", None, "!!!", "???", "..."):
            assert dialled(contacts, phrase) is None

    def test_an_empty_book_matches_nothing(self):
        empty = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
        assert empty.match("call Cait") is None


class TestNaturalSpeechStillConnects:
    """Whisper gives unpunctuated text with
    filler words attached, and a three-word ceiling cut exactly where polite
    speech lands - "yeah um cait please" is four words and failed, while
    "um yeah cait" passed, with nothing to tell the player why."""

    @pytest.mark.parametrize("phrase, expected", [
        ("cait are you there", "Cait"),
        ("yeah um cait please", "Cait"),
        ("um yeah cait", "Cait"),
        ("it's cait i want", "Cait"),
        ("i would like cait", "Cait"),
        ("cait if you please", "Cait"),
        ("uh pilot kessler please", "Pilot Kessler"),
        ("er piper thanks", "Piper"),
    ])
    def test_filler_does_not_cost_the_call(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected

    def test_a_name_still_needs_to_be_the_point_of_the_sentence(self, contacts):
        assert dialled(contacts, "I saw Cait over by the water pump earlier") is None


class TestContactsNamedAfterOrdinaryWords:
    """Generic settlers are given generated names, so a contact really can
    be called Water or Stone. Those need a stricter shape than a distinctive
    name does, or "i need water" places a call."""

    @pytest.fixture
    def odd_book(self):
        book = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
        for name in ("Water", "Mayor", "Marshal Stone", "Doc Sun", "Cait"):
            book.observe(name, True, False, "voice", 0, "0001")
        return book

    @pytest.mark.parametrize("phrase", [
        "i need water", "no water", "the water", "the mayor",
        "sun is hot", "that is a strong point", "put the stone down",
    ])
    def test_ordinary_use_of_the_word_does_not_dial(self, odd_book, phrase):
        assert dialled(odd_book, phrase) is None

    @pytest.mark.parametrize("phrase, expected", [
        ("Water", "Water"),
        ("call Water", "Water"),
        ("get me Marshal Stone", "Marshal Stone"),
        ("Doc Sun", "Doc Sun"),
        ("put me through to the mayor", "Mayor"),
    ])
    def test_but_a_real_hail_still_reaches_them(self, odd_book, phrase, expected):
        assert dialled(odd_book, phrase) == expected

    def test_a_distinctive_name_keeps_the_looser_rule(self, odd_book):
        assert dialled(odd_book, "cait are you there") == "Cait"


class TestDiallingVerbsAreWholeWords:
    """`"call" in spoken` also matched "recall", and a verb bypasses BOTH
    length bounds and opens the fuzzy path on a whole sentence."""

    @pytest.mark.parametrize("phrase", [
        "i recall the water tasted bad",
        "the recall notice for the water pump",
        "i can't recall his name but the coat was blue",
        "that's a regional dialect isn't it",
        "he was unreachable for weeks",
    ])
    def test_a_word_that_merely_contains_a_verb_is_not_one(self, contacts, phrase):
        assert dialled(contacts, phrase) is None

    @pytest.mark.parametrize("phrase, expected", [
        ("call Cait", "Cait"),
        ("please call Cait for me right now", "Cait"),
        ("put me through to Piper if you can", "Piper"),
        ("get me Deacon", "Deacon"),
    ])
    def test_a_real_verb_still_works_at_any_length(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected


class TestNonEnglishSpeechCanStillDial:
    """Word splitting on [^a-z0-9'] treated every non-ASCII character as a
    separator, so a Cyrillic or Japanese transcript produced zero words and
    could never dial at all."""

    def test_an_accented_name_is_reachable(self):
        book = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
        book.observe("Renée", True, False, "voice", 0, "0001")
        assert dialled(book, "Renée") == "Renée"

    def test_a_cyrillic_transcript_is_not_silently_empty(self):
        from src.radio_contacts import RadioContacts as R
        by_name, phonetic = R._hail_shape("кейт")
        assert by_name and phonetic, "non-latin speech could never dial"

    def test_a_hyphenated_or_numbered_name_still_works(self):
        book = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
        for name in ("X6-88", "Anne-Marie"):
            book.observe(name, True, False, "voice", 0, "0001")
        assert dialled(book, "X6-88") == "X6-88"
        assert dialled(book, "call Anne-Marie") == "Anne-Marie"


class TestFillerIsNotFree:
    """Second review pass. Stripping a 40-word filler list before counting
    let long sentences collapse under the budget: "it is like i want to get
    over there and see <name>" is eleven words but only two once filler goes,
    and it dialled that contact.

    The rule is now simply: without a dialling verb, the utterance must be
    the NAME and nothing but filler. That is what an answer to "who are you
    calling?" looks like, and it does not depend on the filler list being
    complete.
    """

    @pytest.mark.parametrize("phrase", [
        "it is like i want to get over there and see piper",
        "i just want to get to the ada terminal",
        "i think ada is over there now",
        "the ada unit is broken",
        "i want ada to know",
        "i can see piper and cait",
        "i can hear the deacon now",
        "i want to get the piper i mean the paper",
        "i saw cait and she looked tired",
        "there is a piper article about it",
    ])
    def test_a_sentence_about_someone_is_not_a_call_to_them(self, contacts, phrase):
        assert dialled(contacts, phrase) is None

    @pytest.mark.parametrize("phrase, expected", [
        ("cait are you there", "Cait"),
        ("yeah um cait please", "Cait"),
        ("it's cait i want", "Cait"),
        ("i would like cait", "Cait"),
        ("cait if you please", "Cait"),
        ("uh pilot kessler please", "Pilot Kessler"),
    ])
    def test_the_name_plus_filler_still_connects(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected


class TestTitlesAreNotNames:
    """Two contacts sharing a title collided: with both Doc Sun and Doc
    Winters in the book, "doc sun" reached Doc Winters, because the shared
    word "doc" matched and the longer name won."""

    @pytest.fixture
    def titled(self):
        book = RadioContacts(path=pathlib.Path(tempfile.mkdtemp()) / "c.json")
        for name in ("Doc Sun", "Doc Winters", "Pilot Kessler", "Marshal Stone"):
            book.observe(name, True, False, "voice", 0, "0001")
        return book

    def test_the_right_one_of_two_shared_titles_answers(self, titled):
        assert dialled(titled, "doc sun") == "Doc Sun"
        assert dialled(titled, "doc winters") == "Doc Winters"

    def test_the_title_alone_does_not_pick_one(self, titled):
        assert dialled(titled, "doc") is None

    def test_the_distinctive_half_is_enough(self, titled):
        assert dialled(titled, "winters") == "Doc Winters"
        assert dialled(titled, "kessler") == "Pilot Kessler"


class TestPhrasesFromRealPlay:
    """Phrases players actually use to ask for a contact.

    "Give me <name>" once cleared the channel although the contact was on
    file and the operator had just read the name out. The dialling-verb list had "get me" and not
    "give me", so it fell through to the strict rule, and "give" is neither
    a verb nor filler. Being over-strict here costs a call; the phonetic
    path is where strictness actually matters, because that is the one that
    invents a name out of a word that merely sounds like one.
    """

    @pytest.mark.parametrize("phrase, expected", [
        ("Give me Cait", "Cait"),
        ("give me cait", "Cait"),
        ("gimme Cait", "Cait"),
        ("I want Cait", "Cait"),
        ("I need Cait", "Cait"),
        ("hand me Cait", "Cait"),
        ("connect me to Cait", "Cait"),
        ("ring Cait", "Cait"),
        ("hail Pilot Kessler", "Pilot Kessler"),
        ("try MacCready", "MacCready"),
        ("call up Piper", "Piper"),
        # These already worked and must keep working.
        ("Pilot Kessler.", "Pilot Kessler"),
        ("Cait", "Cait"),
    ])
    def test_a_natural_request_connects(self, contacts, phrase, expected):
        assert dialled(contacts, phrase) == expected

    @pytest.mark.parametrize("phrase", [
        # Also from the log - these correctly did NOT dial and must not start.
        "Why is the phone silent?",
        "Let's go to the next video.",
        "I forgot to ask, do you have enough tatoes at Dalton Farm?",
        "Why are you calling me Soul Survivor?",
        "That's a strange name",
        "Over and out.",
        # And the sentence-about-someone case stays rejected.
        "I saw Cait over by the water pump earlier",
        "i can see piper and cait over there",
    ])
    def test_conversation_still_does_not_dial(self, contacts, phrase):
        assert dialled(contacts, phrase) is None


class TestTheGreetingNamesTheContacts:
    """The player could not tell who was on file until after a failed
    attempt - and only had two. Three clears in four minutes."""

    def test_the_greeting_asks_rather_than_reciting(self):
        # Listing every contact on every call was
        # tried in game and reads as a speech once the book grows; the
        # operator asks, and the list is kept for the retry where the player
        # has shown they need it. See test_radio_cue.py.
        from src.radio_operator import RadioOperator
        operator = RadioOperator()

        class Book:
            def names(self):
                return ["Pilot Kessler", "Cait", "Nick Valentine"]

        greeting = operator.greet(Book())
        assert "Cait" not in greeting
        # The greeting explains the tone that follows it; the point
        # of this test is that it does NOT recite the book.
        assert "name" in greeting.lower()

    def test_it_still_works_with_no_contacts_at_all(self):
        from src.radio_operator import RadioOperator
        operator = RadioOperator()

        class Empty:
            def names(self):
                return []

        assert operator.greet(Empty())

    def test_the_greeting_survives_being_called_without_a_book(self):
        # game_manager calls greet() on the first turn before anything else.
        from src.radio_operator import RadioOperator
        assert RadioOperator().greet()

    def test_there_is_more_than_one_chance_to_be_understood(self):
        from src.radio_operator import RadioOperator
        assert RadioOperator.MAX_ATTEMPTS >= 3
