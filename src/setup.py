import logging
import os
from typing import Hashable
import src.color_formatter as cf
import src.utils as utils
import pandas as pd
import sys
from src.config.config_loader import ConfigLoader
from src.telemetry.telemetry import get_telemetry_manager
from src.actions.function_manager import FunctionManager


def config_problem_lines(problems: dict[str, list[str]]) -> list[str]:
    """One log line per fault, so "not all settings are set" says which setting and why."""
    return [f"  {identifier}: {text}" for identifier, faults in problems.items() for text in faults]


# logging.log: at each start, a file past LOG_MAX_BYTES becomes logging.log.1 (and .1 -> .2 ...),
# LOG_BACKUPS older files kept
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_BACKUPS = 2


def rotate_log(file_name: str) -> None:
    """Start a fresh log when the current one is past the cap. A file held open elsewhere cannot be
    renamed on Windows: then the log is simply appended to, as before."""
    try:
        if os.path.getsize(file_name) <= LOG_MAX_BYTES:
            return
    except OSError:
        return                      # no log yet
    try:
        for i in range(LOG_BACKUPS, 0, -1):
            older = f"{file_name}.{i - 1}" if i > 1 else file_name
            if os.path.exists(older):
                os.replace(older, f"{file_name}.{i}")
    except OSError:
        pass


class AlreadyRunning(Exception):
    """Another Mantella server has this one's port: this one must leave everything as it is."""


def port_in_use(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", int(port)))
        except OSError:
            return True
    return False


class MantellaSetup:
    def __init__(self):
        self.save_folder = ""
        self.config = None
        self.language_info = {}

    def initialise(self, config_file, logging_file, language_file, mantella_version) -> tuple[ConfigLoader, dict[Hashable, str]]:
        '''Initialize Mantella with configuration, logging, and language settings'''
        self._set_cwd_to_exe_dir()
        self.save_folder = self._data_folder()
        self.config = ConfigLoader(self.save_folder, config_file)    
        self._setup_logging(os.path.join(self.save_folder, logging_file), self.config.advanced_logs)
        # Before anything else: a second server found the port taken only at the very end, after it had
        # swapped the bar's songs and emptied the voice line folder of the server already running.
        if port_in_use(self.config.port):
            raise AlreadyRunning(self.config.port)
        
        FunctionManager.load_all_actions()
        from src import addons
        addons.server_started(self.save_folder)
        FunctionManager.log_actions_enabled(self.config.advanced_actions_enabled)
        self.config.actions = FunctionManager.get_legacy_actions(
            self.config.game.base_game.display_name,
            internal_only=not self.config.actions_enabled)

        logger = utils.get_logger()
        # a modlist's server sits beside the Mantella mod and under the list's own game copy: a new player's
        # folders are set from that before anything checks them
        from src import setup_checks
        for identifier in setup_checks.fill_in_folders(self.config):
            logger.info(f"setup: {identifier} set to the modlist's own: {setup_checks.value_of(self.config, identifier)}")
        if self.config.has_any_config_value_changed:
            self.config.update_config_loader_with_changed_config_values()
        logger.log(23, f'''The server is running in:
    {os.getcwd()}
Conversation histories, the settings and logging.log are in:
    {self.save_folder}''')
        logger.log(23, f'''Mantella currently running for {self.config.game.display_name}. Mantella mod files located in: 
    {self.config.mod_path_base}''')
        if not self.config.have_all_config_values_loaded_correctly:
            # a first start has none of these yet: the Setup page is where they are set, and the server is up
            # and serving it. It said "ERROR: Cannot start Mantella" here, on a server that had started.
            logger.warning(f"Setup is not finished. These are set on the Setup page "
                           f"(http://localhost:{self.config.port}/setup):")
            for line in config_problem_lines(self.config.config_problems):
                logger.warning(line)

        # clean up old instances of exe runtime files
        utils.cleanup_mei(self.config.remove_mei_folders)
        utils.cleanup_tmp(self.config.save_folder+'data\\tmp')
        utils.cleanup_tmp(os.getenv('TMP')+'\\voicelines') # cleanup temp voicelines

        self.language_info = self._get_language_info(language_file, self.config.language)
        self._setup_telemetry(self.config, mantella_version)

        return self.config, self.language_info

    def _set_cwd_to_exe_dir(self):
        '''Set the current working directory to the executable's directory if running as exe'''
        if getattr(sys, 'frozen', False): # if exe and not Python script
            # change the current working directory to the executable's directory
            os.chdir(os.path.dirname(sys.executable))

    def _data_folder(self) -> str:
        '''Where everything Mantella keeps is: Documents/My Games/Mantella. One folder for every playthrough -
        each save has its own world inside it - so no file names another one.'''
        return utils.get_my_games_directory()

    def _setup_logging(self, file_name, advanced_logs=False):
        '''Configure logging with custom levels and formatters'''
        logging_level = logging.DEBUG if advanced_logs else logging.INFO
        logger = utils.get_logger()
        logger.propagate = False
        logger.level = logging_level

        # create custom formatter
        formatter = cf.CustomFormatter()

        # add formatter to ch
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging_level)
        console_handler.setFormatter(formatter)

        # Create a formatter for file output
        file_formatter = logging.Formatter('%(asctime)s %(levelname)s: %(message)s')

        # Create a file handler and set the formatter. The file is capped by rotating it here, once per
        # start (it was appended to for good and reached hundreds of MB on a player's disk). Never
        # mid-session: on Windows the rename fails while anything else has the log open (a log
        # watcher, a report tool), and a rotating handler then loses every line after that.
        rotate_log(file_name)
        file_handler = logging.FileHandler(file_name, encoding='utf-8')
        file_handler.setLevel(logging_level)
        file_handler.setFormatter(file_formatter)

        # Add the handlers to the logger
        logger.addHandler(console_handler)
        logger.addHandler(file_handler)

        # custom levels
        logging.addLevelName(21, "INFO")
        logging.addLevelName(22, "INFO")
        logging.addLevelName(23, "INFO")
        logging.addLevelName(24, "Startup")

        logging.addLevelName(27, "STT")
        logging.addLevelName(28, "LLM")
        logging.addLevelName(29, "TTS")

        logging.addLevelName(41, "HTTP-in")
        logging.addLevelName(42, "HTTP-out")
        logging.addLevelName(43, "Queue")

    def _get_language_info(self, file_name, language) -> dict[Hashable, str]:
        language_df = pd.read_csv(file_name)
        try:
            language_info: dict[Hashable, str] = language_df.loc[language_df['alpha2']==language].to_dict('records')[0]
            return language_info
        except:
            logging.error(f"Could not load language '{language}'. Please choose a valid language on the Settings page\n")
            return {}

    def _setup_telemetry(self, config: ConfigLoader, version: str):
        telemetry_manager = get_telemetry_manager()
        enable_telemetry = getattr(config, 'enable_telemetry', False)
        telemetry_manager.initialize(
            config=config,
            version=version,
            enable_telemetry=enable_telemetry,
        )
