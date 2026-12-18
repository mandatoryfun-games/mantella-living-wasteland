"""Power-armor radio comms.

When the player and the speaking follower are BOTH in power armor, their
lines render as helmet radio: telephone-band EQ plus mild saturation. The
condition is re-evaluated per line, so either party stepping out of their
suit reverts the very next line - no state machine.

The filters are RBJ biquads run through scipy.signal.lfilter (scipy is
already a Mantella dependency - stt.py imports it). Two cascaded
high-passes and two low-passes give ~24dB/oct skirts - enough that rumble
and sparkle drop out and the "small speaker" character appears.
"""
import math

import numpy as np

# Auditioned on a companion voice: 300/3400 too bassy, 500/3000
# still too warm, 700/2800 (walkie-talkie) approved. Tighter than this
# starts costing intelligibility.
HIGHPASS_HZ = 700.0
LOWPASS_HZ = 2800.0
DRIVE = 1.6          # soft saturation into tanh - "hot mic" edge
STAGES = 2           # cascade count per side


def _biquad(x: np.ndarray, b0, b1, b2, a1, a2) -> np.ndarray:
    # lfilter is the same direct-form difference equation the old per-sample
    # Python loop computed, minus the 150-500ms it cost per line.
    from scipy.signal import lfilter
    return lfilter([b0, b1, b2], [1.0, a1, a2], x)


def _coeffs(kind: str, freq: float, sr: int, q: float = 0.707):
    w0 = 2 * math.pi * freq / sr
    alpha = math.sin(w0) / (2 * q)
    cos_w0 = math.cos(w0)
    if kind == "highpass":
        b0 = (1 + cos_w0) / 2
        b1 = -(1 + cos_w0)
        b2 = (1 + cos_w0) / 2
    else:
        b0 = (1 - cos_w0) / 2
        b1 = 1 - cos_w0
        b2 = (1 - cos_w0) / 2
    a0 = 1 + alpha
    a1 = -2 * cos_w0
    a2 = 1 - alpha
    return b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0


def apply_radio_eq(x: np.ndarray, sr: int) -> np.ndarray:
    """Telephone-band the signal and add a little grit. Mono in, mono out."""
    if x.ndim > 1:
        x = x.mean(axis=1)
    y = x.astype(np.float64)
    hp = _coeffs("highpass", HIGHPASS_HZ, sr)
    lp = _coeffs("lowpass", LOWPASS_HZ, sr)
    for _ in range(STAGES):
        y = _biquad(y, *hp)
    for _ in range(STAGES):
        y = _biquad(y, *lp)
    # Soft saturation; tanh is strictly bounded, so no post-clip needed.
    y = np.tanh(y * DRIVE)
    return y.astype(np.float32)


# 20 metres in game units (78.74/m) - beyond conversational earshot.
SKY_RADIO_DISTANCE = 1575.0


def is_sky_radio(vertibird_airborne: bool, speaker_distance, speaker_is_teammate: bool = True) -> bool:
    """Anyone aboard the flying vertibird - the pilot on follow/orbit, a
    follower riding gunner - is far away by design and speaks over the
    radio. Unknown distance means off: a missing field must never
    radio-ize a normal conversation.

    Only the player's own people ride along: two settlers chatting on the
    ground in a settlement came through the in-ear radio because the
    airborne flag was up and they were far away. The pilot has their own rule (is_pilot_radio); everyone else
    must be a teammate (a follower) to be "aboard"."""
    return (bool(vertibird_airborne)
            and bool(speaker_is_teammate)
            and isinstance(speaker_distance, (int, float))
            and speaker_distance > SKY_RADIO_DISTANCE)


def is_pilot_radio(speaker_name, speaker_distance) -> bool:
    """A pilot beyond earshot speaks over the radio, full stop.

    FPVFlyingStatus tracks only MANUAL flight (FPV's own doc string:
    "Manual Flying State"), so during the primary use case - the bird on
    follow/orbit/patrol without the player - the airborne flag never rose
    and the pilot's lines played world-positionally from far away (the
    distance climbed into the thousands of units with the flag false
    throughout).
    Pilots are recognised by the registry's role prefix; they live with the
    bird, so far away means flying or parked at a distant pad - radio
    either way. Unknown distance means off, as everywhere else.
    """
    from src.generic_npc_registry import PILOT_PREFIX
    return (isinstance(speaker_name, str)
            and speaker_name.startswith(PILOT_PREFIX + " ")
            and isinstance(speaker_distance, (int, float))
            and speaker_distance > SKY_RADIO_DISTANCE)


def is_radio_active(player_in_pa: bool, speaker_in_pa) -> bool:
    """Comms only when BOTH ends are sealed. Unknown speaker state = off -
    a missing flag must never radio-ize an ordinary conversation."""
    return bool(player_in_pa) and speaker_in_pa is True

class RadioLatch:
    """Hold the comms channel open through brief PA-state dropouts.

    FRIK spuriously flickers the power-armor state in VR (known upstream
    bug - see bugs_frik_pipboy_pa_flicker). A raw per-line check caught the
    blips and dropped lines out of comms mid-conversation. Once BOTH ends
    have been sealed, the channel survives dropouts shorter than
    hold_seconds; a sustained exit closes it. Never latches a channel that
    was never genuinely open.
    """

    def __init__(self, hold_seconds: float = 10.0):
        self.__hold = hold_seconds
        self.__last_true: dict = {}

    def hold(self, speaker: str, active: bool, now: float | None = None) -> bool:
        """Smooth ANY radio condition - PA-state flicker, distance jitter
        around the sky threshold - through brief dropouts."""
        import time as _time
        if now is None:
            now = _time.time()
        if active:
            self.__last_true[speaker] = now
            return True
        last = self.__last_true.get(speaker)
        return last is not None and (now - last) < self.__hold

    def update(self, speaker: str, player_in_pa: bool, speaker_in_pa,
               now: float | None = None) -> bool:
        return self.hold(speaker, is_radio_active(player_in_pa, speaker_in_pa),
                         now=now)

    def clear(self, speaker: str | None = None) -> None:
        """Forget the hold - for one speaker, or everyone.

        Keyed by name and never reset, the latch outlived the handset call:
        the relay wears the contact's name, so a face-to-face line from the
        same person inside the hold window after hanging up was EQ'd, its
        fuz muted and played in-ear.
        """
        if speaker is None:
            self.__last_true.clear()
        else:
            self.__last_true.pop(speaker, None)

