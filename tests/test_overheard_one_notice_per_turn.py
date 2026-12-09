"""Overheard chatter is ONE background notice per player turn, not one per poll.

The subtitle capture is handed to the server on every context poll, and the
game polls several times between two player lines. Each batch used to be
framed as its own event, so one prompt carried three "Background chatter..."
notices, each taking one of the five event slots.
"""
import inspect

from src.conversation.context import Context
from src.subtitle_feed import frame_overheard


def _context():
    ctx = Context.__new__(Context)
    ctx._Context__ingame_events = []
    ctx._Context__overheard_lines = []
    ctx._Context__ingame_events_cache = None
    return ctx


def _notices(ctx):
    return [e for e in ctx._Context__ingame_events if e.startswith("Background chatter")]


class TestMerging:

    def test_three_polls_make_one_notice_with_every_line(self):
        ctx = _context()
        Context.add_overheard(ctx, ['Cait said: "What is it?"'])
        Context.add_overheard(ctx, ['Nick Valentine said: "If synths were meant to fly..."'])
        Context.add_overheard(ctx, ['Cait said: "Keep yer shirt on."'])
        notices = _notices(ctx)
        assert len(notices) == 1
        for line in ("What is it?", "meant to fly", "shirt on"):
            assert line in notices[0]

    def test_the_notice_keeps_its_place_among_other_events(self):
        ctx = _context()
        ctx._Context__ingame_events.append("Current location is now Commonwealth.")
        Context.add_overheard(ctx, ["A: one."])
        ctx._Context__ingame_events.append("The player is Sneaking")
        Context.add_overheard(ctx, ["B: two."])
        events = ctx._Context__ingame_events
        assert events[0] == "Current location is now Commonwealth."
        assert events[1].startswith("Background chatter") and "two." in events[1]
        assert events[2] == "The player is Sneaking"

    def test_a_line_repeated_by_the_capture_is_not_repeated(self):
        ctx = _context()
        Context.add_overheard(ctx, ["A: one."])
        Context.add_overheard(ctx, ["A: one.", "B: two."])
        assert _notices(ctx) == [frame_overheard(["A: one.", "B: two."])]

    def test_nothing_new_changes_nothing(self):
        ctx = _context()
        Context.add_overheard(ctx, ["A: one."])
        before = list(ctx._Context__ingame_events)
        Context.add_overheard(ctx, ["A: one."])
        Context.add_overheard(ctx, [])
        Context.add_overheard(ctx, None)
        assert ctx._Context__ingame_events == before

    def test_the_turn_boundary_starts_a_fresh_notice(self):
        ctx = _context()
        Context.add_overheard(ctx, ["A: one."])
        Context.clear_context_ingame_events(ctx)
        Context.add_overheard(ctx, ["B: two."])
        assert _notices(ctx) == [frame_overheard(["B: two."])]


class TestTheGameManagerUsesIt:

    def test_overheard_goes_through_the_context_not_the_event_list(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "talk.add_overheard(overheard)" in src
        assert "+ [frame_overheard(overheard)]" not in src

    def test_the_conversation_forwards_it_to_its_context(self):
        # `talk` in the game manager is the Conversation, not the Context.
        # The first cut called a method only the Context had, and the
        # player's next line ended the conversation with an AttributeError.
        from src.conversation.conversation import Conversation
        received = []
        conv = Conversation.__new__(Conversation)
        conv._Conversation__context = type("Ctx", (), {"add_overheard": lambda self, lines: received.append(list(lines))})()
        conv.add_overheard(["A: one."])
        assert received == [["A: one."]]
