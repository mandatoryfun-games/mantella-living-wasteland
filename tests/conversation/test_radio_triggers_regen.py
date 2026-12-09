"""A changed song has to reach the NPC.

The prompt is only rebuilt when game_context_changed is set, and that was driven
by quests and settlement data alone. Diamond City Radio changes track every few
minutes, so without this the NPC keeps being told about a song that finished
long ago - and when asked directly, invents one."""
from src.http.communication_constants import communication_constants as cc


class TestRadioChangeRebuildsThePrompt:

    def test_new_song_marks_context_changed(self, default_context):
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:4"}, None)
        default_context.game_context_changed = False
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:21"}, None)
        assert default_context.game_context_changed is True

    def test_same_song_does_not(self, default_context):
        same = {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:4"}
        default_context.update_context(None, None, None, None, None, same, None)
        default_context.game_context_changed = False
        default_context.update_context(None, None, None, None, None, dict(same), None)
        assert default_context.game_context_changed is False

    def test_radio_switched_off_marks_context_changed(self, default_context):
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:4"}, None)
        default_context.game_context_changed = False
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_RADIO: ""}, None)
        assert default_context.game_context_changed is True

    def test_screen_change_also_rebuilds(self, default_context):
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_SCREEN: ""}, None)
        default_context.game_context_changed = False
        default_context.update_context(
            None, None, None, None, None, {cc.KEY_CONTEXT_NEARBY_SCREEN: "type:television|src:video"}, None)
        assert default_context.game_context_changed is True
