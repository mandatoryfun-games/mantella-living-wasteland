"""On the radio a pilot with no aircraft figures invents them ("topped off", "eighty percent");
the call carries the last gauge reading the call check took."""
from src.incoming_calls import aircraft_on_call


def test_no_reading_means_no_number():
    text = aircraft_on_call(None, 1000.0)
    assert "never give a number" in text


def test_the_last_reading_with_its_age_and_the_spares_caveat():
    text = aircraft_on_call(({"fuel": 15, "hull": 100}, 1000.0), 1000.0 + 600)
    assert "15%" in text and "hull is at 100%" in text and "about 10 minutes ago" in text
    assert "Spare fusion cores" in text and "never a different number" in text


def test_spare_cores_are_given_as_a_number():
    # spare cores were invented without a figure; the hold's spares are part of the reading
    text = aircraft_on_call(({"fuel": 15, "cores": 4, "hull": 90}, 0.0), 0.0)
    assert "15%" in text and "4 spare fusion cores in the hold" in text and "no emergency" in text
    assert "not counted" not in text
    none_left = aircraft_on_call(({"fuel": 15, "cores": 0}, 0.0), 0.0)
    assert "no spare fusion core in the hold" in none_left


def test_a_fresh_reading_says_just_now():
    assert "(just now)" in aircraft_on_call(({"fuel": 40}, 50.0), 60.0)


def test_the_age_alone_does_not_rebuild_the_prompt():
    # the pilot's prompt must not be rebuilt every minute of a call
    from src.incoming_calls import aircraft_on_call_key
    status = ({"fuel": 40, "hull": 90}, 0.0)
    assert aircraft_on_call_key(aircraft_on_call(status, 60.0)) == aircraft_on_call_key(aircraft_on_call(status, 60.0 * 7))
    assert aircraft_on_call_key(aircraft_on_call(status, 60.0)) != aircraft_on_call_key(aircraft_on_call(({"fuel": 30}, 0.0), 60.0))
    assert aircraft_on_call_key(None) is None


def test_no_gauges_while_the_call_still_rings():
    # (second review) the operator answered with the pilot's readings during the ring
    import inspect
    from src.game_manager import GameStateManager
    src = inspect.getsource(GameStateManager)
    block = src.split("on_pilot_call = bool(", 1)[1].split("if on_pilot_call:", 1)[0]
    assert "not self.__radio_ringing" in block
