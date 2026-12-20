"""Tool calling shows an action's `description`, never its `prompt`.

Every restriction written into `prompt` is invisible at the moment the model
decides whether to call the action."""
import json
from pathlib import Path


def _action(name):
    return json.loads(Path(f"data/actions/{name}.json").read_text(encoding="utf-8"))


class TestVisionDescriptionStillGuarded:
    """Fixed earlier for the same reason - guard against regression."""

    def test_vision_description_limits_when_it_fires(self):
        d = _action("vision")["description"].lower()
        assert "only" in d or "explicit" in d
