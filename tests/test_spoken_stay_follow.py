"""A model may answer "Alright, staying put" without ever writing [stay]: the player's own spoken
stay/follow order goes to the game. Lines below are realistic player phrasings."""
from src.power_armour_command import Companion, spoken_stay_follow, order_event, STAY, FOLLOW

PIPER = Companion("Piper", "00002F1F", False, False)
DEACON = Companion("Deacon", "00050976", False, False)
REYES = Companion("Pilot Reyes", "FF000123", False, False, is_pilot=True)


def who(text, people):
    return [(p.name, k) for p, k in spoken_stay_follow(text, people)]


def test_orders_to_one():
    assert who("Just stay there", [DEACON]) == [("Deacon", STAY)]
    assert who("Piper, wait here.", [PIPER, DEACON]) == [("Piper", STAY)]
    assert who("Deacon stay put", [PIPER, DEACON]) == [("Deacon", STAY)]
    assert who("Okay Piper, follow me", [PIPER, DEACON]) == [("Piper", FOLLOW)]
    assert who("Alright. Wait here, Deacon.", [PIPER, DEACON]) == [("Deacon", STAY)]


def test_orders_to_everyone():
    assert who("Both of you wait here", [PIPER, DEACON]) == [("Piper", STAY), ("Deacon", STAY)]
    assert who("Guys, come with me", [PIPER, DEACON, REYES]) == [("Piper", FOLLOW), ("Deacon", FOLLOW)]


def test_no_name_with_two_is_nobody():
    assert who("Wait here", [PIPER, DEACON]) == []


def test_not_orders():
    for said in ("We'll stay here tonight.",
                 "Better stay in the settlement, Piper",
                 "We'll wait till this stands up again",
                 "Waiting for Piper to put on her armor.",
                 "Don't wait here", "I'll stay here", "Are you going to follow me?",
                 "Hold on a second"):
        assert who(said, [PIPER, DEACON]) == [], said
        assert who(said, [DEACON]) == [], said


def test_the_pilot_is_never_told():
    # her "follow me" is a flight order (orbit); this never touches her
    assert who("Reyes, follow me", [REYES]) == []
    assert who("Wait here", [REYES]) == []


def test_the_event_says_it_has_gone():
    assert "order has gone to the game" in order_event("Deacon", STAY)
    assert "Do not write [follow]" in order_event("Piper", FOLLOW)
