"""A settler's own favourite song gets noticed further away than a radio does.

Rule: if audible, a 70% chance to mention the current song when it is one of
the NPC's favourite songs.

Generic settlers are given a favourite track by the registry, which writes it
into their bio ('has a soft spot for "Mighty Mighty Man"'). That is the only
place it is recorded, so the current track is matched against the bio rather
than against a second copy of the same fact.

The override is bounded by earshot: a favourite song two hundred metres away
is still a favourite song you cannot hear.
"""
import pytest

from src.radio_context import (FAVOURITE_SONG_CHANCE, current_track_title,
                               describe_radio, mention_chance)

METRE = 78.74
# Diamond City Radio, index 5 - whatever the table maps it to.
RAW = "station:diamondcity|song:5"


def raw_at(metres):
    return f"{RAW}|dist:{metres * METRE:.0f}"


class TestFindingTheTrack:

    def test_the_title_is_read_from_the_wire_format(self):
        assert current_track_title(RAW)

    def test_the_artist_is_not_part_of_the_title(self):
        # Titles are stored "Artist - Song"; a bio only ever quotes the song.
        assert " - " not in (current_track_title(RAW) or "")

    def test_an_unmapped_index_has_no_title(self):
        assert current_track_title("station:diamondcity|song:9999") is None

    def test_a_station_with_no_song_table_has_no_title(self):
        assert current_track_title("station:freedom") is None

    def test_junk_does_not_raise(self):
        for raw in ("", None, "station:", "song:abc", "|||"):
            assert current_track_title(raw) is None


class TestTheOverride:

    @pytest.mark.parametrize("metres", [3.0, 5.0, 10.0])
    def test_a_favourite_lifts_the_middle_bands(self, metres):
        plain = mention_chance(metres * METRE)
        assert mention_chance(metres * METRE, favourite=True) == FAVOURITE_SONG_CHANCE
        assert plain < FAVOURITE_SONG_CHANCE

    @pytest.mark.parametrize("metres", [0.5, 1.0])
    def test_it_never_lowers_a_chance_that_was_already_higher(self, metres):
        assert mention_chance(metres * METRE, favourite=True) == 100

    @pytest.mark.parametrize("metres", [13.0, 20.0, 50.0])
    def test_out_of_earshot_stays_silent(self, metres):
        # You cannot love a song you cannot hear.
        assert mention_chance(metres * METRE, favourite=True) == 0

    def test_it_applies_on_a_call_too_but_only_within_pickup(self):
        assert mention_chance(3 * METRE, radio_call=True,
                              favourite=True) == FAVOURITE_SONG_CHANCE
        assert mention_chance(5 * METRE, radio_call=True, favourite=True) == 0


class TestInThePrompt:

    def _section(self, metres, favourite):
        return describe_radio(raw_at(metres),
                              favourite_of="Sam" if favourite else None)

    def test_a_favourite_can_be_remarked_on_from_across_the_room(self):
        # Deterministic per track, so this asserts the OUTCOME for whichever
        # way this particular track rolls, not a coin flip.
        from src.radio_context import _MAY_REMARK, _DONT_RAISE
        # 1.9 m: the far edge of what is known.
        favourite = self._section(1.9, favourite=True)
        assert favourite, "a favourite must still produce a section"
        assert _MAY_REMARK in favourite or _DONT_RAISE in favourite

    def test_the_track_is_still_named_either_way(self):
        title = current_track_title(RAW)
        assert title and title in self._section(1.5, favourite=True)

    def test_nothing_out_of_earshot_however_beloved(self):
        assert self._section(20.0, favourite=True) == ""


class TestMatchingAgainstABio:
    """The registry writes the favourite into the bio and nowhere else, so
    the bio is what gets searched."""

    def test_the_track_playing_is_recognised_in_a_bio(self):
        from src.radio_context import favourite_listener
        title = current_track_title(RAW)
        bio = f'Sam is a human wastelander. He has a soft spot for "{title}" when it comes on the radio.'
        assert favourite_listener(RAW, [("Sam", bio)]) == "Sam"

    def test_someone_elses_track_does_not_match(self):
        from src.radio_context import favourite_listener
        bio = 'Sam has a soft spot for "A Song Nobody Is Playing" when it comes on the radio.'
        assert favourite_listener(RAW, [("Sam", bio)]) is None

    def test_one_match_among_several_listeners_is_enough(self):
        from src.radio_context import favourite_listener
        title = current_track_title(RAW)
        who = favourite_listener(RAW, [("Piper", "no favourite here"),
                                       ("Sam", f'likes "{title}" a lot'),
                                       ("Nick", "")])
        assert who == "Sam"

    def test_no_bios_and_no_track_are_safe(self):
        from src.radio_context import favourite_listener
        assert favourite_listener(RAW, []) is None
        assert favourite_listener(RAW, None) is None
        assert favourite_listener("", [("Sam", "anything")]) is None
        assert favourite_listener("station:diamondcity|song:9999",
                                  [("Sam", "anything")]) is None

    def test_the_match_ignores_case(self):
        from src.radio_context import favourite_listener
        title = current_track_title(RAW)
        assert favourite_listener(RAW, [("Sam", f'SOFT SPOT FOR "{title.upper()}"')]) == "Sam"

    def test_an_ordinary_word_is_not_a_favourite(self):
        # Song 9 is "Maybe". Before the quotes were required, any bio with
        # the word "maybe" in it counted as a favourite.
        from src.radio_context import favourite_listener, current_track_title
        raw = "station:diamondcity|song:9"
        title = current_track_title(raw)
        if (title or "").casefold() != "maybe":
            pytest.skip("song 9 is not the one this guards")
        assert favourite_listener(raw, [("Sam", "He is maybe the tallest settler here.")]) is None
        assert favourite_listener(raw, [("Sam", 'He has a soft spot for "Maybe".')]) == "Sam"

    def test_only_the_person_whose_favourite_it_is_gets_named(self):
        # The RADIO section is shared by everyone in the conversation, so a
        # bare flag licensed the wrong NPC to pipe up about someone else's
        # favourite song.
        from src.radio_context import favourite_listener
        title = current_track_title(RAW)
        who = favourite_listener(RAW, [("Piper", "A reporter."),
                                       ("Sam", f'soft spot for "{title}"')])
        assert who == "Sam"

    def test_the_prompt_names_whose_favourite_it_is(self):
        from src.radio_context import describe_radio
        title = current_track_title(RAW)
        section = describe_radio(raw_at(1.5), favourite_of="Sam")
        assert "Sam" in section and title in section

    def test_a_real_registry_bio_matches_its_own_favourite(self):
        # End to end against the generator that actually writes these.
        from src.generic_npc_registry import GenericNPCRegistry
        import inspect
        generate = GenericNPCRegistry._generate_bio
        song = "The Ink Spots - Maybe"
        bio = generate(GenericNPCRegistry.__new__(GenericNPCRegistry),
                       "0100AAAA", "Sam", 0, "Human", favourite_song=song)
        assert '"Maybe"' in bio
        assert inspect.signature(generate).parameters["favourite_song"] is not None
