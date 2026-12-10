"""A radio being switched off has to be announced, not merely un-mentioned.

Dropping the RADIO section tells an NPC nothing - the prompt simply stops saying
the radio is on, which reads exactly like nothing having changed. NPCs carried
on discussing the song long after the radio was off, faithfully continuing the
conversation they had been given."""
from src.http.communication_constants import communication_constants as cc


def _radio(context, value):
    context.update_context(None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_RADIO: value}, None)


class TestSwitchingOffIsAnnounced:

    def test_radio_turned_off_raises_an_event(self, default_context):
        _radio(default_context, "station:diamondcity|song:40")
        default_context.clear_context_ingame_events()
        _radio(default_context, "")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "radio" in events
        assert "off" in events or "stopped" in events or "silent" in events

    def test_radio_turned_on_raises_an_event(self, default_context):
        _radio(default_context, "")
        default_context.clear_context_ingame_events()
        _radio(default_context, "station:diamondcity|song:40")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "radio" in events

    def test_changing_station_is_announced(self, default_context):
        _radio(default_context, "station:diamondcity|song:40")
        default_context.clear_context_ingame_events()
        _radio(default_context, "station:freedom")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "radio freedom" in events


class TestNoiseIsNotAnnounced:

    def test_a_new_song_on_the_same_station_raises_nothing(self, default_context):
        _radio(default_context, "station:diamondcity|song:40")
        default_context.clear_context_ingame_events()
        _radio(default_context, "station:diamondcity|song:41")
        assert default_context.get_context_ingame_events() == []

    def test_no_radio_throughout_raises_nothing(self, default_context):
        _radio(default_context, "")
        default_context.clear_context_ingame_events()
        _radio(default_context, "")
        assert default_context.get_context_ingame_events() == []


class TestScreenChangesAnnounced:
    """Same flaw: a film ending is invisible if the section merely disappears."""

    def _screen(self, context, value):
        context.update_context(None, None, None, None, None,
                               {cc.KEY_CONTEXT_NEARBY_SCREEN: value}, None)

    def test_screen_switched_off_is_announced(self, default_context):
        self._screen(default_context, "type:television|src:video")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "screen" in events or "television" in events
        assert "off" in events or "stopped" in events

    def test_screen_switched_on_is_announced(self, default_context):
        self._screen(default_context, "")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "type:projector|src:video")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "projector" in events or "screen" in events

    def test_the_old_on_off_reading_never_makes_an_event(self, default_context):
        # Scripts up to v48 sent the display's on/off value bare. It sticks on
        # a dark projector after a reload, so only readings that
        # come from a placed video (src:video, scripts v49) are trusted.
        self._screen(default_context, "")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "type:projector")
        assert default_context.get_context_ingame_events() == []

    def test_unchanged_screen_raises_nothing(self, default_context):
        self._screen(default_context, "type:television|src:video")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "type:television|src:video")
        assert default_context.get_context_ingame_events() == []


class TestScreenRestartInvalidatesTheOldFilm:
    """Turning a screen off and on means a different film. "Has started playing
    something" does not say the last one is over, so an NPC told it was Nosferatu
    keeps believing that after the tape is swapped."""

    def _screen(self, context, value):
        context.update_context(None, None, None, None, None,
                               {cc.KEY_CONTEXT_NEARBY_SCREEN: value}, None)

    def test_starting_says_the_previous_film_has_ended(self, default_context):
        self._screen(default_context, "")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "type:television|src:video")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "do not know" in events or "different" in events or "new" in events

    def test_off_then_on_produces_both_events(self, default_context):
        self._screen(default_context, "type:television|src:video")
        default_context.clear_context_ingame_events()
        self._screen(default_context, "")
        self._screen(default_context, "type:projector|src:video")
        events = " ".join(default_context.get_context_ingame_events()).lower()
        assert "stopped" in events and "projector" in events
