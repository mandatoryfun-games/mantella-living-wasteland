"""Chatterbox TTS backend (devnen/Chatterbox-TTS-Server).

Clones per NPC from reference wavs stored ON THE SERVER - the same speaker
names the XTTS setup uses, so copying the XTTS server's speakers/en/*.wav into
the Chatterbox server's reference folder migrates the whole voice library.

Chosen after a blind A/B against XTTS: base speech quality tied,
but Chatterbox Turbo additionally supports paralinguistic tags - [laugh],
[sigh], [gasp], [cough] and friends - spoken as actual vocalisations. Known
tags are preserved through cleaning; unknown bracketed text is stripped so the
model never reads stage directions aloud.
"""
from __future__ import annotations

import io
import random
import re

import requests

from src.config.config_loader import ConfigLoader
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions
import src.utils as utils

logger = utils.get_logger()

# The tag vocabulary Chatterbox Turbo reports via /api/model-info. Kept as a
# constant so cleaning does not depend on the server being up; refreshed from
# the live server at startup when possible.
KNOWN_TAGS = {"laugh", "chuckle", "sigh", "gasp", "cough",
              "clear throat", "sniff", "groan", "shush"}


class Chatterbox(TTSable):
    """Chatterbox TTS handler."""

    # Loudness parity with XTTS, measured over 20 identical lines/voices:
    # XTTS averages RMS 0.132; Chatterbox 0.050 - a 2.65x gap, far beyond any
    # safe fixed gain (peaks already reach 0.78). Each line is therefore
    # normalised to the XTTS target, with the gain capped per line so peaks
    # never exceed PEAK_CEILING.
    # 0.132 is XTTS's measured level, which sounded slightly TOO loud
    # in the mix - so the target sits ~15% under it (about -1.4 dB).
    TARGET_RMS = 0.112
    PEAK_CEILING = 0.97

    @utils.time_it
    def __init__(self, config: ConfigLoader, game) -> None:
        super().__init__(config)
        self.__base_url = config.chatterbox_url
        self.__tags = set(KNOWN_TAGS)
        self.__available_refs: set[str] = set()

        logger.log(self._loglevel, 'Connecting to Chatterbox...')
        try:
            info = requests.get(f"{self.__base_url}/api/model-info", timeout=10).json()
            logger.log(self._loglevel,
                       f"Chatterbox model: {info.get('type')} on {info.get('device')}")
            server_tags = info.get("available_paralinguistic_tags") or []
            if server_tags:
                self.__tags = set(server_tags)
            elif not info.get("supports_paralinguistic_tags", False):
                # The full (non-turbo) model reads tags as words - never keep them.
                self.__tags = set()
            self.__refresh_references()
        except requests.RequestException as e:
            logger.error(f"Chatterbox server not reachable at {self.__base_url}: {e}")
            raise

        if not self.__available_refs:
            logger.warning(
                "Chatterbox has NO reference voices. Copy the XTTS server's "
                "speakers/en/*.wav into the Chatterbox server's reference "
                "audio folder, then restart.")

    def __refresh_references(self):
        files = requests.get(f"{self.__base_url}/get_reference_files", timeout=10).json()
        self.__available_refs = {
            self._sanitize_voice_name(f[:-4]) for f in files
            if isinstance(f, str) and f.lower().endswith(".wav")}
        logger.log(self._loglevel,
                   f"Chatterbox references available: {len(self.__available_refs)}")

    # --- voice selection -----------------------------------------------------

    def _resolve_reference(self, voice, in_game_voice, csv_in_game_voice,
                           advanced_voice_model, gender: int | None = None) -> str | None:
        """First candidate with a reference on the server, XTTS-style chain."""
        candidates = [advanced_voice_model, voice, in_game_voice,
                      csv_in_game_voice, f"fo4_{voice}" if voice else None]
        for cand in candidates:
            if not cand:
                continue
            name = self._sanitize_voice_name(cand)
            if name in self.__available_refs:
                return name
        prefix = "rand_f" if gender == 1 else "rand_m" if gender == 0 else "rand_"
        pool = [r for r in self.__available_refs if r.startswith(prefix)]
        if pool:
            pick = random.choice(sorted(pool))
            logger.warning(f"No Chatterbox reference for {voice}/{in_game_voice}; "
                           f"falling back to {pick}")
            return pick
        return None

    @utils.time_it
    def change_voice(self, voice: str, in_game_voice: str | None = None,
                     csv_in_game_voice: str | None = None,
                     advanced_voice_model: str | None = None,
                     voice_accent: str | None = None,
                     voice_gender: int | None = None,
                     voice_race: str | None = None,
                     voice_language: str | None = None):
        logger.log(self._loglevel,
                   f'Chatterbox voice: {voice} (in_game: {in_game_voice})')
        selected = self._resolve_reference(voice, in_game_voice, csv_in_game_voice,
                                           advanced_voice_model, gender=voice_gender)
        if selected is None:
            logger.error("Chatterbox has no usable reference at all.")
            selected = ""
        self._last_voice = selected

    # --- text ----------------------------------------------------------------

    def _clean_text(self, text: str) -> str:
        """Same spirit as XTTS's cleaner, but keep KNOWN paralinguistic tags.

        Unknown [bracketed text] is removed outright: the model reads it as
        words ("nods enthusiastically"), which is worse than losing an emote.
        """
        text = re.sub(r'\*[^*]+\*', '', text)
        text = text.replace('…', '...')
        text = re.sub(r'[—–]', ',', text)

        def keep_known(match):
            tag = match.group(1).strip().lower()
            return match.group(0) if tag in self.__tags else ''
        text = re.sub(r'\[([^\][]*)\]', keep_known, text)

        text = re.sub(r'-{2,}', '', text)
        text = re.sub(r'\.{3,}', '...', text)
        text = re.sub(r'\s{2,}', ' ', text)
        return text.strip()

    # --- synthesis -----------------------------------------------------------

    @utils.time_it
    def tts_synthesize(self, voiceline: str, final_voiceline_file: str,
                       synth_options: SynthesizationOptions):
        line = self._clean_text(voiceline)
        if not line:
            return
        # Generation parameters sent EXPLICITLY: the server fills omitted
        # fields from its config.yaml generation_defaults, and that file was
        # found shipping exaggeration 1.3 - theatrical and unstable. These are
        # the values the blind A/B actually compared.
        response = requests.post(f"{self.__base_url}/tts", json={
            "text": line,
            "voice_mode": "clone",
            "reference_audio_filename": f"{self._last_voice}.wav",
            "output_format": "wav",
            "split_text": False,
            "temperature": 0.8,
            "exaggeration": 0.5,
            "cfg_weight": 0.5,
            "speed_factor": 1.0,
        }, timeout=120)
        if response.status_code == 200:
            self._convert_to_16bit(io.BytesIO(response.content), final_voiceline_file)
        else:
            logger.error(f"Chatterbox synthesis failed "
                         f"({response.status_code}): {response.text[:200]}")

    def _convert_to_16bit(self, input_file, output_file=None):
        # XTTS's conversion, verbatim - it lives on that class rather than the
        # base, and the float scaling matters for clipping.
        import numpy as np
        import soundfile as sf
        if output_file is None:
            output_file = input_file
        data, samplerate = sf.read(input_file)
        if np.issubdtype(data.dtype, np.floating):
            rms = float(np.sqrt(np.mean(np.square(data)))) if data.size else 0.0
            peak = float(np.abs(data).max()) if data.size else 0.0
            if rms > 1e-6 and peak > 1e-6:
                gain = min(self.TARGET_RMS / rms, self.PEAK_CEILING / peak)
                data = data * max(gain, 1.0)   # never make a line QUIETER
            data = np.clip(data, -1.0, 1.0)
            data = (data * 32767).astype(np.int16)
        elif not np.issubdtype(data.dtype, np.int16):
            data = data.astype(np.int16)
        sf.write(output_file, data, samplerate, subtype='PCM_16')
