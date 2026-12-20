"""A screenshot is only worth taking when it shows the world.

Workshop mode was already suppressed (the green build overlay corrupts the
frame). Menus are the same problem and were not: the Pip-Boy, a container, a
terminal or a pause screen fills the capture, and the vision model describes the
interface as if it were the scene.
"""
from src.http.communication_constants import communication_constants as comm_consts
from src.vision_suppression import should_suppress_vision


class TestShouldSuppressVision:
    def test_clear_view_is_not_suppressed(self):
        assert should_suppress_vision({}, activity_running=False) is False

    def test_workshop_mode_is_suppressed(self):
        values = {comm_consts.KEY_CONTEXT_IS_IN_WORKSHOP_MODE: True}
        assert should_suppress_vision(values, activity_running=False) is True

    def test_menu_is_suppressed(self):
        values = {comm_consts.KEY_CONTEXT_IS_IN_MENU: True}
        assert should_suppress_vision(values, activity_running=False) is True

    def test_scene_is_suppressed(self):
        assert should_suppress_vision({}, activity_running=True) is True

    def test_missing_values_are_survivable(self):
        assert should_suppress_vision(None, activity_running=False) is False

    def test_falsey_flags_do_not_suppress(self):
        values = {comm_consts.KEY_CONTEXT_IS_IN_MENU: False,
                  comm_consts.KEY_CONTEXT_IS_IN_WORKSHOP_MODE: False}
        assert should_suppress_vision(values, activity_running=False) is False
