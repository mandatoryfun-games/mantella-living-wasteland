"""WRVR, text stage: the record library, Rex, and the running order of a stretch of airtime.

Driven through the real program with a stand-in model that records what it was asked, so these check what
reaches the model and what comes back on air - not how the code is written.
"""
import random

import pytest

from src.radio_news import program, rex
from src.radio_news.facts import NewsFact
from src.radio_news.songs import (BACKLOT, CLASSICAL, DIAMOND_CITY, Rotation, library_from_paths, song_from_path,
                                  words)

DCR = "Sound\\FX\\MUS\\Radio\\DiamondCity\\"
INST = "Sound\\FX\\MUS\\Radio\\Institute\\"
BACK = "Sound\\fx\\mus\\radio\\BacklotRadio\\"


class TestTheRecordLibrary:

    def test_diamond_city_names_give_artist_and_title(self):
        s = song_from_path(DCR + "MUS_Radio_Diamond_BettyHutton_HesADemon.xwm")
        assert (s.title, s.artist, s.source) == ("He's A Demon", "Betty Hutton", DIAMOND_CITY)

    def test_classical_names_give_composer_and_piece(self):
        s = song_from_path(INST + "MUS_Institute_Brahms_TragicOvertureOp81.xwm")
        assert (s.title, s.artist, s.source) == ("Tragic Overture Op. 81", "Brahms", CLASSICAL)

    def test_backlot_names_give_title_and_artist_or_title_alone(self):
        s = song_from_path(BACK + "38. Rum And Coca-Cola - The Andrew Sisters.wav")
        assert (s.title, s.artist, s.source) == ("Rum And Coca-Cola", "The Andrew Sisters", BACKLOT)
        alone = song_from_path(BACK + "1. A Kiss to Build a Dream On.wav")
        assert (alone.title, alone.artist) == ("A Kiss to Build a Dream On", "")

    def test_titles_the_file_names_cut_short_are_billed_properly(self):
        s = song_from_path(DCR + "MUS_Radio_Diamond_TheInkSpots_IDontWantToSet.xwm")
        assert s.title == "I Don't Want to Set the World on Fire"
        assert song_from_path(INST + "MUS_Institute_RimskyKorsakov_Scheherezade.xwm").artist == "Rimsky-Korsakov"

    def test_the_alternate_edit_is_not_a_second_song(self):
        assert song_from_path(DCR + "MUS_Radio_Diamond_Dion_TheWandererXXX.xwm") is None

    def test_a_song_on_two_stations_counts_once(self):
        lib = library_from_paths([DCR + "MUS_Radio_Diamond_Dion_TheWanderer.xwm",
                                  "Sound\\FX\\MUS\\Radio\\Atomic\\MUS_Radio_Diamond_Dion_TheWanderer.xwm"])
        assert len(lib) == 1

    def test_anything_else_is_not_a_song(self):
        assert song_from_path("Sound\\FX\\UI\\PipBoy\\Radio\\StaticBursts\\burst01.xwm") is None

    def test_camel_case_becomes_words(self):
        assert words("WholeLottaShakinGoinOn") == "Whole Lotta Shakin' Goin' On"
        assert words("Rocket69") == "Rocket 69"


class TestTheRotation:

    @pytest.fixture
    def library(self):
        return library_from_paths(
            [DCR + f"MUS_Radio_Diamond_Artist{i}_Song{i}.xwm" for i in range(30)]
            + [INST + f"MUS_Institute_Composer{i}_Piece{i}.xwm" for i in range(10)]
            + [BACK + f"{i}. Tune {i} - Band {i}.wav" for i in range(20)])

    def test_no_record_comes_round_again_within_the_window(self, library):
        rot = Rotation(library, no_repeat=40, rng=random.Random(3))
        played = [rot.next().key for _ in range(41)]
        assert len(set(played)) == 41

    def test_every_station_gets_airtime(self, library):
        rot = Rotation(library, rng=random.Random(5))
        sources = {rot.next().source for _ in range(60)}
        assert sources == {DIAMOND_CITY, CLASSICAL, BACKLOT}

    def test_an_empty_library_plays_nothing(self):
        assert Rotation([]).next() is None


class Recorder:
    """A stand-in model: answers each call with a short line, optionally quoting the first Bard line offered."""

    def __init__(self, quote=False):
        self.calls, self.quote = [], quote

    def __call__(self, msgs):
        self.calls.append(msgs)
        user = msgs[-1]["content"]
        line = ""
        if self.quote and "quote only one of these lines" in user:
            line = user.split("quote only one of these lines")[1].split("\n- ")[1].split("\n")[0]
        return f"*Rex* speaks. {line}"


@pytest.fixture
def rotation():
    return Rotation(library_from_paths([DCR + f"MUS_Radio_Diamond_A{i}_S{i}.xwm" for i in range(20)]),
                    rng=random.Random(1))


NEWS = [NewsFact("event", "a certain traveller fought - drove off raiders", 100.0, "Greygarden")]
HISTORY = [NewsFact("from the archives", "a certain traveller saved - the caravan", 40.0, "", "about 2 months ago")]
ADVERTS = [NewsFact("advert", "Ada Vale sings as Doris Day at the bar, every night", None, "Greygarden")]


class TestTheRunningOrder:

    def test_the_first_airing_opens_with_the_debut_and_tells_the_rescue(self, rotation):
        segs = program.run(program.FIRST_AIRING, [], HISTORY, ADVERTS, rotation, Recorder(), random.Random(1))
        kinds = [s.kind for s in segs]
        assert kinds[0] == "debut" and "rescue" in kinds and "news" not in kinds

    def test_a_regular_stretch_has_the_news_a_look_back_and_an_advert(self, rotation):
        kinds = [s.kind for s in program.run(program.REGULAR, NEWS, HISTORY, ADVERTS, rotation, Recorder(),
                                             random.Random(1))]
        assert kinds[0] == "news" and "history" in kinds and "advert" in kinds and "debut" not in kinds

    def test_no_news_makes_it_a_quiet_stretch(self, rotation):
        kinds = [s.kind for s in program.run(program.REGULAR, [], HISTORY, ADVERTS, rotation, Recorder(),
                                             random.Random(1))]
        assert "news" not in kinds and kinds[0] == "history" and "rescue" in kinds

    def test_nothing_to_say_is_not_said(self, rotation):
        kinds = [s.kind for s in program.run(program.QUIET, [], [], [], rotation, Recorder(), random.Random(1))]
        assert "advert" not in kinds and "history" not in kinds

    def test_every_record_is_introduced_and_played(self, rotation):
        segs = program.run(program.REGULAR, NEWS, HISTORY, ADVERTS, rotation, Recorder(), random.Random(1))
        songs = [s for s in segs if s.kind == "song"]
        assert songs and all(s.song for s in songs)
        assert len({s.song.key for s in segs if s.song}) == len([s for s in segs if s.song])

    def test_what_goes_on_air_is_plain_speech(self, rotation):
        segs = program.run(program.QUIET, [], HISTORY, ADVERTS, rotation, Recorder(), random.Random(1))
        assert all("*" not in s.text for s in segs)


class TestRex:

    def test_every_segment_is_rex_under_the_station_rules(self, rotation):
        rec = Recorder()
        program.run(program.REGULAR, NEWS, HISTORY, ADVERTS, rotation, rec, random.Random(1))
        for msgs in rec.calls:
            assert "Rex Goodman" in msgs[0]["content"] and "never name" in msgs[0]["content"]

    def test_the_rescue_is_told_from_a_few_of_his_own_facts(self, rotation):
        rec = Recorder()
        program.run(program.QUIET, [], HISTORY, ADVERTS, rotation, rec, random.Random(2))
        rescue = next(m for m in rec.calls if "rescue from Trinity Tower" in m[0]["content"])[0]["content"]
        told = [f for f in rex.RESCUE_FACTS if f in rescue]
        assert len(told) == program.RESCUE_MOMENTS

    def test_only_genuine_bard_lines_are_offered_and_none_twice(self, rotation):
        rec = Recorder(quote=True)
        segs = program.run(program.REGULAR, NEWS, HISTORY, ADVERTS, rotation, rec, random.Random(4))
        offered = []
        for msgs in rec.calls:
            user = msgs[-1]["content"]
            if "quote only one of these lines" in user:
                block = user.split("quote only one of these lines")[1].split("Quote nothing else")[0]
                offered += [ln[2:].strip() for ln in block.splitlines() if ln.startswith("- ")]
        assert offered and set(offered) <= set(rex.BARD_LINES)
        said = [ln for ln in rex.BARD_LINES if any(ln in s.text for s in segs)]
        assert said and all(sum(ln in s.text for s in segs) == 1 for ln in said)

    def test_the_previous_stretch_is_passed_on(self, rotation):
        rec = Recorder()
        program.run(program.QUIET, [], HISTORY, ADVERTS, rotation, rec, random.Random(1),
                    earlier=["Last hour Rex compared the mutants to drama critics."])
        assert all("drama critics" in m[-1]["content"] for m in rec.calls)


class TestTheStationRemembers:
    """What has aired rests: news never comes back, adverts and look backs take turns, the debut airs once."""

    @pytest.fixture
    def library(self):
        return library_from_paths([DCR + f"MUS_Radio_Diamond_A{i}_S{i}.xwm" for i in range(60)])

    def adverts(self):
        return [NewsFact("advert", f"Singer {i} sings as Act {i} at the bar, every night", None, "") for i in range(3)]

    def test_the_debut_airs_once_then_news_then_quiet(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        log = StationLog(tmp_path / "wrvr.db")
        two_looks = HISTORY + [NewsFact("from the archives", "a certain traveller found - the old vault", 20.0, "",
                                        "about 3 months ago")]
        firsts = [program.air(log, NEWS, two_looks, self.adverts(), library, Recorder(), random.Random(i))[0].kind
                  for i in range(3)]
        assert firsts == ["debut", "news", "history"]      # the second look back, the first is resting

    def test_news_is_never_read_twice(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        log = StationLog(tmp_path / "wrvr.db")
        program.air(log, [], [], [], library, Recorder(), random.Random(0))             # the debut
        assert [s.kind for s in program.air(log, NEWS, [], [], library, Recorder(), random.Random(1))][0] == "news"
        assert "news" not in [s.kind for s in program.air(log, NEWS, [], [], library, Recorder(), random.Random(2))]

    def test_adverts_take_turns_and_rest(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        log = StationLog(tmp_path / "wrvr.db")
        aired = []
        for i in range(4):
            segs = program.air(log, [], [], self.adverts(), library, Recorder(), random.Random(i))
            aired += [f.text for s in segs if s.kind == "advert" for f in s.facts]
        assert aired[:3] == sorted(set(aired[:3]), key=aired.index) and len(set(aired[:3])) == 3
        assert aired[3] == aired[0]                        # back after resting three stretches

    def test_the_rescue_story_is_rationed(self, tmp_path, library):
        from src.radio_news.station_log import StationLog, RESCUE_EVERY
        log = StationLog(tmp_path / "wrvr.db")
        told = [any(s.kind == "rescue" for s in program.air(log, [], [], [], library, Recorder(), random.Random(i)))
                for i in range(RESCUE_EVERY + 1)]
        assert told[0] and not any(told[1:RESCUE_EVERY]) and told[RESCUE_EVERY]

    def test_no_record_repeats_across_stretches(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        log = StationLog(tmp_path / "wrvr.db")
        played = []
        for i in range(3):
            played += [s.song.key for s in program.air(log, [], HISTORY, [], library, Recorder(), random.Random(i))
                       if s.song]
        assert len(played) == len(set(played))

    def test_bard_lines_rest_across_stretches(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        log = StationLog(tmp_path / "wrvr.db")
        first = program.quotes_in(program.air(log, [], HISTORY, [], library, Recorder(quote=True), random.Random(1)))
        second = program.quotes_in(program.air(log, [], HISTORY, [], library, Recorder(quote=True), random.Random(2)))
        assert first and second and not set(first) & set(second)

    def test_the_log_survives_a_restart(self, tmp_path, library):
        from src.radio_news.station_log import StationLog
        path = tmp_path / "wrvr.db"
        program.air(StationLog(path), NEWS, [], [], library, Recorder(), random.Random(0))
        again = StationLog(path)
        assert again.debuted and again.stretch == 1 and again.songs and again.said
