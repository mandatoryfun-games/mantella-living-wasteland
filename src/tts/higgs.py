"""Higgs TTS handler - bosonai/higgs-audio-v3-tts-4b via sglang-omni.

Runs on THIS machine in the HiggsTTS WSL distro (serve script
/opt/higgs/serve.sh, port 8010, --mem-fraction-static 0.40). Won a
listening test on a companion's voice; ~2.8s/line warm on the 5090
against OmniVoice's ~1.5s over LAN. VRAM with all stages loaded measured
17.8GB - co-residency with FO4VR at Quest 3 resolution is UNPROVEN.

License note: research/non-commercial with a creator carve-out - fine
locally, but this backend cannot be what the public Wabbajack list ships.

Server behaviours this module is built around:

* A missing reference FAILS LOUDLY - HTTP 500 naming the file. This is the
  best behaviour of any engine: the backend retries once with a gendered
  rand_* reference instead of the line coming out as a stranger.

* References are LOCAL PATHS inside the distro (/opt/higgs/refs), under
  --allowed-local-media-path. Only a subset of the 433-voice library is
  copied there so far; the fallback covers the gaps.

* Supplying the reference transcript "materially improves cloning quality"
  (their docs). Optional per-voice transcripts load from
  data/higgs_transcripts.json when present.

Output measures rms 0.082 / peak 0.64 - the same normalisation as the
OmniVoice backend reaches the target without the limiter engaging on
typical lines.
"""
import io
import json
import pathlib

import requests

from src.config.config_loader import ConfigLoader
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions
import src.utils as utils
# Loudness tuning (TARGET_RMS etc.) lives in omnivoice: _convert_to_16bit is
# rebound from there, so its lookups resolve through omnivoice's globals -
# re-importing the constants here would be dead weight that edits ignore.

logger = utils.get_logger()

MODEL = "bosonai/higgs-audio-v3-tts-4b"
REF_DIR = "/opt/higgs/refs"


class Higgs(TTSable):
    """Higgs TTS handler."""

    @utils.time_it
    def __init__(self, config: ConfigLoader, game) -> None:
        super().__init__(config)
        self.__base_url = config.higgs_url
        self._last_voice = ""
        self._last_gender: int | None = None
        logger.log(self._loglevel, 'Connecting to Higgs...')
        try:
            r = requests.get(f"{self.__base_url}/health", timeout=10)
            logger.log(self._loglevel, f'Higgs server: {r.json().get("status")}')
        except Exception as e:
            logger.error(f"Higgs server not reachable at {self.__base_url}: {e}")

    # --- voice ---------------------------------------------------------------

    # Same resolution semantics as the OmniVoice backend - the reference
    # library uses identical names.
    from src.tts.omnivoice import Omnivoice as _O
    _sanitize_voice_name = staticmethod(_O._sanitize_voice_name)
    _resolve_reference = _O._resolve_reference

    def change_voice(self, voice: str, in_game_voice: str | None = None,
                     csv_in_game_voice: str | None = None,
                     advanced_voice_model: str | None = None,
                     voice_accent: str | None = None,
                     voice_gender: int | None = None,
                     voice_race: str | None = None,
                     voice_language: str | None = None):
        logger.log(self._loglevel,
                   f'Higgs voice: {voice} (in_game: {in_game_voice})')
        self._last_gender = voice_gender
        self._last_voice = self._resolve_reference(
            voice, in_game_voice, csv_in_game_voice, advanced_voice_model,
            gender=voice_gender)

    # --- text ----------------------------------------------------------------

    TAG_SPOKEN = _O.TAG_SPOKEN
    SOUND_STEMS = _O.SOUND_STEMS          # *laughs* / (sighs) -> the written sound
    BARE_STAGE_STEMS = _O.BARE_STAGE_STEMS  # "Laugh, ..." with the brackets dropped
    _sound_for = _O._sound_for
    _clean_text = _O._clean_text

    # --- synthesis -----------------------------------------------------------

    @staticmethod
    def _transcripts() -> dict:
        try:
            p = pathlib.Path("data/higgs_transcripts.json")
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _payload(self, line: str, reference: str) -> dict:
        ref = {"audio_path": f"{REF_DIR}/{reference}.wav"}
        text = self._transcripts().get(reference)
        if text:
            ref["text"] = text
        return {
            "model": MODEL,
            "input": line,
            "references": [ref],
            "response_format": "wav",
            "temperature": 0.8,
            "top_k": 50,
            # ~13s of audio; game lines run 3-6s, this caps runaway generation.
            "max_new_tokens": 1024,
        }

    def tts_synthesize(self, voiceline: str, final_voiceline_file: str,
                       synth_options: SynthesizationOptions):
        line = self._clean_text(voiceline)
        if not line:
            return
        reference = self._last_voice
        for attempt in range(2):
            logger.log(self._loglevel, f"Higgs synth as {reference}")
            try:
                r = requests.post(f"{self.__base_url}/v1/audio/speech",
                                  json=self._payload(line, reference),
                                  timeout=120)
            except Exception as e:
                logger.error(f"Higgs synthesis failed: {e}")
                return
            if r.status_code == 200:
                self._convert_to_16bit(io.BytesIO(r.content),
                                       final_voiceline_file,
                                       radio=getattr(synth_options, "radio_comms", False))
                return
            # A missing reference names the file in a 500 - retry once with a
            # gendered rand voice rather than dropping the line.
            if (attempt == 0 and r.status_code == 500
                    and "No such file" in r.text):
                # _last_gender is only set by change_voice, which multi-NPC
                # flows skip - fall back on the reference NAME too, or a
                # female speaker with a missing wav came back male.
                ref_l = reference.lower()
                is_female = (self._last_gender == 1
                             or ref_l.startswith(("rand_f", "npcf"))
                             or "female" in ref_l)
                fallback = "rand_f01" if is_female else "rand_m01"
                logger.warning(f"Higgs reference {reference} missing on server;"
                               f" falling back to {fallback}")
                reference = fallback
                continue
            logger.error(f"Higgs synthesis failed ({r.status_code}): "
                         f"{r.text[:200]}")
            return

    _convert_to_16bit = _O._convert_to_16bit
