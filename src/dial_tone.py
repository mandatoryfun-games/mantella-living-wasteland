"""The dialling tone the handset plays while a call is being placed.

Using the item and then hearing nothing for a couple of seconds reads as a
failure - the player wonders whether the item did anything at all. A ring
tone turns that unavoidable wait (the request reaching Mantella, the
operator's line being synthesized) into part of the fiction, and it stops
of its own accord about when the switchboard answers.

Two sine tones in a ring cadence, generated on first use rather than
shipped: it keeps the mod free of another audio file, and the tone can be
retuned by editing numbers instead of re-recording anything.
"""
import math
import pathlib
import struct
import wave

import src.utils as utils

logger = utils.get_logger()

SAMPLERATE = 24000
DIAL_TONE_SECONDS = 2.4

# The classic pair used for a ringing line - together they beat in a way a
# single tone does not, which is what makes it read as "telephone".
TONE_HZ = (440.0, 480.0)
RING_ON = 0.8            # seconds of tone
RING_OFF = 0.4           # silence between rings
AMPLITUDE = 0.22         # quiet: it plays under nothing and must not startle


def ensure_dial_tone(path: pathlib.Path | str) -> pathlib.Path:
    """Return the tone file, generating it the first time it is needed."""
    path = pathlib.Path(path)
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)

    frames = bytearray()
    total = int(SAMPLERATE * DIAL_TONE_SECONDS)
    period = RING_ON + RING_OFF
    for n in range(total):
        t = n / SAMPLERATE
        if (t % period) < RING_ON:
            sample = sum(math.sin(2 * math.pi * hz * t) for hz in TONE_HZ)
            sample *= AMPLITUDE / len(TONE_HZ)
            # Soft edges, or each ring starts and stops with an audible click.
            edge = min(t % period, RING_ON - (t % period), 0.01) / 0.01
            sample *= max(0.0, edge)
        else:
            sample = 0.0
        frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLERATE)
        w.writeframes(bytes(frames))
    logger.info(f"Generated handset dialling tone at {path}")
    return path


# The radio channel's version of the "cough" cue the game plays when the
# microphone opens. Short, single tone, clearly not the ring cadence: the
# ring means "your call is being placed", the beep means "talk now".
# Two tones, high then low. A single flat sine is the thinnest waveform
# there is and reads as a glitch; a pair reads unmistakably as "your turn",
# which is why radios and answering machines use them.
BEEP_HZ = (1180.0, 880.0)
# 0.14s was too short to read as anything: in game it landed as a blip out
# of nowhere rather than a cue to speak. An answering-machine tone is about
# a third of a second, which is long enough to be unmistakably deliberate
# without delaying the reply.
BEEP_SECONDS = 0.45
# Louder than the dial tone (0.22), which is deliberately quiet background,
# but not by much: 0.55 was too loud in game, and 0.18 inaudible. This
# plays directly in the player's ears.
BEEP_AMPLITUDE = 0.32


def ensure_beep(path: pathlib.Path | str):
    """Return the mic-open cue, generating it the first time it is needed.

    Returns None if it cannot be written - a missing cue is a worse call,
    never a broken one.
    """
    path = pathlib.Path(path)
    try:
        total = int(SAMPLERATE * BEEP_SECONDS)
        if path.is_file():
            # The cache must not outlive the constants that made it: an
            # earlier loudness fix silently never reached any install
            # that had already generated the old quiet beep. Duration is
            # the cheap fingerprint - a tuned constant changes it or the
            # content, and regeneration costs nothing.
            try:
                with wave.open(str(path)) as existing:
                    if existing.getnframes() == total:
                        # Duration alone missed a loudness-only retune
                        # (0.55 -> 0.32): same length, wrong
                        # file served. Peak amplitude is the other tuned
                        # constant, so check both.
                        head = existing.readframes(min(total, 4096))
                        peak = max((abs(v) for (v,) in struct.iter_unpack("<h", head)),
                                   default=0) / 32767.0
                        if abs(peak - BEEP_AMPLITUDE) < 0.05:
                            return path
            except Exception:
                pass  # unreadable = stale; fall through and regenerate
        path.parent.mkdir(parents=True, exist_ok=True)
        frames = bytearray()
        fade = max(1, int(SAMPLERATE * 0.012))
        half = total // 2
        for n in range(total):
            # High tone then low. Each half restarts its own phase from the
            # start of that half, so the pitch change lands cleanly.
            if n < half:
                hz, t = BEEP_HZ[0], n / SAMPLERATE
            else:
                hz, t = BEEP_HZ[1], (n - half) / SAMPLERATE
            sample = math.sin(2 * math.pi * hz * t) * BEEP_AMPLITUDE
            # Soft in and out, or it clicks - and across the join too.
            edge = min(n, total - n, abs(n - half))
            sample *= min(1.0, edge / fade) if fade else 1.0
            frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLERATE)
            w.writeframes(bytes(frames))
        logger.info(f"Generated radio microphone cue at {path}")
        return path
    except Exception as e:
        logger.warning(f"Could not generate the radio cue at {path}: {e}")
        return None


# Someone calling the PLAYER (src/incoming_calls.py): an old telephone
# bell rather than the dial tone - two tones trilled 20 times a second, a double ring,
# three times. It must not sound like the player's own call being placed.
INCOMING_HZ = (1000.0, 1250.0)
INCOMING_TRILL_HZ = 20.0
INCOMING_PATTERN = ((0.4, True), (0.2, False), (0.4, True), (1.6, False))
INCOMING_RINGS = 3
INCOMING_AMPLITUDE = 0.26


def ensure_incoming_ring(path: pathlib.Path | str):
    """The incoming-call ring, generated the first time. None if it cannot be written."""
    path = pathlib.Path(path)
    try:
        if path.is_file():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        frames = bytearray()
        fade = int(SAMPLERATE * 0.008)
        for _ in range(INCOMING_RINGS):
            for seconds, on in INCOMING_PATTERN:
                count = int(SAMPLERATE * seconds)
                for n in range(count):
                    sample = 0.0
                    if on:
                        t = n / SAMPLERATE
                        hz = INCOMING_HZ[int(t * INCOMING_TRILL_HZ * 2) % 2]
                        sample = math.sin(2 * math.pi * hz * t) * INCOMING_AMPLITUDE
                        sample *= min(1.0, min(n, count - n) / fade) if fade else 1.0
                    frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLERATE)
            w.writeframes(bytes(frames))
        logger.info(f"Generated incoming-call ring at {path}")
        return path
    except Exception as e:
        logger.warning(f"Could not generate the incoming-call ring at {path}: {e}")
        return None


# The channel opening: a call connected and the first line still being written
# and voiced was dead air - about 9 s on an incoming call. A squelch burst, then soft
# radio static fading out, so the wait sounds like a channel and not like a hang.
STATIC_SQUELCH_SECONDS = 0.09
STATIC_SECONDS = 0.9          # short: in-ear playback is one sound at a time, and the first line waits for it
STATIC_AMPLITUDE = 0.10
SQUELCH_AMPLITUDE = 0.22


def ensure_radio_static(path: pathlib.Path | str):
    """The squelch + static played when a call connects, generated the first time. None on failure."""
    path = pathlib.Path(path)
    try:
        if path.is_file():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        import random
        rng = random.Random(7)
        frames = bytearray()
        total = int(SAMPLERATE * (STATIC_SQUELCH_SECONDS + STATIC_SECONDS))
        squelch = int(SAMPLERATE * STATIC_SQUELCH_SECONDS)
        lp = hp_in = hp_out = 0.0
        for n in range(total):
            noise = rng.uniform(-1.0, 1.0)
            # radio band: a one-pole low-pass (~3 kHz) and high-pass (~400 Hz) on white noise
            lp += 0.55 * (noise - lp)
            hp_out = 0.9 * (hp_out + lp - hp_in)
            hp_in = lp
            if n < squelch:
                t = n / SAMPLERATE
                sample = SQUELCH_AMPLITUDE * (0.6 * hp_out + 0.4 * math.sin(2 * math.pi * 1600.0 * t))
            else:
                k = (n - squelch) / (total - squelch)
                sample = STATIC_AMPLITUDE * hp_out * (1.0 - k) ** 1.5      # fades away
            edge = min(n, total - n) / (SAMPLERATE * 0.005)
            sample *= min(1.0, edge)
            frames += struct.pack("<h", int(max(-1.0, min(1.0, sample)) * 32767))
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SAMPLERATE)
            w.writeframes(bytes(frames))
        logger.info(f"Generated radio channel static at {path}")
        return path
    except Exception as e:
        logger.warning(f"Could not generate the radio static at {path}: {e}")
        return None


DIAL_TONE_FILE = "dial_tone.wav"
BEEP_FILE = "radio_beep.wav"
INCOMING_RING_FILE = "incoming_ring.wav"
RADIO_STATIC_FILE = "radio_static.wav"


def prepare_radio_audio(save_folder) -> None:
    """Build the handset's tones ahead of the first call.

    Both are generated on demand, and on demand means on the request path -
    adding work to the one moment the player is already waiting through,
    between using the handset and hearing it ring. Doing it at startup costs
    nothing anybody is waiting for.

    Only into a folder that already exists as a directory. Every real
    save_folder does - Mantella wrote config.ini there long before this
    runs - while a test's MagicMock config turns its repr into a relative
    path that mkdir() happily created under the repo root, piling up
    directories of MagicMock/... wavs.
    """
    try:
        folder = pathlib.Path(save_folder)
        if not folder.is_dir():
            logger.debug(f"Not preparing radio audio: {save_folder!r} is not "
                         f"an existing directory")
            return
    except (TypeError, ValueError):
        return
    try:
        ensure_dial_tone(folder / DIAL_TONE_FILE)
    except Exception as e:
        logger.warning(f"Could not prepare the dialling tone: {e}")
    ensure_beep(folder / BEEP_FILE)
