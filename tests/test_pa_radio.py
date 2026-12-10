"""Power-armor radio comms - the helmet-radio EQ and its activation rule.

When the player AND the speaking follower are both sealed in power armor,
their Mantella lines render as radio: telephone-band EQ (~300-3400Hz), a
touch of saturation. Either party exiting PA reverts the next line - the
condition is evaluated per line, no state to manage.
"""
import numpy as np

from src.pa_radio import apply_radio_eq, is_radio_active


def _tone(freq, sr=24000, dur=0.5):
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    return np.sin(2 * np.pi * freq * t).astype(np.float32)


def _rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


class TestRadioEq:

    def test_band_survives_and_edges_die(self):
        sr = 24000
        low, mid, high = _tone(100, sr), _tone(1000, sr), _tone(8000, sr)
        fl, fm, fh = (apply_radio_eq(x, sr) for x in (low, mid, high))
        # speech band passes...
        assert _rms(fm) > 0.5 * _rms(mid)
        # ...rumble and sparkle are cut hard relative to it
        assert _rms(fl) < 0.25 * _rms(fm)
        assert _rms(fh) < 0.25 * _rms(fm)

    def test_output_stays_finite_and_bounded(self):
        sr = 24000
        x = 0.9 * _tone(440, sr) + 0.3 * np.random.default_rng(1).standard_normal(12000).astype(np.float32)
        y = apply_radio_eq(x, sr)
        assert np.isfinite(y).all()
        assert float(np.abs(y).max()) <= 1.0

    def test_silence_in_silence_out(self):
        y = apply_radio_eq(np.zeros(1000, dtype=np.float32), 24000)
        assert float(np.abs(y).max()) < 1e-6


class TestActivation:

    def test_both_in_pa_activates(self):
        assert is_radio_active(True, True)

    def test_either_out_deactivates(self):
        assert not is_radio_active(True, False)
        assert not is_radio_active(False, True)
        assert not is_radio_active(False, False)

    def test_unknown_speaker_state_means_off(self):
        assert not is_radio_active(True, None)


class TestRadioLatch:
    """FRIK spuriously flickers the PA state in VR (documented upstream bug) -
    a per-line raw check caught the blips and a couple of mid-conversation
    lines dropped out of comms. Once established, the channel holds through
    brief dropouts; only a sustained exit closes it."""

    def test_blip_does_not_break_the_channel(self):
        from src.pa_radio import RadioLatch
        latch = RadioLatch(hold_seconds=10)
        assert latch.update("Piper", True, True, now=100.0)
        assert latch.update("Piper", True, False, now=103.0)   # FRIK blip
        assert latch.update("Piper", True, True, now=105.0)

    def test_sustained_exit_closes_it(self):
        from src.pa_radio import RadioLatch
        latch = RadioLatch(hold_seconds=10)
        latch.update("Piper", True, True, now=100.0)
        assert not latch.update("Piper", True, False, now=111.0)

    def test_never_established_never_latches(self):
        from src.pa_radio import RadioLatch
        latch = RadioLatch(hold_seconds=10)
        assert not latch.update("Piper", True, False, now=100.0)
        assert not latch.update("Piper", False, True, now=101.0)

    def test_latch_is_per_speaker(self):
        from src.pa_radio import RadioLatch
        latch = RadioLatch(hold_seconds=10)
        latch.update("Piper", True, True, now=100.0)
        assert not latch.update("Cait", True, False, now=101.0)


class TestSkyRadio:
    """The vertibird flies WITHOUT the player on follow/orbit/travel. Anyone
    aboard it - the pilot, a follower riding gunner - is far away by
    design and speaks over the radio. Condition: bird airborne AND speaker
    beyond earshot. Distance arrives in game units (78.74/metre)."""

    def test_far_speaker_under_flying_bird_is_radio(self):
        from src.pa_radio import is_sky_radio
        assert is_sky_radio(True, 6000.0)      # ~76m up/away

    def test_near_speaker_is_normal_even_when_bird_flies(self):
        from src.pa_radio import is_sky_radio
        assert not is_sky_radio(True, 400.0)   # ~5m - standing next to you

    def test_grounded_bird_is_never_sky_radio(self):
        from src.pa_radio import is_sky_radio
        assert not is_sky_radio(False, 6000.0)

    def test_unknown_distance_means_off(self):
        from src.pa_radio import is_sky_radio
        assert not is_sky_radio(True, None)

    def test_settlers_on_the_ground_are_never_sky_radio(self):
        # A radiant chat between two settlers on the ground came through the in-ear radio while the airborne flag was up
        from src.pa_radio import is_sky_radio
        assert not is_sky_radio(True, 6000.0, speaker_is_teammate=False)
        assert is_sky_radio(True, 6000.0, speaker_is_teammate=True)      # a follower aboard


class TestPilotRadio:
    """FPVFlyingStatus turned out to track only MANUAL (player-at-the-stick)
    flight - a patrol flew from 622 to 10684 units with the airborne flag
    false the whole way, so the pilot's lines played
    world-positionally from 135m away: silence. The pilot gets a
    distance-only rule: a pilot beyond earshot is with the bird, and the
    bird is where the radio is - flying or parked at a distant pad."""

    def test_far_pilot_is_radio_even_without_airborne_flag(self):
        from src.pa_radio import is_pilot_radio
        assert is_pilot_radio("Pilot Kessler", 6000.0)

    def test_near_pilot_is_normal(self):
        from src.pa_radio import is_pilot_radio
        assert not is_pilot_radio("Pilot Kessler", 400.0)

    def test_non_pilot_is_untouched(self):
        from src.pa_radio import is_pilot_radio
        assert not is_pilot_radio("Piper", 6000.0)

    def test_unknown_distance_means_off(self):
        from src.pa_radio import is_pilot_radio
        assert not is_pilot_radio("Pilot Kessler", None)


class TestGeneralLatch:
    def test_latch_accepts_raw_active_signal(self):
        # The latch smooths ANY radio condition (PA flicker, distance jitter
        # around the threshold), so it takes the combined bool.
        from src.pa_radio import RadioLatch
        latch = RadioLatch(hold_seconds=10)
        assert latch.hold("Kessler", True, now=100.0)
        assert latch.hold("Kessler", False, now=104.0)    # jitter
        assert not latch.hold("Kessler", False, now=120.0)
