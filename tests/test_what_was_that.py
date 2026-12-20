""""What was that?" said with the eyes on someone starts a conversation with them.

In game, looking at a Minuteman after a noise, the player asked "What was that?" and then "Hey, what was that?": the
model asked whether it was meant for him said no both times, and nobody answered. A short question about what just
happened around the player is put to whoever they look at; the model is not asked.
"""
import pytest

from src.said_to_them import SaidToThem, about_what_just_happened


def _never_asked(question):
    raise AssertionError("the model was asked")


class TestAQuestionAboutWhatJustHappened:

    @pytest.mark.parametrize("line", ["What was that?", "Hey, what was that?", "Did you hear that?",
                                      "What's going on?", "What happened?", "Whoa, did you see that?"])
    def test_is_said_to_the_one_looked_at_without_asking(self, line):
        assert about_what_just_happened(line)
        assert SaidToThem(_never_asked)(line, "Minuteman") is True

    @pytest.mark.parametrize("line", ["What was that mod called again", "I wonder what happened to my save files",
                                      "What was that guy's name in the other game, the one with the dragons?"])
    def test_a_longer_line_is_still_asked(self, line):
        assert not about_what_just_happened(line)

    def test_inside_a_running_talk_it_is_still_asked(self):
        asked = []
        SaidToThem(lambda q: (asked.append(q), "no")[1])("What was that?", "Minuteman", talking_with=["Piper"])
        assert asked, "a bystander is brought into a running talk only on the model's yes"
