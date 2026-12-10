"""Hushed lines while the player sneaks.

The game says "sneaking" in the player state with each player line and as each NPC line ends. It
counts a crouch that has lasted, and holds it a while after the player stands (constructPlayerState in
MantellaRepository); no second hold is added here. While it says so, every NPC line is hushed: the prompt asks
for short, whispered wording (context.py, the PLAYER STATE section) and the voice file is made quieter and
softer after synthesis (ttsable.synthesize). The voice itself is untouched: no whisper effect sounded right -
see hushed().

Decided once per reply (output_manager), so a reply never flips volume between its sentences.
The player's own lines and radio lines (the caller is somewhere else) are never hushed.
"""
from __future__ import annotations

import numpy as np

LEVEL = 0.25              # the hushed line's RMS as a share of the spoken line's (-12 dB): -8 dB went unnoticed in the
                          # headset, where the player's own voice and the ambience sit at a similar level
SOFT_ABOVE_HZ = 3000.0    # the treble cut that makes it sound like someone keeping their voice down


def is_sneaking(raw_state: str | None) -> bool:
    """The game's player-state string says the player is sneaking (detected or not)."""
    if not raw_state:
        return False
    if str(raw_state).startswith(STATE_PREFIX):
        return "sneaking" in state_flags(raw_state)
    return any(p in ("sneaking", "sneaking_detected") for p in str(raw_state).split("|"))


# how the game actually reports the state: one event per player line, built by
# MantellaRepository.constructPlayerState - "The player is sneaking", "The player is in power
# armor & sneaking", "The player is overencumbered, sneaking & wounded". No event when there
# is nothing to report.
STATE_PREFIX = "The player is "
STATE_WORDS = {"in power armor", "overencumbered", "sneaking", "bleeding out", "wounded",
               "badly wounded", "irradiated", "badly irradiated"}


def state_flags(event: str) -> set[str]:
    """The flags in one of the game's prose state events; empty for anything else."""
    text = str(event or "").strip().rstrip(".")
    if not text.startswith(STATE_PREFIX):
        return set()
    body = text[len(STATE_PREFIX):]
    # case-insensitive: the game's string pool keeps one entry per word whatever its case, with the casing of
    # whichever script interned it first, so the game once sent "The player is Sneaking" and nothing whispered
    parts = [p.strip().lower() for chunk in body.split(" & ") for p in chunk.split(",")]
    return {p for p in parts if p in STATE_WORDS}


def sneaking_in_events(events) -> bool:
    """Whether the state events in a player-line request say the player is sneaking.

    The event is sent with every player line when there is anything to report, so no state
    event in a player line means a plain standing player."""
    return any("sneaking" in state_flags(e) for e in (events or []) if isinstance(e, str))


def hushed(x: np.ndarray, sr: int) -> np.ndarray:
    """Mono or multi-channel in, mono float32 out, same length: the line quieter and softer, the voice
    itself untouched.

    Two whisper effects were tried and both sounded bad: random-phase whisperization
    (metallic), then linear prediction with breath noise through the vowel shapes, and OmniVoice cloning
    from a whispered reference, which it did not follow. A convincing whisper is not within reach of
    this TTS, so the hush is level and tone only: -12 dB and a cut above 3 kHz."""
    if x.ndim > 1:
        x = x.mean(axis=1)
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x.astype(np.float32)
    from src.pa_radio import _biquad, _coeffs
    y = _biquad(x, *_coeffs("lowpass", SOFT_ABOVE_HZ, sr))
    rms_in = float(np.sqrt(np.mean(x * x)))
    rms_out = float(np.sqrt(np.mean(y * y)))
    if rms_out > 0 and rms_in > 0:
        y = y * (LEVEL * rms_in / rms_out)
    return y.astype(np.float32)


whisperize = hushed      # the name the first version used


def apply_to_file(path: str) -> None:
    """Whisperize a voice file in place, keeping its rate and format."""
    import soundfile as sf
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    info = sf.info(path)
    y = hushed(data, rate)
    y = np.repeat(y[:, None], data.shape[1], axis=1)
    sf.write(path, y, rate, subtype=info.subtype)
