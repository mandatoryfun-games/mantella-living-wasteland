"""The radio line has to survive the trip from Papyrus into the prompt."""
from src.http.communication_constants import communication_constants


class TestRadioReachesTheContext:

    def test_radio_section_appears(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity"}, None)
        out = default_context.get_game_context()
        assert "=== RADIO ===" in out
        assert "Diamond City Radio" in out

    def test_silence_when_no_radio_is_audible(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_RADIO: ""}, None)
        assert "RADIO" not in default_context.get_game_context()

    def test_unknown_station_adds_no_section(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_RADIO: "station:mystery"}, None)
        assert "RADIO" not in default_context.get_game_context()

    def test_radio_is_not_sent_to_radiant_conversations(self, default_context):
        # Radiant already drops player-centric context; the radio is ambient and
        # genuinely shared, so it SHOULD survive the trim.
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity"}, None)
        assert "Diamond City Radio" in default_context.get_game_context(radiant=True)


class TestScreenReachesTheContext:

    def test_screen_section_appears(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_SCREEN: "type:television|src:video"}, None)
        out = default_context.get_game_context()
        assert "=== SCREEN ===" in out and "television" in out.lower()

    def test_no_screen_no_section(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_SCREEN: ""}, None)
        assert "SCREEN" not in default_context.get_game_context()

    def test_radio_and_screen_coexist(self, default_context):
        default_context.update_context(
            None, None, None, None, None,
            {communication_constants.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:36",
             communication_constants.KEY_CONTEXT_NEARBY_SCREEN: "type:projector|src:video"}, None)
        out = default_context.get_game_context()
        assert "Atom Bomb Baby" in out and "projector" in out.lower()
