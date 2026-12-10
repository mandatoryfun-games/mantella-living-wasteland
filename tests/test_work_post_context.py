"""Where a settler actually is: at work, at home, or neither.

An assigned job was reported, but nothing said whether they were standing at it -
the bartender kept serving after walking away, because the settlement name never
changes. Beds are assigned the same way, so "at home" comes free; the awkward case
is a bed built next to the shop, where both are in range at once."""


def d(name, job, raw):
    from src.work_context import describe_post
    return describe_post(name, raw)


class TestAtWork:

    def test_no_data_gives_nothing(self):
        assert d("Agnes", "bartender", "") == ""
        assert d("Agnes", "bartender", None) == ""

    def test_at_the_post(self):
        out = d("Agnes Whit", "bartender", "post:Bar|post_dist:40")
        assert "Bar" in out and "away" not in out.lower()

    def test_away_from_the_post(self):
        out = d("Agnes Whit", "bartender", "post:Bar|post_dist:900")
        assert "away" in out.lower() and "Bar" in out

    def test_distance_never_read_out(self):
        assert "900" not in d("Agnes", "bartender", "post:Bar|post_dist:900")


class TestAtHome:

    def test_at_home_when_near_the_bed(self):
        out = d("Sam", "farmer", "post:Plot|post_dist:2000|home:Shack|home_dist:50")
        assert "home" in out.lower()

    def test_away_from_both(self):
        out = d("Sam", "farmer", "post:Plot|post_dist:2000|home:Shack|home_dist:2000")
        assert "away" in out.lower() or "neither" in out.lower()


class TestOverlap:
    """A bed built beside the shop puts both in range."""

    def test_nearer_one_wins_and_the_overlap_is_acknowledged(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:60|home:Bed|home_dist:120")
        assert "Bar" in out
        assert "bed" in out.lower() or "also" in out.lower() or "same" in out.lower()

    def test_home_nearer_than_work(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:300|home:Bed|home_dist:40")
        assert "home" in out.lower() or "Bed" in out


class TestSafety:

    def test_malformed_never_raises(self):
        for raw in ("garbage", "|||", "post:", "post_dist:", ":", "post_dist:abc"):
            assert isinstance(d("X", "worker", raw), str)


class TestUsingVersusNear:
    """A shopkeeper standing in the shop furniture is working it. One wandering a
    few steps away is near it, which is not the same thing - and saying they are
    serving when they are not is what made the bartender wrong."""

    def test_occupying_the_station_is_working_it(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:20|using:1")
        assert "working" in out.lower() or "behind" in out.lower()
        assert "near" not in out.lower()

    def test_near_but_not_occupying_says_so(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:120|using:0")
        assert "near" in out.lower()
        assert "not actually working" in out.lower() or "stepped away" in out.lower()

    def test_away_unchanged(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:2000|using:0")
        assert "away" in out.lower()

    def test_missing_using_flag_falls_back_to_distance(self):
        out = d("Agnes", "bartender", "post:Bar|post_dist:20")
        assert out and "Bar" in out


class TestAwayWithNoNamesKnown:
    """Papyrus only finds objects near the actor, so once they walk off there is no
    name to report - just that nothing of theirs is in reach. The section must still
    say something, or its disappearance reads as "no change" rather than "they left"
    (the same trap the radio fell into)."""

    def test_bare_distances_still_produce_a_line(self):
        out = d("Agnes Whit", "bartender", "post_dist:9999|home_dist:9999")
        assert out
        assert "away" in out.lower()
        assert "9999" not in out

    def test_unnamed_post_falls_back_to_generic_wording(self):
        out = d("Agnes", "bartender", "post_dist:20|using:1")
        assert "post" in out.lower()
