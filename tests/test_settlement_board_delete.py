"""Delete on the Settlement Board asks for a second press. Picking an entry is reported to the server as its own
event, and it can be handled after the first press: when the pick cleared every first press, the second press only
asked again and the entry was never deleted."""
from src.ui.settlement_board import armed_after_pick


def test_the_pick_of_the_entry_already_asked_about_keeps_the_question():
    assert armed_after_pick("Piper #3", "Piper #3") == "Piper #3"


def test_another_entry_picked_clears_it():
    assert armed_after_pick("Wilma #1", "Piper #3") == ""


def test_nothing_asked_stays_nothing():
    assert armed_after_pick("Piper #3", "") == ""
