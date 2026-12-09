"""A model may claim a power-armour move ("I'm in! Happy now?") without writing its tag, so no order
reaches the game. The player's own words are now the order; real phrasings are replayed here."""
from src.power_armour_command import Companion, spoken_move, order_event, ENTER, EXIT

PIPER = Companion("Piper", "00002F1F", sealed_in=False, frame_near=True)
DEACON = Companion("Deacon", "00045AC9", sealed_in=False, frame_near=True)


def who(text, people):
    return [(p.name, k) for p, k in spoken_move(text, people)]


class TestRealPhrasings:

    def test_named_enter(self):
        for said in ("Piper, get in the power alma.",
                     "Alright Piper, get in the power armor",
                     "Piper, get into the power armour", "Piper, suit up"):
            assert who(said, [PIPER, DEACON]) == [("Piper", ENTER)], said

    def test_unnamed_with_two_who_could_is_nobody(self):
        # two companions could: whose turn it is is not ours to guess
        assert who("Get in the power armor.", [PIPER, DEACON]) == []

    def test_unnamed_with_one_who_could(self):
        sealed_deacon = Companion("Deacon", "00045AC9", sealed_in=True, frame_near=False)
        assert who("Get in the power armor.", [PIPER, sealed_deacon]) == [("Piper", ENTER)]
        assert who("I said get in the power arm.", [PIPER]) == [("Piper", ENTER)]

    def test_exit(self):
        sealed = Companion("Piper", "00002F1F", sealed_in=True, frame_near=False)
        assert who("Alright Piper, get out of your power armor.", [sealed, DEACON]) == [("Piper", EXIT)]
        assert who("Get out of the power armour", [sealed, DEACON]) == [("Piper", EXIT)]

    def test_not_an_order(self):
        for said in ("Who wants to get in the power armor this time?",       # a question
                     "Don't get in the power armour", "You're not in it.", "Waiting for Piper to put on her armor.",
                     "Put on the Brotherhood of Steel Armor"):
            assert who(said, [PIPER, DEACON]) == [], said

    def test_no_free_frame_or_already_in_is_no_order(self):
        far = Companion("Piper", "00002F1F", sealed_in=False, frame_near=False)
        assert who("Piper, get in the power armour", [far]) == []
        inside = Companion("Piper", "00002F1F", sealed_in=True, frame_near=False)
        assert who("Piper, get in the power armour", [inside]) == []

    def test_the_event_says_it_has_gone(self):
        assert "order has gone to the game" in order_event("Piper", ENTER)
        assert "Do not write [exit power armour]" in order_event("Piper", EXIT)

    def test_the_enter_event_says_she_is_not_in_yet(self):
        # the order only starts the walk to the frame; "I'm in" before she is there was the complaint
        event = order_event("Piper", ENTER)
        assert "walking over" in event and "not in it yet" in event
        assert "is climbing into" not in event
