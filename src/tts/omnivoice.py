"""OmniVoice TTS handler - jagerius/OmniSkyrim's server, port 7860.

Chosen for trial after an A/B: quality judged "very good" against
XTTS and Chatterbox Turbo, mean 2.08s/line over LAN (RTF 0.54) including
first-use clone-prompt encoding; warmed voices ~1.5s. The server is a plain
Gradio app, so synthesis is queue -> SSE result -> fetch file.

Two server behaviours this module is built around:

* A reference the server cannot find does NOT error - it silently falls back
  to a default MALE voice (verified live: a female companion came out a man).
  Every synthesis logs the reference name so a wrong-voice report can be
  traced, and the server's voices/ folder must hold the full reference set.

* speaker_audio must be the path WITH the folder: "voices/<name>.wav".
  A bare filename never resolves and (see above) silently falls back - fast,
  which is what made it look like a cache hit when this was first probed.
  The real file costs ~25s once (clone-prompt encoding), then is cached.

Output is quieter than XTTS (measured rms 0.041 vs 0.133 over the same 20
lines) but with LOW peaks (mean 0.29, max 0.69), so unlike Chatterbox the
full RMS boost fits under the peak ceiling and plain normalisation reaches
parity.

A voice the server does NOT hold. The server may run on another PC; a
reference built here - a bar singer's - is then not in its voices folder,
the fast route answers 404 and the Gradio flow speaks each line in a random
voice (switching between male, female and different versions). The fast route takes names inside its own folder only,
so the sample cannot be put there from here. What does work: the server's
second Gradio endpoint (/lambda: text + an uploaded reference file). When a
name is not on the server and its wav is known locally, the wav is uploaded
once per session and lines in that voice go through /lambda - measured 0.82 s
a line against 0.65-0.85 s on the fast route, 2.4 s for the first. A voice
that IS on the server always takes the fast route; this is the net under it.
"""
import io
import json
import logging
import pathlib
import threading
import time

import requests

from src.config.config_loader import ConfigLoader
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions
import src.utils as utils

logger = utils.get_logger()

# 0.112 (XTTS parity minus 15%) was judged ~20% too quiet in game,
# which lands back at XTTS's own measured 0.132-0.133.
TARGET_RMS = 0.134
# Above the knee, peaks are rounded with tanh instead of capping the whole
# line's gain - at this target the peakiest lines exceed the ceiling, and a
# hard cap would silently keep exactly the emphatic lines quiet.
SOFT_KNEE = 0.90
SOFT_CEILING = 0.99      # tanh asymptote: peaks approach but never reach this
MAX_GAIN = 8.0

# /gradio_api/info parameter order for generate_audio. Zonos-flavoured.
_N_PARAMS = 29
_IDX_TEXT, _IDX_LANGUAGE, _IDX_SPEAKER = 1, 2, 3
_IDX_PITCH_STD = 15
_IDX_SPEAKER_NOISED, _IDX_JOB_ID, _IDX_RANDOMIZE = 18, 26, 27

# The server default renders noticeably flat next to Chatterbox Turbo.
# 45 / 70 / 100 were auditioned on three companion voices;
# 70 won, with 100 judged good but no better.
PITCH_STD = 70.0

# OmniVoice's own sound tags (its README): written in the line ("[laughter] You got me."), they are performed. Any
# other name in brackets is read out as a word - a listening test gave "Chuckle, you actually pay for that?".
OMNIVOICE_TAGS = frozenset({
    "laughter", "sigh", "confirmation-en", "question-en", "question-ah", "question-oh", "question-ei", "question-yi",
    "surprise-ah", "surprise-oh", "surprise-wa", "surprise-yo", "dissatisfaction-hnn"})
# the model's many names for a sound, by the start of the word, to the one tag OmniVoice performs it with
SOUND_STEM_TAGS = {
    "laugh": "laughter", "chuckl": "laughter", "giggl": "laughter", "snicker": "laughter", "cackl": "laughter",
    "chortl": "laughter",
    "sigh": "sigh",
    "gasp": "surprise-oh",
    "scoff": "dissatisfaction-hnn", "groan": "dissatisfaction-hnn", "huff": "dissatisfaction-hnn",
    "grumbl": "dissatisfaction-hnn", "hmph": "dissatisfaction-hnn", "tsk": "dissatisfaction-hnn",
}


def omnivoice_sound_tag(inner: str) -> str | None:
    """The OmniVoice tag for what the model wrote in brackets or as an emote ("chuckle", "laughs softly",
    "sighs"), or None when it is not a sound OmniVoice performs. A sound with a word or two after it counts
    ("laughs softly"); a described action does not ("leans on the bar and laughs", "grins and sighs at the sky")."""
    text = str(inner or "").strip().lower()
    if text in OMNIVOICE_TAGS:
        return text
    words = text.split()
    if not words or len(words) > 3:
        return None
    for stem, tag in SOUND_STEM_TAGS.items():
        if words[0].startswith(stem):
            return tag
    return None
# a 5xx from the server is its own passing trouble (out of VRAM, clearing its cache): the line is tried once
# more after this, instead of going to the game with no audio
FAST_RETRY_SECONDS = 1.0
VOICE_NOT_HELD = "does not resolve"     # in the fast route's 404 for a voice the server has no sample of

# The running backend, for callers that hold only a reference name (the bar
# singers hand out voices). None while another voice engine is in use.
_active = None
# Folders on THIS machine that hold reference wavs by name (<name>.wav).
_sample_dirs: list[pathlib.Path] = []


OWN_PREFIX = "own_"         # a voice the player uploaded on the Voices page (src/voice_library.py)


def add_sample_dir(folder) -> None:
    """Reference wavs built on this machine live here; a name the server does
    not hold is looked up in these folders and sent with the request."""
    f = pathlib.Path(folder)
    if f not in _sample_dirs:
        _sample_dirs.append(f)


def remove_sample_dir(folder) -> None:
    f = pathlib.Path(folder)
    if f in _sample_dirs:
        _sample_dirs.remove(f)


def local_sample(stem: str) -> pathlib.Path | None:
    for d in _sample_dirs:
        f = d / f"{stem}.wav"
        if f.is_file():
            return f
    return None


def ensure_reference(stem: str) -> str:
    """Make sure lines in this voice will come out in this voice.
    "server" - the server holds it; "sent" - it does not, the local sample
    was uploaded for this session; "missing" - neither; "" - OmniVoice is not
    the voice engine in use (nothing to check)."""
    tts = _active
    if tts is None:
        return ""
    return tts.ensure_reference(stem)


def build_generate_payload(text: str, speaker_audio: str) -> list:
    """The positional data array for /gradio_api/call/generate_audio.

    Every tuning knob is None so the server's own defaults apply - the same
    takes the A/B judged. randomize_seed stays False for reproducibility.
    """
    data = [None] * _N_PARAMS
    data[_IDX_TEXT] = text
    data[_IDX_LANGUAGE] = "en"
    data[_IDX_SPEAKER] = speaker_audio
    data[_IDX_PITCH_STD] = PITCH_STD
    data[_IDX_SPEAKER_NOISED] = False
    data[_IDX_JOB_ID] = 0
    data[_IDX_RANDOMIZE] = False
    return data


def parse_sse_result(text: str, base: str = "") -> str | None:
    """The wav URL out of a finished /gradio_api/call GET, or None.

    The stream's last data: line carries the return values; the first is a
    gradio FileData dict (url/path) or a bare path string.
    """
    payload = None
    for line in text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
    if not payload or payload == "null":
        return None
    try:
        result = json.loads(payload)[0]
    except (ValueError, IndexError, TypeError):
        return None
    if isinstance(result, dict):
        if result.get("url"):
            # Windows resolves localhost as ::1 first and the server binds
            # IPv4 only - the fallback costs ~2s per request. Numeric always.
            return result["url"].replace("//localhost:", "//127.0.0.1:")
        result = result.get("path")
    if not result:
        return None
    return f"{base}/gradio_api/file={result}"


class Omnivoice(TTSable):
    """OmniVoice TTS handler."""

    # what the reply pipeline asks a voice service (output_manager): a sound the model writes is kept for this
    # voice as its own tag instead of being cut with the stage directions
    sound_tag = staticmethod(omnivoice_sound_tag)

    @utils.time_it
    def __init__(self, config: ConfigLoader, game) -> None:
        super().__init__(config)
        self.__base_url = config.omnivoice_url
        self._last_voice = ""
        self._on_server: set[str] = set()         # names the server answered with audio
        self._sent: dict[str, str] = {}           # name -> the uploaded sample's path on the server
        self._lambda_defaults: list | None = None
        global _active
        _active = self
        self._manifest = self._load_manifest()
        logger.log(self._loglevel, 'Connecting to OmniVoice...')
        self._fast_route = False
        try:
            requests.get(f"{self.__base_url}/gradio_api/info", timeout=10)
            logger.log(self._loglevel, 'OmniVoice server is up.')
            # Direct route (one POST, wav bytes back) vs the three-request
            # Gradio flow - worth ~0.3s per line. Optional server-side.
            # Probed with a REAL one-word synthesis: Gradio's catch-all
            # swallows GETs (404 either way). Two answers mean the route is there: audio, or its
            # own "does not resolve" 404 - a player's server holds no voices at first. An absent route
            # answers a bare "Not Found". Also pre-warms one voice's clone cache.
            stem = sorted(self._manifest)[0] if self._manifest else "rand_f01"
            r = requests.post(f"{self.__base_url}/tts_to_audio",
                              json={"text": "OK.", "speaker_wav": stem,
                                    "language": "en"}, timeout=30)
            self._fast_route = ((r.status_code == 200 and r.content[:4] == b"RIFF")
                                or (r.status_code == 404 and VOICE_NOT_HELD in r.text))
            logger.log(self._loglevel,
                       f"OmniVoice fast route: "
                       f"{'available' if self._fast_route else 'absent (Gradio flow)'}")
        except Exception as e:
            logger.error(f"OmniVoice server not reachable at "
                         f"{self.__base_url}: {e}")

    # --- voice ---------------------------------------------------------------

    @staticmethod
    def _load_manifest() -> set:
        """data/tts_reference_manifest.txt - the reference names VERIFIED to
        exist on the server (every one fetched successfully).
        The server has no listing endpoint and a missing name is a silent
        RANDOM voice per line, so this file is the only availability check."""
        # the voices built from the player's own game (src/game_voices.py) are known too: their samples are
        # on this PC and are sent to the server when a character first speaks in one
        from src import game_voices
        built = set(game_voices.built())
        try:
            path = pathlib.Path("data/tts_reference_manifest.txt")
            names = {l.strip() for l in path.read_text(encoding="utf-8").splitlines()
                     if l.strip()} | built
            if names:
                logger.log(logging.INFO,
                           f"OmniVoice manifest: {len(names)} verified references")
            return names
        except Exception:
            if built:
                return built
            logger.warning("No voices are known yet: a voice the voice server does not have plays as a random "
                           "voice. Build the voices from your game on the Setup page.")
            return set()

    @staticmethod
    def _sanitize_voice_name(name: str) -> str:
        """"NPCFPiper (0001928A)" -> "npcfpiper"."""
        import re
        name = re.sub(r'\s*\([^)]*\)\s*$', '', name)
        return name.lower().replace(' ', '')

    def _resolve_reference(self, voice: str | None, in_game_voice: str | None,
                           csv_in_game_voice: str | None,
                           advanced_voice_model: str | None,
                           gender: int | None = None) -> str:
        """Best reference name under the XTTS naming convention.

        The server offers no listing endpoint, so unlike the other backends
        this cannot CHECK a name exists - and a miss is a silent male
        fallback. The order therefore leans on the library's convention
        instead of availability:

          1. advanced_voice_model - an explicit override, always honoured
          2. voice, when it is a rand_* name - the registry's persistent
             settler voices, which always exist
          3. in_game_voice - the VOICE TYPE (npcfpiper), which is how the
             383 game references are named. A character's display name
             is NOT a reference and would silently come out male.
          4. the remaining names, as a last resort
        """
        manifest = getattr(self, "_manifest", set())

        def usable(name):
            # a voice the player uploaded is not in the list of the server's voices: its clip is on this PC
            # and is sent with the line
            return name and (not manifest or name in manifest
                             or (name.startswith(OWN_PREFIX) and local_sample(name) is not None))

        if advanced_voice_model:
            name = self._sanitize_voice_name(advanced_voice_model)
            if usable(name):
                return name
        # a voice the registry chose on purpose - a generic settler's rand_ voice,
        # a bar singer's pack (singer_<id>) - wins over the in-game voice type
        if voice and voice.lower().startswith(("rand_", "singer_", OWN_PREFIX)):
            name = self._sanitize_voice_name(voice)
            if usable(name):
                return name
        for candidate in (in_game_voice, csv_in_game_voice, voice):
            if candidate:
                name = self._sanitize_voice_name(candidate)
                if usable(name):
                    return name
        # Nothing verified - a stable gendered rand voice, hashed from the
        # character so the same NPC keeps the same voice every line.
        prefix = "rand_f" if gender == 1 else "rand_m"
        pool = sorted(n for n in manifest if n.startswith(prefix))
        if not pool:
            # a player's voice server has no rand_ voices: the settler pool built from their game stands in
            from src.settler_voices import SETTLER_VOICES
            pool = sorted(n for n in SETTLER_VOICES["female" if gender == 1 else "male"] if n in manifest)
        if pool:
            seed = self._sanitize_voice_name(
                in_game_voice or voice or csv_in_game_voice or "x")
            # zlib.crc32, not hash(): hash() is salted per process, and the
            # voice must survive a Mantella restart.
            import zlib
            pick = pool[zlib.crc32(seed.encode()) % len(pool)]
            logger.warning(f"OmniVoice: no verified reference for "
                           f"{voice}/{in_game_voice}; using {pick}")
            return pick
        return f"{prefix}01"

    def change_voice(self, voice: str, in_game_voice: str | None = None,
                     csv_in_game_voice: str | None = None,
                     advanced_voice_model: str | None = None,
                     voice_accent: str | None = None,
                     voice_gender: int | None = None,
                     voice_race: str | None = None,
                     voice_language: str | None = None):
        logger.log(self._loglevel,
                   f'OmniVoice voice: {voice} (in_game: {in_game_voice})')
        self._last_voice = self._resolve_reference(
            voice, in_game_voice, csv_in_game_voice, advanced_voice_model,
            gender=voice_gender)

    # --- a voice the server does not hold -------------------------------------

    def server_has(self, stem: str) -> bool:
        """One short synthesis on the fast route: the only way to ask."""
        return self._ask_server(stem) is True

    def _ask_server(self, stem: str) -> bool | None:
        """True: the server holds the voice. False: it said it does not (404). None: no answer (unreachable,
        timed out, busy) - not knowing is not "it lacks it", and the player's own copy there must still win."""
        if stem in self._on_server:
            return True
        try:
            r = requests.post(f"{self.__base_url}/tts_to_audio",
                              json={"text": "OK.", "speaker_wav": stem, "language": "en"}, timeout=30)
        except Exception as e:
            logger.warning(f"OmniVoice: could not ask the server about '{stem}': {e}")
            return None
        if r.status_code == 200 and r.content[:4] == b"RIFF":
            self._on_server.add(stem)
            return True
        if r.status_code == 404:
            return False
        logger.warning(f"OmniVoice: the server gave no answer about '{stem}' ({r.status_code})")
        return None

    def warm_voice(self, stem: str) -> None:
        """Load a voice on the server before its first line, in the background:
        a throwaway one-word synthesis. A cold voice took 3.0 s for a one-word line (1.4 s of
        audio) on an incoming call, warm ones 0.6-0.8 s. Used while a call rings."""
        if not stem:
            return

        def _warm():
            t0 = time.time()
            try:
                if stem in self._on_server:
                    requests.post(f"{self.__base_url}/tts_to_audio",
                                  json=self._fast_payload("Hm.", stem), timeout=30)
                elif not self.server_has(stem):      # server_has itself synthesizes one word
                    self.ensure_reference(stem)      # not on the server: send its sample now
                logger.log(self._loglevel, f"OmniVoice: warmed '{stem}' in {time.time() - t0:.2f} s")
            except Exception as e:
                logger.debug(f"OmniVoice: could not warm '{stem}': {e}")

        threading.Thread(target=_warm, name=f"warm-{stem}", daemon=True).start()

    def send_reference(self, stem: str, sample: pathlib.Path) -> bool:
        """Upload a reference wav; it is then usable through /lambda for as
        long as the server keeps its upload folder (until it restarts)."""
        try:
            with open(sample, "rb") as f:
                r = requests.post(f"{self.__base_url}/gradio_api/upload",
                                  files={"files": (f"{stem}.wav", f, "audio/wav")}, timeout=60)
            r.raise_for_status()
            self._sent[stem] = r.json()[0]
            return True
        except Exception as e:
            logger.error(f"OmniVoice: could not send the sample for '{stem}' to the server: {e}")
            self._sent.pop(stem, None)
            return False

    def ensure_reference(self, stem: str) -> str:
        if not stem:
            return "missing"
        if stem in self._sent:
            return "sent"
        held = self._ask_server(stem)
        if held:
            return "server"
        sample = local_sample(stem)
        if held is None:
            # no answer: nothing is sent; the lines try the server's own copy first (tts_synthesize)
            return "unreachable" if sample else "missing"
        if sample and self.send_reference(stem, sample):
            logger.log(self._loglevel,
                       f"OmniVoice: '{stem}' is not in the server's voices folder - its sample was sent for this "
                       f"session. Copy {sample} into the server's voices folder to have it there for good.")
            return "sent"
        # the sample is here but the server could not take it: unreachable, not
        # missing - "build the pack again" was the wrong advice for a server at a changed address
        return "unreachable" if sample else "missing"

    def _lambda_settings(self) -> list:
        """The server's own defaults for /lambda's sliders (guidance, steps, speed, seed)."""
        if self._lambda_defaults is None:
            values = [2.0, 12, 1.1, 0]
            try:
                info = requests.get(f"{self.__base_url}/gradio_api/info", timeout=10).json()
                params = info["named_endpoints"]["/lambda"]["parameters"]
                got = [p.get("parameter_default") for p in params[2:6]]
                if len(got) == 4 and all(isinstance(v, (int, float)) for v in got):
                    values = got
            except Exception:
                pass
            self._lambda_defaults = values
        return list(self._lambda_defaults)

    def _synth_with_sample(self, line: str, stem: str) -> bytes | None:
        """One line through /lambda with the uploaded sample. None on failure."""
        file_data = {"path": self._sent[stem], "meta": {"_type": "gradio.FileData"}}
        try:
            r = requests.post(f"{self.__base_url}/gradio_api/call/lambda",
                              json={"data": [line, file_data] + self._lambda_settings()}, timeout=30)
            r.raise_for_status()
            event_id = r.json()["event_id"]
            r = requests.get(f"{self.__base_url}/gradio_api/call/lambda/{event_id}", timeout=120)
            r.raise_for_status()
        except Exception as e:
            logger.error(f"OmniVoice synthesis with a sent sample failed: {e}")
            return None
        payload = None
        for row in r.text.splitlines():
            if row.startswith("data:"):
                payload = row[5:].strip()
        try:
            result = json.loads(payload)[0] if payload and payload != "null" else None
        except (ValueError, IndexError, TypeError):
            result = None
        if not isinstance(result, dict) or not (result.get("path") or result.get("url")):
            return None
        # by path through THIS base address: the url the server gives names its own idea of its host
        url = (f"{self.__base_url}/gradio_api/file={result['path']}" if result.get("path") else result["url"])
        try:
            audio = requests.get(url, timeout=60)
        except requests.RequestException as e:
            # escaping here skipped the re-send retry and the fallbacks
            logger.warning(f"OmniVoice: could not fetch the line's audio: {e}")
            return None
        return audio.content if audio.status_code == 200 and audio.content[:4] == b"RIFF" else None

    def _speak_with_sample(self, line: str, stem: str, final_voiceline_file: str, synth_options) -> bool:
        """True when the line was written in the sent voice. A sample the
        server no longer has (it restarted) is sent again, once."""
        for attempt in (1, 2):
            if stem not in self._sent:
                sample = local_sample(stem)
                if not sample or not self.send_reference(stem, sample):
                    return False
            wav = self._synth_with_sample(line, stem)
            if wav:
                self._convert_to_16bit(io.BytesIO(wav), final_voiceline_file,
                                       radio=getattr(synth_options, "radio_comms", False))
                return True
            self._sent.pop(stem, None)
        return False

    @staticmethod
    def _reference_path(name: str) -> str:
        """The server resolves references only as voices/<name>.wav - a bare
        filename silently becomes a RANDOM default voice per request."""
        return f"voices/{name}.wav"

    # --- text ----------------------------------------------------------------

    # A sound OmniVoice has a tag for goes as that tag (OMNIVOICE_TAGS, omnivoice_sound_tag). For the rest
    # it vocalises WRITTEN sounds convincingly. Every entry here passed a listening test on a companion's voice
    # at pitch_std 70; a written sniff was the one failure, so
    # [sniff] is stripped along with unknown tags. The LLM keeps emitting the
    # same tag vocabulary regardless of engine - Chatterbox Turbo vocalises
    # the brackets natively, this backend translates them.
    TAG_SPOKEN = {
        "laugh": "Ha ha ha!",
        "chuckle": "Heh heh.",
        "sigh": "Ahhh...",
        "gasp": "Ah!",
        "groan": "Ughhh.",
        "cough": "Kh-khm.",
        "clear throat": "Ahem.",
        "shush": "Shhh!",
    }

    # An emote that IS a sound - "*laughs*", "(sighs)", "[chuckles]",
    # "*laughs softly*", "*clears her throat*" - becomes the written sound
    # from TAG_SPOKEN. Keyed on the emote's FIRST word, stem-matched, so
    # "laughs softly" laughs but "smirks and laughs at ..." (a described
    # action) is dropped. Otherwise an NPC says the word "laugh" when the
    # model writes the laugh as an emote, not as the [laugh] tag.
    SOUND_STEMS = {
        "laugh": "laugh", "giggl": "laugh", "chuckl": "chuckle", "sigh": "sigh",
        "gasp": "gasp", "groan": "groan", "cough": "cough", "clear": "clear throat",
        "shush": "shush",
    }
    # Words that only ever open a line as a stage direction when a comma
    # follows straight after: the sounds above, plus the silent emotes the
    # model writes the same way. Deliberately short - "Well," "Look," "Right,"
    # are speech.
    BARE_STAGE_STEMS = tuple(SOUND_STEMS) + (
        "smirk", "grin", "snort", "shrug", "wink", "scoff", "smil", "nod", "frown",
    )

    def _sound_for(self, inner: str) -> str | None:
        # OmniVoice's own tag; a service that borrows this cleaner (higgs) has no sound_tag and gets the written sound
        tag_of = getattr(self, "sound_tag", None)
        tag = tag_of(inner) if tag_of else None
        if tag:
            return f"[{tag}]"
        words = inner.strip().lower().split()
        if not words:
            return None
        first = words[0]
        for stem, tag in self.SOUND_STEMS.items():
            if first.startswith(stem):
                if tag == "clear throat" and "throat" not in inner.lower():
                    return None
                # a bare sound, or a sound plus a qualifier ("laughs softly");
                # not a sound buried in a longer described action
                if len(words) <= 3:
                    return self.TAG_SPOKEN[tag]
        return None

    def _clean_text(self, text: str) -> str:
        """Translate known tags, strip the rest - the model reads leftover
        brackets as words. Drops *emotes* and (actions) WHOLE: stripping
        only the asterisks voiced "*smirks*" as the word "smirks"
        - unless the emote is itself a sound, which is voiced."""
        import re

        def replace_tag(match):
            inner = match.group(1).strip().lower()
            return self._sound_for(inner) or self.TAG_SPOKEN.get(inner) or ''

        text = re.sub(r'\[([^\]]*)\]', replace_tag, text)

        # The brackets dropped: "Laugh, don't be callin' me that", "Smirk,
        # ah, respect" - a recurring model habit. A
        # stage word standing alone at the START of the line, cut off by a
        # comma - optionally with one qualifier, "Laughs softly," - is the
        # emote without its brackets: a sound is voiced, anything else
        # goes. "Laugh all you want, ..." has no comma after the word and
        # is a sentence, so it stays.
        def replace_bare_opener(match):
            inner = match.group(1)
            first = inner.split()[0].lower()
            if not any(first.startswith(stem) for stem in self.BARE_STAGE_STEMS):
                return match.group(0)
            sound = self._sound_for(inner)
            return (sound + ' ') if sound else ''

        text = re.sub(r'^\s*([A-Za-z]+(?:\s+[A-Za-z]+)?)\s*,\s*', replace_bare_opener, text, count=1)

        def replace_emote(match):
            # "*smirks*" at a sentence boundary or "*walks off*" is an emote
            # and goes whole; "Not *that* bad" is emphasis and keeps its word.
            inner = match.group(1).strip()
            sound = self._sound_for(inner)
            if sound:
                return ' ' + sound + ' '
            before = text[:match.start()].rstrip()
            at_boundary = not before or before.endswith(('.', '!', '?', '"', ':'))
            return ' ' if (' ' in inner or at_boundary) else inner

        text = re.sub(r'\*([^*]*)\*', replace_emote, text)
        text = text.replace('*', '')
        # a parenthesised stage direction; a whole-line one is speech
        whole = re.fullmatch(r'\s*\((.*)\)\s*', text, re.S)
        if whole and re.search(r'[.!?]\s*$', whole.group(1).strip()):
            text = whole.group(1)

        def replace_paren(match):
            sound = self._sound_for(match.group(1))
            return ' ' + sound + ' ' if sound else ' '

        text = re.sub(r'\(([^()]*)\)', replace_paren, text)
        text = re.sub(r'\s+([,.;:!?])', r'\1', text)
        text = text.replace('…', '...')
        return ' '.join(text.split())

    # --- synthesis -----------------------------------------------------------

    def _fast_payload(self, line: str, stem: str) -> dict:
        """Contract agreed with the server side: speaker_wav is
        the STEM (the route resolves voices/<stem>.wav itself, so the
        bare-filename fallback bug cannot recur), wav bytes come straight
        back in the response body."""
        return {
            "text": line,
            "speaker_wav": stem,
            "language": "en",
            "pitch_std": PITCH_STD,
        }

    def tts_synthesize(self, voiceline: str, final_voiceline_file: str,
                       synth_options: SynthesizationOptions):
        line = self._clean_text(voiceline)
        if not line:
            return
        stem = self._last_voice
        if stem in getattr(self, "_sent", {}):
            # not on the server: its sample travels with the request
            logger.log(self._loglevel, f"OmniVoice synth as {stem} (sample sent this session)")
            if self._speak_with_sample(line, stem, final_voiceline_file, synth_options):
                return
        if getattr(self, "_fast_route", False):
            logger.log(self._loglevel, f"OmniVoice fast synth as {self._last_voice}")
            try:
                r = requests.post(f"{self.__base_url}/tts_to_audio",
                                  json=self._fast_payload(line, self._last_voice),
                                  timeout=120)
            except Exception as e:
                logger.error(f"OmniVoice fast route failed: {e}")
                return
            if r.status_code >= 500:
                logger.warning(f"OmniVoice fast route {r.status_code}: {r.text[:120]} - the line is tried once "
                               f"more in {FAST_RETRY_SECONDS:.0f} s")
                time.sleep(FAST_RETRY_SECONDS)
                try:
                    r = requests.post(f"{self.__base_url}/tts_to_audio",
                                      json=self._fast_payload(line, self._last_voice),
                                      timeout=120)
                except Exception as e:
                    logger.error(f"OmniVoice fast route failed: {e}")
                    return
            if r.status_code == 200:
                self._convert_to_16bit(io.BytesIO(r.content), final_voiceline_file,
                                       radio=getattr(synth_options, "radio_comms", False))
                return
            if r.status_code == 404 and local_sample(stem):
                # The server does not hold this voice and its sample is here:
                # send it, rather than let the Gradio flow pick a random voice.
                logger.log(self._loglevel, f"OmniVoice: '{stem}' is not on the server - sending its sample")
                if self._speak_with_sample(line, stem, final_voiceline_file, synth_options):
                    return
            logger.error(f"OmniVoice fast route {r.status_code}: {r.text[:160]} "
                         f"- falling back to Gradio flow for this line")
        elif stem not in getattr(self, "_sent", {}) and local_sample(stem):
            # without the fast route the server cannot say which voices it holds, and the flow below speaks one it
            # lacks in its default voice: a sample on this PC is always sent
            logger.log(self._loglevel, f"OmniVoice: sending the sample of '{stem}'")
            if self._speak_with_sample(line, stem, final_voiceline_file, synth_options):
                return
        reference = self._reference_path(self._last_voice)
        logger.log(self._loglevel, f"OmniVoice synth as {reference}")
        try:
            r = requests.post(
                f"{self.__base_url}/gradio_api/call/generate_audio",
                json={"data": build_generate_payload(line, reference)},
                timeout=30)
            r.raise_for_status()
            event_id = r.json()["event_id"]
            # Blocks until the job finishes, streaming SSE lines.
            r = requests.get(
                f"{self.__base_url}/gradio_api/call/generate_audio/{event_id}",
                timeout=120)
            r.raise_for_status()
        except Exception as e:
            logger.error(f"OmniVoice synthesis failed: {e}")
            return
        url = parse_sse_result(r.text, base=self.__base_url)
        if not url:
            logger.error(f"OmniVoice returned no audio: {r.text[:200]}")
            return
        audio = requests.get(url, timeout=60)
        if audio.status_code != 200:
            logger.error(f"OmniVoice file fetch failed ({audio.status_code})")
            return
        self._convert_to_16bit(io.BytesIO(audio.content), final_voiceline_file,
                               radio=getattr(synth_options, "radio_comms", False))

    def _convert_to_16bit(self, input_file, output_file=None, radio: bool = False):
        """Normalise to TARGET_RMS with a soft knee on the peaks.

        Unlike the Chatterbox backend's min(rms_gain, peak_gain), the full
        RMS boost is always applied and only the samples above SOFT_KNEE are
        compressed (tanh) into the remaining headroom - so a single transient
        cannot keep the whole line quiet."""
        import numpy as np
        import soundfile as sf
        if output_file is None:
            output_file = input_file
        data, samplerate = sf.read(input_file)
        if radio and np.issubdtype(data.dtype, np.floating):
            from src.pa_radio import apply_radio_eq
            data = apply_radio_eq(data, samplerate)
        if np.issubdtype(data.dtype, np.floating):
            rms = float(np.sqrt(np.mean(np.square(data)))) if data.size else 0.0
            if rms > 1e-6:
                gain = min(TARGET_RMS / rms, MAX_GAIN)
                data = data * max(gain, 1.0)   # never make a line QUIETER
                over = np.abs(data) > SOFT_KNEE
                if over.any():
                    head = SOFT_CEILING - SOFT_KNEE
                    data[over] = np.sign(data[over]) * (
                        SOFT_KNEE + head * np.tanh(
                            (np.abs(data[over]) - SOFT_KNEE) / head))
            data = np.clip(data, -1.0, 1.0)
            data = (data * 32767).astype(np.int16)
        elif not np.issubdtype(data.dtype, np.int16):
            data = data.astype(np.int16)
        sf.write(output_file, data, samplerate, subtype='PCM_16')
