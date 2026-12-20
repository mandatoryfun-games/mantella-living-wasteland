"""A crouch whose end the game never reported is over all the same.

The end of a crouch comes from an animation event, and putting on power armour replaces the player's animations: the
event no longer arrives. The crouch stayed open, and every NPC whispered for the rest of the session - and again in a
later one, once its clock had passed the old crouch's start. The scripts themselves are run here (papyrus_run.py).
"""
import types

import pytest

from tests.papyrus_run import Script


class Game:
    """The player, the clock, and which animation events still reach the script."""

    def __init__(self):
        self.now, self.sneaking, self.heard = 1000.0, False, set()
        player = types.SimpleNamespace(issneaking=lambda: self.sneaking)
        engine = dict(utility=types.SimpleNamespace(getcurrentrealtime=lambda: self.now),
                      game=types.SimpleNamespace(getplayer=lambda: player), playerref=player)
        self.repository = Script("MantellaRepository", **engine)
        r = self.repository
        r.playercrouchopen, r.playersneakstartedat, r.playersneakseenat = False, 0.0, 0.0
        r.playerlastcrouchseconds, r.sneak_hold_seconds, r.sneak_meant_seconds = 0.0, 10.0, 5.0
        self.listener = Script("MantellaListenerScript", repository=r,
                               registerforanimationevent=lambda who, event: self.heard.add(event.lower()),
                               unregisterforanimationevent=lambda who, event: self.heard.discard(event.lower()),
                               **engine)
        self.heard = {"sneakstateenter", "sneakstateexit"}

    def crouch(self):
        self.sneaking = True
        self.listener.call("OnEnterSneaking")
        if "sneakstateenter" in self.heard:
            self.listener.call("OnAnimationEvent", None, "sneakStateEnter")

    def stand(self):
        self.sneaking = False
        if "sneakstateexit" in self.heard:
            self.listener.call("OnAnimationEvent", None, "sneakStateExit")

    def into_power_armour(self):
        """The player's animations are replaced: what was listened for is gone, and a crouch ends unreported."""
        self.heard.clear()
        self.sneaking = False

    def whispered(self):
        return self.repository.call("CrouchStateLine") == "The player is sneaking"


@pytest.fixture
def game():
    return Game()


class TestACrouchAsBefore:

    def test_one_that_lasts_is_sneaking(self, game):
        game.crouch()
        game.now += 6
        assert game.whispered()

    def test_a_quick_dip_is_not(self, game):
        game.crouch()
        game.now += 1
        game.stand()
        assert not game.whispered()

    def test_it_holds_a_while_after_standing_to_look_at_someone(self, game):
        game.crouch()
        game.now += 20
        game.stand()
        game.now += 5
        assert game.whispered()
        game.now += 10
        assert not game.whispered()


class TestAnEndNobodyReported:

    def test_power_armour_put_on_while_crouched(self, game):
        game.crouch()
        game.into_power_armour()
        game.now += 540
        assert not game.whispered()

    def test_a_dip_in_power_armour_later_does_not_bring_the_old_crouch_back(self, game):
        game.crouch()
        game.into_power_armour()
        game.now += 540
        game.crouch()
        game.now += 1
        assert not game.whispered()

    def test_a_crouch_in_power_armour_is_whispered_and_its_end_is_heard(self, game):
        game.into_power_armour()
        game.crouch()
        game.now += 20
        assert game.whispered()
        game.stand()
        game.now += 5
        assert game.whispered()         # held, as without the armour: the end was reported
        game.now += 10
        assert not game.whispered()

    def test_the_full_state_line_goes_by_the_same_rule(self, game):
        game.crouch()
        game.into_power_armour()
        game.now += 540
        r = game.repository
        seen = r.call("PlayerCrouched")
        assert seen is False and r.playercrouchopen is False


class TestASaveWithAnOpenCrouch:

    def test_is_forgotten_at_the_load(self, game):
        """The clock starts again at each launch, so the old start lies ahead of it."""
        game.repository.playercrouchopen = True
        game.repository.playersneakstartedat = game.repository.playersneakseenat = 3996.7
        game.now = 30.0
        game.repository.call("ForgetCrouch")
        game.sneaking = True
        game.now = 4100.0
        assert not game.whispered()
