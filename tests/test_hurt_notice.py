"""Companions notice the player is hurt - once per real drop.
A player a little below full health must not hear about bleeding over and over."""
import inspect

from src.hurt_notice import HurtNotice


class T:
    pass


def test_a_scratch_says_nothing():
    h, t = HurtNotice(), T()
    for v in (1.0, 0.99, 0.9, 0.8, 0.6, 0.51):
        assert h.observe(v, t) == ""


def test_one_line_per_drop_not_per_turn():
    h, t = HurtNotice(), T()
    assert "taken a beating" in h.observe(0.45, t)
    for v in (0.44, 0.40, 0.49, 0.3):
        assert h.observe(v, t) == ""                 # still hurt: said already
    assert "badly hurt" in h.observe(0.2, t)
    assert h.observe(0.1, t) == ""
    assert h.observe(0.6, t) == ""                  # partly healed: not re-armed yet
    assert h.observe(0.4, t) == ""


def test_healing_rearms():
    h, t = HurtNotice(), T()
    h.observe(0.4, t)
    assert h.observe(0.8, t) == ""                  # healed
    assert "taken a beating" in h.observe(0.45, t)  # a new drop counts


def test_a_new_conversation_with_the_player_already_hurt_hears_it_once():
    h = HurtNotice()
    h.observe(0.3, T())
    t2 = T()
    assert "taken a beating" in h.observe(0.3, t2)
    assert h.observe(0.3, t2) == ""


def test_no_numbers_and_bad_values_ignored():
    h, t = HurtNotice(), T()
    line = h.observe(0.45, t)
    assert "%" not in line and "0.45" not in line
    assert HurtNotice().observe(None, t) == "" and HurtNotice().observe("x", t) == ""


def test_wired_outside_radio_calls_and_radiants():
    from src import game_manager
    src = inspect.getsource(game_manager)
    assert "self.__hurt_notice.observe(" in src
    assert "contains_player_character()" in src.split("self.__hurt_notice.observe(")[0][-600:]
