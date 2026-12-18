"""Changing out of a whole outfit leaves the skin on.

The "everything" order took off whatever the game reported worn in each slot from hair to eyes. A slot with no clothes in it reports the actor's skin - a nameless armour - and taking that off
brought back the plain body without the actor's body shape; clothes put on later did not fit it. Taking clothes off
by hand never touched the skin and kept the shape. The script's own rule is run here (papyrus_run.py).
"""
import types

from tests.papyrus_run import Script


def _armour(name):
    return types.SimpleNamespace(getname=lambda: name)


def _rule():
    contains = lambda text, part: part.lower() in text.lower()
    return Script("MantellaConversation", sup_f4sevr=types.SimpleNamespace(stringcontains=contains))


class TestWhatEverythingTakesOff:

    def test_clothes_and_armour_come_off(self):
        rule = _rule()
        for name in ("Vault-Tec Lab Coat", "Laundered Cream Dress", "Combat Armor Chest Piece", "Hat"):
            assert rule.call("TakesOffWithEverything", _armour(name)), name

    def test_the_skin_stays_on(self):
        assert not _rule().call("TakesOffWithEverything", _armour(""))

    def test_the_pip_boy_stays_on(self):
        assert not _rule().call("TakesOffWithEverything", _armour("Pip-Boy"))

    def test_an_empty_slot_is_nothing_to_take_off(self):
        assert not _rule().call("TakesOffWithEverything", None)
