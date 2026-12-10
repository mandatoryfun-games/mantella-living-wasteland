"""The player aboard the vertibird: the game's word, held only while the aircraft is in the air.

Nobody steps out of a flying aircraft, so a false reading up there (a worldspace jump re-seats the player) is no
landing: the flight goes on. On the ground the game's word stands at once - held for three requests after the player
got out, as before, the pilot was still told the player sat aboard.
"""
from src.flight_events import AboardWhileUp


class TestInTheAir:

    def test_a_false_reading_up_there_is_no_landing(self):
        aboard = AboardWhileUp()
        assert aboard.update(True, aircraft_up=True)
        assert aboard.update(False, aircraft_up=True)
        assert aboard.update(False, aircraft_up=True)

    def test_never_aboard_without_boarding(self):
        aboard = AboardWhileUp()
        for _ in range(5):
            assert not aboard.update(False, aircraft_up=True)      # an aircraft summoned to the player flies empty


class TestOnTheGround:

    def test_out_is_out_at_once(self):
        aboard = AboardWhileUp()
        aboard.update(True, aircraft_up=True)
        aboard.update(True, aircraft_up=False)                     # landed, still seated
        assert not aboard.update(False, aircraft_up=False)         # stood up

    def test_seated_on_the_pad_is_aboard(self):
        assert AboardWhileUp().update(True, aircraft_up=False)

    def test_boarding_again_after_getting_out(self):
        aboard = AboardWhileUp()
        aboard.update(True, aircraft_up=False)
        aboard.update(False, aircraft_up=False)
        assert aboard.update(True, aircraft_up=False)
