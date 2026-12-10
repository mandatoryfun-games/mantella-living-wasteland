"""The game's accumulated event array is not news twice.

The game re-sends its WHOLE in-game event array on every context poll and
clears it only when the player speaks. Between two player lines the same
"The player stood up from a(n) Chair." came back on every poll, and every
unprompted NPC turn saw it again - the characters would not stop remarking
on the chair. Only what the array has grown by
since it was last handed to the model counts.
"""


def _events(ctx):
    return [e for e in ctx.get_context_ingame_events() if "Chair" in e or "Bed" in e]


class TestOnlyGrowthIsNew:

    def test_the_same_array_on_the_next_poll_adds_nothing(self, default_context):
        arr = ["The player stood up from a(n) Chair."]
        default_context.update_context(None, None, list(arr), None, None, {}, None, None)
        default_context.clear_context_ingame_events()          # handed to the model
        default_context.update_context(None, None, list(arr), None, None, {}, None, None)
        assert _events(default_context) == []

    def test_growth_is_delivered_once(self, default_context):
        arr = ["The player stood up from a(n) Chair."]
        default_context.update_context(None, None, list(arr), None, None, {}, None, None)
        default_context.clear_context_ingame_events()
        arr = arr + ["The player rested on / used a(n) Bed."]
        default_context.update_context(None, None, list(arr), None, None, {}, None, None)
        default_context.update_context(None, None, list(arr), None, None, {}, None, None)
        assert _events(default_context) == ["The player rested on / used a(n) Bed."]

    def test_a_cleared_array_starts_over(self, default_context):
        # The player spoke: the game cleared its array and starts a new one.
        default_context.update_context(None, None, ["The player stood up from a(n) Chair."], None, None, {}, None, None)
        default_context.clear_context_ingame_events()
        default_context.update_context(None, None, ["The player rested on / used a(n) Bed."], None, None, {}, None, None)
        assert _events(default_context) == ["The player rested on / used a(n) Bed."]

    def test_an_identical_event_twice_in_one_poll_is_one_event(self, default_context):
        default_context.update_context(
            None, None, ["The player stood up from a(n) Chair.", "The player stood up from a(n) Chair."],
            None, None, {}, None, None)
        assert _events(default_context) == ["The player stood up from a(n) Chair."]

    def test_before_anything_was_delivered_everything_is_new(self, default_context):
        default_context.update_context(None, None, ["The player stood up from a(n) Chair."], None, None, {}, None, None)
        assert _events(default_context) == ["The player stood up from a(n) Chair."]
