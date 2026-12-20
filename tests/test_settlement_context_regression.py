"""What the settlement summary says today, pinned before changing it.

Written ahead of adding supply-line detail. The parser has a lot
of unguarded branches - four food bands, four water, four defence, three
bed, four morale, plus power, supply lines, the recruitment beacon and six
recency bands for the last attack - and only two of them had tests. This
covers the lot, so the next change to the file has something to fail
against.

These assert CURRENT behaviour, including wording. If a change here is
deliberate, change the test in the same commit and say why.
"""
import pytest

from src.conversation.context import Context


@pytest.fixture
def parse():
    return lambda raw: Context._parse_settlement_context(None, raw)


def build(**kw):
    base = {"name": "Test Farm", "population": 10, "food": 15, "water": 15,
            "defense": 30, "beds": 10, "happiness": 85, "power": 50}
    base.update(kw)
    return "|".join(f"{k}:{v}" for k, v in base.items())


class TestTheOpening:

    def test_it_names_the_settlement_and_the_player_as_owner(self, parse):
        out = parse(build())
        assert "You are at Test Farm, a settlement owned and built by the player." in out

    def test_it_states_the_population(self, parse):
        assert "The settlement has 10 residents." in parse(build())

    def test_it_closes_with_guidance_not_to_recite(self, parse):
        assert "don't recite statistics" in parse(build())


class TestFoodBands:

    @pytest.mark.parametrize("food, phrase", [
        (15, "Food is abundant"),
        (10, "Food supply is adequate"),
        (5, "Food is tight"),
        (1, "Food is critically low"),
    ])
    def test_each_band(self, parse, food, phrase):
        assert phrase in parse(build(food=food))


class TestWaterBands:

    @pytest.mark.parametrize("water, phrase", [
        (15, "Clean water is plentiful"),
        (10, "Water supply is sufficient"),
        (5, "Water is scarce"),
        (1, "Water is critically short"),
    ])
    def test_each_band(self, parse, water, phrase):
        assert phrase in parse(build(water=water))


class TestDefenceBands:

    @pytest.mark.parametrize("defense, phrase", [
        (30, "heavily fortified"),
        (10, "Defenses are solid"),
        (5, "Defenses are thin"),
        (1, "barely defended"),
    ])
    def test_each_band(self, parse, defense, phrase):
        assert phrase in parse(build(defense=defense))


class TestBeds:

    def test_enough_beds(self, parse):
        assert "Everyone has a place to sleep." in parse(build(beds=10))

    def test_a_small_shortfall_is_ignored_as_a_counting_error(self, parse):
        out = parse(build(beds=9))
        assert "place to sleep" not in out and "proper beds" not in out

    def test_a_real_shortfall_is_reported(self, parse):
        assert "don't have proper beds" in parse(build(beds=3))


class TestMorale:

    @pytest.mark.parametrize("happiness, phrase", [
        (85, "Morale is high"),
        (65, "Morale is decent"),
        (45, "Morale is low"),
        (20, "Morale is terrible"),
    ])
    def test_each_band(self, parse, happiness, phrase):
        assert phrase in parse(build(happiness=happiness))


class TestPower:

    def test_power_is_reported_when_present(self, parse):
        assert "50 units of power generation" in parse(build(power=50))

    def test_no_power_is_not_mentioned(self, parse):
        assert "power generation" not in parse(build(power=0))


class TestSupplyLines:
    """Today this is a bare boolean. The next change adds who and which way."""

    def test_connected(self, parse):
        assert "connected to a supply network" in parse(build() + "|supply_lines:1")

    def test_isolated_is_only_said_for_a_settlement_big_enough_to_notice(self, parse):
        assert "isolated" in parse(build(population=10) + "|supply_lines:0")
        assert "isolated" not in parse(build(population=3) + "|supply_lines:0")


class TestRecruitmentBeacon:
    """Never the bare word "radio", which collided with
    the music radio section in the same prompt, and never "Minutemen",
    which had settlers claiming an allegiance they may not hold."""

    def test_a_broadcasting_beacon_on_a_small_settlement(self, parse):
        out = parse(build(population=3) + "|radio:1")
        assert "recruitment beacon is broadcasting" in out
        assert "minutemen" not in out.lower()

    def test_no_beacon_on_a_tiny_settlement(self, parse):
        assert "No recruitment beacon" in parse(build(population=2) + "|radio:0")

    def test_a_large_settlement_is_told_nothing_either_way(self, parse):
        assert "beacon" not in parse(build(population=25) + "|radio:1")

    def test_the_bare_word_radio_is_never_used(self, parse):
        for pop in (2, 3, 25):
            for r in (0, 1):
                out = parse(build(population=pop) + f"|radio:{r}")
                for line in out.splitlines():
                    if "radio" in line.lower():
                        assert "recruitment beacon" in line.lower(), line


class TestRecentAttack:

    @pytest.mark.parametrize("days, phrase", [
        (0, "attacked"),
        (1, "yesterday"),
        (2, "just a few days ago"),
    ])
    def test_recent_attacks_are_reported(self, parse, days, phrase):
        assert phrase in parse(build() + f"|last_attack_days:{days}")

    def test_an_old_attack_is_not_news(self, parse):
        assert "attack" not in parse(build() + "|last_attack_days:200").lower()

    def test_never_attacked_is_silent(self, parse):
        assert "attack" not in parse(build() + "|last_attack_days:-1").lower()


class TestPlacesThatAreNotSettlements:

    @pytest.mark.parametrize("name", ["Home Plate", "Boston Airport",
                                      "The Mechanist's Lair"])
    def test_they_get_no_settlement_summary(self, parse, name):
        assert parse(build(name=name)) == ""


class TestSafety:

    @pytest.mark.parametrize("raw", ["", "   ", None, "|||", "name:", "garbage"])
    def test_junk_never_raises(self, parse, raw):
        parse(raw)

    def test_a_missing_population_does_not_divide_by_zero(self, parse):
        parse(build(population=0))

    def test_unparseable_numbers_fall_back(self, parse):
        parse("name:X|population:abc|food:xyz")
