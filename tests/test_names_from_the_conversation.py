"""Names come from who is in the conversation, never from a fixed list: any player's pilot and companions."""
from types import SimpleNamespace

from src import flight_command as fc
from src.reading import wants_read_aloud


class TestThePilotsName:

    def teardown_method(self):
        fc.set_pilot_names([])

    def test_any_pilot_name_and_its_misheard_forms_are_filler(self):
        fc.set_pilot_names(["Pilot Marlowe"])
        assert fc.resolve_order("Marlowe, land").plugin == "land"
        assert fc.resolve_order("Pilot Marlowe's, patrol this area", named=False).plugin == "patrol"
        fc.set_pilot_names(["Pilot Reyes"])
        assert fc.resolve_order("Reys, land now").plugin == "land"           # "es" heard as "s"

    def test_a_name_that_is_not_the_pilots_is_not_filler(self):
        fc.set_pilot_names(["Pilot Marlowe"])
        assert fc.resolve_order("Reyes, land") is None

    def test_the_forms(self):
        assert {"reyes", "reyes's", "reys"} <= fc.name_forms(["Pilot Reyes"])
        assert {"kessler", "kessler's"} <= fc.name_forms(["Pilot Kessler"])
        assert "pilot" not in fc.name_forms(["Pilot Kessler"])

    def test_a_place_after_the_name_still_resolves(self):
        fc.set_pilot_names(["Pilot Marlowe"])
        assert fc.resolve_destination("Marlowe, Goodneighbor", ["Goodneighbor", "Sanctuary Hills"]).name == "Goodneighbor"


class TestWhoeverIsAddressed:

    def test_a_leading_name_is_not_part_of_the_request(self):
        for said in ("Marlowe, read it out", "Hey Lucy Abernathy, read it out", "read it out"):
            assert wants_read_aloud(said), said


class TestAHitOnAnyoneHere:

    def _filter(self, names, events):
        from src.conversation.conversation import Conversation
        conv = Conversation.__new__(Conversation)
        conv._Conversation__context = SimpleNamespace(npcs_in_conversation=SimpleNamespace(
            get_all_characters=lambda: [SimpleNamespace(name=n, is_player_character=False) for n in names]))
        return conv._Conversation__filter_and_merge_events(events)

    def test_kept_for_someone_in_the_conversation(self):
        event = "A raider hit Marlowe and Marlowe is crippled."
        assert self._filter(["Marlowe"], [event]) == [event]

    def test_not_for_someone_elsewhere(self):
        assert self._filter(["Lucy"], ["A raider hit Marlowe and Marlowe is crippled."]) == []


def test_a_misheard_fly_us_to_is_still_a_flight():
    """Speech recognition can hear "Fly us to X" as "Flyers to X"."""
    assert fc.resolve_destination("Flyers to Jamaica Plain", ["Jamaica Plain", "Sanctuary Hills"]).name == "Jamaica Plain"


def test_a_course_set_in_the_air_is_not_a_take_off():
    d = fc.Destination("Jamaica Plain", "settlement")
    assert "takes off" in fc.confirmed_event(d)
    airborne = fc.confirmed_event(d, airborne=True)
    assert "takes off" not in airborne and "already in the air" in airborne


def test_a_drunk_moment_is_a_reason_to_speak_unprompted():
    """A noise or spew happens while the player is quiet: the witness's turn must carry it."""
    from src.event_priority import worth_an_unprompted_line
    for event in ("Deacon let out a loud fart in his sleep. Marlowe was close enough to hear it and has come over: "
                  "Marlowe speaks first, reacting to it in a few words, in character.",
                  "Deacon was sick on the ground.", "Deacon came round with a hangover.",
                  "Deacon slumped down on the ground, blind drunk and barely conscious."):
        assert worth_an_unprompted_line(event), event
    assert not worth_an_unprompted_line("Deacon equipped Combat Armor Chest Piece")
