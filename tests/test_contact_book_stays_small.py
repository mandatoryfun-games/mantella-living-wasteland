"""The switchboard reaches companions, not everyone you have ever met.

Two wrong rules this guards against:

  - `is_teammate or faction == "companion"`: the wire's faction was not
    "companion" for a companion parked at a settlement, so in practice it
    meant "is at my heel right now", and a companion left working at a
    settlement was never written down. (The faction comes off the wire and
    Papyrus does send the literal "companion" for active CompanionFaction
    members.)

  - any named non-hostile character: the book filled with traders and
    stationary quest NPCs, while companions not met since the change got
    "didn't catch that".

A radio reaches companions (whether or not they are currently following)
and pilots. Someone merely following you for a while - told to by the
conversation or another mod - is not a contact, and nor is a shopkeeper
you traded with.

Keeping it small matters beyond tidiness: every name is prepended to the
Whisper vocabulary, which hard-truncates at 850 characters, so a bloated
book degrades the transcription the calls depend on.
"""
import types

import pytest

from src.radio_contacts import RadioContacts, observe_character


def actor(name, teammate=False, generic=False, enemy=False):
    return types.SimpleNamespace(
        name=name, is_player_character=False, is_teammate=teammate,
        is_generic_npc=generic, is_enemy=enemy, tts_voice_model="v",
        gender=1, ref_id="001234", bio="A bio.", game_name=name,
        in_game_voice_model="", csv_in_game_voice_model="",
        advanced_voice_model="")


@pytest.fixture
def book(tmp_path):
    return RadioContacts(path=tmp_path / "c.json")


class TestCompanionsAreReachable:
    """Whether or not they happen to be following you right now."""

    @pytest.mark.parametrize("name", [
        "Curie", "Preston Garvey", "Cait", "Piper", "Nick Valentine",
        "MacCready", "Codsworth", "Deacon", "Hancock", "Strong",
        "Paladin Danse", "X6-88", "Ada", "Old Longfellow", "Porter Gage",
        "Dogmeat",
    ])
    def test_a_companion_is_captured_even_when_not_following(self, book, name):
        observe_character(book, actor(name), None)
        assert name in book.names()

    def test_the_two_the_player_could_not_reach(self, book):
        # The exact failure: dialled twice, then a third time, all missed.
        for name in ("Curie", "Preston Garvey"):
            observe_character(book, actor(name), None)
        assert "Curie" in book.names()
        assert "Preston Garvey" in book.names()


class TestEverybodyElseStaysOut:

    @pytest.mark.parametrize("name", [
        "June Parr", "Arnold Trent", "Irene Bright", "Angus Roehl",
        "Cornelius Yates", "Patience York", "Fletcher Fenn",
        "Clinton Yates", "Carmen York", "Lorene Saxon", "Margot Mead",
    ])
    def test_a_trader_you_bartered_with_is_not_a_contact(self, book, name):
        observe_character(book, actor(name), None)
        assert book.names() == []

    def test_a_stationary_quest_npc_is_not_a_contact(self, book):
        # DiMA lives in a vault under Acadia and cannot be radioed.
        observe_character(book, actor("DiMA"), None)
        assert book.names() == []

    def test_a_hostile_is_never_captured(self, book):
        observe_character(book, actor("Kellogg", enemy=True), None)
        assert book.names() == []


class TestFollowingYouIsNotEnough:
    """Companions by role: a teammate who is not a companion stays out."""

    def test_a_settler_following_you_is_not_a_contact(self, book):
        observe_character(book, actor("Random Settler", teammate=True,
                                      generic=True), None)
        assert book.names() == []

    @pytest.mark.parametrize("name", ["Mama Murphy", "Trashcan Carla"])
    def test_a_named_npc_told_to_follow_is_not_a_contact(self, book, name):
        observe_character(book, actor(name, teammate=True), None)
        assert book.names() == []

    def test_a_companion_faction_member_is_a_contact(self, book):
        # a mod companion or a player-built robot: not on the name list, in CompanionFaction
        observe_character(book, actor("Ironsides Mk II", teammate=True), "companion")
        assert "Ironsides Mk II" in book.names()

    def test_a_pilot_is_captured(self, book):
        observe_character(book, actor("Pilot Kessler", generic=True), None)
        assert "Pilot Kessler" in book.names()


class TestTheBookStaysSmall:

    def test_an_evening_of_trading_adds_nobody(self, book):
        for name in ("June Parr", "Arnold Trent", "Carmen York",
                     "Lorene Saxon", "Margot Mead", "DiMA"):
            observe_character(book, actor(name), None)
        observe_character(book, actor("Curie"), None)
        assert book.names() == ["Curie"]
