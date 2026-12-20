"""Lines written for someone who is not in the conversation are never read
aloud by whoever holds the floor.

Case A: one NPC's reply embedded another NPC's line ('<name> said: "..."')
and all pieces went out in the first NPC's voice, quote marks and
attribution included. The model copies the format the overheard chatter
arrives in.

Case B: a one-word "<name>:" label for someone not in the conversation was
left as text (the unknown-name rule spared single words so "Listen:"
survives), glued to the previous one-word fragment by the short-line
merger, and spoken in the current speaker's voice.
"""
from src.characters_manager import Characters
from src.llm.output.change_character_parser import change_character_parser
from src.llm.output.output_parser import sentence_generation_settings


def _parser(*npcs, reserved=()):
    chars = Characters()
    for c in npcs:
        chars.add_or_update_character(c)
    return change_character_parser(chars, reserved_words=reserved)


class TestReportedSpeechForSomeoneAbsent:

    def test_the_exact_logged_turn_loses_deacons_line_only(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        # The accumulator cuts at '?', then at ':', then at '.', then at '?'.
        cut, rest = p.cut_sentence(
            "Sounds like those feral ghouls are causin' some trouble, I'm itchin' for a fight, how about you, Sebastian?", s)
        assert cut is None and rest.startswith("Sounds like")
        cut, rest = p.cut_sentence(" Deacon said:", s)
        assert cut is None and rest == "" and s.drop_reported_line
        cut, rest = p.cut_sentence(' "I\'m with you, Cait, let\'s go show those ghouls who\'s boss.', s)
        assert cut is None and rest == "" and s.drop_reported_line       # still inside the quote
        cut, rest = p.cut_sentence(
            '" I\'m thinkin\' we should get movin\' soon, don\'t want those ghouls gettin\' too comfy, eh?', s)
        assert cut is None
        assert rest == "I'm thinkin' we should get movin' soon, don't want those ghouls gettin' too comfy, eh?"
        assert not s.drop_reported_line
        assert s.current_speaker is example_skyrim_npc_character

    def test_unquoted_reported_words_are_dropped_for_one_piece(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        assert p.cut_sentence("Deacon said:", s) == (None, "")
        assert p.cut_sentence(" I'm with you, let's go.", s) == (None, "")
        assert not s.drop_reported_line
        assert p.cut_sentence(" Anyway, ready when you are.", s) == (None, " Anyway, ready when you are.")

    def test_curly_quotes_and_two_word_names(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        assert p.cut_sentence("Old Longfellow says:", s) == (None, "")
        assert p.cut_sentence(" “The fog's thick tonight.", s) == (None, "")
        assert p.cut_sentence("” Best we stay in.", s) == (None, "Best we stay in.")

    def test_ordinary_said_colons_are_untouched(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        for line in ("Like I said:", "As Cait said:", "So I said:", "What she said:"):
            assert p.cut_sentence(line, s) == (None, line), line
            assert not s.drop_reported_line

    def test_a_present_speaker_still_switches(self, example_skyrim_npc_character,
                                              another_example_skyrim_npc_character):
        present = another_example_skyrim_npc_character
        p = _parser(example_skyrim_npc_character, present)
        s = sentence_generation_settings(example_skyrim_npc_character)
        cut, rest = p.cut_sentence(f"{present.name} said:", s)
        assert cut is None
        assert s.current_speaker is present
        assert not s.drop_reported_line


class TestTheAbsentSpeakersWordsGoToo:
    """The pilot had left; the model wrote a 'Pilot <name>:' line greeting
    the companion present, and the companion spoke both sentences,
    greeting himself."""

    def test_the_logged_turn_goes_silent_until_a_present_label(self, example_skyrim_npc_character,
                                                              another_example_skyrim_npc_character):
        me, other = example_skyrim_npc_character, another_example_skyrim_npc_character
        p = _parser(me, other)
        s = sentence_generation_settings(me)
        assert p.cut_sentence("Pilot Kessler: Ah, MacCready, you're as cheerful as ever.", s) == (None, "")
        assert s.drop_absent_speaker
        # Still the pilot's words: no label, so they go too.
        assert p.cut_sentence(" I'll get the Vertibird secured, you go check in with Cait.", s) == (None, "")
        # A present speaker's label ends it, and switches the speaker.
        cut, rest = p.cut_sentence(f" {other.name}: Fine, I'll head in.", s)
        assert not s.drop_absent_speaker
        assert s.current_speaker is other
        assert rest.strip() == "Fine, I'll head in."

    def test_words_in_front_of_the_returning_label_were_the_absentees(self, example_skyrim_npc_character,
                                                                   another_example_skyrim_npc_character):
        me, other = example_skyrim_npc_character, another_example_skyrim_npc_character
        p = _parser(me, other)
        s = sentence_generation_settings(me)
        assert p.cut_sentence("Pilot Kessler: Clear skies.", s) == (None, "")
        cut, rest = p.cut_sentence(f" Take care up there. {other.name}: Will do.", s)
        assert cut is None and rest.strip() == "Will do." and s.current_speaker is other

    def test_a_second_absent_label_keeps_dropping(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        assert p.cut_sentence("Pilot Kessler: One.", s) == (None, "")
        assert p.cut_sentence(" Nick Valentine: Two.", s) == (None, "")
        assert s.drop_absent_speaker


class TestALoneLabelForSomeoneAbsent:

    def test_a_lone_absent_name_is_dropped(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(example_skyrim_npc_character)
        assert p.cut_sentence("Piper:", s) == (None, "")
        s.drop_absent_speaker = False
        assert p.cut_sentence("Piper: (chiming in) Oh, don't be dramatic.", s) == (None, "")
        assert s.drop_absent_speaker
        assert s.current_speaker is example_skyrim_npc_character

    def test_openers_and_command_keywords_are_left_alone(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character, reserved=["Vision", "Listen", "OnMyWay", "StayPut"])
        s = sentence_generation_settings(example_skyrim_npc_character)
        for line in ("Listen: it is late.", "Note: bring caps.", "OnMyWay: I'm coming.",
                     "Vision:", "StayPut: fine, I'll wait.", "Ok: sure", "3 caps: that's all"):
            assert p.cut_sentence(line, s) == (None, line), line

    def test_nothing_is_dropped_before_anyone_has_spoken(self, example_skyrim_npc_character):
        p = _parser(example_skyrim_npc_character)
        s = sentence_generation_settings(None)
        assert p.cut_sentence("Piper: hello", s) == (None, "Piper: hello")
