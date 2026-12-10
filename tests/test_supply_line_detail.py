"""Settlers know who runs the caravan, and which way it goes.

Papyrus already worked all of this out and threw it away
(MantellaConversation.psc:1603-1627): it walks GetAllLinkedLocations for
outgoing lines, scans CaravanActorAliases for incoming ones, holds the
provisioner Actor itself and compares GetCaravanDestinationID - then
collapsed the lot to "supply_lines:1". The settler was told an abstraction:
"connected to a supply network".

Direction matters to someone living there. Outgoing is where their surplus
goes; incoming is where their food comes from. And a provisioner is a
PERSON they see come and go, or a robot - either way something concrete to
talk about, rather than a statistic.

Wire format, extending the existing pipe-delimited scheme:

    supply_out:<provisioner>><destination settlement>
    supply_in:<provisioner><<origin settlement>

Multiple routes are separated by commas. The old supply_lines:N is still
understood so an older Papyrus build keeps working.
"""
import pytest

from src.conversation.context import Context


@pytest.fixture
def parse():
    return lambda raw: Context._parse_settlement_context(None, raw)


BASE = ("name:Test Farm|population:10|food:15|water:15|defense:30"
        "|beds:10|happiness:85|power:50")


class TestOutgoingRoutes:

    def test_the_provisioner_is_named(self, parse):
        assert "Sturges" in parse(BASE + "|supply_out:Sturges>Sanctuary Hills")

    def test_the_destination_is_named(self, parse):
        assert "Sanctuary Hills" in parse(BASE + "|supply_out:Sturges>Sanctuary Hills")

    def test_it_reads_as_goods_leaving(self, parse):
        out = parse(BASE + "|supply_out:Sturges>Sanctuary Hills").lower()
        assert "runs a supply route" in out or "hauls" in out or "takes" in out


class TestIncomingRoutes:

    def test_the_provisioner_and_origin_are_named(self, parse):
        out = parse(BASE + "|supply_in:Ada<Abernathy Farm")
        assert "Ada" in out and "Abernathy Farm" in out

    def test_incoming_and_outgoing_read_differently(self, parse):
        out_line = parse(BASE + "|supply_out:Sturges>Sanctuary Hills")
        in_line = parse(BASE + "|supply_in:Ada<Abernathy Farm")
        assert out_line != in_line


class TestSeveralRoutes:

    def test_every_provisioner_is_named(self, parse):
        out = parse(BASE + "|supply_out:Sturges>Sanctuary Hills,Jun Long>Tenpines Bluff")
        assert "Sturges" in out and "Jun Long" in out

    def test_both_directions_at_once(self, parse):
        out = parse(BASE + "|supply_out:Sturges>Sanctuary|supply_in:Ada<Abernathy")
        assert "Sturges" in out and "Ada" in out


class TestTheOldFormatStillWorks:
    """An older Papyrus build sends the boolean. It must not regress."""

    def test_the_boolean_still_says_connected(self, parse):
        assert "supply network" in parse(BASE + "|supply_lines:1")

    def test_the_boolean_zero_still_says_isolated(self, parse):
        assert "isolated" in parse(BASE + "|supply_lines:0")

    def test_detail_is_preferred_over_the_boolean_when_both_arrive(self, parse):
        out = parse(BASE + "|supply_lines:1|supply_out:Sturges>Sanctuary")
        assert "Sturges" in out
        assert "connected to a supply network" not in out


class TestNoRoutes:

    def test_empty_detail_is_treated_as_isolated(self, parse):
        assert "isolated" in parse(BASE + "|supply_out:|supply_in:")

    def test_a_small_settlement_is_not_told_it_is_isolated(self, parse):
        # Matches the existing rule: only settlements big enough to notice.
        assert "isolated" not in parse(BASE.replace("population:10", "population:3")
                                       + "|supply_out:|supply_in:")


class TestSafety:

    @pytest.mark.parametrize("frag", [
        "|supply_out:Sturges",            # no destination
        "|supply_out:>Sanctuary",         # no name
        "|supply_out:>",
        "|supply_in:<",
        "|supply_out:,,,",
        "|supply_in:Ada<Abernathy<Extra",
        "|supply_out:" + "x" * 500,
    ])
    def test_malformed_detail_never_raises(self, parse, frag):
        parse(BASE + frag)

    def test_a_route_with_no_destination_does_not_invent_one(self, parse):
        out = parse(BASE + "|supply_out:Sturges")
        assert "None" not in out and ">" not in out
