"""(v155) "What's this song?" is answered with the track as that turn's event. The RADIO section of the system
prompt already said which track was on and to name it, and both companions answered "I'm not sure" twice in one
evening - a direct question gets the fact on the turn it is asked."""
import pytest

from src import radio_context as rc

STATION = next(iter(rc.SONG_TITLES))
INDEX, TITLE = next(iter(rc.SONG_TITLES[STATION].items()))
RAW = f"station:{STATION}|song:{INDEX}|dist:120|on:1"


class TestTheQuestion:

    @pytest.mark.parametrize("line", ["Does anyone know what this song is called?", "What's this song?",
                                      "What is that tune?", "Who's singing this?", "What's playing?",
                                      "Do you know this one?", "What's the name of this track?"])
    def test_asks(self, line):
        assert rc.asks_whats_playing(line), line

    @pytest.mark.parametrize("line", ["I like this song.", "Turn the radio off.", "Sing us a song, Curie.",
                                      "What's the plan?", "Who's this coming up the road?"])
    def test_does_not_ask(self, line):
        assert not rc.asks_whats_playing(line), line


class TestTheAnswer:

    def test_the_track_on_the_radio_in_range(self):
        event = rc.whats_playing_event(RAW)
        artist, _, song = TITLE.rpartition(" - ")
        assert f'"{song}"' in event and artist in event and "say so plainly" in event
        assert rc.STATIONS[STATION][0] in event

    def test_no_radio_in_range_is_no_event(self):
        assert rc.whats_playing_event("") is None and rc.whats_playing_event(None) is None

    def test_an_unknown_song_says_nobody_knows(self):
        event = rc.whats_playing_event(f"station:{STATION}|song:99999|dist:120|on:1")
        assert "Nobody here knows the name" in event and "rather than guess" in event
