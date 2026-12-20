import re
import logging
import sys
import numpy as np
from faster_whisper import WhisperModel
from src.config.config_loader import ConfigLoader
import src.utils as utils
import requests
import json
import io
from openai import OpenAI
from typing import Optional
from datetime import datetime
import queue
import threading
import time
import os
import wave
try:
    from moonshine_onnx import MoonshineOnnxModel, load_tokenizer
except ImportError:
    MoonshineOnnxModel = None
    load_tokenizer = None
try:
    import onnxruntime as ort
    ort.set_default_logger_severity(4)
except (ImportError, OSError):
    ort = None
from scipy.io import wavfile
from sounddevice import InputStream, PortAudioError
from silero_vad_lite import SileroVAD

logger = utils.get_logger()


# A queued reaction to an add-on activity is delivered through the same call that waits for the
# player to speak, so a long silence timeout swallows it. Cut the wait short when one
# is pending; the player has not been interrupted, they were not talking anyway.
ACTIVITY_SILENCE_TIMEOUT = 8.0

# Local Whisper decoding (see whisper_transcribe): faster-whisper's default
# beam, and at most two retries at higher temperature for a clip the model is
# unsure of (its default is five, each a full decode).
WHISPER_BEAM_SIZE = 5
WHISPER_TEMPERATURES = [0.0, 0.2, 0.4]
# A lone goodbye Whisper doubts was speech: dropped, not ended on.
PHANTOM_GOODBYES = {"bye", "bye bye", "bye-bye", "byebye", "goodbye", "good bye", "bye now"}   # as clean_text leaves them
PHANTOM_NO_SPEECH = 0.4     # segment.no_speech_prob above this: probably not speech
PHANTOM_LOGPROB = -0.9      # segment.avg_logprob below this: Whisper guessing

# While an add-on activity runs the player rarely speaks, so the silence wait would sit at its
# full length between reactions. Papyrus only polls for a reply for a bounded time,
# and a 90-second wait plus generation and synthesis overruns it - the game then
# reports an HTTP timeout and the line is lost. Capped well inside that window.
ACTIVITY_IDLE_TIMEOUT = 30.0

# How finely the silence wait is sliced, so a reaction is noticed promptly.
ACTIVITY_WAIT_SLICE = 2.0


def effective_silence_timeout(silence_timeout: float) -> float:
    """The silence wait, shortened while an NPC has something to say about an add-on activity."""
    if not silence_timeout:
        return silence_timeout
    from src import addons
    if addons.pending_reaction():
        return min(silence_timeout, ACTIVITY_SILENCE_TIMEOUT)
    if addons.activity_running():
        return min(silence_timeout, ACTIVITY_IDLE_TIMEOUT)
    return silence_timeout


class Transcriber:
    """Handles real-time speech-to-text transcription using Moonshine."""
    
    SAMPLING_RATE = 16000
    CHUNK_SIZE = 512  # Required chunk size for Silero VAD
    CHUNK_DURATION = CHUNK_SIZE / SAMPLING_RATE  # Explicit calculation of chunk duration in seconds
    # Kept from before speech is detected: half a second, so the opening of a sentence that began while a
    # voiceline was still playing (and was not counted as speech) is in the chunk
    LOOKBACK_CHUNKS = 32      # a second before the detector trips: a soft opening ("they're doing") at this player's
                              # low mic level fell under the threshold and the line arrived as "pretty well."
    # Kept while no sentence is being recorded. Speech that begins while a voiceline plays (held back as the
    # line's own sound until it outlasts the line) is recovered from where it began, not from the half second
    # the lookback kept: "Curie, get in the power armor" came through as "Power Armor."
    HOLD_LOOKBACK_SECONDS = 6.0   # a sentence spoken over a whole line is kept from its start
    HELD_RUN_GAP = 1.0            # a pause this long between words, while the line plays, still counts as one run
                                  # of speech: at 0.3 s only the last phrase of a sentence spoken over a line survived
    # faster-whisper keeps the LAST 223 prompt tokens: a prompt over that lost the names at its start
    WHISPER_PROMPT_TOKENS = 200
    SENTENCE_GRACE_SECONDS = 0.15     # after a sentence ends, before it is taken as finished (see the reader)
    NPC_AUDIO_MARGIN = 0.4   # the game starts a line a little after it is handed over
    BARGE_IN_PROB = 0.7      # while a line plays, only speech this clear to the detector can be the player (0.9 held
                             # back 42 lines in one session, every one at least half the player's usual level)
    BARGE_IN_LEVEL = 0.5     # ... and at least this share of the player's usual loudness at the mic: the line's
                             # own voice through the headset is as clear to the detector, but much quieter
    BARGE_IN_GAP = 0.3       # a dip this short between words does not start the count again: speech dips below
                             # BARGE_IN_PROB between words, and a count that restarted on every dip held back
                             # nearly everything the player said over a line
    
    @utils.time_it
    def __init__(self, config: ConfigLoader, stt_secret_key_file: str, secret_key_file: str):
        self.loglevel = 27
        self.language = config.stt_language
        # Convert 'auto' to None for Whisper auto-detection
        if self.language == 'auto':
            self.language = None
        self.task = "translate" if config.stt_translate == 1 else "transcribe"
        self.stt_service = config.stt_service
        self.full_moonshine_model = config.moonshine_model
        self.moonshine_model, self.moonshine_precision = self.full_moonshine_model.rsplit('/', 1)
        self.moonshine_folder = config.moonshine_folder
        self.moonshine_model_path = os.path.join(self.moonshine_folder, self.full_moonshine_model)
        self.whisper_model = config.whisper_model
        self.process_device = config.whisper_process_device
        self.listen_timeout = config.listen_timeout
        self.external_whisper_service = config.external_whisper_service
        self.whisper_service = config.whisper_url
        self.whisper_url = self.__get_endpoint(config.whisper_url)
        self.prompt = ''
        self.show_mic_warning = True
        self.play_cough_sound = config.play_cough_sound
        self.transcription_times = []
        self.proactive_mic_mode = config.proactive_mic_mode
        self.min_refresh_secs = config.min_refresh_secs # Minimum time between transcription updates
        self.refresh_freq = self.min_refresh_secs // self.CHUNK_DURATION # Number of chunks between transcription updates
        self.pause_threshold = config.pause_threshold
        self._temporary_pause_override: float | None = None  # Temporary pause threshold for Listen action
        self.audio_threshold = config.audio_threshold
        logger.log(self.loglevel, f"Audio threshold set to {self.audio_threshold}. If the mic is not picking up your voice, try lowering this `Speech-to-Text`->`Audio Threshold` value in the Mantella UI. If the mic is picking up too much background noise, try increasing this value.\n")

        self.__audio_input_error_count = 0
        self.__mic_input_process_error_count = 0
        self.__processing_audio_error_count = 0
        self.__warning_frequency = 5
        
        self.__save_mic_input = config.save_mic_input
        if self.__save_mic_input:
            self.__mic_input_path: str = config.save_folder+'data\\tmp\\mic'
            os.makedirs(self.__mic_input_path, exist_ok=True)

        self.__stt_secret_key_file = stt_secret_key_file
        self.__secret_key_file = secret_key_file
        self.__api_key: str | None = self.__get_api_key()
        self.__initial_client: OpenAI | None = None
        if (self.stt_service == 'whisper') and (self.__api_key) and ('openai' in self.whisper_url) and (self.external_whisper_service):
            self.__initial_client = self.__generate_sync_client() # initialize first client in advance to save time

        self.__ignore_list = ['', 'thank you', 'thank you for watching', 'thanks for watching', 'the transcript is from the', 'the', 'thank you very much', "thank you for watching and i'll see you in the next video", "we'll see you in the next video", 'see you next time']
        
        self.transcribe_model: WhisperModel | MoonshineOnnxModel | None = None
        if self.stt_service == 'whisper':
            # if using faster_whisper, load model selected by player, otherwise skip this step
            if not self.external_whisper_service:
                if self.process_device == 'cuda':
                    logger.warning(f'''Depending on your NVIDIA CUDA version, setting the Whisper process device to `cuda` may cause errors! For more information, see here: https://github.com/SYSTRAN/faster-whisper#gpu''')
                    try:
                        self.transcribe_model = WhisperModel(self.whisper_model, device=self.process_device)
                    except Exception as e:
                        utils.play_error_sound()
                        raise e
                else:
                    self.transcribe_model = WhisperModel(self.whisper_model, device=self.process_device, compute_type="float32")
        else:
            if self.language != 'en':
                logger.warning(f"Selected language is '{self.language}', but Moonshine only supports English. Please change the selected speech-to-text model to Whisper in `Speech-to-Text`->`STT Service` in the Mantella UI")

            if self.moonshine_model == 'moonshine/tiny':
                logger.warning('Speech-to-text model set to Moonshine Tiny. If mic input is being transcribed incorrectly, try switching to a larger model in the `Speech-to-Text` tab of the Mantella UI')
            
            if os.path.exists(f'{self.moonshine_model_path}/encoder_model.onnx'):
                logger.log(self.loglevel, 'Loading local Moonshine model...')
                self.transcribe_model = MoonshineOnnxModel(models_dir=self.moonshine_model_path, model_name=self.moonshine_model)
            else:
                logger.log(self.loglevel, 'Loading Moonshine model from Hugging Face...')
                self.transcribe_model = MoonshineOnnxModel(model_name=self.moonshine_model, model_precision=self.moonshine_precision)
            self.tokenizer = load_tokenizer()
        
        # Initialize VAD
        self.vad = SileroVAD(self.SAMPLING_RATE)
        
        # Audio processing state
        self._audio_buffer = np.array([], dtype=np.float32)
        self._audio_queue = queue.Queue()
        self._stream: Optional[InputStream] = None
        
        # Threading and synchronization
        self._lock = threading.Lock()
        self._processing_thread: Optional[threading.Thread] = None
        self._running = False
        
        # Speech detection state
        self._speech_detected = False
        self._speech_start_time = 0.0
        self._speech_end_time = 0
        self._last_update_time = 0
        self._current_transcription = ""
        self._transcription_ready = threading.Event()
        self._consecutive_empty_count = 0
        self._max_consecutive_empty = 10
        self.interruption_delay = config.interruption_delay
        # A voiceline is playing in game until then: its sound reaches the mic too (the headset's speakers sit
        # next to it), and the detector took it for the player, cutting their sentence around the line
        self._npc_audio_until = 0.0
        self._strong_since: float | None = None
        self._weak_since: float | None = None
        # a run of speech-like sound while no sentence is recorded: where the player's sentence began if it
        # turns out to be one (BARGE_IN_GAP of quiet between words does not end the run)
        self._held_run_since: float | None = None
        self._held_gap_since: float | None = None
        self._fitted_prompt: tuple[str, str] = ("", "")
        self._hold_logged = False
        self._usual_level = 0.0     # the player's loudness at the mic, learnt from their own sentences
        self._held_level = 0.0      # the loudest sound held back during the current line
        self._pilot_name = ""
        self._prompt_names: set[str] = set()

    @property
    def is_listening(self) -> bool:
        """Returns True if actively listening."""
        return self._processing_thread is not None and self._processing_thread.is_alive()

    @property
    def has_pending_transcription(self) -> bool:
        """True while a finished sentence sits unread.

        `has_player_spoken` reports speech in progress and goes false the moment
        a sentence ends, because the state is reset once the audio is
        transcribed. Anything that polls for "the player said something" needs a
        signal that outlives the sentence — otherwise it only catches speech
        mid-flow and a completed sentence is missed entirely.

        Empty results are ignored: the event also fires on background noise.
        """
        # only while listening: a sentence left unread when the mic was closed is nobody's to read
        return self._running and self._transcription_ready.is_set() and bool((self._current_transcription or "").strip())

    @property
    def has_player_spoken(self) -> bool:
        """Check if sustained speech has been detected.

        Returns True only after speech has been continuous for at least
        `interruption_delay` seconds. This filters out coughs, pops, and
        brief background noise that would otherwise falsely interrupt NPC speech.
        """
        with self._lock:
            if not self._speech_detected:
                return False
            if self.interruption_delay <= 0:
                return True
            return (time.time() - self._speech_start_time) >= self.interruption_delay
    
    def npc_line_playing_until(self, until: float, text: str = "") -> None:
        """A voiceline plays in game until `until`. Sound at the mic until then is taken for the line's own
        audio, unless it is unmistakably the player: loud and sustained for the interruption delay.
        text: the line's words - taken out again of a sentence the player was speaking while it played
        (see _without_lines_played)."""
        with self._lock:
            now = time.time()
            played = [l for l in getattr(self, "_lines_played", []) if now - l[1] <= self.LINE_KEPT_SECONDS][-12:]
            if (text or "").strip():
                played.append((now, until, text.strip()))
            self._lines_played = played
            if self._held_level > 0:
                logger.log(self.loglevel, f'Held back during the last line: loudest {self._held_level:.3f}, '
                                          f'the player\'s usual {self._usual_level:.3f}')
            self._npc_audio_until = until + self.NPC_AUDIO_MARGIN
            self._hold_logged = False
            self._held_level = 0.0

    def _finish_sentence(self, text: str | None) -> None:
        """A sentence has ended: what was heard is kept for the reader, who is woken whatever came of it. A
        reader that saw the speech begin waits for its end with no timeout: woken only for text, it waited
        forever after a sound Whisper made nothing of (a cough), and the silence reply never came. The harm
        in waking for nothing (the reader took it for noise and cleared the speech flag mid-sentence) is
        dealt with where it was done - the reader leaves the flag alone, and an event left set with nothing
        behind it is cleared when the next sentence begins."""
        self._store_transcription(text)
        if not (self._current_transcription or "").strip():
            logger.log(self.loglevel, 'Nothing transcribed from that')
            self._sentence_from = 0.0       # a noise: not where the next sentence began (_without_lines_played)
        elif (text or "").strip():
            # the sentence, so far, was spoken by the time this speech ended - not by now: writing it down
            # takes a while, and a noise that came to nothing after it is no more of it
            spoken = getattr(self, "_last_utterance", None)
            self._sentence_until = spoken[1] if spoken else time.time()
        self._transcription_ready.set()

    def _store_transcription(self, text: str | None) -> None:
        """Keep a finished chunk for the conversation to read. One it has not read yet (it was busy with the
        reply, or the player went on after a pause) is joined, not replaced: a pause mid-sentence makes two
        chunks of one sentence."""
        text = (text or "").strip()
        unread = (self._current_transcription or "").strip()
        if not text:
            self._current_transcription = unread
        elif unread:
            if text.lower() == unread.lower():
                # said again while the first was unread ("Heather, take a seat" twice): once is the sentence
                logger.log(self.loglevel, f"Said again, kept once: {text!r}")
                return
            logger.log(self.loglevel, f"Joined to the unread sentence before it: {text!r}")
            self._current_transcription = f"{unread} {text}"
        else:
            self._current_transcription = text

    def _begin_partial(self) -> None:
        """New speech starts: a finished sentence nobody has read yet is kept in front of it (proactive mode
        refreshes the transcript while the player talks, and the refresh wrote over it).
        Called from the audio loop with self._lock held."""
        unread = (self._current_transcription or "").strip()
        self._unread_before = unread

    def _refresh_partial(self, partial: str | None) -> None:
        """Called from the audio loop with self._lock held."""
        partial = (partial or "").strip()
        before = getattr(self, "_unread_before", "")
        self._current_transcription = f"{before} {partial}".strip() if before else partial

    def set_temporary_pause(self, pause_seconds: float) -> None:
        """Set a temporary pause threshold override for the next transcription
        
        This is used by the Listen action to give the player more time to formulate their response.
        The temporary pause will be automatically cleared after the next successful transcription.
        
        Args:
            pause_seconds: The pause threshold in seconds
        """
        with self._lock:
            # Recorded but currently unread: the VAD pathway this fed was
            # skipped along with moonshine, and the old code here called
            # self._create_vad_iterator() - a method that exists nowhere -
            # so any Listen while audio was running died on AttributeError.
            # Kept as a value so a revived VAD path can
            # read it; nothing to rebuild until then.
            self._temporary_pause_override = pause_seconds
        

    @utils.time_it
    def __generate_sync_client(self):
        if self.__initial_client:
            client = self.__initial_client
            self.__initial_client = None # do not reuse the same client
        else:
            client = OpenAI(api_key=self.__api_key, base_url=self.whisper_url)

        return client
    

    @utils.time_it
    def __get_endpoint(self, whisper_url):
        known_endpoints = {
            'OpenAI': 'https://api.openai.com/v1',
            'Groq': 'https://api.groq.com/openai/v1',
            'whisper.cpp': 'http://127.0.0.1:8080/inference',
        }
        if whisper_url in known_endpoints:
            return known_endpoints[whisper_url]
        else: # if not found, use value as is
            return whisper_url
        

    @utils.time_it
    def __get_api_key(self) -> str:
        if self.external_whisper_service:
            # the speech service's own key first, then the language model's, each where the Setup page keeps it
            from src import setup_checks
            api_key = setup_checks.read_key(self.__stt_secret_key_file) or setup_checks.read_key(self.__secret_key_file)

            if not api_key:
                logger.error(f'''No secret key found in GPT_SECRET_KEY.txt. Paste your key on the Setup page (http://localhost:4999/setup); it is kept in Documents\My Games\Mantella.
If using OpenAI, see here on how to create a secret key: https://help.openai.com/en/articles/4936850-where-do-i-find-my-openai-api-key
If you would prefer to run speech-to-text locally, please ensure the `Speech-to-Text`->`External Whisper Service` setting in the Mantella UI is disabled.''')
                input("Press Enter to continue.")
                sys.exit(0)
            return api_key


    # letters outside the English alphabet: Latin with accents, Greek, Cyrillic, CJK (curly quotes and dashes are fine)
    _NOT_ENGLISH = re.compile(r"[À-ɏͰ-ϿЀ-ӿ぀-ヿ一-鿿]")

    @utils.time_it
    def _transcribe(self, audio: np.ndarray) -> str:
        """Transcribe audio using Moonshine model."""
        # Count speech end time from when the last transcribe is called
        self._speech_end_time = time.time()
        if self.stt_service == 'moonshine':
            transcription = self.moonshine_transcribe(audio)
        else:
            logger.log(self.loglevel, f'whisper_transcribe prompt: {self.prompt}')
            transcription = self.whisper_transcribe(audio, self.prompt)
        if transcription and self._NOT_ENGLISH.search(transcription):
            # Whisper's foreign-language hallucination on a quiet clip, with the language pinned to English all the
            # same: "und wir hätten ihnen Zeit" joined to the player's "See you later". Nothing the player said in
            # this game has letters outside the English alphabet.
            logger.log(self.loglevel, f'Discarded a line Whisper heard in another language: {transcription!r}')
            transcription = ''
        if transcription:
            transcription = self._without_stuck_run(transcription, len(audio) / self.SAMPLING_RATE)

        self.transcription_times.append((time.time() - self._speech_end_time))
        if (self.proactive_mic_mode) and (len(self.transcription_times) % 5 == 0):
            max_transcription_time = max(self.transcription_times[-5:])
            if max_transcription_time > self.min_refresh_secs:
                logger.warning(f'Mic transcription took {round(max_transcription_time,3)} to process. To improve performance, try setting `Speech-to-Text`->`Refresh Frequency` to a value slightly higher than {round(max_transcription_time,3)} in the Mantella UI')

        if self.proactive_mic_mode:
            logger.log(self.loglevel, f'Interim transcription: {transcription}')
        
        # Fix common Whisper mistranscriptions of NPC names (a common word or spelling heard for an unusual name)
        if transcription:
            transcription = self._apply_name_corrections(transcription)

        # Open-mic input makes every sound in the room a player turn. Whisper is
        # conditioned on a prompt naming the character, and on non-speech audio it
        # echoes that prompt back - "<Name>, <Name>, <Name>, <Name>," - which the NPC
        # then answers, looking for all the world like the NPC spamming.
        if transcription and self.is_noise_transcription(transcription):
            logger.log(self.loglevel, f'Discarded noise transcription: {transcription!r}')
            transcription = ''
        elif transcription and self.is_lone_hint_word(transcription, self.prompt, len(audio) / self.SAMPLING_RATE):
            logger.log(self.loglevel, f'Discarded lone vocabulary word from {len(audio) / self.SAMPLING_RATE:.1f} s of sound: {transcription!r}')
            transcription = ''

        # Only update the transcription if it contains a value, otherwise keep the existing transcription
        if transcription:
            return transcription
        else:
            self._consecutive_empty_count += 1
            return self._current_transcription


    def _fit_prompt(self, prompt: str) -> str:
        """The prompt within what Whisper keeps of it, cut at a term boundary from the END: faster-whisper
        keeps the last WHISPER_PROMPT_TOKENS-odd tokens, so a long prompt lost the names at its start."""
        if not prompt or self._fitted_prompt[0] == prompt:
            return self._fitted_prompt[1] if prompt else prompt
        tokenizer = getattr(self.transcribe_model, "hf_tokenizer", None)
        fitted = prompt
        if tokenizer is not None:
            try:
                count = lambda text: len(tokenizer.encode(" " + text.strip()).ids)
                if count(prompt) > self.WHISPER_PROMPT_TOKENS:
                    kept: list[str] = []
                    for part in prompt.split(","):
                        if count(",".join(kept + [part])) > self.WHISPER_PROMPT_TOKENS:
                            break
                        kept.append(part)
                    kept = kept or prompt.split(",")[:1]        # a first term over the budget on its own stays
                    fitted = ",".join(kept).strip()
                    logger.log(self.loglevel, f'Whisper prompt cut to {self.WHISPER_PROMPT_TOKENS} tokens: '
                                              f'{prompt.count(",") + 1 - len(kept)} term(s) dropped from the end')
            except Exception as e:
                logger.debug(f'Whisper prompt not measured: {e}')
        self._fitted_prompt = (prompt, fitted)
        return fitted

    STUCK_MIN_REPEATS = 8       # fewer than this in a row may be the player
    STUCK_WORDS_PER_SECOND = 8  # nobody speaks faster: more repeated words than the sound has room for were never said
    STUCK_PHRASE_WORDS = 4      # the longest phrase looked for

    @classmethod
    def _without_stuck_run(cls, text: str, seconds: float) -> str:
        """The text less a word or short phrase written down over and over, more often than it could be said in
        that time. Whisper gets stuck like that on a short unclear sound, and breaks off inside the last one
        ("<Name>, <Name>, <Na"). What was said before and after the run is kept."""
        words = list(re.finditer(r"[^\W_]+(?:['’][^\W_]+)*", text or ""))
        said = [w.group().lower() for w in words]
        most = cls.STUCK_WORDS_PER_SECOND * max(seconds, 0.0)
        at = 0
        while at < len(said):
            for size in range(1, cls.STUCK_PHRASE_WORDS + 1):
                phrase = said[at:at + size]
                end = at + size
                while len(phrase) == size and said[end:end + size] == phrase:
                    end += size
                if (end - at) // size < cls.STUCK_MIN_REPEATS or end - at <= most:
                    continue
                # the last one, broken off: the phrase's first words, the final one perhaps cut short
                rest = said[end:]
                if rest and len(rest) <= size and rest[:-1] == phrase[:len(rest) - 1] and phrase[len(rest) - 1].startswith(rest[-1]):
                    end = len(said)
                before = text[:words[at].start()].rstrip()
                after = text[words[end].start():] if end < len(words) else ""
                logger.log(23, f"Whisper got stuck: {' '.join(phrase)!r} {(end - at) // size} times in {seconds:.1f} s of sound, left out")
                return cls._without_stuck_run(f"{before} {after}".strip(), seconds)
            at += 1
        return text

    REPEAT_MIN_WORDS = 3        # a segment shorter than this said twice is the player's own ("No. No.")

    @classmethod
    def _without_repeats(cls, texts: list[str]) -> list[str]:
        """The recogniser's segments, less one that says again what the one before it said - all of it, or its
        end. On a clip with a tail of quiet Whisper writes its last segment again, up to several times over: a
        sentence went to the NPC doubled, another five times."""
        import re
        kept: list[str] = []
        before: list[str] = []
        for text in texts:
            words = re.findall(r"[a-z0-9']+", (text or "").lower())
            if len(words) >= cls.REPEAT_MIN_WORDS and before[-len(words):] == words:
                logger.log(23, f"Whisper wrote a segment again, kept once: {(text or '').strip()!r}")
                continue
            kept.append(text)
            before = words
        return kept

    @utils.time_it
    def whisper_transcribe(self, audio: np.ndarray, prompt: str):
        if self.transcribe_model: # local model
            # vad_filter=True helps filter out non-speech audio for better transcription.
            # Speed: one-word replies took 5-11 s to
            # transcribe on a GPU shared with the game and the voice model.
            # beam_size was 10 (faster-whisper's default is 5), and a clip the
            # model is unsure of - short ones usually are - was decoded again
            # at five more temperatures, each with the 10-wide beam. Now the
            # default beam and at most two retries.
            started = time.perf_counter()
            segments, info = self.transcribe_model.transcribe(
                audio, task=self.task, language=self.language, beam_size=WHISPER_BEAM_SIZE,
                temperature=WHISPER_TEMPERATURES, vad_filter=True, initial_prompt=self._fit_prompt(prompt))
            segments = list(segments)       # decode now: the text and each segment's confidence are needed
            result_text = ' '.join(Transcriber._without_repeats([segment.text for segment in segments]))   # segments decode lazily: time after this
            # "Bye." transcribed from a second of near-silence can end a conversation the
            # player said nothing in. A goodbye is only dropped when Whisper
            # itself doubts there was speech; a clear "bye" still ends the conversation.
            if utils.clean_text(result_text) in PHANTOM_GOODBYES and segments and any(
                    getattr(s, "no_speech_prob", 0.0) > PHANTOM_NO_SPEECH or getattr(s, "avg_logprob", 0.0) < PHANTOM_LOGPROB
                    for s in segments):
                logger.log(self.loglevel, f'Discarded a goodbye Whisper doubted was speech: {result_text!r} '
                                          f'(no-speech {max(getattr(s, "no_speech_prob", 0.0) for s in segments):.2f}, '
                                          f'confidence {min(getattr(s, "avg_logprob", 0.0) for s in segments):.2f})')
                return ''
            logger.log(self.loglevel, f'[TIMING] stt: Whisper {len(audio) / self.SAMPLING_RATE:.1f} s of audio transcribed in {time.perf_counter() - started:.2f} s')
            # Log detected language if auto-detection was used
            if self.language is None and info.language:
                logger.log(self.loglevel, f'Detected language: {info.language} (probability: {info.language_probability:.2f})')
            if utils.clean_text(result_text) in self.__ignore_list: # common phrases hallucinated by Whisper
                return ''
            return result_text
        
        # Server versions of Whisper require the audio data to be a file type
        audio_file = io.BytesIO()
        wavfile.write(audio_file, self.SAMPLING_RATE, audio)
        # Audio file needs a name or else Whisper gets angry
        audio_file.name = 'out.wav'

        if 'openai' in self.whisper_url: # OpenAI compatible endpoint
            client = self.__generate_sync_client()
            try:
                # Only pass language if it's set (not None for auto-detection)
                if self.language is None:
                    response_data = client.audio.transcriptions.create(model=self.whisper_model, file=audio_file, prompt=prompt)
                else:
                    response_data = client.audio.transcriptions.create(model=self.whisper_model, language=self.language, file=audio_file, prompt=prompt)
            except Exception as e:
                utils.play_error_sound()
                error_code = getattr(e, 'code', None)
                if error_code in [404, 'model_not_found']:
                    if self.whisper_service == 'OpenAI':
                        logger.error(f"Selected Whisper model '{self.whisper_model}' does not exist in the OpenAI service. Try changing 'Speech-to-Text'->'Model Size' to 'whisper-1' in the Mantella UI")
                    elif self.whisper_service == 'Groq':
                        logger.error(f"Selected Whisper model '{self.whisper_model}' does not exist in the Groq service. Try changing 'Speech-to-Text'->'Model Size' to one of the following models in the Mantella UI: https://console.groq.com/docs/speech-text#supported-models")
                    else:
                        logger.error(f"Selected Whisper model '{self.whisper_model}' does not exist in the selected service {self.whisper_service}. Try changing 'Speech-to-Text'->'Model Size' to a compatible model in the Mantella UI")
                else:
                    logger.error(f'STT error: {e}')
                input("Press Enter to exit.")
                client.close()
                return ''
            client.close()
            if utils.clean_text(response_data.text) in self.__ignore_list: # common phrases hallucinated by Whisper
                return ''
            return response_data.text.strip()
        else: # custom server model
            data = {'model': self.whisper_model, 'prompt': prompt}
            files = {'file': ('audio.wav', audio_file, 'audio/wav')}
            # The one requests call in src/ that had no timeout - and it runs
            # under the transcription lock, so a hung local Whisper wedged the
            # whole server.
            response = requests.post(self.whisper_url, files=files, data=data,
                                     timeout=30)
            if response.status_code != 200:
                logger.error(f'STT Error: {response.content}')
                return ''
            try:
                response_data = json.loads(response.text)
            except json.JSONDecodeError:
                logger.error(f'STT returned invalid JSON: {response.text[:200]}')
                return ''
            if 'text' in response_data:
                if utils.clean_text(response_data['text']) in self.__ignore_list: # common phrases hallucinated by Whisper
                    return ''
                return response_data['text'].strip()
            return ''
            

    @utils.time_it
    def moonshine_transcribe(self, audio: np.ndarray) -> str:
        """Transcribe audio using Moonshine model"""
        tokens = self.transcribe_model.generate(audio[np.newaxis, :].astype(np.float32))
        text = self.tokenizer.decode_batch(tokens)[0]
        text = self.ensure_sentence_ending(text)
        
        return text
    

    def ensure_sentence_ending(self, text: str) -> str:
        '''Moonshine transcriptions tend to be missing sentence-ending characters, which can confuse LLMs'''
        if not text:  # Handle empty string
            return text
        
        end_chars = {'.', '?', '!', ':', ';', '。'}
        
        if text[-1] == ',':
            return text[:-1] + '.'
        elif text[-1] not in end_chars:
            return text + '.'
        
        return text


    @utils.time_it
    def start_listening(self, prompt: str = '') -> None:
        '''Start background listening thread'''
        if self._running:
            return
            
        self._running = True
        self._reset_state()
        # nothing heard before this start is the new listener's: a transcription that outlasted the last
        # stop finished after it, and would be read as the first thing said now
        self._current_transcription = ""
        self._unread_before = ""
        self._transcription_ready.clear()
        self.set_prompt(prompt, force=True)
        
        # Start audio stream. The headset mic is the default input device and
        # vanishes when the headset sleeps or the Link drops - PortAudio then
        # reports device -1. That must not error the whole conversation
        # request: reinitialise PortAudio once so it rescans devices, and if
        # the mic is still gone, carry on without listening. The game side is
        # unaffected; the player just cannot speak until the mic returns and
        # the next start_listening finds it.
        # Opened, started and registered as one operation. A restart landing
        # between the open and the register would tear down a stream nobody
        # had declared yet, and it would then be registered already dead with
        # _running still True - the original silent-microphone failure.
        from src import audio_backend
        with audio_backend.stream_lock():
            self._stream = self._open_input_stream()
            if self._stream is None:
                self._running = False
                logger.warning("No usable input device (mic disconnected?) - "
                               "speech input disabled until the next attempt.")
                return
            self._stream.start()
            audio_backend.register_stream_owner(self)
        
        # Start processing thread
        self._processing_thread = threading.Thread(
            target=self._process_audio,
            daemon = True
        )
        self._processing_thread.start()
        logger.log(self.loglevel, 'Listening...')


    def close_for_restart(self) -> None:
        """Give up the input stream so PortAudio can be torn down."""
        stream = self._stream
        self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as e:
                logger.warning(f"Could not close the input stream cleanly: {e}")

    def reopen_after_restart(self) -> None:
        """Take a new input stream once PortAudio is back."""
        if not self._running:
            # Listening stopped while the backend was down; nothing to hold.
            return
        self._stream = self._open_input_stream()
        if self._stream is None:
            logger.warning("Microphone did not come back after the audio "
                           "restart - speech input is off until the next attempt.")
            self._running = False
            return
        self._stream.start()
        # Back on the register: _open_input_stream takes itself off before
        # asking for a restart (so it cannot recurse into itself), and
        # without this the reopened stream would be invisible to the next
        # restart - the very failure this coordinates against.
        from src import audio_backend
        audio_backend.register_stream_owner(self)
        logger.info("Microphone reopened after the audio restart")

    def _open_input_stream(self):
        """An InputStream on the current default device, or None without one.

        On failure PortAudio is torn down and reinitialised once: its device
        list is a snapshot from startup, so a mic that changed identity (headset
        reconnect) is only visible after a rescan.
        """
        def build():
            return InputStream(
                samplerate=self.SAMPLING_RATE,
                channels=1,
                blocksize=self.CHUNK_SIZE,
                dtype=np.float32,
                callback=self._create_input_callback(self._audio_queue),
                latency='low'
            )
        try:
            return build()
        except PortAudioError as e:
            logger.warning(f"Input device unavailable ({e}); rescanning audio devices.")
        from src import audio_backend
        # Unregister first: this IS the owner, and it has no stream open yet,
        # so it must not be asked to close and reopen one mid-restart.
        audio_backend.unregister_stream_owner(self)
        audio_backend.restart()
        try:
            return build()
        except PortAudioError as e:
            logger.warning(f"Input device still unavailable after rescan: {e}")
            return None

    def _process_audio(self) -> None:
        """Process audio data in a separate thread."""
        lookback_size = int(self.HOLD_LOOKBACK_SECONDS * self.SAMPLING_RATE)
        chunk_count = 0
        debug_counter = 0  # Separate counter for debug logging
        
        # Smoothing: keep last N probabilities to avoid ending on brief dips
        from collections import deque
        prob_history: deque[float] = deque(maxlen=10)  # ~320ms of history at 32ms/chunk
        
        while self._running:
            try:
                # Get audio chunk and status from queue
                chunk, status = self._audio_queue.get(timeout=0.1)
                if status:
                    if self.__processing_audio_error_count % self.__warning_frequency == 0:
                        logger.log(23, f"STT WARNING: Processing audio error: {status}")
                    self.__processing_audio_error_count += 1
                    # the chunk itself is sound; what the overflow lost came before it. Dropped as well, the
                    # player's words had a second hole

                with self._lock:
                    # Update audio buffer
                    self._audio_buffer = np.concatenate((self._audio_buffer, chunk))
                    if not self._speech_detected:
                        # Keep limited lookback buffer when not recording
                        self._audio_buffer = self._audio_buffer[-lookback_size:]

                    # Process with VAD
                    probability = self.vad.process(chunk)
                    prob_history.append(probability)
                    
                    # Use smoothed probability for speech-end detection (avoids ending on brief dips)
                    smoothed_prob = sum(prob_history) / len(prob_history) if prob_history else probability
                    
                    # Hysteresis: use lower threshold to END speech (more tolerant during speech)
                    end_threshold = self.audio_threshold # * 0.5  # Half the start threshold
                    
                    # Debug: log probability periodically (~every 2s) - less verbose
                    debug_counter += 1
                    # if debug_counter % 60 == 0:
                    #     logger.debug(f'VAD prob={probability:.3f} smooth={smoothed_prob:.3f} speech={self._speech_detected}')

                    # Handle speech detection (use raw probability for quick detection)
                    if probability > self.audio_threshold:
                        self._last_update_time = time.time()
                    # # During speech, also update time if above end_threshold (more tolerant)
                    # elif self._speech_detected and smoothed_prob > end_threshold:
                    #     self._last_update_time = time.time()

                    level = float(np.sqrt(np.mean(np.square(chunk)))) if chunk.size else 0.0
                    if not self._speech_detected:
                        now = time.time()
                        # the run a sentence is kept from starts on sound as loud as the player, not on the
                        # line's own voice through the headset: anchored on that, the clip handed to Whisper
                        # opened with the NPC's last words
                        loud = self._usual_level <= 0 or level >= self.BARGE_IN_LEVEL * self._usual_level
                        if probability > self.audio_threshold and loud:
                            self._held_run_since = self._held_run_since or now
                            self._held_gap_since = None
                        elif self._held_run_since is not None:
                            self._held_gap_since = self._held_gap_since or now
                            if now - self._held_gap_since > self.HELD_RUN_GAP:
                                self._held_run_since = self._held_gap_since = None
                    if not self._speech_detected and time.time() < self._npc_audio_until:
                        # a voiceline is playing: its sound is not the player, unless loud and sustained
                        loud = self._usual_level <= 0 or level >= self.BARGE_IN_LEVEL * self._usual_level
                        if probability > self.BARGE_IN_PROB and loud:
                            self._strong_since = self._strong_since or time.time()
                            self._weak_since = None
                        elif self._strong_since is not None:
                            # a dip between words: the count goes on unless it lasts
                            self._weak_since = self._weak_since or time.time()
                            if time.time() - self._weak_since > self.BARGE_IN_GAP:
                                self._strong_since = self._weak_since = None
                        if self._strong_since is None or time.time() - self._strong_since < self.interruption_delay:
                            if probability > self.audio_threshold:
                                self._held_level = max(self._held_level, level)
                                if not self._hold_logged:
                                    logger.log(self.loglevel, 'Sound while a voiceline plays - not taken for speech')
                                    self._hold_logged = True
                            continue
                        logger.log(self.loglevel, f'The player is talking over the voiceline (level {level:.3f}, '
                                                  f'usual {self._usual_level:.3f})')
                    self._strong_since = self._weak_since = None
                    if self._speech_detected and probability > self.audio_threshold and time.time() >= self._npc_audio_until:
                        # the player's own sentences set the level that a barge-in has to reach
                        self._usual_level = level if self._usual_level <= 0 else 0.9 * self._usual_level + 0.1 * level

                    if probability > self.audio_threshold and not self._speech_detected:
                        logger.log(self.loglevel, 'Speech detected')
                        self._speech_detected = True
                        self._speech_start_time = time.time()
                        if not getattr(self, "_sentence_from", 0.0):
                            # where the sentence now being heard began, kept until it is read: a pause
                            # mid-sentence makes two chunks of one sentence
                            self._sentence_from = self._held_run_since or self._speech_start_time
                        # from where the sound began: the half-second lookback for a sentence that starts in
                        # quiet, further back for one that began while the line still played
                        keep = self.LOOKBACK_CHUNKS * self.CHUNK_SIZE
                        if self._held_run_since is not None:
                            back = min(self.HOLD_LOOKBACK_SECONDS, time.time() - self._held_run_since + 0.3)
                            if back * self.SAMPLING_RATE > keep:
                                keep = int(back * self.SAMPLING_RATE)
                                logger.log(self.loglevel, f'Speech began {back:.1f} s back, during the line - kept from there')
                        self._held_run_since = self._held_gap_since = None
                        self._audio_buffer = self._audio_buffer[-keep:]
                        if self._transcription_ready.is_set() and not (self._current_transcription or "").strip():
                            self._transcription_ready.clear()         # left set with nothing behind it
                        self._begin_partial()

                    # Use smoothed probability and lower end_threshold for speech-end
                    if smoothed_prob <= end_threshold and self._speech_detected and time.time() - self._last_update_time > self.pause_threshold:
                        logger.log(self.loglevel, 'Speech ended')
                        # kept for the live link: the state is reset below, before the transcription is read
                        self._last_utterance = (self._speech_start_time, time.time())
                        # If proactive mode is disabled, transcribe mic input only when speech end has been detected
                        if not self.proactive_mic_mode:
                            self._finish_sentence(self._transcribe(self._audio_buffer))
                        else:
                            self._transcription_ready.set()
                        if self.__save_mic_input:
                            self._save_audio(self._audio_buffer)
                        self._reset_state()

                    # Update transcription periodically during speech
                    elif self._speech_detected:
                        chunk_count += 1

                        # Check for maximum speech duration
                        if (len(self._audio_buffer) / self.SAMPLING_RATE) > self.listen_timeout:
                            logger.warning(f'Listen timeout of {self.listen_timeout} seconds reached. Processing mic input...')
                            if self.proactive_mic_mode:
                                # the sentence in progress is already in the transcript: the whole of it
                                # replaces that part, not joined after it (said twice)
                                self._refresh_partial(self._transcribe(self._audio_buffer))
                                self._transcription_ready.set()
                            else:
                                # cut for running long: it ends here, not where the sentence before it did
                                self._last_utterance = (self._speech_start_time, time.time())
                                self._finish_sentence(self._transcribe(self._audio_buffer))
                            self._reset_state()
                        # Regular update during speech
                        elif (self.proactive_mic_mode) and (chunk_count >= self.refresh_freq):
                            logger.debug(f'Transcribing {self.min_refresh_secs} of mic input...')
                            self._refresh_partial(self._transcribe(self._audio_buffer))

                            if self._consecutive_empty_count >= self._max_consecutive_empty:
                                logger.warning(f'Could not transcribe input')
                                self._transcription_ready.set()
                                self._reset_state()

                            chunk_count = 0  # Reset counter
            
            except queue.Empty:
                continue
            except Exception as e:
                if self.__mic_input_process_error_count % self.__warning_frequency == 0:
                    logger.log(23, f'STT WARNING: Error processing mic input: {str(e)}')
                self.__mic_input_process_error_count += 1
                self._reset_state()
                time.sleep(0.1)


    def _create_input_callback(self, q: queue.Queue):
        """Create callback for audio input stream."""
        def input_callback(indata, frames, time, status):
            if status:
                if self.__audio_input_error_count % self.__warning_frequency == 0:
                    logger.log(23, f"STT WARNING: Audio input error: {status}")
                self.__audio_input_error_count += 1
            # Store both data and status in queue
            q.put((indata.copy().flatten(), status))
        return input_callback


    def _reset_state(self) -> None:
        """Reset internal state."""
        self._speech_detected = False
        self._speech_start_time = 0.0
        self._audio_buffer = np.array([], dtype=np.float32)
        # the detector is kept: a new one was loaded from disk here after every sentence, under the lock,
        # and the audio stream overflowed meanwhile ("input overflow" after each turn)
        self._consecutive_empty_count = 0


    @utils.time_it
    def _save_audio(self, audio: np.ndarray) -> None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        audio_path = os.path.join(self.__mic_input_path, f'mic_input_{timestamp}.wav')
        with wave.open(audio_path, 'wb') as wf:
            wf.setnchannels(1)  # Mono audio
            wf.setsampwidth(2)  # 16-bit audio
            wf.setframerate(self.SAMPLING_RATE)
            # Convert float32 to int16
            audio_int16 = (audio * 32767).astype(np.int16)
            wf.writeframes(audio_int16.tobytes())


    def wake(self) -> bool:
        """End the mic wait in progress now, the way a silence would, so an NPC can speak first (a companion
        who just walked up greets the player). Not while the player is talking: their line comes first and
        the NPC answers it. False when no read is waiting."""
        if not getattr(self, "_reading", False):
            return False
        self._woken = True
        self._transcription_ready.set()
        return True

    @utils.time_it
    def get_latest_transcription(self, silence_timeout: float = 0, quiet: bool = False) -> str | None:
        """Get the latest transcription, blocking until speech ends or silence timeout

        Args:
            silence_timeout: How long to wait (in seconds) for speech before returning None. If 0 or negative, waits indefinitely.
            quiet: a timeout with nothing said is not worth a log line (the open mic waits in short rounds)

        Returns:
            The transcribed text, or None if silence_timeout elapsed without any speech being detected,
            or wake() was called
        """
        self._woken = False
        self._reading = True
        try:
            return self._wait_for_transcription(silence_timeout, quiet)
        finally:
            self._reading = False
            self._woken = False

    LINE_KEPT_SECONDS = 30.0    # a line's words are remembered this long after it ended
    LINE_SHARE = 0.75           # this much of a run of the sentence, in order, is the line's: speech-to-text mangles it

    def _without_lines_played(self, transcription: str) -> str:
        """What was heard, less the words of a line that played while the sentence was being spoken.

        Sound during a line is held back only when it would START a sentence. A sentence already being spoken
        when the answer to the one before begins to play takes the line in with it ("and repelled 40 synths,
        roughly.  Oh no, I'm so sorry." - the last sentence was the NPC's, in the player's ear), and so does one
        that cuts in on a line. A line that had ended before the player spoke is not looked at: repeating
        someone's words back to them is the player's own. Never allowed to cost the transcription anything."""
        try:
            since = getattr(self, "_sentence_from", 0.0)
            played = getattr(self, "_lines_played", [])
            if not since or not played or not (transcription or "").strip():
                return transcription
            from src.live_link import _echo_words, less_the_words
            reach_back = 0.5 * self.LOOKBACK_CHUNKS * self.CHUNK_SIZE / 16000.0
            spoken_by = getattr(self, "_sentence_until", 0.0) or time.time()
            for began, until, text in played:
                # not one that had ended before the sentence began, nor one that began after it was spoken (a
                # reply that starts while the sentence still waits to be read)
                if began > spoken_by or until + self.NPC_AUDIO_MARGIN <= since - reach_back:
                    continue
                own = less_the_words(transcription, _echo_words(text), self.LINE_SHARE)
                if own != transcription:
                    logger.log(self.loglevel, f"Heard '{transcription.strip()}': the line that played meanwhile "
                                              f"('{text}') is taken out of it")
                    transcription = own
                    if not transcription.strip():
                        break
            return transcription
        except Exception as e:
            logger.debug(f"A line played meanwhile could not be taken out of what was heard: {e}")
            return transcription

    @staticmethod
    def _without_spoken_aloud(transcription: str) -> str:
        """What was heard, less what a tool on this PC said it would say aloud (src/live_link.py). Never
        allowed to cost the transcription anything."""
        try:
            from src.live_link import live_link
            return live_link.without_spoken_aloud(transcription)
        except Exception as e:
            logger.debug(f"LIVE: what was spoken aloud could not be asked after: {e}")
            return transcription

    def _tell_live_link(self, transcription: str) -> None:
        """(open mic, phase 1) What was said, from when the speech started, to the live link: it logs who an open
        mic would have sent it to. Never allowed to cost the transcription anything."""
        try:
            from src.live_link import live_link
            # from when the speech began to when it ended - not to when it was transcribed (the look a second later
            # is no part of it). The start is cleared as the sentence ends, so both are taken from what was kept then.
            began, ended = getattr(self, "_last_utterance", None) or (self._speech_start_time,
                                                                       getattr(self, "_speech_end_time", 0) or 0)
            start = datetime.fromtimestamp(began) if began and began > 0 else None
            end = datetime.fromtimestamp(ended) if ended and ended > (began or 0) else datetime.now()
            live_link.said(transcription, start=start, end=end)
        except Exception as e:
            logger.debug(f"LIVE: what was said could not be passed on: {e}")

    def _wait_for_transcription(self, silence_timeout: float, quiet: bool = False) -> str | None:
        # measured from here: noise woke the wait with nothing transcribed and every wake-up started the
        # silence over, so a noisy room never let the NPC carry on
        wait_started = time.time()
        while True:
            # Exit immediately if stop_listening was called (e.g. conversation ended on another thread)
            if not self._running:
                logger.debug('STT stopped externally, exiting get_latest_transcription')
                return None

            # Use timeout only if silence_timeout > 0 and player hasn't started speaking yet
            use_timeout = silence_timeout > 0 and not self._speech_detected

            if use_timeout:
                # Waited in slices rather than one long block, so a reaction
                # queued part-way through is noticed instead of sitting behind a
                # two-minute wait. Elapsed time is tracked against the real timeout,
                # so the silence feature itself behaves exactly as configured.
                waited = time.time() - wait_started
                received_transcription = False
                while waited < silence_timeout and self._running:
                    limit = effective_silence_timeout(silence_timeout)
                    if waited >= limit:
                        break
                    slice_seconds = min(ACTIVITY_WAIT_SLICE, limit - waited)
                    received_transcription = self._transcription_ready.wait(timeout=slice_seconds)
                    if received_transcription or self._speech_detected:
                        break
                    waited = time.time() - wait_started
            else:
                received_transcription = self._transcription_ready.wait(timeout=None)

            # Check again after waking — stop_listening may have fired the event
            if not self._running:
                logger.debug('STT stopped while waiting, exiting get_latest_transcription')
                return None
            if getattr(self, "_woken", False) and not self._speech_detected:
                with self._lock:
                    nothing_said = not (self._current_transcription or "").strip()
                if nothing_said:
                    self._transcription_ready.clear()
                    logger.log(self.loglevel, 'Mic wait ended early: an NPC speaks first')
                    return None
                self._woken = False
            if received_transcription:
                # a moment for the sound already at the mic: a sentence that ended at a pause may be going on
                # (the player drew breath), and that shows as speech in progress by the time the lock is taken
                time.sleep(self.SENTENCE_GRACE_SECONDS)

            if not received_transcription and use_timeout and not self._speech_detected:
                logger.log(logging.DEBUG if quiet else self.loglevel,
                           f"Silence timeout of {silence_timeout} seconds reached without speech")
                return None

            with self._lock:
                transcription = self._current_transcription
                if (transcription or "").strip() and self._speech_detected:
                    # the player went on after a pause: the rest of the sentence is coming and joins this.
                    # Returned now, the first half was answered and the mic was stopped on the second
                    self._transcription_ready.clear()
                    logger.log(self.loglevel, 'The player is still talking - waiting for the rest of the sentence')
                    continue
                self._current_transcription = ''
                self._unread_before = ""
                if transcription:
                    heard_with_line = transcription
                    transcription = self._without_lines_played(transcription)
                    self._sentence_from = 0.0
                    if not transcription.strip():
                        # nothing but a line that was playing: nobody spoke, and the wait goes on
                        self._transcription_ready.clear()
                        self._speech_detected = False
                        logger.log(self.loglevel, f"Heard '{heard_with_line.strip()}': a line playing in the "
                                                  f"game, not the player - dropped")
                        continue
                if transcription:
                    own = self._without_spoken_aloud(transcription)
                    if not own.strip():
                        # a tool on this PC said it would say this (a spoken test guide ended a conversation
                        # as the player's goodbye): not the player, and the wait goes on
                        self._transcription_ready.clear()
                        self._speech_detected = False
                        logger.log(self.loglevel, f"Heard '{transcription.strip()}': spoken aloud by a tool on "
                                                  f"this PC, not the player - dropped")
                        continue
                    transcription = own
                if transcription:
                    self._transcription_ready.clear()
                    self._speech_detected = False
                    self._temporary_pause_override = None  # Reset temporary pause after transcription
                    logger.log(self.loglevel, f"Player said '{transcription.strip()}'")
            if transcription:
                # outside the lock: the live link may ask a model whether the words were meant for anyone, and
                # the audio loop waited on this lock for as long as that took
                self._tell_live_link(transcription)
                return transcription

            # Event fired but transcription was empty — likely a spurious wakeup
            # from background noise or NPC audio bleed. If still listening, just
            # clear the event and wait for real speech.
            if self._running:
                if received_transcription:
                    # an event with nothing transcribed behind it (the mic stopped, or left over): cleared, and
                    # the speech flag is the audio loop's to clear - cleared here, a sentence in progress lost
                    # its first seconds
                    self._transcription_ready.clear()
                    logger.debug('Spurious transcription event (empty result), waiting for real speech...')
                continue
            self._transcription_ready.clear()

            # Not running anymore (stop_listening was called) — no more speech coming
            if self.play_cough_sound:
                utils.play_no_mic_input_detected_sound()
            logger.warning('Could not detect speech from mic input')

            self._speech_detected = False
            self._current_transcription = ''
            return None


    def set_prompt(self, prompt: str, force: bool = False, in_conversation: bool = True) -> None:
        """The Whisper prompt and the names read from it, for a stream already open: an NPC who joined
        mid-conversation is spelled right from their first line. Nothing happens when the prompt is unchanged.
        Between conversations (in_conversation False) the names are only those in earshot: hinted to the
        recogniser, but nobody is in a conversation, so none is taken for a word set off by a comma."""
        if not force and prompt == getattr(self, "prompt", None):
            return
        self.prompt = prompt
        self._name_corrections = self._build_name_corrections(prompt)
        self._prompt_names, self._pilot_name = self._people_in_prompt(prompt)
        self._present_names = self._present_people(prompt) if in_conversation else []

    def stop_listening(self, between_turns: bool = False) -> None:
        """Stop listening for speech.

        between_turns=True is the seam after the player's line, when the next NPC reply is generated: the stream
        and its thread stay open and nothing is reset. Closed and reopened here, as it was every turn, the mic
        came back with an empty buffer a quarter of a second later and anything the player was already saying
        lost its first word ("Take off" -> "Off.", "What's going on" -> "going on."), and while the model thought
        (up to 6 s) nothing was heard at all. Speech caught during the reply is an interruption, which the
        conversation loop already handles; the line's own sound is kept out by npc_line_playing_until."""
        if not self._running:
            return
        if between_turns:
            logger.log(self.loglevel, 'Mic kept open between turns')
            return

        self._running = False
        self._speech_detected = False
        self._sentence_from = 0.0       # a sentence nobody read is not where the next one began
        from src import audio_backend

        # Wake up any thread blocked in get_latest_transcription so it exits promptly
        self._transcription_ready.set()

        # Stop and clean up audio stream, under the coordinator's lock: a
        # restart running concurrently with a close is a native
        # use-after-free rather than a Python error.
        with audio_backend.stream_lock():
            audio_backend.unregister_stream_owner(self)
            if self._stream:
                self._stream.stop()
                self._stream.close()
                self._stream = None
        
        # Wait for processing thread to finish
        if self._processing_thread:
            self._processing_thread.join(timeout=2.0)
            self._processing_thread = None
        
        # Clear queue
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except queue.Empty:
                break
                
        self._reset_state()
        logger.log(self.loglevel, 'Stopped listening for mic input')


    @staticmethod
    def _build_name_corrections(prompt: str) -> dict[str, str]:
        """Build case-insensitive correction map for NPC names from Whisper prompt.

        Whisper often mistranscribes unusual names phonetically, as a common
        word or a more usual spelling. This extracts names from the prompt
        and maps common phonetic variants back to the correct spelling.
        """
        # Common Whisper mistranscriptions: {wrong: right}
        # Only activated when the correct name is in the current prompt
        PHONETIC_VARIANTS: dict[str, list[str]] = {
            'Cait': ['Kate', 'Cate', 'Kait'],
            'Danse': ['Dance', 'Dants', 'Dunce'],
            'Codsworth': ['Cotsworth', 'Codsworth'],
            'Curie': ['Curry', 'Curios', 'Curious'],
            'Deacon': ['Deakon', 'Deeken'],
            'Piper': ['Pyper', 'Viper'],
            'MacCready': ['McCready', 'McReady', 'Macready'],
            'Hancock': ['Handcock'],
            'Minutemen': ['Minute Men', 'Minute men'],
            'Paladin': ['Palladin'],
            'Prydwen': ['Pridden', 'Prudwen', 'Prydwin'],
            # Not a name, but misheard just as consistently and far more costly:
            # 'rad storm' came through as 'red storm' every time, so NPCs were told
            # the player was describing something that does not exist and argued
            # with them about it. Plural handled separately below.
            'rad storm': ['red storm', 'redstorm', 'red-storm'],
            'rad storms': ['red storms', 'redstorms', 'red-storms'],
        }
        # Applied whether or not the character is in this conversation. Gating on the
        # prompt meant the player could only be understood while talking TO someone -
        # a misheard companion's name reached the LLM misspelt and got corrected
        # back at the player, which is worse than the mishearing.
        corrections: dict[str, str] = {}
        for correct_name, variants in PHONETIC_VARIANTS.items():
            for variant in variants:
                if variant.lower() != correct_name.lower():
                    corrections[variant.lower()] = correct_name
        return corrections

    @staticmethod
    def _people_in_prompt(prompt: str) -> tuple[set[str], str]:
        """The names in the prompt's first sentence ("<Name>, Pilot <Name>, <Place>.") and, when exactly one of
        them is a pilot, that pilot's name."""
        import re
        first = (prompt or "").split(".")[0]
        entries = [e.strip() for e in first.split(",") if e.strip()]
        names = {w.lower() for e in entries for w in re.findall(r"[A-Za-z']+", e)}
        pilots = [e for e in entries if e.lower().startswith("pilot ")]
        return names, (pilots[0] if len(pilots) == 1 else "")

    @staticmethod
    def _present_people(prompt: str) -> list[str]:
        """The names of the people in the conversation, from the prompt's first sentence ("<Name>, Pilot <Name>,
        <Place>."): the last word of each entry but the place, which comes last."""
        import re
        first = (prompt or "").split(".")[0]
        entries = [e.strip() for e in first.split(",") if e.strip()]
        out = []
        for e in entries[:-1]:
            words = re.findall(r"[A-Za-z']+", e)
            if words and len(words[-1]) >= 3:
                out.append(words[-1])
        return out

    @staticmethod
    def _sound_key(word: str) -> str:
        """A Soundex-style key in which C, K and Q sound alike: Curie, Currie, Kerry and Curry share one."""
        from src.sound_key import sound_key
        return sound_key(word)

    # where the player speaks TO someone: after a greeting or "all right", or set off by a comma
    # - and, mid-line, a name set off by commas or closing a sentence ("..., Currie. I'll see you later") or the
    # object of a word that takes a person ("for Kerry", "tell Currie"): Whisper capitalises a name it hears
    _ADDRESS = (r"(?i:\b(?:hey|hi|hello|okay|ok|all right|alright|thanks|thank you|right|well|come on|listen|"
                r"look|yes|no|sorry)),?\s+([A-Z][a-z']{2,})\b|^\s*([A-Z][a-z']{2,}),"
                r"|,\s*([A-Z][a-z']{2,})(?=\s*[.!?,]|\s*$)"
                r"|(?i:\b(?:for|to|with|ask|asked|tell|told|call|meet|find|follow|help|behind|without|from|about|"
                r"and|than|like|thank|trust|need|want|bring|take))\s+([A-Z][a-z']{2,})\b")
    # never taken for a misheard name. The comma positions take any capitalised word, and the first word of a
    # line always is one: "Sure, let's go" with Sarah present became "Sarah, let's go", "Fine," became Finn.
    # A spelling test does not separate them - "Kerry" is no closer to Curie than "Sure" is to Sarah.
    _NOT_A_NAME = {"there", "then", "thanks", "sir", "boss", "pal", "buddy", "friend", "guys", "everyone",
                   "anyway", "please", "okay", "right", "yes", "no", "now", "here", "general", "kid", "mate",
                   # words a line opens or closes on
                   "sure", "sorry", "fine", "great", "cool", "good", "nice", "well", "look", "listen", "wait",
                   "hold", "come", "yeah", "yep", "yup", "nope", "nah", "alright", "also", "and", "but", "actually",
                   "seriously", "honestly", "perfect", "excellent", "awesome", "brilliant", "lovely", "careful",
                   "quick", "quickly", "easy", "stop", "hey", "hello", "morning", "evening", "night", "cheers",
                   "gotcha", "understood", "copy", "roger", "agreed", "deal", "done", "damn", "shit", "hell",
                   "god", "jesus", "christ", "man", "guy", "lady", "folks", "maybe", "probably", "really",
                   "exactly", "absolutely", "definitely", "course", "true", "fair", "wow", "whoa", "huh", "hmm",
                   "remember", "anyone", "somebody", "someone", "you", "they", "we", "everybody",
                   "first", "next", "later", "soon", "today", "tonight", "tomorrow", "again", "still", "though",
                   "too", "either", "instead", "otherwise", "meanwhile", "besides", "sweet", "fantastic"}

    PEOPLE_NEAR = 8         # the nearest in earshot whose names a call is matched against (a settlement has dozens)

    @staticmethod
    def _people_near() -> list[str]:
        """Every word of the names of those in earshot of the player (the VR plugin's picture), but what
        someone is ("Settler", "Trader"). One called over by a name the recogniser wrote its own way ("Hey Ann"
        to Anne) is not in the conversation yet: nobody answered to it, and they could not be called in."""
        try:
            import re
            from src.live_link import live_link
            from src.open_mic_rules import _NOT_A_NAME, _PARTICLES
            out = []
            for name in live_link.names_in_earshot()[:Transcriber.PEOPLE_NEAR]:
                words = [w for w in re.findall(r"[A-Za-z']+", name) if w.lower() not in _PARTICLES]
                if len(words) >= 3:
                    continue                # called in full or not at all ("Vault-Tec Rep" gives no "Rep")
                for word in words:
                    if len(word) >= 3 and word.lower() not in _NOT_A_NAME:
                        out.append(word)
            return out
        except Exception as e:
            logger.debug(f"LIVE: who is in earshot could not be asked after: {e}")
            return []

    def _fix_addressed_names(self, text: str) -> str:
        import re
        in_it = list(getattr(self, "_present_names", None) or [])
        present = in_it + [n for n in self._people_near() if n.lower() not in {p.lower() for p in in_it}]
        if not present:
            return text
        keys, keys_in_it = {}, {}
        for name in present:
            keys.setdefault(self._sound_key(name), set()).add(name)
        for name in in_it:
            keys_in_it.setdefault(self._sound_key(name), set()).add(name)

        def fix(m):
            word = next(g for g in m.groups() if g)
            low = word.lower()
            if low in {n.lower() for n in present} or low in self._NOT_A_NAME:
                return m.group(0)
            # A bystander is meant only straight after a greeting ("Hey Ann" to Anne). Everywhere else - a word
            # in front of a comma ("Dang, that hurt"), one set off by a comma, one spoken OF ("for Kerry") -
            # only someone in the conversation is: an ordinary word, a place or a stranger's name that sounds
            # like a bystander's stays as heard.
            greeted = m.group(1) is not None and re.match(r"(?i)\s*(hey|hi|hello)\b", m.group(0)) is not None
            match = (keys if greeted else keys_in_it).get(self._sound_key(word), set())
            if len(match) != 1:
                return m.group(0)
            name = next(iter(match))
            where = "in the conversation" if name in in_it else "in earshot"
            logger.log(self.loglevel, f"Heard '{word}' addressed - taken as {name}, who is {where}")
            return m.group(0).replace(word, name)

        return re.sub(self._ADDRESS, fix, text)

    # words that follow "pilot" without naming anyone
    _NOT_A_PILOT_NAME = {"chair", "seat", "is", "was", "are", "will", "can", "should", "could", "would", "has",
                         "had", "did", "does", "do", "of", "in", "on", "at", "to", "for", "and", "or", "the", "a",
                         "an", "who", "that", "there", "here", "said", "says", "light", "lights", "program",
                         "error", "status", "radio", "helmet", "suit", "hat", "seats", "episode", "school", "mode",
                         "cabin", "controls", "himself", "herself", "you", "your", "he", "she", "it", "we", "they",
                         "i", "my", "me", "us", "them", "him", "her", "this", "these", "those", "what", "when",
                         "where", "why", "how", "please", "now", "then", "so", "but", "if", "too", "also"}

    def _apply_name_corrections(self, text: str) -> str:
        """Fix common Whisper mistranscriptions of NPC names."""
        if not text:
            return text
        import difflib
        import re
        for wrong_lower, correct in (self._name_corrections or {}).items():
            # Whole words only: without this, "dancehall" became "Dansehall".
            text = re.sub(r"\b" + re.escape(wrong_lower) + r"\b", correct, text, flags=re.IGNORECASE)
        # "Pilot Irks" with one pilot in the conversation is that pilot: a pilot's name is new to the recogniser
        # every time, and the NPC otherwise answers that no such person exists
        pilot = getattr(self, "_pilot_name", "")      # a transcriber built without a prompt has none
        if pilot:
            surname = pilot.split()[-1]

            def fix(m):
                word = m.group(1)
                low = word.lower()
                if (low == surname.lower() or low in self._prompt_names or low in self._NOT_A_PILOT_NAME
                        or len(low) < 3 or difflib.SequenceMatcher(None, low, surname.lower()).ratio() < 0.4):
                    return m.group(0)
                logger.log(self.loglevel, f"Heard 'Pilot {word}' - taken as {pilot}, the pilot in the conversation")
                return f"Pilot {surname}"

            text = re.sub(r"\b[Pp]ilot\s+([A-Za-z']+)", fix, text)
            # "his Oakes": "Pilot" heard as "his" in front of the pilot's surname or a sound-alike of it
            surname_key = self._sound_key(surname)

            def fix_his(m):
                if self._sound_key(m.group(2)) != surname_key:
                    return m.group(0)
                logger.log(self.loglevel, f"Heard '{m.group(0)}' - taken as {pilot}, the pilot in the conversation")
                return f"Pilot {surname}"

            text = re.sub(r"\b([Hh]is|[Hh]igh)\s+([A-Z][a-z']{2,})\b", fix_his, text)
        # "Hey Kerry," / "All right, Currie, you can..." to Curie, who is in the conversation
        return self._fix_addressed_names(text)

    @staticmethod
    def is_lone_hint_word(text: str | None, prompt: str | None, seconds: float, max_seconds: float = 1.0) -> bool:
        """True when Whisper "heard" just one entry of its own vocabulary hint list in
        under a second of sound - its habit on short non-speech noise (a place name from
        0.7 s of noise can become a flight request). The prompt's first sentence
        (the people in the conversation and the place, "<Name>, <Place>.") is exempt:
        calling someone by name stays possible."""
        import re
        if not text or not prompt or seconds >= max_seconds:
            return False
        norm = lambda s: " ".join(re.findall(r"[a-z0-9']+", s.lower()))
        said = norm(text)
        if not said:
            return False
        head, sep, rest = prompt.partition(". ")
        if not sep:
            head, rest = "", prompt
        vocab = {norm(t) for t in rest.split(",") if norm(t)}
        people = {norm(t) for t in head.split(",") if norm(t)}
        return said in vocab and said not in people

    @staticmethod
    def is_noise_transcription(text: str | None) -> bool:
        """True when a transcription is room noise rather than speech.

        Open-mic input makes every sound in the room a player turn. During a long quiet stretch
        the mic picked up coughs and burps, and the NPC answered each one - which
        looked like the NPC spamming. Two signatures are safe to drop:

        - one token repeated three or more times, Whisper's stock output on
          non-speech audio ("<Name>, <Name>, <Name>, <Name>,")
        - purely non-lexical sounds ("Grrrr", "Mmmmm", "ugh")

        Genuine short replies - "Yes", "Stop", "Huh?" - must survive, so this is
        deliberately narrow.
        """
        import re
        if not text or not text.strip():
            return True
        cleaned = text.strip()

        # A word spelled out - "M-I-R-E-L-U-R-K-S" - is speech: each letter alone looked like a grunt
        # and the player's spelling was thrown away
        if re.search(r"(?<![A-Za-z])[A-Za-z](?:[-.][A-Za-z]){2,}(?![A-Za-z])", cleaned):
            return False
        words = [w for w in re.findall(r"[A-Za-z']+", cleaned.lower()) if w]
        if not words:
            return True

        # A single token repeated: hallucination on silence or noise.
        if len(words) >= 3 and len(set(words)) == 1:
            return True

        # Non-lexical noise. Requires an actual stretched letter - "grrrr", "mmmmm",
        # "ahhh" - or one of a short list of written-out grunts. Matching on vowel
        # shape alone swallowed "yeah".
        STRETCHED = re.compile("(.)" + chr(92) + "1{2,}")
        GRUNTS = {"ugh", "hmm", "mmm", "mm", "er", "err", "um", "umm", "uh",
                  "argh", "grr", "hm", "ah", "oh", "eh"}
        def _noise_word(w: str) -> bool:
            return bool(STRETCHED.search(w)) or w in GRUNTS or len(set(w)) == 1
        if all(_noise_word(w) for w in words):
            return True

        return False

    @staticmethod
    @utils.time_it
    def activation_name_exists(transcript: str, activation_names: str | list[str]) -> bool:
        """Identifies keyword in the input transcript"""
        if not transcript:
            return False

        # Convert to a list even if there is only one activation name
        if isinstance(activation_names, str):
            activation_names = [activation_names]

        # Check for a match among individual words in the transcript
        transcript_words = transcript.split()
        if set(transcript_words).intersection(activation_names):
            return True

        # Check if any keyword appears as a substring (handles multi-word keywords
        # like "never mind", "see you later", "cool story", etc.)
        for activation_name in activation_names:
            if activation_name in transcript:
                return True

        return False


    @staticmethod
    @utils.time_it
    def _remove_activation_word(transcript, activation_name):
        transcript = transcript.replace(activation_name, '')
        return transcript