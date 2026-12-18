""""The player handed Settler: Combat Armor Helmet, ... and 1 more." next to the game's
stock trade-menu lines read as a trade. It is the player going through a pack."""
from src.handover_events import plain_words


class TestTheHandoverInPlainWords:

    def test_handed_and_taken_from_one_settler_is_one_notice(self):
        out = plain_words(["The player handed Settler: Combat Armor Helmet, Combat Armor Chest Piece and 1 more.",
                           "The player took from Settler: .45 Round.",
                           "Cait used Beer."])
        assert out == ["The player gave the settler Combat Armor Helmet, Combat Armor Chest Piece and 1 more "
                       "and took .45 Round from their pack. "
                       "Gear changing hands, not a trade and not theft: nothing was bought, sold or stolen.",
                       "Cait used Beer."]
        assert not any("trade" in e and "not a trade" not in e for e in out)

    def test_a_named_companion_keeps_her_name(self):
        out = plain_words(["The player handed Cait: Beer."])
        assert out == ["The player gave Cait Beer. "
                       "Gear changing hands, not a trade and not theft: nothing was bought, sold or stolen."]

    def test_two_hand_overs_to_one_companion_both_count(self):
        """(review) bundled 1.5 s apart, two notices of one kind for one NPC overwrote each other."""
        out = plain_words(["The player handed Cait: Beer.", "The player handed Cait: Stimpak x2."])
        assert out == ["The player gave Cait Beer, Stimpak x2. "
                       "Gear changing hands, not a trade and not theft: nothing was bought, sold or stolen."]

    def test_a_gift_never_reads_as_going_through_their_things(self):
        """A companion given something must not think her pack is being raided: the old wording said
        the player 'went through' her pack."""
        out = plain_words(["The player handed Heather: Bourbon."])
        assert "went through" not in out[0] and "raid" not in out[0].lower()
        assert out[0].startswith("The player gave Heather Bourbon.")
        took = plain_words(["The player took from Heather: Beer."])
        assert took[0].startswith("The player took Beer from Heather's pack.")

    def test_other_events_pass_untouched(self):
        events = ["Cait has entered combat with Raider.", "mantella_radio_on", 7]
        assert plain_words(events) == events
        assert plain_words([]) == [] and plain_words(None) == []

    def test_a_settler_is_never_called_a_companion(self):
        """A settler handed a Tato was told it was "gear shared between companions"."""
        out = plain_words(["The player handed Settler: Tato."])
        assert out[0].startswith("The player gave the settler Tato.")
        assert "companion" not in out[0].lower()
