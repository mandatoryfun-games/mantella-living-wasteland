"""When one NPC asks another a question, the other should answer.

Multi-NPC conversations are turn-based: after the NPCs speak, the system
waits for the player, because the player is a participant. That is right
most of the time and wrong in one specific case - one NPC turns to another and
asks them something, and nothing happens until the player speaks.

Radiant conversations already self-drive; this gives multi-NPC conversations
the same behaviour, but ONLY when the last line actually addressed another
NPC. A line aimed at the player still waits for the player, so the floor is
not taken away.

The hard part is the same one the radio dial had: being ADDRESSED is not the
same as being MENTIONED. "What do you reckon, Travis?" is a question to him.
"I saw Travis yesterday" is not.
"""
import pytest

from src.conversation.npc_address import (MAX_CONSECUTIVE_NPC_TURNS,
                                          addressed_npc)

CAST = ["Piper", "Travis Miles", "Nat"]


def who(line, speaker="Piper", names=None):
    return addressed_npc(line, speaker, names if names is not None else CAST)


class TestBeingAsked:

    @pytest.mark.parametrize("line", [
        "What do you reckon, Travis?",
        "Travis, what do you think?",
        "So how about it, Travis?",
        "Travis? You listening?",
        "Come on, Travis!",
        "Hey Travis, got a second?",
        "What do you reckon, Travis Miles?",
    ])
    def test_a_vocative_counts(self, line):
        assert who(line) == "Travis Miles"

    def test_the_line_from_the_game(self):
        # A line captured from the game; the addressed NPC sat silent
        # until the player spoke. Note it is a STATEMENT, not
        # a question - requiring a question mark would miss it.
        assert who("Travis, you should play it on the show sometime.") == "Travis Miles"

    def test_the_full_name_or_the_first_name_both_work(self):
        assert who("Any thoughts, Travis Miles?") == "Travis Miles"
        assert who("Any thoughts, Travis?") == "Travis Miles"


class TestBeingMentioned:

    @pytest.mark.parametrize("line", [
        "I saw Travis yesterday and he looked rough.",
        "Travis runs the radio station these days.",
        "Somebody should tell Travis about it.",
        "That story about Travis was the best thing I ever printed.",
        "Travis Miles has been on the air all week.",
    ])
    def test_a_mention_does_not_count(self, line):
        assert who(line) is None

    def test_nobody_named_is_nobody(self):
        assert who("Well, that went about as well as expected.") is None


class TestItNeverLoopsOnItself:

    def test_the_speaker_addressing_themselves_does_not_count(self):
        assert who("Come on, Piper, think.", speaker="Piper") is None

    def test_somebody_outside_the_conversation_does_not_count(self):
        assert who("What do you reckon, Hancock?") is None

    def test_the_player_does_not_count(self):
        # Talking to the player is the normal case - it must still wait.
        assert who("What do you reckon, Blue?", names=CAST) is None
        assert who("What now, Sebastian?", names=CAST) is None


class TestSafety:

    @pytest.mark.parametrize("line", ["", "   ", None, "?", ",", "..."])
    def test_junk_is_safe(self, line):
        assert who(line) is None

    def test_no_cast_is_safe(self):
        assert addressed_npc("What do you reckon, Travis?", "Piper", []) is None
        assert addressed_npc("What do you reckon, Travis?", "Piper", None) is None

    def test_a_name_with_regex_characters_is_safe(self):
        assert addressed_npc("Well, X6-88?", "Piper", ["X6-88"]) == "X6-88"

    def test_case_does_not_matter(self):
        assert who("what do you reckon, travis?") == "Travis Miles"


class TestTheTurnCap:
    """They must not be able to lock the player out of their own
    conversation."""

    def test_there_is_a_cap(self):
        assert 1 <= MAX_CONSECUTIVE_NPC_TURNS <= 4

    def test_the_cap_is_small_enough_to_stay_responsive(self):
        # More than a couple of turns and the player is watching a play.
        assert MAX_CONSECUTIVE_NPC_TURNS <= 3


class TestTheFollowUpPromptIsSafe:
    """The auto-continue must not be able to end the player's conversation.

    It was injecting radiant_continue_prompt - "Continue the conversation,
    or call the EndConversation action if the conversation has naturally
    concluded." In a radiant conversation that is correct; in the player's
    conversation it means an NPC turning to another NPC can hang up on the
    player.
    """

    def test_the_prompt_does_not_invite_ending_the_conversation(self):
        from src.conversation.npc_address import follow_up_prompt
        text = follow_up_prompt("Travis Miles").lower()
        assert "endconversation" not in text.replace(" ", "")
        assert "conclude" not in text

    def test_it_names_who_should_answer(self):
        from src.conversation.npc_address import follow_up_prompt
        assert "Travis Miles" in follow_up_prompt("Travis Miles")

    def test_it_asks_for_a_reply(self):
        from src.conversation.npc_address import follow_up_prompt
        assert "reply" in follow_up_prompt("Cait").lower() or                "answer" in follow_up_prompt("Cait").lower()

    def test_it_is_safe_without_a_name(self):
        from src.conversation.npc_address import follow_up_prompt
        assert follow_up_prompt("").strip()
        assert follow_up_prompt(None).strip()

    def test_the_conversation_uses_it(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation)
        assert "follow_up_prompt" in source
        # and no longer reaches for the radiant one
        idx = source.index("directive.get(\"then\")") if "directive.get(\"then\")" in source else 0
        assert "radiant_continue_prompt" not in source.split("__npc_should_answer_npc")[0][idx:]
