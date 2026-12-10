"""Unprompted turns: a reason or nothing - no stream of unasked lines, no
narration of every combat notice, and "the player" never taken for the
player's name."""
from src.conversation.conversation import name_the_player
from src.event_priority import worth_an_unprompted_line
from src.output_manager import is_no_line


class TestReasonsToSpeakUnasked:

    def test_a_death_or_a_change_of_cast_or_place_is_a_reason(self):
        for e in ("The player killed Galactron Defender.",
                  "MacCready has joined the conversation.",
                  "Pilot Kessler has left the conversation.",
                  "The location is now RobCo Battlezone.",
                  "The vertibird has landed at its destination."):
            assert worth_an_unprompted_line(e), e

    def test_combat_progress_chores_and_chatter_are_not(self):
        for e in ("The player is fighting Galactron Defender.",
                  "Cait is no longer in combat.",
                  "MacCready is retrieving Galactron Sentinel at the player's request",
                  "The player is now in combat!",
                  'Background chatter you can hear from other people nearby - Cait said: "Pile of junk!"',
                  "The conversation now takes place in the late evening."):
            assert not worth_an_unprompted_line(e), e


class TestThePlayerHasAName:

    def test_events_and_possessives(self):
        assert name_the_player("The player killed Protectron.", "Sebastian") == "Sebastian killed Protectron."
        assert name_the_player("Cait is retrieving EyeBot at the player's request", "Sebastian") == \
            "Cait is retrieving EyeBot at Sebastian's request"
        assert name_the_player('The player said: "Look alive."', "Sebastian") == 'Sebastian said: "Look alive."'

    def test_unknown_name_changes_nothing(self):
        assert name_the_player("The player killed Protectron.", None) == "The player killed Protectron."

    def test_other_words_survive(self):
        assert name_the_player("The players' lounge is closed.", "Sebastian") == "The players' lounge is closed."


class TestNothingToSay:

    def test_an_ellipsis_is_no_line(self):
        for t in ("...", " ... ", "\u2026", "(...)", "", "  ", "*...*"):
            assert is_no_line(t), repr(t)

    def test_words_are_a_line(self):
        assert not is_no_line("...fine.")
        assert not is_no_line("Aye.")



class TestALineWithNoWords:
    """Never voiced: dropped, or - when an action rides on it - kept with no words, so the action goes on.
    (The end-of-stream flush is covered through the real pipeline in test_reply_behaviour.TestNothingToSay.)"""

    def test_speech_is_never_touched(self, example_skyrim_npc_character):
        from src.output_manager import drop_no_line
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = SentenceContent(example_skyrim_npc_character, "Aye.", SentenceTypeEnum.SPEECH)
        assert drop_no_line(s, "Cait") is s
        assert drop_no_line(None, "Cait") is None

    def test_dots_alone_are_dropped(self, example_skyrim_npc_character):
        from src.output_manager import drop_no_line
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = SentenceContent(example_skyrim_npc_character, "...", SentenceTypeEnum.SPEECH)
        assert drop_no_line(s, "Cait") is None

    def test_dots_with_an_action_keep_the_action_and_no_words(self, example_skyrim_npc_character):
        from src.output_manager import drop_no_line
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        s = SentenceContent(example_skyrim_npc_character, "...", SentenceTypeEnum.SPEECH)
        s.actions = [{"identifier": "mantella_end_conversation"}]
        kept = drop_no_line(s, "Cait")
        assert kept is s and kept.text == "" and kept.actions
