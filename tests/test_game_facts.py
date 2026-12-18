"""The game reports some happenings as plain facts ("mantella_fact|<kind>|..."), measured in game on 2 December
(scripts v176): a trade with a vendor, a weapon or armour mod fitted at a workbench, the game's own tracked stats
(a lock picked, a terminal hacked, a pocket picked, something stolen, a new place found), a wait, a long fall,
and a notable find (a bobblehead, a magazine, the special weapon or armour off a body the game gave one to). The
server words them for the NPC. What the NPC is told is read here through the real context, as a conversation
receives the game's events."""
import pytest

from src.conversation.context import Context


@pytest.fixture(autouse=True)
def _nothing_told_yet(default_context):
    # the test context starts with its cast joining; only what the facts add is read
    default_context.clear_context_ingame_events()


def told(context: Context, *events: str) -> list[str]:
    context.update_context(None, None, list(events), None, None, {}, None, None)
    return context.get_context_ingame_events()


def joined(context: Context, *events: str) -> str:
    return "\n".join(told(context, *events))


class TestATradeWithAVendor:

    def test_what_was_bought_and_sold_and_for_how_much(self, default_context):
        text = joined(default_context, "mantella_fact|trade|Faye|Stimpak~3;10mm Round~50|Pipe Pistol~1|120|12")
        assert "The player bought 3 Stimpak and 50 10mm Round from Faye" in text
        assert "120 caps" in text
        assert "sold Faye a Pipe Pistol" in text and "12 caps" in text

    def test_a_single_purchase(self, default_context):
        text = joined(default_context, "mantella_fact|trade|Faye|Ushanka Hat~1||18|0")
        assert "The player bought an Ushanka Hat from Faye for 18 caps." in text
        assert "sold" not in text

    def test_only_selling(self, default_context):
        text = joined(default_context, "mantella_fact|trade|Faye||Jet~10|0|36")
        assert "The player sold Faye 10 Jet for 36 caps." in text

    def test_a_long_list_is_cut_short(self, default_context):
        bought = ";".join(f"Item {i}~1" for i in range(12))
        text = joined(default_context, f"mantella_fact|trade|Faye|{bought}||300|0")
        assert "Item 0" in text and "Item 5" in text and "Item 6" not in text
        assert "and 6 more things" in text

    def test_nothing_changing_hands_is_not_a_trade(self, default_context):
        assert told(default_context, "mantella_fact|trade|Faye|||0|0") == []


class TestAtTheWorkbench:

    def test_a_mod_fitted(self, default_context):
        assert told(default_context, "mantella_fact|modded|10mm|Light Frame Receiver") == [
            "The player fitted a Light Frame Receiver to their 10mm."]

    def test_several_mods_on_one_weapon_are_one_line(self, default_context):
        lines = told(default_context, "mantella_fact|modded|10mm|Light Frame Receiver",
                     "mantella_fact|modded|10mm|Long Barrel", "mantella_fact|modded|10mm|Reflex Sight")
        assert lines == ["The player fitted a Light Frame Receiver, a Long Barrel and a Reflex Sight to their 10mm."]

    def test_a_different_item_is_its_own_line(self, default_context):
        lines = told(default_context, "mantella_fact|modded|10mm|Long Barrel", "mantella_fact|modded|Combat Armor Chest|Lining")
        assert len(lines) == 2


class TestTheGamesOwnStats:

    @pytest.mark.parametrize("stat, words", [
        ("Locks Picked", "The player picked a lock."),
        ("Computers Hacked", "The player hacked a terminal."),
        ("Pockets Picked", "The player picked someone's pocket."),
        ("Items Stolen", "The player stole something."),
    ])
    def test_a_stat_going_up(self, default_context, stat, words):
        assert told(default_context, f"mantella_fact|stat|{stat}|293|") == [words]

    def test_a_new_place(self, default_context):
        assert told(default_context, "mantella_fact|stat|Locations Discovered|368|Sanctuary Hills") == [
            "The player found a place they had not been before: Sanctuary Hills."]

    def test_a_cleared_place(self, default_context):
        assert told(default_context, "mantella_fact|stat|Dungeons Cleared|133|Corvega Assembly Plant") == [
            "The player cleared out Corvega Assembly Plant."]

    @pytest.mark.parametrize("stat", ["People Killed", "Creatures Killed", "Caps Found", "Hours Waiting", "Days Passed"])
    def test_counts_told_some_other_way_or_not_at_all(self, default_context, stat):
        # kills come as their own events; caps and hours would only be noise
        assert told(default_context, f"mantella_fact|stat|{stat}|1500|") == []


class TestSmallMoments:

    def test_a_wait_of_an_hour_or_more(self, default_context):
        assert told(default_context, "mantella_fact|waited|3") == ["The player waited about 3 hours."]
        assert told(default_context, "mantella_fact|waited|1") == ["The player waited about 3 hours.", "The player waited about an hour."]

    def test_a_short_wait_is_not_told(self, default_context):
        assert told(default_context, "mantella_fact|waited|0") == []

    def test_a_fall_that_hurt(self, default_context):
        assert told(default_context, "mantella_fact|fall|25") == ["The player took a nasty fall."]

    def test_a_fall_that_barely_hurt_is_not_told(self, default_context):
        # measured: 6.5 damage on 1044 health - nobody would notice
        assert told(default_context, "mantella_fact|fall|1") == []


class TestNotableFinds:

    def test_a_bobblehead(self, default_context):
        assert told(default_context, "mantella_fact|find|bobblehead|Bobblehead - Strength|") == [
            "The player picked up a Bobblehead - Strength."]

    def test_a_magazine(self, default_context):
        assert told(default_context, "mantella_fact|find|magazine|Grognak the Barbarian|") == [
            "The player picked up a copy of Grognak the Barbarian."]

    def test_the_special_piece_off_a_body_never_says_legendary(self, default_context):
        lines = told(default_context, "mantella_fact|find|special|Pipe Revolver|Legendary Radroach")
        assert lines == ["The player took an unusual Pipe Revolver off the dead Radroach."]
        assert "egendary" not in "\n".join(lines)


class TestWhatHappenedBeforeTheConversation:
    """A conversation started with no events, so what the player did a minute before was lost. The game keeps the
    last few and hands a new conversation those its people may know of, with how long ago."""

    def test_a_kill_a_few_minutes_before(self, default_context):
        assert told(default_context, "mantella_fact|earlier|4|The player killed a Raider.") == [
            "A few minutes before this conversation: The player killed a Raider."]

    def test_a_trade_earlier_in_the_day(self, default_context):
        lines = told(default_context, "mantella_fact|earlier|180|mantella_fact|trade|Faye|Ushanka Hat~1||18|0")
        assert lines == ["About 3 hours before this conversation: The player bought an Ushanka Hat from Faye for 18 caps."]

    def test_just_before(self, default_context):
        assert told(default_context, "mantella_fact|earlier|0|mantella_fact|fall|40") == [
            "Just before this conversation: The player took a nasty fall."]

    def test_something_not_worth_telling_stays_untold(self, default_context):
        assert told(default_context, "mantella_fact|earlier|10|mantella_fact|fall|2") == []


class TestTheyKeepTheirPlaceInThePrompt:
    """Only a few events reach the prompt; the ranking decides which. A trade or a theft must not lose its place
    to routine notices."""

    @pytest.mark.parametrize("fact", [
        "mantella_fact|trade|Faye|Ushanka Hat~1||18|0",
        "mantella_fact|stat|Items Stolen|76|",
        "mantella_fact|stat|Pockets Picked|1|",
        "mantella_fact|find|special|Pipe Revolver|Legendary Radroach",
        "mantella_fact|fall|40",
        "mantella_fact|earlier|4|The player killed a Raider.",
    ])
    def test_notable(self, default_context, fact):
        from src.event_priority import rank_of
        assert rank_of(told(default_context, fact)[-1]) >= 2

    @pytest.mark.parametrize("fact", [
        "mantella_fact|modded|10mm|Long Barrel",
        "mantella_fact|stat|Locks Picked|293|",
        "mantella_fact|waited|2",
    ])
    def test_worth_a_passing_mention(self, default_context, fact):
        from src.event_priority import rank_of
        assert rank_of(told(default_context, fact)[-1]) >= 1


class TestNotAFact:

    def test_ordinary_events_pass_through_as_they_were(self, default_context):
        assert told(default_context, "The player killed a Raider.") == ["The player killed a Raider."]

    def test_an_unknown_kind_is_dropped_not_shown_raw(self, default_context):
        assert told(default_context, "mantella_fact|somethingnew|x|y") == []
