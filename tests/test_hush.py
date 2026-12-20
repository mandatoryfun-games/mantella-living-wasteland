"""Whispered lines while the player sneaks: src/hush.py, the prompt line in the PLAYER
STATE section, the per-reply decision in output_manager and the file pass in ttsable.synthesize."""
import numpy as np

from src import hush
from src.http.communication_constants import communication_constants as cc


def _saw(sr=24000, seconds=1.0, f0=180.0):
    t = np.arange(int(sr * seconds)) / sr
    return (2 * ((t * f0) % 1.0) - 1.0) * 0.4


def _periodicity(x, sr, f0):
    lag = int(round(sr / f0))
    a, b = x[:-lag], x[lag:]
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


class TestHushed:
    """No whisper effect (filters and a whispered voice reference sounded wrong): the line is
    quieter and softer, the voice untouched."""

    def test_same_length_quieter_softer_and_still_the_same_voice(self):
        sr = 24000
        x = _saw(sr)
        y = hush.hushed(x, sr)
        assert y.shape == x.shape and y.dtype == np.float32 and np.isfinite(y).all()
        rms = lambda v: float(np.sqrt(np.mean(v * v)))
        assert 0.2 * rms(x) < rms(y) < 0.3 * rms(x)              # -12 dB: -8 dB went unnoticed in the headset
        assert _periodicity(y, sr, 180.0) > 0.9                   # the pitch is kept: it is the same voice
        spec_x, spec_y = np.abs(np.fft.rfft(x)), np.abs(np.fft.rfft(y))
        f = np.fft.rfftfreq(len(x), 1 / sr)
        hi = f > 6000
        lo = (f > 150) & (f < 1500)
        assert (spec_y[hi].sum() / spec_y[lo].sum()) < 0.5 * (spec_x[hi].sum() / spec_x[lo].sum())   # treble cut

    def test_stereo_and_empty_input(self):
        sr = 22050
        x = np.stack([_saw(sr, 0.3), _saw(sr, 0.3)], axis=1)
        assert hush.hushed(x, sr).shape == (x.shape[0],)
        assert hush.hushed(np.zeros(0), sr).shape == (0,)
        assert hush.whisperize is hush.hushed

    def test_file_pass_keeps_rate_channels_and_length(self, tmp_path):
        import soundfile as sf
        path = tmp_path / "out.wav"
        sf.write(str(path), _saw(24000, 0.5), 24000, subtype="PCM_16")
        hush.apply_to_file(str(path))
        info = sf.info(str(path))
        assert info.samplerate == 24000 and info.channels == 1 and info.frames == 12000 and info.subtype == "PCM_16"


class TestWhenToWhisper:

    def test_the_player_state_flag(self):
        assert hush.is_sneaking("level:15|weapon:10mm Pistol|sneaking")
        assert hush.is_sneaking("weapon:10mm Pistol|sneaking_detected|in_combat")
        assert not hush.is_sneaking("weapon:10mm Pistol|weapon_drawn")
        assert not hush.is_sneaking(None) and not hush.is_sneaking("")

    def test_the_games_own_wording(self):
        """The game sends the state as one prose event with each player line
        (MantellaRepository.constructPlayerState), not as a "|" value."""
        assert hush.state_flags("The player is sneaking") == {"sneaking"}
        assert hush.state_flags("The player is in power armor & sneaking") == {"in power armor", "sneaking"}
        assert hush.state_flags("The player is overencumbered, sneaking & badly wounded") == {
            "overencumbered", "sneaking", "badly wounded"}
        assert hush.state_flags("The player is overencumbered") == {"overencumbered"}
        assert hush.state_flags("The player is crouched behind the bar") == set()

    def test_the_games_casing_does_not_matter(self):
        # the compiled script sent "Sneaking": a Papyrus string-table entry is shared case-insensitively, and a
        # variable of that name gave the literal its casing. The crouch was logged true and nothing whispered.
        assert hush.state_flags("The player is Sneaking") == {"sneaking"}
        assert hush.state_flags("The player is In Power Armor & Sneaking") == {"in power armor", "sneaking"}
        assert hush.sneaking_in_events(["The player is Sneaking"])
        assert hush.state_flags("Cait has entered combat.") == set()
        assert hush.is_sneaking("The player is in power armor & sneaking")
        assert not hush.is_sneaking("The player is overencumbered")

    def test_the_events_of_a_player_line(self):
        assert hush.sneaking_in_events(["Cait picked up Beer.", "The player is sneaking"])
        assert not hush.sneaking_in_events(["Cait picked up Beer.", "The player is overencumbered"])
        assert not hush.sneaking_in_events([])          # nothing to report: standing
        assert not hush.sneaking_in_events(None)


class TestTheBareRequestCarriesTheState:
    """(scripts v155) A player line that follows an NPC's within six seconds goes out as a bare request with no
    events - 47 of 65 lines in one session - and the crouch never reached the server. The state line now rides on
    the bare request as its own field and is read the same way."""

    def _manager(self):
        from types import SimpleNamespace
        from src.game_manager import GameStateManager
        gm = GameStateManager.__new__(GameStateManager)
        calls = []
        gm._GameStateManager__chat_manager = SimpleNamespace(set_player_sneaking=lambda v: calls.append(("chat", v)))
        talk = SimpleNamespace(context=SimpleNamespace(set_player_sneaking=lambda v: calls.append(("ctx", v)),
                                                       add_ingame_event=lambda t: calls.append(("event", t))))
        return gm, talk, calls

    def test_sneaking_on_the_bare_request(self):
        from src.http.communication_constants import communication_constants as cc
        gm, talk, calls = self._manager()
        gm._apply_player_state_line(talk, {cc.KEY_PLAYER_STATE_LINE: "The player is Sneaking"})
        assert calls == [("chat", True), ("ctx", True), ("event", "The player is Sneaking")]

    def test_standing_and_nothing_to_report(self):
        from src.http.communication_constants import communication_constants as cc
        gm, talk, calls = self._manager()
        gm._apply_player_state_line(talk, {cc.KEY_PLAYER_STATE_LINE: ""})
        assert calls == [("chat", False), ("ctx", False)]
        gm._apply_player_state_line(talk, {"mantella_player_input": ""})     # an older script: no field, no change
        assert calls == [("chat", False), ("ctx", False)]


class TestPromptLine:

    def _state(self, context, raw):
        context.update_context(None, None, None, None, None, {cc.KEY_CONTEXT_PLAYER_STATE: raw}, None)
        return context.get_game_context()

    def test_sneaking_asks_for_whispers(self, default_context):
        out = self._state(default_context, "weapon:10mm Pistol|sneaking")
        assert "Everyone here WHISPERS" in out

    def test_standing_does_not(self, default_context):
        out = self._state(default_context, "weapon:10mm Pistol|weapon_drawn")
        assert "whisper" not in out

    def test_the_flag_from_the_games_event_asks_for_whispers_without_any_state_value(self, default_context):
        """This game never sends the state value; the event sets the flag."""
        default_context.set_player_sneaking(True)
        default_context.update_context(None, None, None, None, None, {}, None)
        out = default_context.get_game_context()
        assert "Everyone here WHISPERS" in out
        assert out.count("Everyone here WHISPERS") == 1
        default_context.set_player_sneaking(False)
        default_context.update_context(None, None, None, None, None, {}, None)
        assert "whisper" not in default_context.get_game_context()
