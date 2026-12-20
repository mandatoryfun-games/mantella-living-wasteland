"""A follower hears the player from further off: 15 m, seen or not.

Anyone else hears the player within 10 m when seen, or 3 m when not (the VR plugin decides it). A companion trails
behind: in game Codsworth was 13 to 20 m back, out of sight, and "We need to go hunt for wood, Codsworth" - and
eight more lines in the same conversation - reached nobody. The plugin lists everyone up to 15 m with their
distance, so a follower within it is taken as hearing.
"""
from tests.test_open_mic_start import World, picture

CODSWORTH, SETTLER = "0001CA7D", "FF002602"


def someone(ref, name, distance, follower, dead=False):
    """As the plugin sends them: behind the player, out of sight, so it says they do not hear."""
    return {"ref": ref, "name": name, "distance": distance, "degrees": 160.0, "in_cone": False, "hears": False,
            "follower": follower, "in_convo": False, "dead": dead, "speaker": True}


def called_over(w, *people):
    w.hold(picture(*people, look=None))
    w.say("Codsworth, we need to go hunt for wood")
    return w.link.take_order()


class TestAFollowerBehindThePlayer:

    def test_hears_at_14_metres(self):
        order = called_over(World(), someone(CODSWORTH, "Codsworth", 14.0, follower=True))
        assert order == {"ref": CODSWORTH, "said": "Codsworth, we need to go hunt for wood"}

    def test_is_in_earshot(self):
        w = World()
        w.hold(picture(someone(CODSWORTH, "Codsworth", 14.9, follower=True)))
        assert w.link.names_in_earshot() == ["Codsworth"]


class TestNotHeard:

    def test_anyone_else_at_14_metres(self):
        assert called_over(World(), someone(SETTLER, "Codsworth", 14.0, follower=False)) is None

    def test_a_follower_further_than_15_metres(self):
        assert called_over(World(), someone(CODSWORTH, "Codsworth", 15.5, follower=True)) is None

    def test_a_dead_follower(self):
        assert called_over(World(), someone(CODSWORTH, "Codsworth", 5.0, follower=True, dead=True)) is None
