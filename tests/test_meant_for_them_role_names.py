"""Someone known only by what they are is asked about as a person: "a settler", not "Settler".

Generic people carry no name of their own: the game calls them "Settler", "Mercenary", "Raider". Put into the
question as a name ("they turned to look straight at Settler"), the model said no to "What's your name?" and
"I said hello" said to a settler's face, three times out of three; asked about "a settler" it said yes to both,
and still refused every recorded line that was not for the one looked at.
"""
import pytest

from src.said_to_them import question


class TestSomeoneKnownByWhatTheyAre:

    @pytest.mark.parametrize("name, person", [("Settler", "a settler"), ("Mercenary", "a mercenary"),
                                              ("Raider", "a raider"), ("Provisioner", "a provisioner")])
    def test_is_asked_about_as_a_person(self, name, person):
        asked = question("What's your name?", name, ["Codsworth"])
        assert f"look straight at {person}" in asked
        assert f"said TO {person}" in asked
        assert name not in asked

    def test_also_with_nothing_running(self):
        asked = question("Hello, what's your name?", "Settler")
        assert "looking at a settler" in asked and "Settler" not in asked


class TestSomeoneWithANameOfTheirOwn:

    @pytest.mark.parametrize("name", ["Bob", "Mary Hale", "Constance Lockett", "Codsworth"])
    def test_is_asked_about_by_name(self, name):
        asked = question("What's your name?", name, ["Piper"])
        assert f"look straight at {name}" in asked
