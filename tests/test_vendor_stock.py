"""A trader knows what they have for sale (scripts v179). The game learns a trader's stock lockers from a trade
with them (measured: a shop keeps its goods and caps in one or more lockers, all moving at Accept) and sends what
is in them with the trader, in the carried-items format; the trader's prompt then says what they sell. Read here
through the real context, as the prompt is built."""
import pathlib
import re

from src.http.communication_constants import communication_constants as cc

STOCK = "weapons:Pipe Pistol,Hunting Rifle|apparel:Ushanka Hat,Militia Hat x2|aid:Stimpak x5,Purified Water x10|ammo:10mm Round x200"


def _npc(context):
    return context.get_characters_excluding_player().get_all_characters()[0]


class TestATraderKnowsTheirStock:

    def test_the_trader_is_told_what_they_sell(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, STOCK)
        out = default_context.get_game_context()
        assert "=== WHAT YOU HAVE FOR SALE ===" in out
        assert "Pipe Pistol" in out and "Ushanka Hat" in out and "Stimpak x5" in out and "10mm Round x200" in out

    def test_what_they_sell_is_not_what_they_carry(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, STOCK)
        out = default_context.get_game_context()
        assert "WHAT YOU ARE CARRYING" not in out
        assert "[wear:" not in out          # stock is for sale, not to put on

    def test_no_stock_no_section(self, default_context):
        assert "FOR SALE" not in default_context.get_game_context()

    def test_in_a_group_the_trader_is_named(self, default_context, example_characters_multi_npc):
        default_context.add_or_update_characters(example_characters_multi_npc.get_all_characters())
        npcs = default_context.get_characters_excluding_player().get_all_characters()
        npcs[0].set_custom_character_value(cc.KEY_ACTOR_STOCK, STOCK)
        out = default_context.get_game_context()
        assert f"{npcs[0].prompt_name} has for sale:" in out


# A settlement trader never traded with had no stock list, and asked what she had for sale named goods she did not
# have (and held to them when the player saw none). The game's WorkshopParentScript links a settler assigned to a
# store to that store's lockers, one keyword per vendor level (VendorContainerKeywords; AssignActor... SetLinkedRef),
# so those lockers are known without a trade. The game's scripts are not run here: what they say is read.
PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", PSC, re.S)
    assert m, name
    return "\n".join(line.split(";")[0] for line in m.group(0).splitlines())


class TestASettlementTraderIsKnownBeforeATrade:

    def test_the_store_lockers_linked_to_the_trader_are_read(self):
        f = _body("TraderStock")
        assert "VendorContainerKeywords" in f
        assert re.search(r"\.GetLinkedRef\(", f)

    def test_lockers_learnt_from_a_trade_still_count(self):
        assert "repository.StockChestsOf(" in _body("TraderStock")

    def test_no_stock_only_when_neither_way_finds_a_locker(self):
        f = _body("TraderStock")
        # the early "no lockers" return comes after the linked lockers are added, not before
        assert f.index("GetLinkedRef(") < f.index("if chests.Length == 0")

    def test_a_locker_found_both_ways_is_read_once(self):
        assert re.search(r"\.Find\(\w+\)\s*<\s*0", _body("TraderStock"))


# A trader asked the price of a baby rattle said ten caps; the trade screen showed two. The stock list named the goods
# but not what they are worth, so the price was made up. Each entry now carries the item's worth in caps from the game
# ("Baby Rattle @1", "Stimpak x5 @75").
PRICED = "aid:Stimpak x5 @75,Purified Water x10 @20|notable:Baby Rattle @1"


class TestATraderKnowsWhatTheirGoodsAreWorth:

    def test_each_item_is_listed_with_its_worth(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, PRICED)
        out = default_context.get_game_context()
        assert re.search(r"Baby Rattle \(1 cap\b", out), out
        assert re.search(r"Stimpak x5 \(75 caps each\)", out), out

    def test_the_worth_is_never_read_as_part_of_the_name(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, PRICED)
        out = default_context.get_game_context()
        assert "@" not in out

    def test_the_trader_is_told_to_price_by_it(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, PRICED)
        out = default_context.get_game_context()
        assert re.search(r"worth in caps", out), out

    def test_a_list_kept_from_before_without_worth_still_reads(self, default_context):
        _npc(default_context).set_custom_character_value(cc.KEY_ACTOR_STOCK, STOCK)
        out = default_context.get_game_context()
        assert "Stimpak x5" in out and "10mm Round x200" in out and "@" not in out

    def test_the_game_sends_each_items_worth(self):
        f = _body("StockSummary")
        assert ".GetGoldValue()" in f
        assert "AppendStockEntry(" in f

    def test_carried_items_keep_their_own_entry_format(self):
        # other scripts call AppendEntry with three arguments: its signature stays
        assert re.search(r"(?im)^\s*String\s+Function\s+AppendEntry\(String \w+, String \w+, int \w+\)\s*$", PSC)


# Every actor's build asked for their stock - lockers learnt from trades, the workshop's vendor keywords, a linked
# ref per keyword - about 14 game calls each, for everyone in the conversation, every turn; a trader whose locker
# read empty (Cricket) and anyone who is no trader came back "" and were asked again the next turn. "None" is kept
# as "-" like any built list, and forgotten the same way (a trade, a load).
class TestNoStockIsRememberedToo:

    def test_a_kept_none_is_returned_as_nothing_without_asking_again(self):
        f = _body("TraderStock")
        assert re.search(r'if\s+built\s*==\s*"-"\s*\n\s*return\s+""', f), f
        assert f.index('== "-"') < f.index("StockChestsOf(")

    def test_no_locker_is_kept_as_none(self):
        f = _body("TraderStock")
        no_lockers = f[f.index("if chests.Length == 0"):]
        assert no_lockers.index('repository.KeepStock(trader, "-")') < no_lockers.index('return ""')

    def test_an_empty_locker_is_kept_as_none(self):
        f = _body("TraderStock")
        after = f[f.index("StockSummary(chests)"):]
        assert 'repository.KeepStock(trader, "-")' in after
