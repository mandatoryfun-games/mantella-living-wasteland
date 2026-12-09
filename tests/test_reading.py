"""Reading aloud: what the player says to turn the page or stop."""
import pytest


class TestTheRequestAsTheFirstWord:
    """"Continue, please" looked like someone addressed by name ("Piper, ...") and lost its only word."""

    @pytest.mark.parametrize("line", ["Continue, please.", "More, please.", "Piper, continue.", "Go on, Piper."])
    def test_the_next_page(self, line):
        from src.reading import wants_next_page
        assert wants_next_page(line), line

    def test_a_name_alone_is_not_a_request(self):
        from src.reading import wants_next_page
        assert not wants_next_page("Piper, please.")
