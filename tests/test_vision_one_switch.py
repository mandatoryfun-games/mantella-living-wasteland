"""Vision switched on in Mantella's settings is enough: the game takes the picture it is asked for.

The game scripts had a switch of their own as well, kept in the save and off in every new game. With it off the picture
was asked for and never taken: every look ended in "No vision capture arrived from the game". The server asks only when
Vision is on in its settings.
"""
import types

import pytest

from tests.papyrus_run import Script


class _Keys:
    """mConsts: every key is its own name."""

    def __getattr__(self, name):
        return name


def _pictures(asked: bool, switch_in_the_game: bool) -> int:
    taken = []
    reply = {"key_vision_capture": True} if asked else {}
    http = types.SimpleNamespace(getstring=lambda handle, key, default: default,
                                 getbool=lambda handle, key, default: reply.get(key, default),
                                 haskey=lambda handle, key: key in reply)
    repository = types.SimpleNamespace(allowvision=switch_in_the_game,
                                       generatemantellavision=lambda: taken.append(True))
    script = Script("MantellaConversation", f4se_http=http, mconsts=_Keys(), repository=repository)
    script.call("ContinueConversation", 1)
    return len(taken)


@pytest.mark.parametrize("switch_in_the_game", [False, True])
def test_a_picture_asked_for_is_taken(switch_in_the_game):
    assert _pictures(asked=True, switch_in_the_game=switch_in_the_game) == 1


@pytest.mark.parametrize("switch_in_the_game", [False, True])
def test_no_picture_is_taken_unasked(switch_in_the_game):
    assert _pictures(asked=False, switch_in_the_game=switch_in_the_game) == 0
