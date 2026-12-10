from abc import ABC, abstractmethod
import datetime
import winsound
from src.config.config_loader import ConfigLoader
import src.utils as utils
import os
from pathlib import Path
from subprocess import DEVNULL, STARTUPINFO, STARTF_USESHOWWINDOW
import subprocess

# Bounded wait for the lip-sync / fuz tools (LipGenerator, FaceFXWrapper,
# LipFuzer). A hung LipGenerator stalled a whole conversation for six
# minutes: the line's audio was ready in under a second
# and every later turn waited on the same stuck thread. On expiry the line
# ships with the placeholder lip file, as it does when the tool is missing.
LIP_TOOL_TIMEOUT_SECONDS = 30
import threading
import time

# one line at a time, whoever asks: conversations and the radio's news share the engine and its voice state
SYNTHESIZE_LOCK = threading.RLock()
from src.tts.synthesization_options import SynthesizationOptions
import requests
import shutil
from src.config.definitions.game_definitions import GameEnum

logger = utils.get_logger()


class TTSable(ABC):
    """Base class for different TTS services
    """
    @utils.time_it
    def __init__(self, config: ConfigLoader) -> None:
        super().__init__()
        self._config: ConfigLoader = config
        self._loglevel = 29
        self._lipgen_path = config.lipgen_path
        self.__has_lipgen_warning_happened = False
        self._facefx_path = config.facefx_path
        self._times_checked = 0
        self._tts_print = config.tts_print # to print output to console
        self._save_folder = config.save_folder
        self._output_path = os.getenv('TMP')
        self._voiceline_folder = f"{self._output_path}/voicelines"
        os.makedirs(f"{self._voiceline_folder}/save", exist_ok=True)
        self._language = config.language
        self._last_voice = '' # last active voice model
        self._last_accent: str | None = None  # last active accent — needed to detect accent-only changes
        self._lip_generation_enabled = config.lip_generation
        # determines whether the voiceline should play internally
        #self.debug_mode = config.debug_mode
        #self.play_audio_from_script = config.play_audio_from_script

        self._game = config.game

    @staticmethod
    def _claim_name(source: str, wanted: str) -> str:
        """Moves the fresh take to `wanted`, or to `wanted` with a number when that file cannot be
        replaced. Returns where it went (the source itself if it could not be moved at all)."""
        stem = wanted[:-4]
        for n in range(10):
            target = wanted if n == 0 else f"{stem} ({n}).wav"
            try:
                os.replace(source, target)
                if n:
                    logger.log(23, f"Voice file in use - this take saved as '{os.path.basename(target)}'")
                return target
            except OSError:
                continue
        logger.warning(f"Could not move the voice file to '{wanted}' - left as it was")
        return source

    def synthesize(self, voice: str, voiceline: str, in_game_voice: str, csv_in_game_voice: str, voice_accent: str, synth_options: SynthesizationOptions, advanced_voice_model: str | None = None, voice_language: str | None = None):
        """Synthesizes a given voiceline
        """
        with SYNTHESIZE_LOCK:
            return self._synthesize(voice, voiceline, in_game_voice, csv_in_game_voice, voice_accent, synth_options,
                                    advanced_voice_model, voice_language)

    @utils.time_it
    def _synthesize(self, voice: str, voiceline: str, in_game_voice: str, csv_in_game_voice: str, voice_accent: str, synth_options: SynthesizationOptions, advanced_voice_model: str | None = None, voice_language: str | None = None):
        logger.debug(f'last_voice: {self._last_voice}, voice: {voice}, in_game_voice: {in_game_voice}, csv_in_game_voice: {csv_in_game_voice}, advanced_voice_model: {advanced_voice_model}, voice_accent: {voice_accent}')
        # A different speaker REQUEST, not "the loaded voice is one of this speaker's names": a settler's
        # pool voice (femalerough) is also a game voice type name, so with the old test a settler whose
        # in-game type matched the previous speaker's voice (femaleboston) was voiced as that speaker.
        request = tuple((v or '').lower() if isinstance(v, str) else '' for v in
                        (voice, in_game_voice, csv_in_game_voice, advanced_voice_model, voice_language))
        voice_changed = self._last_voice == '' or request != getattr(self, '_last_voice_request', None)
        accent_changed = voice_accent != self._last_accent
        # Timing profile: each part of a line's voice, one [TIMING] line per line
        t_start = time.perf_counter()
        t_voice = 0.0
        if voice_changed or accent_changed:
            self.change_voice(voice, in_game_voice, csv_in_game_voice, advanced_voice_model, voice_accent,
                              voice_gender=getattr(synth_options, "gender", None), voice_language=voice_language)
            self._last_accent = voice_accent
            self._last_voice_request = request
            t_voice = time.perf_counter() - t_start

        logger.log(22, f'Synthesizing voiceline: {voiceline.strip()}')

        final_voiceline_file_name = 'out' # "out" is the file name used by XTTS
        final_voiceline_file =  f"{self._voiceline_folder}/{final_voiceline_file_name}.wav"

        try:
            if os.path.exists(final_voiceline_file):
                os.remove(final_voiceline_file)
            if os.path.exists(final_voiceline_file.replace(".wav", ".lip")):
                os.remove(final_voiceline_file.replace(".wav", ".lip"))
        except:
            logger.warning("Failed to remove spoken voicelines")

        t_synth_start = time.perf_counter()
        self.tts_synthesize(voiceline, final_voiceline_file, synth_options)
        if os.path.exists(final_voiceline_file) and not self._readable_wav(final_voiceline_file):
            # OmniVoice left an empty out.wav once, and the failed line ended the
            # conversation (EOFError in get_audio_duration). One more try before giving up.
            logger.warning(f"Voiced line came back empty or broken ({os.path.getsize(final_voiceline_file)} bytes)"
                           f" - trying once more: {voiceline.strip()}")
            try:
                os.remove(final_voiceline_file)
            except OSError:
                pass
            self.tts_synthesize(voiceline, final_voiceline_file, synth_options)
        t_synth = time.perf_counter() - t_synth_start
        if not os.path.exists(final_voiceline_file):
            logger.error(f'TTS failed to generate voiceline at: {Path(final_voiceline_file)}')
            raise FileNotFoundError("no voice came back. Check the TTS server is running and its address in Mantella's settings.")
        if getattr(synth_options, "hush", False):
            # the player is sneaking: whispered, before anything is put in front of it
            try:
                from src.hush import apply_to_file
                apply_to_file(final_voiceline_file)
                logger.log(23, "[HUSH] line whispered - the player is sneaking")
            except Exception as e:
                logger.warning(f"Line not whispered: {e}")
        prefix = getattr(synth_options, "prefix_audio", None)
        if prefix:
            try:
                from src.tts.prefix_sound import prepend
                prepend(final_voiceline_file, prefix)
                logger.log(23, f"[SOUND] {Path(prefix).name} in front of this line")
            except Exception as e:
                logger.warning(f"Sound not added to the line: {e}")
        audio_seconds = utils.get_audio_duration(final_voiceline_file)

        t_files_start = time.perf_counter()
        mute_fuz = getattr(synth_options, "radio_comms", False)
        # the wav has been seen to vanish between synthesis and the lip/fuz step, several times in a
        # minute - not Mantella's doing, cause outside. The audio is kept here and written back once.
        try:
            voice_bytes = Path(final_voiceline_file).read_bytes()
        except OSError:
            voice_bytes = b""

        def make_files() -> str:
            if (self._lip_generation_enabled == 'enabled') or (self._lip_generation_enabled == 'lazy' and not synth_options.is_first_line_of_response):
                self._generate_voiceline_files(final_voiceline_file, voiceline, mute_fuz_audio=mute_fuz)
                return "lip+fuz"
            elif (self._lip_generation_enabled in ['lazy', 'disabled'] and self._game.base_game == GameEnum.FALLOUT4):
                self._generate_voiceline_files(final_voiceline_file, voiceline, skip_lip_generation=True, mute_fuz_audio=mute_fuz)
                return "fuz"
            return "none"

        files_kind = make_files()
        if files_kind != "none" and voice_bytes and not os.path.exists(final_voiceline_file):
            logger.warning(f"[VOICE FILE VANISHED] {Path(final_voiceline_file).name} disappeared while its lip and fuz "
                           f"files were being made - written back from memory and tried once more: {voiceline.strip()}")
            try:
                Path(final_voiceline_file).write_bytes(voice_bytes)
                for stale in (".lip", ".fuz"):
                    try:
                        os.remove(final_voiceline_file.replace(".wav", stale))
                    except OSError:
                        pass
                files_kind = make_files()
            except OSError as e:
                logger.error(f"Voice file could not be written back: {e}")
        t_files = time.perf_counter() - t_files_start
        logger.info(f"[TIMING] voice: {audio_seconds:.1f} s of audio - "
                    f"{'voice switch %.2f s, ' % t_voice if t_voice else ''}synth {t_synth:.2f} s, "
                    f"{files_kind} files {t_files:.2f} s, total {time.perf_counter() - t_start:.2f} s")

        #rename to unique name        
        if (os.path.exists(final_voiceline_file)):
            #timestamp: str = datetime.datetime.now().strftime("%Y_%m_%d_%H_%M_%S_%f_")
            #new_wav_file_name = f"{self._voiceline_folder}/save/{timestamp + final_voiceline_file_name}.wav" 

            #Use a sanitized version of the voice text as filename
            unique_name: str  = f'{voice} {voiceline.strip()}'[:150]
            new_name: str = "".join(c for c in unique_name if c.isprintable() and c not in r'\/:*?"<>|.')
            new_wav_file_name = f'{self._voiceline_folder}/save/{new_name.strip()}.wav'

            # The same phrase in the same voice again: the new take replaces the old one. When the old
            # file is held open (still playing in the player's ear, being copied for the game), the new
            # take gets a name of its own - a failure here used to end the conversation.
            new_wav_file_name = self._claim_name(final_voiceline_file, new_wav_file_name)
            new_lip_file_name = new_wav_file_name.replace(".wav", ".lip")
            new_fuz_file_name = new_wav_file_name.replace(".wav", ".fuz")

            if (self._lip_generation_enabled == 'enabled') or (self._lip_generation_enabled == 'lazy' and not synth_options.is_first_line_of_response):
                try:
                    os.replace(final_voiceline_file.replace(".wav", ".lip"), new_lip_file_name)
                except OSError:
                    logger.error(f'Could not rename {final_voiceline_file.replace(".wav", ".lip")}')
            try:
                fuz_file_name = final_voiceline_file.replace(".wav", ".fuz")
                if (os.path.exists(fuz_file_name)):
                    os.replace(fuz_file_name, new_fuz_file_name)
            except OSError:
                logger.error(f'Could not rename {final_voiceline_file.replace(".wav", ".fuz")}')
            final_voiceline_file = new_wav_file_name

        # if Debug Mode is on, play the audio file
        # if (self.debug_mode == '1') & (self.play_audio_from_script == '1'):
        #     winsound.PlaySound(final_voiceline_file, winsound.SND_FILENAME)
        return final_voiceline_file


    @staticmethod
    def _readable_wav(path: str) -> bool:
        """A wav with a header and at least some audio."""
        try:
            # soundfile first: the wave module of Python 3.11 rejects
            # float and WAVE_FORMAT_EXTENSIBLE files, which another TTS may well write
            import soundfile as sf
            return sf.info(path).frames > 0
        except ImportError:
            pass
        except Exception:
            return False
        try:
            import wave
            with wave.open(path, 'r') as wf:
                return wf.getnframes() > 0
        except Exception:
            return False

    @abstractmethod
    @utils.time_it
    def change_voice(self, voice: str, in_game_voice: str | None = None, csv_in_game_voice: str | None = None, advanced_voice_model: str | None = None, voice_accent: str | None = None, voice_gender: int | None = None, voice_race: str | None = None, voice_language: str | None = None):
        """Change the voice model
        """
        pass


    @abstractmethod
    @utils.time_it
    def tts_synthesize(self, voiceline: str, final_voiceline_file: str, synth_options: SynthesizationOptions):
        """Synthesize the voiceline with the TTS service
        """
        pass


    def _sanitize_voice_name(self, voice_name):
        """Sanitizes the voice name by removing spaces."""
        if isinstance(voice_name, str):
            return voice_name.replace(" ", "").lower()
        else:
            return ''


    @staticmethod
    @utils.time_it
    def _send_request(url, data):
        requests.post(url, json=data, timeout=15)


    @utils.time_it
    def _generate_voiceline_files(self, wav_file: str, voiceline: str, skip_lip_generation: bool = False, mute_fuz_audio: bool = False):
        """Generates .lip files for voicelines using Bethesda's LipGen tool
        with FaceFXWrapper as fallback. Additionally generates a .fuz file which is required for Fallout 4
        Args:
            wav_file (str): The path to the input .wav file containing the voiceline audio
            voiceline (str): The corresponding text voiceline used to help lip sync generation
            skip_lip_generation (bool): Whether to skip the lip file generation process and use a placeholder .lip file instead (useful for when FaceFXWrapper is experiencing issues)
        """
        @utils.time_it
        def run_facefx_command(command, facefx_path, timeout: float = LIP_TOOL_TIMEOUT_SECONDS) -> None:
            startupinfo = STARTUPINFO()
            startupinfo.dwFlags |= STARTF_USESHOWWINDOW
            
            batch_file_path = Path(facefx_path) / "run_mantella_command.bat"
            with open(batch_file_path, 'w', encoding='utf-8') as file:
                file.write(f"@echo off\n{command} >nul 2>&1")

            subprocess.run(batch_file_path, cwd=facefx_path, creationflags=subprocess.CREATE_NO_WINDOW,
                           timeout=timeout)


        def copy_placeholder_lip_file(lip_file: str, game: str) -> None:
            """
            .lip files are needed to generate .fuz files (required by Fallout 4)
            If generating lip files via FaceFXWrapper fails, this function ensures a .lip file exists by copying from a placeholder file
            """
            lip_placeholder_path = Path(utils.resolve_path()) / "data" / game / "placeholder" / "placeholder.lip"
            if not lip_placeholder_path.exists():
                raise FileNotFoundError(f"The source file does not exist: {lip_placeholder_path}")
            else:
                shutil.copy(lip_placeholder_path, lip_file)


        def generate_facefx_lip_file(facefx_path: str, wav_file: str, lip_file: str, voiceline: str, game: str,
                                     timeout: float = LIP_TOOL_TIMEOUT_SECONDS) -> None:
            # Bethesda's LipGen:
            LipGen_path = Path(self._lipgen_path) / "LipGenerator/LipGenerator.exe"
            languages = {
                "fr" : 'French',
                'es' : 'Spanish',
                'de' : 'German',
                'it' : 'Italian',
                'ko' : 'Korean',
                'jp' : 'Japanese'}

            if os.path.exists(LipGen_path):
                language_parm = languages.get(self._language, 'USEnglish')
                # LipGenerator resamples into tmp16khz.wav in this folder, the same name every
                # line, and leaves it behind. A copy still held from an
                # earlier run is cleared first, and said when it cannot be.
                leftover = Path(self._voiceline_folder) / "tmp16khz.wav"
                if leftover.exists():
                    try:
                        leftover.unlink()
                    except OSError as e:
                        logger.warning(f"LipGenerator's temp file is still held by another program: {leftover} ({e})")

                #Using subprocess.run to retrieve the exit code
                args: str = f'"{LipGen_path}" "{wav_file}" "{voiceline}" -Language:{language_parm} -Automated'
                run_result: subprocess.CompletedProcess = subprocess.run(args, cwd=self._voiceline_folder, stderr=DEVNULL, stdout=DEVNULL,
                                                                         creationflags=subprocess.CREATE_NO_WINDOW,
                                                                         timeout=timeout)
                if run_result.returncode != 0 and len(voiceline) > 11 :
                    #Very short sentences sometimes fail to generate a .lip file, so skip warning
                    logger.warning(f'Lipgen returned {run_result.returncode}')
            else:
                if not self.__has_lipgen_warning_happened:
                    logger.info(f'Could not find {LipGen_path}. (Optional) Install or update the Creation Kit from Steam for faster lip sync generation')
                    self.__has_lipgen_warning_happened = True
                # Fall back to using FaceFXWrapper if LipGen not detected
                face_wrapper_executable: Path = Path(self._facefx_path) / "FaceFXWrapper.exe"
                if not face_wrapper_executable.exists():
                    logger.error(f'Could not find FaceFXWrapper.exe in "{face_wrapper_executable.parent}" with which to create a lip sync file, download it from: https://github.com/Nukem9/FaceFXWrapper/releases')
                    raise FileNotFoundError()

                cdf_path = Path(facefx_path) / 'FonixData.cdf' 
                if not cdf_path.exists():
                    logger.error(f'Could not find FonixData.cdf in "{cdf_path.parent}" required by FaceFXWrapper.')
                    raise FileNotFoundError()
        
                # Run FaceFXWrapper.exe
                r_wav = wav_file.replace(".wav", "_r.wav")
                commands = [
                    face_wrapper_executable.name,
                    game,
                    "USEnglish",
                    cdf_path.name,
                    f'"{wav_file}"',
                    f'"{r_wav}"',
                    f'"{lip_file}"',
                    f'"{voiceline}"'
                ]
                command = " ".join(commands)
                run_facefx_command(command, facefx_path, timeout=timeout)

                # remove file created by FaceFXWrapper
                if os.path.exists(wav_file.replace(".wav", "_r.wav")):
                    os.remove(wav_file.replace(".wav", "_r.wav"))

        def generate_fuz_file(facefx_path: str, wav_file: str, lip_file: str) -> None:
            #Fuz files needed for Fallout only
            #LipFuzer is Bethesda's official fuz creator
            LipFuz_path = Path(self._lipgen_path) / "LipFuzer/LipFuzer.exe"

            if os.path.exists(LipFuz_path):
                args: str = f'"{LipFuz_path}" -s "{self._voiceline_folder}" -d "{self._voiceline_folder}" -a wav --norec'
                # LipFuzer fuzes every wav in the folder, LipGenerator's leftover tmp16khz.wav too
                # ("No lip file found"); it goes first. (Its -i / -e filters do not work: any -i
                # made no fuz at all, -e excluded nothing.)
                try:
                    (Path(self._voiceline_folder) / "tmp16khz.wav").unlink(missing_ok=True)
                except OSError:
                    pass
                fuz_file = wav_file.replace(".wav", ".fuz")
                # LipFuzer sometimes exits 0 and writes no fuz (about 1 line in 500); the game then plays whatever line that slot held before.
                # Its output went to DEVNULL, so nothing said why. Now: what it says is kept,
                # one more try after a moment (a file still held by another program is the
                # likeliest cause), and the files of a second failure are kept for a look.
                for attempt in (1, 2):
                    run_result: subprocess.CompletedProcess = subprocess.run(args, cwd=self._voiceline_folder, capture_output=True,
                                                                             text=True, errors="replace",
                                                                             creationflags=subprocess.CREATE_NO_WINDOW,
                                                                             timeout=LIP_TOOL_TIMEOUT_SECONDS)
                    if run_result.returncode != 0:
                        logger.warning(f'LipFuzer returned {run_result.returncode}')
                    if os.path.exists(fuz_file):
                        if attempt == 2:
                            logger.info("LipFuzer made the fuz on the second try")
                        break
                    said = " ".join(((run_result.stdout or "") + " " + (run_result.stderr or "")).split())[:400]
                    logger.warning(f"LipFuzer made no fuz (try {attempt}, exit {run_result.returncode}): "
                                   f"{said or 'no output'} | {describe_voice_files(wav_file, lip_file)}")
                    if attempt == 1:
                        time.sleep(0.3)
                    else:
                        keep_failed_voice_files(wav_file, lip_file, said)
            else:
                #Fall back to using Fuz_extractor and xWMAencode if LipFuzer not found
                # the normal case for a player (no Creation Kit): said once, as a note
                if not getattr(self, "_lipfuzer_noted", False):
                    logger.info(f'Could not find {LipFuz_path}: fuz files are made with xWMAEncode and fuz_extractor '
                                f'instead. (Optional) The Creation Kit from Steam has LipFuzer')
                    self._lipfuzer_noted = True
                fuz_extractor_executable = Path(facefx_path) / "Fuz_extractor.exe"
                if not fuz_extractor_executable.exists():
                    logger.error(f'Could not find Fuz_extractor.exe in "{facefx_path}" with which to create a fuz file, download it from: https://www.nexusmods.com/skyrimspecialedition/mods/55605')
                    raise FileNotFoundError()
        
                xWMAEncode_executable = Path(facefx_path) / "xWMAEncode.exe"
                if not xWMAEncode_executable.exists():
                    logger.error(f'Could not find xWMAEncode.exe in "{facefx_path}" with which to create a fuz file, download it from: https://www.nexusmods.com/skyrimspecialedition/mods/55605')
                    raise FileNotFoundError()

                xwm_file = wav_file.replace(".wav", ".xwm")
                xwmcmds = [
                    xWMAEncode_executable.name,
                    f'"{wav_file}"',
                    f'"{xwm_file}"'
                    ]
                xwm_command = " ".join(xwmcmds)
                run_facefx_command(xwm_command, facefx_path)

                fuzfile = wav_file.replace(".wav", ".fuz")
                fuzcmds = [
                    fuz_extractor_executable.name,
                    "-c",
                    f'"{fuzfile}"',
                    f'"{lip_file}"',
                    f'"{xwm_file}"'
                    ]
                fuz_command = " ".join(fuzcmds)
                run_facefx_command(fuz_command, facefx_path)

        try:

            # path to store .lip file (next to voiceline .wav)
            lip_file: str = wav_file.replace(".wav", ".lip")

            if not skip_lip_generation:
                # A hung lip tool used to hang the whole conversation. It makes a lip file
                # in about 0.3 s for a 6 s line, and a hang is a hang, not a slow run: lines
                # have waited the full 30 s. So the wait fits the line (lip_tool_timeout) and
                # a stuck run is tried once more; after that the line ships with the placeholder.
                budget = lip_tool_timeout(wav_file)
                for attempt in (1, 2):
                    try:
                        generate_facefx_lip_file(self._facefx_path, wav_file, lip_file, voiceline,
                                                 self._game.base_game.display_name, timeout=budget)
                        if attempt == 2:
                            logger.info(f"Lip tool finished on the second try")
                        break
                    except subprocess.TimeoutExpired:
                        logger.warning(f"Lip tool did not finish in {budget:.0f}s (try {attempt}) - "
                                       + ("trying once more" if attempt == 1 else "using the placeholder lip file"))
                        try:
                            if os.path.exists(lip_file):
                                os.remove(lip_file)     # whatever a killed run left half-written
                        except OSError:
                            pass
                # If lip generation failed, fall back to placeholder so FUZ can still be created
                if not os.path.exists(lip_file):
                    logger.warning(f"Lip generation failed, using placeholder for FUZ creation")
                    copy_placeholder_lip_file(lip_file, self._game.base_game.display_name)
            else:
                copy_placeholder_lip_file(lip_file, self._game.base_game.display_name)

            # Fallout 4 requires voicelines in a .fuz format
            if self._game.base_game == GameEnum.FALLOUT4:
                if mute_fuz_audio:
                    # PA radio comms: the game's copy of the line is SILENT
                    # (lips and timing stay real - the lip file was built from
                    # the real audio above), and the real EQ'd wav is played
                    # in-ear at delivery. Swap-in silence, build, restore.
                    import wave as _wave
                    with open(wav_file, 'rb') as _f:
                        _original = _f.read()
                    with _wave.open(wav_file, 'rb') as _w:
                        _params = _w.getparams()
                        _nframes = _w.getnframes()
                    with _wave.open(wav_file, 'wb') as _w:
                        _w.setparams(_params)
                        _w.writeframes(chr(0).encode() * (_nframes * _params.sampwidth * _params.nchannels))
                    try:
                        generate_fuz_file(self._facefx_path, wav_file, lip_file)
                    finally:
                        with open(wav_file, 'wb') as _f:
                            _f.write(_original)
                else:
                    generate_fuz_file(self._facefx_path, wav_file, lip_file)
                fuz_file = wav_file.replace(".wav", ".fuz")
                if not os.path.exists(fuz_file):
                    logger.error(f"[FUZ GEN FAILED] FUZ file was not created at {fuz_file} — check LipFuzer/FaceFX installation")

        except Exception as e:
            logger.warning(f"Voice file generation failed: {e}")


def lip_tool_timeout(wav_file: str) -> float:
    """How long the lip tool may take for this line: about 0.05 s per second of audio is
    normal, so 2 s plus half the line's length is ten times that, never under 4 s or over
    LIP_TOOL_TIMEOUT_SECONDS."""
    try:
        seconds = float(utils.get_audio_duration(wav_file))
    except Exception:
        return float(LIP_TOOL_TIMEOUT_SECONDS)
    if seconds <= 0:            # length unknown (unreadable file): the full wait
        return float(LIP_TOOL_TIMEOUT_SECONDS)
    return float(min(LIP_TOOL_TIMEOUT_SECONDS, max(4.0, 2.0 + 0.5 * seconds)))


def describe_voice_files(wav_file: str, lip_file: str) -> str:
    """The wav's format and the lip file's size, for the log of a failed fuz."""
    import wave
    parts = []
    try:
        with wave.open(wav_file, "rb") as w:
            parts.append(f"wav {w.getnchannels()} ch, {w.getframerate()} Hz, {8 * w.getsampwidth()} bit, "
                         f"{w.getnframes() / max(1, w.getframerate()):.1f} s")
    except Exception as e:
        parts.append(f"wav unreadable ({type(e).__name__}: {e})" if os.path.exists(wav_file) else "wav missing")
    parts.append(f"lip {os.path.getsize(lip_file)} bytes" if os.path.exists(lip_file) else "lip missing")
    return ", ".join(parts)


def keep_failed_voice_files(wav_file: str, lip_file: str, said: str) -> None:
    """Copies of a line LipFuzer would not fuze, in %TEMP%/voicelines_failed (the voicelines
    folder is emptied at every start); the newest 20 are kept."""
    import datetime
    import tempfile
    try:
        root = Path(tempfile.gettempdir()) / "voicelines_failed"
        folder = root / datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        folder.mkdir(parents=True, exist_ok=True)
        for f in (wav_file, lip_file):
            if os.path.exists(f):
                shutil.copy2(f, folder / Path(f).name)
        (folder / "lipfuzer_output.txt").write_text(said or "(no output)", encoding="utf-8")
        for old in sorted(p for p in root.iterdir() if p.is_dir())[:-20]:
            shutil.rmtree(old, ignore_errors=True)
        logger.warning(f"LipFuzer still made no fuz - the line's files are kept in {folder}")
    except Exception as e:
        logger.warning(f"Could not keep the failed voice files: {e}")
