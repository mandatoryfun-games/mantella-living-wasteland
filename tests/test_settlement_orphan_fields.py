"""The recruitment beacon must not read as the music radio.

Papyrus sends "...|last_attack_days:36|radio:1|supply_lines:1" but
_parse_settlement_context only ever read name, population, food, water,
defense, beds, happiness and power. The rest was computed, sent over HTTP,
and dropped on the floor.

The beacon needed careful wording. "radio:1" is WorkshopRatings[9],
WorkshopRatingRadio - the Minutemen recruitment beacon that attracts
settlers. It has nothing to do with the music radio, which is a separate
feature with its own proximity rules (radio_context.py). Both would appear
in the same prompt, so the phrasing has to make confusion impossible.
"""
import pytest


@pytest.fixture
def parse():
    from src.conversation.context import Context
    return lambda raw: Context._parse_settlement_context(None, raw)


BASE = ("name:Dalton Farm|population:3|beds:25|food:29|water:43"
        "|defense:143|power:100|happiness:85")


class TestTheRecruitmentBeacon:

    def test_it_is_named_so_it_cannot_be_the_music_radio(self, parse):
        out = parse(BASE + "|radio:1")
        assert "recruitment beacon is broadcasting" in out

    def test_it_does_not_imply_the_settlers_are_minutemen(self, parse):
        # The beacon is Minutemen-flavoured kit; the people living here are
        # not necessarily Minutemen, and must not start claiming to be.
        out = parse(BASE + "|radio:1")
        assert "minutemen" not in out.lower()

    def test_it_says_what_the_beacon_is_for(self, parse):
        out = parse(BASE + "|radio:1").lower()
        assert "settler" in out or "new arrival" in out

    def test_a_beacon_that_is_off_is_not_mentioned(self, parse):
        out = parse(BASE + "|radio:0")
        assert "beacon" not in out.lower()

    def test_the_bare_word_radio_never_appears(self, parse):
        # It would sit in the same prompt as the music radio section.
        out = parse(BASE + "|radio:1")
        for line in out.splitlines():
            if "radio" in line.lower():
                assert "recruitment beacon" in line.lower(), line


class TestWhenTheSettlementWasLastAttacked:

    def test_a_recent_attack_is_worth_mentioning(self, parse):
        assert "attack" in parse(BASE + "|last_attack_days:2").lower()

    def test_a_long_quiet_stretch_is_simply_not_mentioned(self, parse):
        # There is no "it has been quiet" branch, and that is fine - an
        # attack 200 days ago is not news.
        assert "attack" not in parse(BASE + "|last_attack_days:200").lower()

    def test_never_attacked_is_not_reported_as_an_attack(self, parse):
        out = parse(BASE + "|last_attack_days:-1").lower()
        assert "attacked -1" not in out


class TestSupplyLines:

    def test_a_connected_settlement_says_so(self, parse):
        assert "supply network" in parse(BASE + "|supply_lines:1").lower()

    def test_an_isolated_one_is_not_described_as_connected(self, parse):
        assert "supply network" not in parse(BASE + "|supply_lines:0").lower()


class TestNothingElseChanged:

    def test_the_existing_summary_still_reads(self, parse):
        out = parse(BASE)
        assert "Dalton Farm" in out and "3 residents" in out

    def test_missing_fields_are_safe(self, parse):
        assert parse(BASE)
        assert parse("name:X|population:0")

    def test_junk_is_safe(self, parse):
        for raw in ("", "|||", "name:", None):
            parse(raw)
