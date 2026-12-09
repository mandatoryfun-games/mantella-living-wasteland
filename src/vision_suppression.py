"""Decide whether a screenshot is worth taking at all.

A capture is only useful when it shows the world. Workshop mode was already
handled - the green build overlay corrupts the frame - but menus were not, and a
Pip-Boy, container, terminal or pause screen fills the capture completely. The
vision model then describes the interface as though it were the scene, which
reads as the NPC hallucinating.

Kept apart from game_manager so the rule is testable on its own and there is one
place to add the next exclusion.
"""
from src.http.communication_constants import communication_constants as comm_consts


def should_suppress_vision(custom_context_values: dict | None,
                           activity_running: bool) -> bool:
    """True when the current frame would not show the world.

    Suppression deliberately does NOT clear a pending "look at this" - the
    request survives until the view is worth capturing.
    """
    values = custom_context_values or {}
    if activity_running:
        # An add-on activity: the screenshot is a first-person view of an animation the LLM already
        # has a written description of, and a slow vision call loses the line
        # outright - the sentence queue gives up at 30s, calls have taken 57.
        return True
    if values.get(comm_consts.KEY_CONTEXT_IS_IN_WORKSHOP_MODE, False):
        return True
    if values.get(comm_consts.KEY_CONTEXT_IS_IN_MENU, False):
        return True
    return False
