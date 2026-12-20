"""The 36 Old World Radio stations, and what an NPC is allowed to say about them.

OWR builds its stations the way the game does - a workshop-buildable
Radio<CODE>Receiver / ...ReceiverOff pair - so Mantella can find them the same
way it finds Diamond City. What it cannot do is name a track: every OWR audio
file is called 1.xwm, 2.xwm, the terminals hold only volume settings, and the
per-station global is the NEXT track, not the one playing. So the prompt names
the station and says the content is unknown, rather than leaving the model to
fill the gap from the station's name.
"""
import pytest

from src.owr_stations import BY_CODE, STATIONS, Station
from src.radio_context import STATIONS as PROMPT_STATIONS
from src.radio_context import _describe_radio, current_track_title


class TestTheTable:

    def test_both_plugins_are_covered(self):
        plugins = {s.plugin for s in STATIONS}
        assert plugins == {"OWR.esp", "OWR2.esp"}

    def test_every_station_has_a_receiver_pair(self):
        for s in STATIONS:
            assert s.receiver, f"{s.code} has no receiver"
            assert s.receiver_off, f"{s.code} has no switched-off variant"
            assert s.receiver != s.receiver_off

    def test_form_ids_are_local(self):
        # Game.GetFormFromFile takes the low 24 bits; a full FormID carrying a
        # load-order index would resolve to nothing at all.
        for s in STATIONS:
            for formid in (s.receiver, s.receiver_off, s.track_global):
                assert 0 <= formid <= 0xFFFFFF, f"{s.code}: {formid:08X}"

    def test_codes_are_unique_across_both_plugins(self):
        # The code lowercased IS the wire id, so a clash would make one station
        # answer for another.
        codes = [s.code for s in STATIONS]
        assert len(codes) == len(set(codes))
        assert len(BY_CODE) == len(STATIONS)

    def test_a_receiver_is_not_shared_within_one_plugin(self):
        seen = {}
        for s in STATIONS:
            key = (s.plugin, s.receiver)
            assert key not in seen, f"{s.code} and {seen.get(key)} share a receiver"
            seen[key] = s.code

    def test_names_came_from_the_plugin_not_the_code(self):
        assert BY_CODE["TTZ"].name == "The Twilight Zone"
        assert BY_CODE["GNR"].name == "Galaxy News Radio"
        assert BY_CODE["TCM"].name == "The Cat's Meow (Atom Cats Radio)"


class TestThePromptTable:

    def test_every_station_can_be_named(self):
        for s in STATIONS:
            assert s.code.lower() in PROMPT_STATIONS

    def test_the_vanilla_stations_are_untouched(self):
        name, blurb = PROMPT_STATIONS["diamondcity"]
        assert name == "Diamond City Radio"
        assert blurb, "Diamond City still says what it plays"

    def test_no_owr_station_displaced_a_vanilla_one(self):
        for known in ("diamondcity", "freedom", "institute", "classical",
                      "atomicradio"):
            assert PROMPT_STATIONS[known][1], f"{known} lost its blurb"


class TestWhatAnNpcMaySay:

    def test_the_station_is_named(self):
        said = _describe_radio("station:ttz")
        assert "The Twilight Zone" in said

    def test_and_the_content_is_refused(self):
        said = _describe_radio("station:twc")
        assert "The Weird Circle" in said
        assert "could not tell" in said
        assert "do not name a track" in said

    def test_a_vanilla_station_still_reads_the_old_way(self):
        said = _describe_radio("station:freedom")
        assert "Radio Freedom" in said
        assert "could not tell" not in said

    def test_no_track_is_ever_offered_for_owr(self):
        # Even if a song index somehow arrived - it cannot, there is no table -
        # nothing should come back to put in a settler's bio.
        assert current_track_title("station:ttz|song:3") is None

    def test_an_unknown_station_is_still_silence(self):
        assert _describe_radio("station:notastation") == ""


class TestThePapyrusSideAgrees:
    """The FormIDs in the script are generated from the same table. If the two
    drift, the game scans base objects that belong to another station and an
    NPC names the wrong one."""

    @staticmethod
    def _psc():
        import pathlib
        p = pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc"
        return p.read_text(encoding="utf-8", errors="replace")

    def test_every_station_is_registered(self):
        src = self._psc()
        for s in STATIONS:
            line = (f'AddOwrStation("{s.plugin}", 0x{s.receiver:06X}, '
                    f'0x{s.receiver_off:06X}, "{s.code.lower()}")')
            assert line in src, f"{s.code} is not registered in the script"

    def test_nothing_extra_is_registered(self):
        import re
        src = self._psc()
        found = re.findall(r'AddOwrStation\("[^"]+", 0x[0-9A-F]{6}, '
                           r'0x[0-9A-F]{6}, "([a-z0-9]+)"\)', src)
        assert sorted(found) == sorted(s.code.lower() for s in STATIONS)

    def test_the_scan_is_wired_into_both_sweeps(self):
        src = self._psc()
        # The playing scan, or a station is never reported...
        assert "FindNearestOwr(radius)" in src
        # ...and the silent one, or a settlement with only an OWR set reports
        # "none" and never fires a switched-on or switched-off event.
        assert "ClosestSilentOwr(radius, best)" in src

    def test_the_sweep_is_cached(self):
        # 72 base objects searched on every poll is ten times the vanilla scan.
        src = self._psc()
        assert "OWR_RESCAN_SECONDS" in src
        assert "owrSweptIn" in src and "owrSweptAt" in src


@pytest.mark.parametrize("code", [s.code for s in STATIONS])
def test_every_station_produces_a_usable_line(code):
    said = _describe_radio(f"station:{code.lower()}")
    assert said.startswith("A radio nearby is playing ")
    assert BY_CODE[code].name in said
