"""The player's own voices: a clip of someone speaking, uploaded on the Voices page, usable like any other voice.

A clip is decoded here, whatever its format, into what the voice server clones from (one channel, 24 kHz), and
kept as <Mantella folder>/voices/<name>.wav; what the player said about it - its name, its gender, whether new
settlers may be given it - is stored with the settings. The voice engine finds the clip by its name and sends
it to the voice server when a line needs it (src/tts/omnivoice.py), so the server may be on another PC.
"""
import io
import json
import re
import time
from pathlib import Path

import src.utils as utils

logger = utils.get_logger()

PREFIX = "own_"                     # every voice made here is named own_<something>: never a game voice's name
RATE = 24000
MIN_SECONDS, MAX_SECONDS = 5.0, 40.0
MAX_UPLOAD_BYTES = 60 * 1024 * 1024
DOCUMENT = "voices"
GENDERS = ("female", "male")

_folder: str | None = None


class NotAVoice(ValueError):
    """Why a file cannot be a voice, in words for the page."""


def use_folder(save_folder) -> None:
    """The Mantella folder whose voices these are. Without this call (a test, a tool) there are none."""
    global _folder
    _folder = str(save_folder) if save_folder else None


def clips_folder(save_folder=None) -> Path | None:
    folder = save_folder or _folder
    return Path(folder) / "voices" if folder else None


def stem_for(name: str) -> str:
    """The voice's name on the voice server: own_ and the letters and digits of what the player called it."""
    slug = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return PREFIX + slug if slug else ""


def _read(save_folder) -> dict:
    from src.config import settings_store
    found = settings_store.read_document(save_folder, DOCUMENT)
    try:
        data = json.loads(found[0]) if found else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _write(save_folder, voices: dict) -> None:
    from src.config import settings_store
    settings_store.write_document(save_folder, DOCUMENT, json.dumps(voices, ensure_ascii=False, indent=1, sort_keys=True))


def listing(save_folder=None) -> list[dict]:
    """The player's voices whose clip is there, by name: stem, name, gender, seconds, new_settlers."""
    save_folder = save_folder or _folder
    clips = clips_folder(save_folder)
    if not save_folder or clips is None:
        return []
    out = []
    for stem, about in _read(save_folder).items():
        if isinstance(about, dict) and (clips / f"{stem}.wav").is_file():
            out.append({"stem": stem, "name": about.get("name") or stem, "gender": about.get("gender") or "",
                        "seconds": about.get("seconds") or 0, "new_settlers": bool(about.get("new_settlers"))})
    return sorted(out, key=lambda v: v["name"].lower())


def known(save_folder=None) -> set[str]:
    """The names of the player's voices, for the voice engine's list of usable voices."""
    return {v["stem"] for v in listing(save_folder)}


def for_new_settlers(gender: str, save_folder=None) -> list[str]:
    """The player's voices of this gender that new settlers may be given."""
    return [v["stem"] for v in listing(save_folder) if v["new_settlers"] and v["gender"] == gender]


def decode(data: bytes):
    """The clip as one channel of 24 kHz samples (int16), whatever it was recorded as. NotAVoice when it is
    not sound that can be read."""
    import av
    import numpy as np
    try:
        with av.open(io.BytesIO(data)) as container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                raise NotAVoice("there is no sound in that file")
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            chunks = []
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    chunks.append(out.to_ndarray().reshape(-1))
            for out in resampler.resample(None):
                chunks.append(out.to_ndarray().reshape(-1))
    except NotAVoice:
        raise
    except Exception as e:
        # the decoder's own errors are in its terms ("invalid data found when processing input")
        raise NotAVoice("that file could not be read as sound") from e
    if not chunks:
        raise NotAVoice("there is no sound in that file")
    return np.concatenate(chunks).astype(np.int16)


def _even_loudness(samples):
    """Peaks brought to the same level for every clip: a quiet recording clones into a quiet voice."""
    import numpy as np
    peak = int(np.abs(samples.astype(np.int32)).max()) if samples.size else 0
    if peak < 200:
        raise NotAVoice("that clip is silent")
    return (samples.astype(np.float64) * (0.7 * 32767 / peak)).astype(np.int16)


def add(name: str, gender: str, data: bytes, new_settlers: bool = False, save_folder=None) -> tuple[str, str]:
    """Stores a clip as a voice. (its name on the voice server, the reason it was not stored - "" when it was)."""
    save_folder = save_folder or _folder
    clips = clips_folder(save_folder)
    if clips is None:
        return "", "Voices cannot be stored: no Mantella folder is in use."
    shown = " ".join((name or "").split())
    stem = stem_for(shown)
    if not stem:
        return "", "Give the voice a name."
    if gender not in GENDERS:
        return "", "Say whether the voice is male or female: new settlers are matched to it."
    if not data:
        return "", "Choose a sound file to upload."
    if len(data) > MAX_UPLOAD_BYTES:
        return "", "That file is too large. A clip of 10 to 40 seconds is all a voice needs."
    voices = _read(save_folder)
    if stem in voices and (clips / f"{stem}.wav").is_file():
        return "", f"There is a voice called {voices[stem].get('name') or stem} already. Remove it first, or pick another name."
    try:
        samples = decode(data)
        seconds = samples.size / RATE
        if seconds < MIN_SECONDS:
            return "", f"That clip is {seconds:.0f} seconds. A voice needs at least {MIN_SECONDS:.0f} seconds of someone speaking."
        samples = _even_loudness(samples[: int(MAX_SECONDS * RATE)])
    except NotAVoice as e:
        return "", f"Not stored: {e}."
    import soundfile
    clips.mkdir(parents=True, exist_ok=True)
    soundfile.write(str(clips / f"{stem}.wav"), samples, RATE, subtype="PCM_16")
    voices[stem] = {"name": shown, "gender": gender, "seconds": round(min(seconds, MAX_SECONDS), 1),
                    "new_settlers": bool(new_settlers), "added": int(time.time())}
    _write(save_folder, voices)
    logger.info(f"voices: stored {stem} ({min(seconds, MAX_SECONDS):.0f} s)")
    return stem, ""


def set_new_settlers(stem: str, on: bool, save_folder=None) -> bool:
    save_folder = save_folder or _folder
    voices = _read(save_folder) if save_folder else {}
    if stem not in voices:
        return False
    voices[stem]["new_settlers"] = bool(on)
    _write(save_folder, voices)
    return True


def remove(stem: str, save_folder=None) -> bool:
    """Takes one of the player's voices away: its clip and what was stored about it."""
    save_folder = save_folder or _folder
    clips = clips_folder(save_folder)
    voices = _read(save_folder) if save_folder else {}
    if clips is None or not stem.startswith(PREFIX) or stem not in voices:
        return False
    del voices[stem]
    _write(save_folder, voices)
    try:
        (clips / f"{stem}.wav").unlink()
    except OSError:
        pass
    return True
