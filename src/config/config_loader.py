import configparser
import os
import sys
from src import voice_folders
from src.config.definitions.llm_definitions import NarrationHandlingEnum, NarrationIndicatorsEnum
from src.config.definitions.game_definitions import GameEnum
from src.config.definitions.tts_definitions import TTSEnum
from src.conversation.action import Action
from src.config.config_values import ConfigValues
from src.config.mantella_config_value_definitions_new import MantellaConfigValueDefinitionsNew
from src.config.config_json_writer import ConfigJsonWriter
from src.config import settings_store
import src.utils as utils
from pathlib import Path
import json
logger = utils.get_logger()


def default_lip_folders(lipgen: str, facefx: str, game_path: str | None, mod_path: str | None) -> tuple[str, str]:
    """The lip tools' folders. Blank means the usual places, so a new install speaks with nothing set: the Creation
    Kit's LipGen in the game's folder or the flat game's beside it, and the FaceFX tools the Mantella mod ships."""
    if not lipgen and game_path:
        game = Path(game_path)
        for folder in (game / "Tools" / "LipGen", game.parent / "Fallout 4" / "Tools" / "LipGen"):
            if folder.is_dir():
                lipgen = str(folder)
                break
    if not facefx and mod_path:
        folder = Path(mod_path) / "Sound" / "Voice" / "Processing"
        if folder.is_dir():
            facefx = str(folder)
    return lipgen, facefx


class ConfigLoader:
    def __init__(self, mygame_folder_path: str, file_name='config.ini', game_override: GameEnum | None = None,
                 read_only: bool = False):
        """Settings live in settings.db in this folder (src/config/settings_store.py). A config.ini found
        there when nothing is stored yet is read in once and set aside. read_only: nothing in the folder is
        made, changed or renamed - for a look at another install's settings."""
        self.__read_only = read_only
        self.is_run_integrated = "--integrated" in sys.argv
        self.save_folder = mygame_folder_path
        self.__has_any_value_changed: bool = False        
        self.__is_initial_load: bool = True
        self.__file_name = os.path.join(mygame_folder_path, file_name)
        self.__game_override = game_override
        
        # Actions will be loaded in setup.py
        self.actions = []
        
        self.__definitions: ConfigValues = MantellaConfigValueDefinitionsNew.get_config_values(self.is_run_integrated, self.__on_config_value_change)
        stored = settings_store.read_all(mygame_folder_path)
        if stored is not None:
            for each_key, each_value in stored.items():
                self.__parse(each_key, each_value, "the stored settings")
        elif os.path.exists(self.__file_name):
            # an install from before the settings pages: its config.ini is read in once
            self.__read_in_config_ini()
            if not read_only:
                self.__write_config_state(self.__definitions)
                self.__retire_config_ini()
        elif not read_only:
            logger.log(24, "No settings stored yet: a first start. The defaults are stored.")
            self.__write_config_state(self.__definitions)

        self.__is_initial_load = False
        self.__update_config_values_from_current_state()
        self.__has_any_value_changed = False
    
    @property
    def have_all_config_values_loaded_correctly(self) -> bool:
        return self.__definitions.have_all_loaded_values_succeded

    @property
    def config_problems(self) -> dict[str, list[str]]:
        """Why have_all_config_values_loaded_correctly is False: each setting's faults."""
        return self.__definitions.constraint_violations

    @property
    def has_any_config_value_changed(self) -> bool:
        return self.__has_any_value_changed
    
    @property
    def definitions(self) -> ConfigValues:
        return self.__definitions
    
    def update_config_loader_with_changed_config_values(self):
        self.__update_config_values_from_current_state()
        self.__has_any_value_changed = False
    
    def __on_config_value_change(self):
        self.__has_any_value_changed = True
        if not self.__is_initial_load:
            self.__write_config_state(self.__definitions)
    
    def __parse(self, key: str, text: str, source: str) -> None:
        try:
            self.__definitions.get_config_value_definition(key).parse(text)
        except Exception:
            # a setting this version does not have: left where it is, not loaded
            logger.warning(f"'{key}' in {source} is not a setting of this version. It is not loaded.")

    def __read_in_config_ini(self) -> None:
        # no interpolation: a "%" in a value ("50% of the time" in a prompt) is text
        config = configparser.ConfigParser(interpolation=None)
        try:
            config.read(self.__file_name, encoding='utf-8')
        except Exception as e:
            logger.error(f"config.ini could not be read ({e!r}): the settings start from their defaults.")
            return
        # Models, servers and request settings are not set here: data/model_table.json alone.
        for section_name in config.sections():
            for (each_key, each_value) in config.items(section_name):
                self.__parse(each_key, each_value, "config.ini")

    def __retire_config_ini(self) -> None:
        """The file the settings were read in from is kept under another name: nothing reads it again."""
        if settings_store.read_all(self.save_folder) is None:
            return                  # nothing was stored: the file stays the settings
        retired = self.__file_name + settings_store.RETIRED_SUFFIX
        try:
            if os.path.exists(retired):
                os.replace(retired, retired + ".older")
            os.replace(self.__file_name, retired)
            logger.log(24, f"Settings read in from config.ini and stored. The file is kept as {os.path.basename(retired)}; "
                           "settings are changed on the Mantella pages from now on.")
        except OSError as e:
            logger.warning(f"config.ini was read in but could not be set aside ({e}). It is not read again.")

    def __write_config_state(self, definitions: ConfigValues, create_back_up_configini: bool = False):
        if self.__read_only:
            return
        try:
            settings_store.write_all(self.save_folder, {k: v.value for k, v in definitions.all_values.items()})
        except Exception as e:
            utils.play_error_sound()
            logger.error(f"The settings could not be stored in {self.save_folder}: {repr(e)}")

    def __update_config_values_from_current_state(self):
        self.__definitions.clear_constraint_violations()
        try:
            # if the exe is being run by another process, replace config.ini paths with relative paths
            if "--integrated" in sys.argv:
                # Plugins/MantellaSoftware folder
                exe_folder = Path(utils.resolve_path())
                # Working backwards from MantellaSoftware (where the .exe runs) -> Plugins -> F4SE/SKSE -> Data (mod folder) -> Game
                self.game_path = str(exe_folder.parent.parent.parent.parent)
                # Working backwards from MantellaSoftware (where the .exe runs) -> Plugins -> F4SE/SKSE -> Data (mod folder)
                self.mod_path = str(exe_folder.parent.parent.parent)

                self.lipgen_path = self.game_path+"\\Tools\\LipGen\\"
                self.facefx_path = self.mod_path+"\\Sound\\Voice\\Processing\\"
                self.moonshine_folder = str(Path(utils.resolve_path()))

                game_parent_folder_name = os.path.basename(self.game_path).lower()
                if 'vr' in game_parent_folder_name:
                    if 'fallout' in game_parent_folder_name:
                        self.game = GameEnum.FALLOUT4_VR
                        # Fallout 4 VR uses the same creation kit as Fallout 4, so the lip gen folder needs to be set to the Fallout 4 folder
                        # Note that this path assumes that both Fallout 4 versions are installed in the same directory
                        # Working backwards from MantellaSoftware (where the .exe runs) -> Plugins -> F4SE -> Data -> Fallout 4 VR -> common (Steam folder for all games)
                        if not os.path.exists(self.lipgen_path):
                            self.lipgen_path = str(exe_folder.parent.parent.parent.parent.parent)+"\\Fallout 4"+"\\Tools\\LipGen\\"
                            if not os.path.exists(self.lipgen_path):
                                self.lipgen_path = ''
                    elif 'skyrim' in game_parent_folder_name:
                        self.game = GameEnum.SKYRIM_VR
                        # Skyrim VR uses the same creation kit as Skyrim Special Edition, so the lip gen folder needs to be set to the Skyrim Special Edition folder
                        # Note that this path assumes that both Skyrim versions are installed in the same directory
                        # Working backwards from MantellaSoftware (where the .exe runs) -> Plugins -> SKSE -> Data -> Skyrim VR -> common (Steam folder for all games)
                        if not os.path.exists(self.lipgen_path):
                            self.lipgen_path = str(exe_folder.parent.parent.parent.parent.parent)+"\\Skyrim Special Edition"+"\\Tools\\LipGen\\"
                            if not os.path.exists(self.lipgen_path):
                                self.lipgen_path = ''
                else:
                    if 'fallout' in game_parent_folder_name:
                        self.game = GameEnum.FALLOUT4
                    elif 'skyrim' in game_parent_folder_name:
                        self.game = GameEnum.SKYRIM
                    else: # default to Skyrim
                        self.game = GameEnum.SKYRIM

            else:
                # Allow chosen game to be overriden for testing purposes
                if self.__game_override:
                    self.game = self.__game_override
                else:
                    self.game: GameEnum = self.__definitions.get_enum_value("game", GameEnum)
                
                if self.game == GameEnum.FALLOUT4:
                    self.game_path: str = self.__definitions.get_string_value("fallout4_folder")
                    self.mod_path: str = self.__definitions.get_string_value("fallout4_mod_folder")
                elif self.game == GameEnum.FALLOUT4_VR:
                    self.game_path: str = self.__definitions.get_string_value("fallout4vr_folder")
                    self.mod_path: str = self.__definitions.get_string_value("fallout4vr_mod_folder")
                elif self.game == GameEnum.SKYRIM_VR:
                    self.game_path = None
                    self.mod_path: str = self.__definitions.get_string_value("skyrimvr_mod_folder")
                #if the game is not recognized Mantella will assume it's Skyrim since that's the most frequent one.
                else:
                    self.game = GameEnum.SKYRIM
                    self.game_path = None
                    self.mod_path: str = self.__definitions.get_string_value("skyrim_mod_folder")

                # a server inside a list's own mods folder works with that list's Mantella mod and its Stock Game,
                # whatever the shared settings name (src/voice_folders.py)
                if self.game in (GameEnum.FALLOUT4, GameEnum.FALLOUT4_VR):
                    listed = voice_folders.list_mantella_mod()
                    if listed:
                        utils.get_logger().info(f"Mantella mod: {listed} (this server's own list)")
                        self.mod_path = listed
                if self.game == GameEnum.FALLOUT4_VR:
                    listed_game = voice_folders.list_game_folder()
                    if listed_game:
                        utils.get_logger().info(f"Game folder: {listed_game} (this server's own list)")
                        self.game_path = listed_game

                self.lipgen_path = self.__definitions.get_string_value("lipgen_folder")
                self.facefx_path = self.__definitions.get_string_value("facefx_folder")
                self.lipgen_path, self.facefx_path = default_lip_folders(self.lipgen_path, self.facefx_path,
                                                                         self.game_path, self.mod_path)

            self.mod_path_base = self.mod_path
            self.mod_path += "\\Sound\\Voice\\Mantella.esp"

            self.language = self.__definitions.get_string_value("language")
            self.end_conversation_keyword = self.__definitions.get_string_value("end_conversation_keyword")
            self.goodbye_npc_response = self.__definitions.get_string_value("goodbye_npc_response")
            self.collecting_thoughts_npc_response = self.__definitions.get_string_value("collecting_thoughts_npc_response")

            #TTS
            self.tts_service: TTSEnum = self.__definitions.get_enum_value("tts_service", TTSEnum)
            self.xtts_url = self.__definitions.get_string_value("xtts_url").rstrip('/')
            self.chatterbox_url = self.__definitions.get_string_value("chatterbox_url").rstrip('/')
            self.omnivoice_url = utils.this_pc_by_number(self.__definitions.get_string_value("omnivoice_url").rstrip('/'))
            self.higgs_url = self.__definitions.get_string_value("higgs_url").rstrip('/')

            # Do not check if a given path exists unless the TTS service is actually selected
            validate_xtts_path = False
            if self.tts_service == TTSEnum.XTTS:
                if 'http://127.0.0.1:8020' in self.xtts_url: # Only validate the XTTS folder if running locally
                   validate_xtts_path = True

            self.xtts_server_path = self.__definitions.get_string_value("xtts_server_folder", validate_xtts_path)

            self.lip_generation = self.__definitions.get_string_value("lip_generation").strip().lower()
            self.fast_response_mode = self.__definitions.get_bool_value("fast_response_mode")
            self.fast_response_mode_volume = self.__definitions.get_int_value("fast_response_mode_volume")

            #Added from xTTS implementation
            self.xtts_default_model = self.__definitions.get_string_value("xtts_default_model")
            self.xtts_deepspeed = self.__definitions.get_bool_value("xtts_deepspeed")
            self.xtts_lowvram = self.__definitions.get_bool_value("xtts_lowvram")
            self.xtts_device = self.__definitions.get_string_value("xtts_device")
            self.number_words_tts = self.__definitions.get_int_value("number_words_tts")
            self.xtts_data = self.__definitions.get_string_value("xtts_data")
            self.xtts_accent = self.__definitions.get_bool_value("xtts_accent")

            self.tts_print = self.__definitions.get_bool_value("tts_print")

            #STT
            self.stt_service = self.__definitions.get_string_value("stt_service").lower()
            self.moonshine_model = self.__definitions.get_string_value("moonshine_model_size")
            if not hasattr(self, 'moonshine_folder'):
                try:
                    self.moonshine_folder = str(Path(self.__definitions.get_string_value("moonshine_folder")).parent) # go up one folder since moonshine/ is in the model name
                except:
                    self.moonshine_folder = ''
            self.whisper_model = self.__definitions.get_string_value("whisper_model_size")
            self.whisper_process_device = self.__definitions.get_string_value("process_device")
            self.stt_language = self.__definitions.get_string_value("stt_language")
            if (self.stt_language == 'default'):
                self.stt_language = self.language
            self.stt_translate = self.__definitions.get_bool_value("stt_translate")
            self.audio_threshold = self.__definitions.get_float_value("audio_threshold")
            self.proactive_mic_mode = self.__definitions.get_bool_value("proactive_mic_mode")
            self.min_refresh_secs = self.__definitions.get_float_value("min_refresh_secs")
            self.play_cough_sound = self.__definitions.get_bool_value("play_cough_sound")
            self.allow_interruption = self.__definitions.get_bool_value("allow_interruption")
            self.interruption_delay = self.__definitions.get_float_value("interruption_delay")
            self.save_mic_input = self.__definitions.get_bool_value("save_mic_input")
            self.pause_threshold = self.__definitions.get_float_value("pause_threshold")
            self.listen_timeout = self.__definitions.get_int_value("listen_timeout")
            self.external_whisper_service = self.__definitions.get_bool_value("external_whisper_service")
            self.whisper_url = self.__definitions.get_string_value("whisper_url")
            self.silence_auto_response_enabled = self.__definitions.get_bool_value("silence_auto_response_enabled")
            self.silence_auto_response_timeout = self.__definitions.get_float_value("silence_auto_response_timeout")
            self.silence_beat_timeout = self.__definitions.get_float_value("silence_beat_timeout")
            self.silence_auto_response_jitter = self.__definitions.get_float_value("silence_auto_response_jitter")
            self.silence_auto_response_max_count = self.__definitions.get_int_value("silence_auto_response_max_count")
            self.silence_auto_response_message = self.__definitions.get_string_value("silence_auto_response_message")

            #LLM
            self.max_response_sentences_single = self.__definitions.get_int_value("max_response_sentences_single")
            self.max_response_sentences_multi = self.__definitions.get_int_value("max_response_sentences_multi")
            self.wait_time_buffer = self.__definitions.get_float_value("wait_time_buffer")
            # Models, servers, token limits and request settings (llm, llm_api, llm_params, the
            # summary / recall models, vision and tool calling): set from
            # data/model_table.json at the end of this method - see src/model_table.apply_to_config.

            # self.stop_llm_generation_on_assist_keyword: bool = self.__definitions.get_bool_value("stop_llm_generation_on_assist_keyword")
            
            self.narration_handling: NarrationHandlingEnum = self.__definitions.get_enum_value("narration_handling", NarrationHandlingEnum)
            self.narrator_voice = self.__definitions.get_string_value("narrator_voice")
            self.narration_start_indicators = self.__definitions.get_string_list_value("narration_start_indicators")
            self.narration_end_indicators = self.__definitions.get_string_list_value("narration_end_indicators")
            self.speech_start_indicators = self.__definitions.get_string_list_value("speech_start_indicators")
            self.speech_end_indicators = self.__definitions.get_string_list_value("speech_end_indicators")
            self.narration_indicators: NarrationIndicatorsEnum = self.__definitions.get_enum_value("narration_indicators", NarrationIndicatorsEnum)
            
            #Folder settings
            self.remove_mei_folders = self.__definitions.get_bool_value("remove_mei_folders")

            #UI
            self.auto_launch_ui = self.__definitions.get_bool_value("auto_launch_ui")

            self.play_startup_sound = self.__definitions.get_bool_value("play_startup_sound")

            #Conversation
            self.automatic_greeting = self.__definitions.get_bool_value("automatic_greeting")
            self.capture_vanilla_dialogue = self.__definitions.get_bool_value("capture_vanilla_dialogue")
            self.capture_vanilla_dialogue_dry_run = self.__definitions.get_bool_value("capture_vanilla_dialogue_dry_run")
            self.max_count_events = self.__definitions.get_int_value("max_count_events")
            self.events_refresh_time = self.__definitions.get_int_value("events_refresh_time")
            self.radio_checkin_days = self.__definitions.get_float_value("radio_checkin_days")
            self.radio_calls_per_day = self.__definitions.get_int_value("radio_calls_per_day")
            self.hourly_time = self.__definitions.get_bool_value("hourly_time")
            self.player_character_description: str = self.__definitions.get_string_value("player_character_description")
            self.voice_player_input: bool = self.__definitions.get_bool_value("voice_player_input")
            self.player_voice_model: str = self.__definitions.get_string_value("player_voice_model")

            #HTTP
            self.port = self.__definitions.get_int_value("port")
            self.show_http_debug_messages: bool = self.__definitions.get_bool_value("show_http_debug_messages")

            self.advanced_logs = self.__definitions.get_bool_value("advanced_logs")

            self.save_audio_data_to_character_folder = self.__definitions.get_bool_value("save_audio_data_to_character_folder")

            # Game-specific prompts
            if self.game.base_game == GameEnum.FALLOUT4:
                self.prompt = self.__definitions.get_string_value("fallout4_prompt")
                self.multi_npc_prompt = self.__definitions.get_string_value("fallout4_multi_npc_prompt")
                self.radiant_prompt = self.__definitions.get_string_value("fallout4_radiant_prompt")
                self.stt_prompt = self.__definitions.get_string_value("stt_prompt_fallout4")
            else:
                self.prompt = self.__definitions.get_string_value("skyrim_prompt")
                self.multi_npc_prompt = self.__definitions.get_string_value("skyrim_multi_npc_prompt")
                self.radiant_prompt = self.__definitions.get_string_value("skyrim_radiant_prompt")
                self.stt_prompt = self.__definitions.get_string_value("stt_prompt_skyrim")

            self.radiant_start_prompt = self.__definitions.get_string_value("radiant_start_prompt")
            self.radiant_continue_prompt = self.__definitions.get_string_value("radiant_continue_prompt")
            self.radiant_end_prompt = self.__definitions.get_string_value("radiant_end_prompt")
            self.radiant_max_turns = self.__definitions.get_int_value("radiant_max_turns")
            self.quest_trigger_phrase = self.__definitions.get_string_value("quest_trigger_phrase")
            from src import addons
            for value in addons.config_values():     # an add-on pack's own settings, by their names
                setattr(self, value.identifier, self.__definitions.get_string_value(value.identifier))
            self.memory_prompt = self.__definitions.get_string_value("memory_prompt")
            self.memory_prompt_datetime_prefix = self.__definitions.get_bool_value("memory_prompt_datetime_prefix")
            self.resummarize_prompt = self.__definitions.get_string_value("resummarize_prompt")
            self.diary_prompt = self.__definitions.get_string_value("diary_prompt")
            self.diary_interval_days = self.__definitions.get_int_value("diary_interval_days")
            self.diary_min_summaries = self.__definitions.get_int_value("diary_min_summaries")
            self.arc_prompt = self.__definitions.get_string_value("arc_prompt")
            self.arc_interval_days = self.__definitions.get_int_value("arc_interval_days")
            self.arc_min_diaries = self.__definitions.get_int_value("arc_min_diaries")
            self.memory_graph = self.__definitions.get_string_value("memory_graph")
            self.rumor_prompt = self.__definitions.get_string_value("rumor_prompt")
            self.vision_prompt = self.__definitions.get_string_value("vision_prompt")
            self.function_llm_prompt = self.__definitions.get_string_value("function_llm_prompt")

            # Vision
            self.vision_enabled = self.__definitions.get_bool_value('vision_enabled')
            self.low_resolution_mode = self.__definitions.get_bool_value("low_resolution_mode")
            self.save_screenshot = self.__definitions.get_bool_value('save_screenshot')
            self.image_quality = self.__definitions.get_int_value("image_quality")
            self.resize_method = self.__definitions.get_string_value("resize_method")
            self.capture_offset = json.loads(self.__definitions.get_string_value("capture_offset"))
            self.use_game_screenshots = self.__definitions.get_bool_value("use_game_screenshots")

            # Telemetry
            self.enable_telemetry = self.__definitions.get_bool_value("enable_telemetry")
            self.telemetry_otlp_endpoint = self.__definitions.get_string_value("telemetry_otlp_endpoint")
            self.telemetry_protocol = self.__definitions.get_string_value("telemetry_protocol")
            
            # Actions
            self.actions_enabled = self.__definitions.get_bool_value("actions_enabled")
            self.advanced_actions_enabled = self.__definitions.get_bool_value("advanced_actions_enabled")

            from src import model_table
            model_table.apply_to_config(self)
        except Exception as e:
            utils.play_error_sound()
            logger.error('A setting is missing or not valid: check the Setup and Settings pages.')
            raise e