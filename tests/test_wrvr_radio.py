"""A settlement radio tuned to WRVR (the station this project builds, WRVR.esp) is recognised like Backlot's:
the station is named, the record Rex has on is named, and the game-side scan looks for the station's own
receivers and song counter. And a companion who arrives after a radio summons is put into the conversation
with the player, or opens one, with a line that has them announce themselves."""
import pytest
import json
import pathlib
import re

from src.event_priority import worth_an_unprompted_line
from src.owr_stations import STATIONS as OWR_STATIONS
from src.radio_context import SONG_TITLES, STATIONS, RadioSwitchWatch, current_track_title, describe_radio
from src.radio_songs import WRVR_SONGS

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONVERSATION_PSC = ROOT / "papyrus" / "MantellaConversation.psc"
REPOSITORY_PSC = ROOT / "papyrus" / "MantellaRepository.psc"
STATION_SCRIPT = ROOT / "tools" / "wrvr" / "script.json"


class TestTheStation:

    def test_it_is_named_with_rex_and_what_he_plays(self):
        name, blurb = STATIONS["wrvr"]
        assert name == "WRVR"
        assert "Rex Goodman" in blurb and "news" in blurb
        text = describe_radio("station:wrvr|dist:60")
        assert "WRVR" in text and "Rex Goodman" in text

    def test_it_does_not_take_an_old_world_radio_code(self):
        assert "wrvr" not in {s.code.lower() for s in OWR_STATIONS}

    def test_switching_it_on_names_the_station(self):
        watch = RadioSwitchWatch(cooldown=0)
        assert watch.observe("", "", now=0) is None                       # baseline
        event = watch.observe("none", "station:wrvr|song:3|dist:60", now=1)
        assert event is not None and "WRVR" in event


class TestTheRecord:

    def test_every_record_of_the_station_has_a_title(self):
        assert sorted(WRVR_SONGS) == list(range(1, len(WRVR_SONGS) + 1))
        assert all(t.strip() and "`" not in t and "  " not in t for t in WRVR_SONGS.values())
        assert SONG_TITLES["wrvr"] == WRVR_SONGS

    @pytest.mark.private_files
    def test_the_table_is_the_station_script_in_order(self):
        # the station's song scene plays song n when CurrentSong == n, and n is the entry's place in its script
        songs = json.loads(STATION_SCRIPT.read_text(encoding="utf-8"))["songs"]
        assert len(songs) == len(WRVR_SONGS)
        for s in songs:
            title = WRVR_SONGS[s["n"]]
            assert title.endswith(" ".join(s["title"].split()))          # one record's title has a doubled space
            if s.get("artist"):
                assert title.startswith(" ".join(s["artist"].split()))

    def test_the_record_that_is_on_is_named(self):
        text = describe_radio("station:wrvr|song:1|dist:60")
        assert "WRVR" in text
        assert "Billie Holiday" in text and "Crazy He Calls Me" in text
        assert current_track_title("station:wrvr|song:1") == "Crazy He Calls Me"      # the song half, as spoken

    def test_a_record_with_two_artists_keeps_its_title(self):
        # the last " - " splits artist from title: a two-artist credit must not land in the song name
        two_artists = [n for n, t in WRVR_SONGS.items() if t.count(" - ") > 1]
        assert two_artists
        for n in two_artists:
            spoken = current_track_title(f"station:wrvr|song:{n}")
            assert spoken and " - " not in spoken

    def test_a_number_without_a_title_is_never_shown(self):
        text = describe_radio("station:wrvr|song:999|dist:60")
        assert "WRVR" in text and "999" not in text
        assert "not sure" in text


class TestTheGameSide:
    """The script must send what the server reads, and look for the station's own objects."""

    def test_the_script_reports_the_station_and_its_record(self):
        src = CONVERSATION_PSC.read_text(encoding="utf-8")
        assert 'data = "station:wrvr"' in src
        assert 'CastAs("WRVRQuest")' in src and 'GetFormFromFile(0x000801, "WRVR.esp") as Quest' in src
        # both receivers (on / off) are looked for when playing and when silent
        for form in ("0x000806", "0x000807"):
            assert len(re.findall(form + r', "WRVR\.esp"', src)) == 2, form
        assert "if wrvrSong > 0" in src            # CurrentSong is 0 until Rex's first introduction

    @pytest.mark.private_files
    def test_the_receiver_ids_are_the_station_build_s(self):
        # tools/wrvr/build.py: own records are 0x02000800.. in the order (REF, QUEST, TOPIC, FIRST_SEGMENT,
        # SCENE, DISPLAY, RECEIVER_ON, RECEIVER_OFF, ...) - the quest is 0x801, the receivers 0x806 and 0x807
        build = (ROOT / "tools" / "wrvr" / "build.py").read_text(encoding="utf-8")
        names = re.search(r"\((REF, QUEST, TOPIC, [^)]*)\) = \(OWN \| i for i in range\(0x800", build).group(1)
        order = [n.strip() for n in names.split(",")]
        assert order.index("QUEST") == 1 and order.index("RECEIVER_ON") == 6 and order.index("RECEIVER_OFF") == 7


class TestTheArrival:
    """Summoned over the radio and arrived: into the player's conversation, or a new one, with a greeting."""

    def test_the_arrival_joins_or_opens_a_conversation(self):
        src = REPOSITORY_PSC.read_text(encoding="utf-8")
        arrive = src[src.index("Function ArriveCompanion("):src.index("Function GreetOnArrival(")]
        assert "GreetOnArrival(who)" in arrive
        # after the recruit or the walk: a non-companion's walk is latent and ends beside the player
        assert arrive.index("PathToReference(player") < arrive.index("GreetOnArrival(who)")
        greet = src[src.index("Function GreetRetry("):src.index("EndFunction", src.index("Function GreetRetry("))]
        assert "conversation.AddActorsToConversation(toAdd)" in greet
        assert "conversation.StartConversationWithEvent(pair, ArrivalGreeting(name))" in greet
        assert "conversation.Start()" in greet
        # never into a radio call
        assert "conversation.IsRadioCall()" in greet
        # a conversation still ending is tried again, not abandoned
        assert "StartTimer(GREET_RETRY_SECONDS, ArriveGreetTimer)" in greet
        # spoken only within earshot: the walker is put down metres away, and a line from there is not heard
        assert greet.index("dist > GREET_EARSHOT_UNITS") < greet.index("conversation.IsRunning()")
        assert re.search(r"GREET_EARSHOT_UNITS = (\d+\.?\d*) const", src)
        assert float(re.search(r"GREET_EARSHOT_UNITS = (\d+\.?\d*) const", src).group(1)) <= 400.0   # about five metres
        assert "ArriveGreetTimer" in src[src.index("Event Ontimer("):src.index("EndEvent", src.index("Event Ontimer("))]

    def test_a_started_conversation_can_carry_an_opening_event(self):
        src = CONVERSATION_PSC.read_text(encoding="utf-8")
        # the signature every other script was compiled against stays as it is: Papyrus fills default arguments
        # at the caller's compile time, so a new optional parameter breaks every caller until it is rebuilt
        assert "function StartConversation(Actor[] actorsToStartConversationWith)\n" in src
        assert "Function StartConversationWithEvent(Actor[] actorsToStartConversationWith, String openingEvent)" in src
        body = src[src.index("function StartConversation("):src.index("Function StartRadioCall(")]
        # after the events reset, before the request goes out (the last send in the function is the start request;
        # an earlier one is commented out)
        assert body.index("_ingameEvents = new string[0]") < body.index("_ingameEvents.Add(_openingEvent)") < body.rindex("sendHTTPRequest(")

    def test_no_script_calls_start_conversation_with_two_arguments(self):
        for psc in (ROOT / "papyrus").glob("*.psc"):
            for line in psc.read_text(encoding="utf-8").splitlines():
                if "StartConversation(" in line and "StartConversationWithEvent" not in line and not line.strip().startswith(";"):
                    inside = line[line.index("StartConversation(") + len("StartConversation("):]
                    assert "," not in inside.split(")")[0], (psc.name, line.strip())

    def test_the_greeting_is_worth_an_unprompted_line(self):
        # the line the script builds: with the player quiet, only events worth it reach an unasked turn
        src = REPOSITORY_PSC.read_text(encoding="utf-8")
        parts = re.findall(r'"([^"]*)"', src[src.index("Function ArrivalGreeting("):src.index("Function GreetRetry(")])
        line = "Cait" + parts[0] + "Cait" + parts[1]
        assert "speaks first" in line and "has joined the conversation" in line
        assert worth_an_unprompted_line(line)
