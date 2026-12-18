"""A sound in front of a voice line, in the same audio file, so it comes out of the speaker."""
from pathlib import Path

GAP_SECONDS = 0.25         # between the sound and the voice


def prepend(voice_wav: str, sound_wav: str | Path) -> None:
    """Put the sound (and a short gap) in front of the voice, in place, at the voice's format."""
    import numpy as np
    import soundfile as sf
    voice, rate = sf.read(voice_wav, dtype="float32", always_2d=True)
    info = sf.info(voice_wav)
    sound, sound_rate = sf.read(str(sound_wav), dtype="float32", always_2d=True)
    sound = sound.mean(axis=1)
    if sound_rate != rate:
        n = max(1, int(round(len(sound) * rate / sound_rate)))
        sound = np.interp(np.linspace(0, len(sound) - 1, n), np.arange(len(sound)), sound).astype("float32")
    # level with the voice: the sound's peak a little under the voice's
    peak_voice = float(np.abs(voice).max()) or 0.5
    peak_sound = float(np.abs(sound).max()) or 1.0
    sound = sound * (0.9 * peak_voice / peak_sound)
    channels = voice.shape[1]
    lead = np.concatenate([sound, np.zeros(int(rate * GAP_SECONDS), dtype="float32")])
    lead = np.repeat(lead[:, None], channels, axis=1)
    sf.write(voice_wav, np.concatenate([lead, voice]), rate, subtype=info.subtype)
