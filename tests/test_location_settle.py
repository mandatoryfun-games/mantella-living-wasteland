"""A walk through a dense city area, replayed: without settling, an NPC is told two places at once
and a new one every few seconds, and calls it teleporting."""
from src.location_settle import LocationSettle, SETTLE_SECONDS

# the context poll's location, second by second, as a real log has it (first poll = 0)
WALK = [(0, "Trinity Tower"), (7, "Boston Public Library"), (7, "Trinity Tower"), (7, "Boston Public Library"),
        (14, "Trinity Tower"), (52, "Boston Public Library"), (62, "Fens Intersection"), (67, "Commonwealth"),
        (72, "Fens Intersection"), (72, "Commonwealth"), (94, "Church")]


def replay(walk, start="Boston Public Library", end=None, step=1):
    s = LocationSettle()
    s.observe(start, -100)
    told = []
    last_t = walk[-1][0] if end is None else end
    i = 0
    for t in range(walk[0][0], last_t + 1, step):
        while i < len(walk) and walk[i][0] <= t:
            ev = s.observe(walk[i][1], t)
            if ev:
                told.append((t, ev))
            i += 1
        ev = s.observe(s.current, t)
        if ev:
            told.append((t, ev))
    return told


class TestTheWalkThroughBoston:

    def test_no_flicker_reaches_the_conversation(self):
        told = replay(WALK, end=94 + int(SETTLE_SECONDS) + 1)
        # Trinity Tower held 14 -> 52: told once; then the walk to the church, told once on arrival
        assert [e for _, e in told] == [
            "The location is now Trinity Tower.",
            "Walked past Boston Public Library and Fens Intersection; now at Church."], told

    def test_nothing_is_told_inside_the_settle_time(self):
        told = replay(WALK, end=94 + int(SETTLE_SECONDS) - 2)
        assert all(t >= 14 + SETTLE_SECONDS for t, _ in told), told

    def test_the_open_world_is_never_walked_past(self):
        told = replay([(0, "Commonwealth"), (5, "Lexington"), (40, "Lexington")], start="Concord", end=40)
        assert told == [(25, "The location is now Lexington.")], told

    def test_ending_up_in_the_open(self):
        told = replay([(0, "Corvega Assembly Plant"), (5, "the Commonwealth")], start="Lexington", end=60)
        assert told == [(50, "Walked past Corvega Assembly Plant; now out in the Commonwealth.")], told


class TestDoorsAndFlights:

    def test_a_door_is_told_at_once_when_the_game_sends_the_flag(self):
        s = LocationSettle()
        s.observe("Boston Common", 0, interior=False)
        assert s.observe("Boston Bordello", 5, interior=True) == "Went inside: Boston Bordello."
        assert s.observe("Boston Bordello", 40, interior=True) is None          # not told twice
        assert s.observe("Boston Common", 50, interior=False) == "Stepped back outside: Boston Common."

    def test_without_the_flag_a_door_settles_like_anything_else(self):
        s = LocationSettle()
        s.observe("Boston Common", 0)
        assert s.observe("Boston Bordello", 5) is None
        assert s.observe("Boston Bordello", 5 + SETTLE_SECONDS) == "The location is now Boston Bordello."

    def test_nothing_from_the_air_and_the_landing_is_told_once_settled(self):
        s = LocationSettle()
        s.observe("Spectacle Island", 0)
        for t, place in [(10, "The Island"), (20, "Commonwealth"), (30, "Concord"), (40, "Sanctuary Hills")]:
            assert s.observe(place, t, airborne=True) is None
        assert s.observe("Sanctuary Hills", 45) is None
        assert s.observe("Sanctuary Hills", 40 + SETTLE_SECONDS) == "The location is now Sanctuary Hills."

    def test_the_opening_place_is_not_announced(self):
        s = LocationSettle()
        assert s.observe("Hangman's Alley", 0) is None
        assert s.observe("Hangman's Alley", 100) is None


class TestThroughTheContext:
    """The real context update, poll by poll, with the clock moved by hand."""

    def test_the_walk_is_told_once_settled(self, default_context, monkeypatch):
        import src.conversation.context as ctx
        clock = {"t": 1000.0}
        monkeypatch.setattr(ctx.time, "time", lambda: clock["t"])

        def poll(place, t):
            clock["t"] = 1000.0 + t
            default_context.update_context(place, None, [], None, None, {}, None, None)

        poll("Boston Public Library", 0)
        for t, place in [(1, "Trinity Tower"), (2, "Boston Public Library"), (3, "Trinity Tower"),
                         (10, "Fens Intersection"), (12, "Church"), (20, "Church")]:
            poll(place, t)
        said = [e for e in default_context.get_context_ingame_events() if "location" in e.lower() or "past" in e]
        assert said == [], said                                   # nothing yet: still settling
        poll("Church", 33)
        said = [e for e in default_context.get_context_ingame_events() if "location" in e.lower() or "past" in e]
        assert said == ["Walked past Trinity Tower and Fens Intersection; now at Church."], said
