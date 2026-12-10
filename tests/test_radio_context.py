from src.radio_context import describe_radio
"""Nearby workshop-built radios.

Papyrus scans for radio receivers near the NPC and reports the nearest one that
is switched on. State and station both come from the base object: the game swaps
between paired ON/OFF activators when a radio is toggled."""


class TestParsing:

    def test_no_radio_gives_nothing(self):
        from src.radio_context import describe_radio
        assert describe_radio("") == ""
        assert describe_radio(None) == ""

    def test_station_alone_is_described(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity")
        assert "Diamond City Radio" in out

    def test_unknown_station_is_ignored_not_guessed(self):
        from src.radio_context import describe_radio
        assert describe_radio("station:somemodradio") == ""

    def test_classical_station_named_for_what_it_plays(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:institute")
        assert "classical" in out.lower()
        assert "Institute Radio" in out


class TestInstituteOffAir:
    """Destroying the Institute takes its station off air permanently. A
    receiver left switched on is then broadcasting nothing, and NPCs must not
    be told music is playing."""

    def test_institute_suppressed_once_destroyed(self):
        from src.radio_context import describe_radio
        assert describe_radio("station:institute", institute_destroyed=True) == ""

    def test_other_stations_unaffected_by_institute_falling(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity", institute_destroyed=True)
        assert "Diamond City Radio" in out


class TestSongIndex:
    """CurrentSong is an int the station quest tracks. Titles need a per-station
    lookup built from the ESM; until one exists the index must not leak."""

    def test_bare_index_is_never_shown_to_the_llm(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:7")
        assert "7" not in out
        assert "Diamond City Radio" in out

    def test_known_title_is_used_when_mapped(self):
        from src.radio_context import describe_radio, SONG_TITLES
        SONG_TITLES.setdefault("diamondcity", {})[7] = "Atom Bomb Baby"
        try:
            out = describe_radio("station:diamondcity|song:7")
            assert "Atom Bomb Baby" in out
        finally:
            SONG_TITLES["diamondcity"].pop(7, None)


class TestInstituteDetectionFromMilestones:
    """Whether the Institute fell is already known - it is one of the milestone
    quests the world-facts system tracks. No new plumbing from the game."""

    def test_any_nuclear_option_ending_counts_as_destroyed(self):
        from src.radio_context import institute_is_destroyed
        for formid in ("0010C64A", "0010C64B", "0010C64C"):
            assert institute_is_destroyed({str(int(formid, 16))}) is True

    def test_institute_intact_by_default(self):
        from src.radio_context import institute_is_destroyed
        assert institute_is_destroyed(set()) is False

    def test_unrelated_completed_quests_do_not_count(self):
        from src.radio_context import institute_is_destroyed
        shadow_of_steel = str(int("0002BF21", 16))
        assert institute_is_destroyed({shadow_of_steel}) is False


class TestDiamondCitySongTable:
    """Built from the ESM: each Travis intro INFO carries a script fragment that
    assigns CurrentSong, and its response text names the track."""

    def test_table_is_loaded(self):
        from src.radio_context import SONG_TITLES
        assert len(SONG_TITLES.get("diamondcity", {})) > 30

    def test_a_known_index_resolves(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:36")
        assert "Atom Bomb Baby" in out

    def test_titles_are_readable_not_edids(self):
        from src.radio_context import SONG_TITLES
        for title in SONG_TITLES["diamondcity"].values():
            assert "MUSRadio" not in title
            assert title == title.strip() and len(title) > 3

    def test_indices_without_a_mapping_still_degrade(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:9999")
        assert "Diamond City Radio" in out and "9999" not in out


class TestPhrasing:
    def test_artist_and_title_read_naturally(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:36")
        assert 'The Five Stars, "Atom Bomb Baby"' in out
        assert '"The Five Stars - ' not in out


class TestTheTrackIsStatedAsFact:
    """A passing mention gets overridden by the model's own knowledge of the era:
    told "Johnny Mercer, Personality" it answered "It's called Cheek to Cheek".
    The line has to read as the authority on what is playing, not as flavour."""

    def test_line_instructs_rather_than_merely_mentions(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:21")
        assert "Personality" in out
        assert "asked" in out.lower()
        assert "no other" in out.lower() or "only" in out.lower()

    def test_stationonly_line_has_no_such_claim(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:freedom")
        assert "no other" not in out.lower()


class TestUnknownTrackIsAdmitted:
    """Five Diamond City indices have no mapping. Falling back to the station
    name alone leaves the LLM free to invent a title - it answered "Cheek to
    Cheek" for a track it had no name for. The NPC must be told it does not
    know."""

    def test_unmapped_index_tells_the_npc_it_does_not_know(self):
        from src.radio_context import describe_radio, SONG_TITLES
        unmapped = next(i for i in range(1, 47) if i not in SONG_TITLES["diamondcity"])
        out = describe_radio(f"station:diamondcity|song:{unmapped}").lower()
        assert "do not" in out or "don't" in out or "not know" in out
        assert str(unmapped) not in out

    def test_mapped_index_makes_no_such_disclaimer(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:diamondcity|song:36").lower()
        assert "atom bomb baby" in out
        assert "do not know" not in out

    def test_station_with_no_song_data_is_unaffected(self):
        from src.radio_context import describe_radio
        out = describe_radio("station:freedom").lower()
        assert "do not know" not in out


class TestMagnoliaBlock:
    """Indices 41-45 are one singer's five songs in alphabetical order. 41, 42 and
    45 were confirmed from titles quoted in Travis's intros; 43 and 44 are the
    two remaining songs, in the same order."""

    def test_all_five_magnolia_indices_mapped(self):
        from src.radio_context import SONG_TITLES
        dc = SONG_TITLES["diamondcity"]
        for i in range(41, 46):
            assert i in dc, f"index {i} unmapped"
            assert "magnolia" in dc[i].lower()

    def test_no_duplicate_magnolia_titles(self):
        from src.radio_context import SONG_TITLES
        titles = [SONG_TITLES["diamondcity"][i] for i in range(41, 46)]
        assert len(set(titles)) == 5

class TestUnpromptedChatter:
    """The RADIO section goes into every prompt while a radio is in range, so
    the LLM is continually reminded of it and keeps remarking on the station and
    whether it is on. It should be background the NPC can draw on if asked, not
    a standing invitation to comment - the same restriction the vision action
    needed for the same reason.
    """

    def test_the_line_tells_the_npc_not_to_raise_it(self):
        out = describe_radio("station:diamondcity|song:1")
        assert "unless" in out.lower() or "do not bring" in out.lower(), out

    def test_silence_is_still_silent(self):
        assert describe_radio(None) == ""
        assert describe_radio("") == ""


class TestDistanceGating:
    """A radio 10m away should not be part of the conversation.

    The Papyrus sweep looks 20 metres out, so a receiver across the
    settlement was described as though the NPC were standing next to it and
    they brought it up immediately.
    """

    def test_a_radio_in_the_room_is_described(self):
        from src.radio_context import describe_radio
        assert describe_radio("station:diamondcity|song:15|dist:150")

    def test_a_radio_across_the_settlement_is_not(self):
        from src.radio_context import describe_radio
        # 15 m and 25 m: out of knowledge altogether, so NPCs do not
        # narrate a set the player is walking past (see
        # test_radio_switch_spam.py).
        assert describe_radio("station:diamondcity|song:15|dist:1200") == ""
        assert describe_radio("station:diamondcity|song:15|dist:2000") == ""

    def test_the_boundary_is_five_metres(self):
        from src.radio_context import describe_radio, AUDIBLE_RADIO_DISTANCE, METRE
        # Twenty metres (the whole Papyrus sweep) was too far; two metres was
        # too short - a radio in the settlement was never mentioned at all.
        assert 4.9 * METRE < AUDIBLE_RADIO_DISTANCE <= 5.0 * METRE
        assert describe_radio(f"station:freedom|dist:{AUDIBLE_RADIO_DISTANCE - 1}")
        assert describe_radio(f"station:freedom|dist:{AUDIBLE_RADIO_DISTANCE + 1}") == ""

    def test_without_a_distance_it_still_describes(self):
        # Older Papyrus builds send no distance; behaviour must not change
        # for them.
        from src.radio_context import describe_radio
        assert describe_radio("station:diamondcity|song:15")


class TestRadioWithinArmsReach:
    """A radio you are standing over is worth a word.

    Within about a metre an NPC may comment on it. Further off it stays
    background nobody raises; past five metres it is not known at all.
    """

    def test_a_radio_at_arms_reach_may_be_remarked_on(self):
        from src.radio_context import describe_radio
        described = describe_radio("station:diamondcity|song:15|dist:60")
        assert "do not bring the radio up" not in described.lower()

    def test_across_the_room_it_is_known_but_not_raised(self):
        # 3.8 m: inside the five-metre earshot.
        # They know what is on and will answer, but do not raise it.
        from src.radio_context import describe_radio
        described = describe_radio("station:diamondcity|song:15|dist:300")
        assert "Diamond City Radio" in described
        assert "do not bring the radio up" in described.lower()

    def test_beyond_earshot_it_is_not_known_at_all(self):
        # 7.6 m: past the five-metre limit.
        from src.radio_context import describe_radio
        assert describe_radio("station:diamondcity|song:15|dist:600") == ""

    def test_the_track_is_still_named_at_arms_reach(self):
        from src.radio_context import describe_radio
        assert "Diamond City Radio" in describe_radio("station:diamondcity|song:15|dist:60")


class TestWhatCarriesDownTheLine:
    """A microphone picks up a radio playing beside the player.

    Suppressing it entirely was an over-correction: on a call, sound at the
    player's end carries (as gunfire does), only sight does not. So the set
    on the table is heard over the line; the one across the settlement is
    not.
    """

    def test_a_radio_beside_the_player_carries(self):
        from src.radio_context import describe_radio
        described = describe_radio("station:diamondcity|song:26|dist:60",
                                   radio_call=True)
        assert described
        assert "over the" in described.lower() or "line" in described.lower()

    def test_a_radio_across_the_room_does_not_carry(self):
        # Beyond 3 m nothing reaches the microphone at all.
        from src.radio_context import describe_radio
        assert describe_radio("station:diamondcity|song:26|dist:500",
                              radio_call=True) == ""

    def test_across_the_settlement_certainly_does_not(self):
        from src.radio_context import describe_radio
        assert describe_radio("station:diamondcity|song:26|dist:1036",
                              radio_call=True) == ""

    def test_in_person_behaviour_is_unchanged(self):
        from src.radio_context import describe_radio
        # 1.5 m in person: known. 13 m: not known at all.
        assert describe_radio("station:diamondcity|song:26|dist:118")
        assert describe_radio("station:diamondcity|song:26|dist:1036") == ""


class TestFaintPickupOnACall:
    """Between arm's reach and the edge of hearing, a mic picks the radio up
    only sometimes.

    The roll is deterministic on the station and track, not random per poll:
    the context is rebuilt every few seconds, so a fresh roll each time would
    both flicker and fire almost every call.
    """

    def _heard(self, dist, station="diamondcity", song=26):
        from src.radio_context import describe_radio
        return bool(describe_radio(f"station:{station}|song:{song}|dist:{dist}",
                                   radio_call=True))

    def test_arms_reach_always_carries(self):
        assert self._heard(60)

    def test_beyond_hearing_never_carries(self):
        assert not self._heard(1200)

    def test_the_middle_is_the_same_answer_every_time(self):
        # Stable while the same track plays - no flickering mid-call.
        answers = {self._heard(230) for _ in range(20)}
        assert len(answers) == 1

    def test_the_middle_band_carries_about_a_quarter_of_the_time(self):
        # 3 m on a call is a 25% band: half the in-person figure, because a
        # handset mic rejects ambient sound.
        carried = sum(self._heard(230, song=s) for s in range(100))
        assert 15 <= carried <= 40, f"{carried}/100 carried - meant to be ~25%"

    def test_a_carried_one_is_still_not_raised_unprompted(self):
        from src.radio_context import describe_radio
        for song in range(100):
            out = describe_radio(f"station:diamondcity|song:{song}|dist:300",
                                 radio_call=True)
            if out:
                assert "do not bring the radio up" in out.lower()
                return
