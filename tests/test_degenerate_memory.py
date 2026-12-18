"""Degenerate model output (token salad) must never be saved as a memory."""
from src.remember.degenerate import looks_degenerate

SALAD = (r"===); << alm (& (\"Temperature\\\\Another }  \\\\ money)/  Lauren\\ ngôi\\\\ Airlines Art Buzz "
         r"[(setting privateunk HE\\fv\\ upto03 Street*/ \"No country\\\ andactively\\{:not\\\\ Interface\"N"
         r"\\ologists\\\\\(\\\\_item purse\\\\\\\\17)_\\\\'} gusta\\\`. snowy here ( SECOND-work\\195av*vour Franz")
LINE_SALAD = "Curie: 377\\\\\\\\)+ ignorance\\\\\\\\ISH\\\\\\\\Bachelorb Ig\\b Hill."
PROSE = ("I was a member of the Railroad, working to help synths escape and find safety. Through my "
         "experiences with the player, I've come to care about the people of the Commonwealth and want to "
         "help them. I've been working with the player and other companions like Sebastian, Piper, and "
         "MacCready to help settlements and deal with raiders.")


def test_the_arc_salad_is_caught():
    assert looks_degenerate(SALAD)


def test_a_salad_line_is_caught():
    assert looks_degenerate(LINE_SALAD)


def test_real_prose_passes():
    assert not looks_degenerate(PROSE)
    assert not looks_degenerate("[Day 627, 11 in the morning] Cait and I talked about the rain at the bar.")


def test_short_and_empty_texts_pass():
    assert not looks_degenerate("")
    assert not looks_degenerate("Aye.")
    assert not looks_degenerate("Voilà, mon ami.")       # a little French is not six scripts


def test_a_list_of_names_is_not_salad():
    # low on stopwords but plainly language - under the word threshold
    assert not looks_degenerate("Sanctuary, Red Rocket, Abernathy Farm, Tenpines Bluff, Starlight Drive-In.")
