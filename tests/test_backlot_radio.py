"""Backlot Radio (the mod, BacklotRadio.esp) gets the treatment Atomic Radio has: a
settlement radio tuned to it is recognised, named, and - because its station quest
keeps a CurrentSong the way Diamond City's does - the track that is on is named too."""
import pathlib
import re

from src.owr_stations import STATIONS as OWR_STATIONS
from src.radio_context import SONG_TITLES, STATIONS, current_track_title, describe_radio
from src.radio_songs import BACKLOT_SONGS

PSC = pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc"


class TestTheStation:

    def test_it_is_named_with_what_it_plays(self):
        name, blurb = STATIONS["backlot"]
        assert name == "Backlot Radio"
        assert "Ms. Marquee" in blurb
        text = describe_radio("station:backlot|dist:60")
        assert "Backlot Radio" in text

    def test_it_does_not_take_an_old_world_radio_code(self):
        assert "backlot" not in {s.code.lower() for s in OWR_STATIONS}


class TestTheTrack:

    def test_every_song_of_the_station_has_a_title(self):
        assert sorted(BACKLOT_SONGS) == list(range(1, 56))
        assert all(t.strip() and "`" not in t and "  " not in t for t in BACKLOT_SONGS.values())
        assert SONG_TITLES["backlot"] == BACKLOT_SONGS

    def test_the_track_that_is_on_is_named(self):
        text = describe_radio("station:backlot|song:5|dist:60")
        assert "Backlot Radio" in text
        assert "Johnny Frank" in text and "All Right Louis Drop the Gun" in text
        assert current_track_title("station:backlot|song:36") == "Planting Rice"      # the song half, as spoken

    def test_a_song_without_an_artist_still_reads_as_a_title(self):
        text = describe_radio("station:backlot|song:1|dist:60")
        assert '"A Kiss to Build a Dream On"' in text

    def test_a_number_without_a_title_is_never_shown(self):
        text = describe_radio("station:backlot|song:99|dist:60")
        assert "Backlot Radio" in text and "99" not in text
        assert "not sure" in text


class TestTheGameSide:
    """The script must send what the server reads, and look for the mod's own objects."""

    def test_the_script_reports_the_station_and_its_song(self):
        src = PSC.read_text(encoding="utf-8")
        assert 'data = "station:backlot"' in src
        assert 'CastAs("RadioBacklotScript")' in src and 'GetPropertyValue("CurrentSong")' in src
        # both receivers (on / off) are looked for when playing and when silent
        for form in ("0x000F9D", "0x000F9E"):
            assert len(re.findall(form + r', "BacklotRadio\.esp"', src)) == 2, form
        assert 'GetFormFromFile(0x000FA0, "BacklotRadio.esp") as Quest' in src

    def test_no_song_goes_out_before_one_has_played(self):
        # CurrentSong is 0 until the first introduction: the script sends a song only above 0
        src = PSC.read_text(encoding="utf-8")
        assert "if blSong > 0" in src
