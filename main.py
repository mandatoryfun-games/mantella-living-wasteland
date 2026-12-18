import os
# Disable symlinks for Hugging Face Hub on Windows to avoid privilege issues
os.environ['HF_HUB_DISABLE_SYMLINKS'] = '1'

# Gradio phones home on startup from a background thread. Nothing here wants
# that - it is an outbound request the user did not ask for, it fails noisily
# when offline, and it must be set before gradio is imported anywhere.
os.environ.setdefault('GRADIO_ANALYTICS_ENABLED', 'False')

# MUST import onnxruntime before pandas to avoid DLL conflicts on Windows
import onnxruntime  # noqa: F401

from src.http.http_server import http_server
import traceback
from src.http.routes.routeable import routeable
from src.http.routes.mantella_route import mantella_route
from src.setup import AlreadyRunning, MantellaSetup
from src.ui.start_ui import StartUI
import src.utils as utils

def main():
    logger = utils.get_logger()     # before the try: a failed setup is reported through it
    try:
        mantella_version = '0.14 Preview 1 - The Living Wasteland 1.0.0'
        config, language_info = MantellaSetup().initialise(
            config_file='config.ini',
            logging_file='logging.log', 
            language_file='data/language_support.csv',
            mantella_version=mantella_version)

        logger.log(24, f'\nMantella v{mantella_version}')

        # The scripts the game will actually load must match this repo,
        # or the server speaks a protocol the game does not (user
        # 2026-09-25: "fail fast if it fails"). Fallout 4 only - the
        # papyrus/ folder here is the Fallout 4 build. MANTELLA_SKIP_SCRIPT_CHECK=1
        # runs an old bundle on purpose.
        # What stops the game being answered at this start. The pages are served all the same, and the
        # Setup page says what is wrong: a window that closed told a new player nothing.
        start_problems: list[str] = []
        from src.config.definitions.game_definitions import GameEnum
        if config.game in (GameEnum.FALLOUT4, GameEnum.FALLOUT4_VR):
            from check_installed_scripts import startup_check
            if not startup_check(config.mod_path_base, out=lambda line: logger.log(24, line)):
                start_problems.append("The game would load a Mantella script that does not match this "
                                      "server. In the mod manager the newest MantellaScripts mod must be "
                                      "lowest in the left pane.")

            # Spoken lines go to Mod Organizer's overwrite folder (src/voice_folders.py); the game sees only the
            # files there when it starts, so the voice slots are put there now, before it does.
            try:
                from src import voice_folders
                write = voice_folders.write_folder_for(config.mod_path)
                made = voice_folders.prepare_slots(config.mod_path, write)
                if made:
                    logger.info(f"Voice slots: {made} put in {write}; start the game after the server, or "
                                f"restart it once, for the game to see them")
            except Exception as e:
                logger.warning(f"Voice slots could not be put in Mod Organizer's overwrite folder: {e}")

            # Bar singers: with the server off the song folder cannot be switched, so a
            # shutdown puts Singing Settler's own songs back and a start puts the last
            # singer's song back in (src/bar_singers.py). Never in the way of starting.
            try:
                from src.bar_singers import startup as bar_singers_startup
                bar_singers_startup(config.mod_path, config.save_folder)
                # pack builds asked for on the Bar Singers page that the last closing cut short go on
                from src import singer_builds
                from src.singer_packs import default_root as singers_root
                singer_builds.builds_for(singers_root()).resume_unfinished()
            except Exception as e:
                logger.warning(f"Bar singers: start-up step skipped: {e}")

            # The modlist's settings files for Documents\My Games (FRIK, ROCK, ...): the ones a player
            # does not have yet are put in place; a player's own file is never replaced, only its settings
            # still at the mod's default (the game was started first) get the list's values.
            try:
                from pathlib import Path
                from src import my_games_files
                placed = my_games_files.place(Path(__file__).resolve().parent, Path(config.save_folder).parent)
                if placed:
                    logger.log(24, f"Settings files put in Documents\\My Games: {', '.join(placed)}")
                filled = my_games_files.fill_in(Path(__file__).resolve().parent, Path(config.save_folder).parent,
                                                Path(config.save_folder))
                if filled:
                    logger.log(24, f"The list's settings filled in where the mod's default stood: {', '.join(filled)}")
            except Exception as e:
                logger.warning(f"My Games settings files: start-up step skipped: {e}")

        # Models, their servers and request settings: data/model_table.json, the one place they are
        # set, checked against schemas/model_table.schema.json - a table that is missing or fails the
        # check stops the start with what is wrong, like the script check.
        from src import model_table
        model_table.use_folder(config.save_folder)      # stored with the settings, edited on the Models page
        from src import spoken_phrases
        spoken_phrases.use_folder(config.save_folder)   # the player's own wordings for the spoken commands
        from src import settler_voices
        settler_voices.use_folder(config.save_folder)   # the voices the player switched off for new settlers
        from src import voice_library
        from src.tts import omnivoice as voice_engine
        voice_library.use_folder(config.save_folder)    # the voices the player uploaded
        voice_engine.add_sample_dir(voice_library.clips_folder())
        from src import game_voices
        game_voices.use_folder(config.save_folder)      # the voices built from the player's own game
        model_table.ensure_exists()
        model_table.apply_to_config(config)
        table_problems = model_table.check()
        if table_problems:
            start_problems.append(f"The model table has entries the server cannot use: {'; '.join(table_problems[:3])}")
        else:
            logger.log(24, f"Model table checked: {model_table.where()}")
        # OpenRouter's model list gives each model's context length (the prompt size Mantella keeps
        # to) and whether it takes images. The settings page's model dropdown used to fetch it; with
        # models set in the table there is no dropdown, so it is fetched here, before any client exists.
        # Without a key (a first start) it is fetched when one is saved on the Setup page: asked for here it
        # sounded the error tone and said "No secret key found" before the player had seen that page.
        from src import setup_checks
        if (not start_problems and model_table.uses_service("openrouter")
                and setup_checks.key_present(settings_folder=config.save_folder)):
            from src.llm.client_base import ClientBase
            ClientBase.get_model_list("OpenRouter", "GPT_SECRET_KEY.txt")
            logger.log(23, f"OpenRouter model list: {len(ClientBase.api_token_limits)} context lengths known")

        mantella_http_server = http_server()

        should_debug_http = config.show_http_debug_messages
        if start_problems:
            # pages only: the game is not answered by a server that would answer it wrongly
            for line in start_problems:
                logger.error(line)
            logger.error("Mantella is NOT answering the game. The Setup page says what to fix; then start again.")
            mantella_http_server.start(int(config.port), [StartUI(config, start_problems)], False, should_debug_http)
            return 1
        conversation = mantella_route(
            config=config, 
            stt_secret_key_file='STT_SECRET_KEY.txt', 
            image_secret_key_file='IMAGE_SECRET_KEY.txt', 
            function_llm_secret_key_file='FUNCTION_GPT_SECRET_KEY.txt',
            secret_key_file='GPT_SECRET_KEY.txt', 
            language_info=language_info, 
            show_debug_messages=should_debug_http
        )
        ui = StartUI(config)
        routes: list[routeable] = [conversation, ui]
        
        mantella_http_server.start(int(config.port), routes, config.play_startup_sound, should_debug_http)

    except AlreadyRunning as e:
        logger.warning(f"Mantella is already running: port {e} is in use. This window can be closed - the server "
                       "already open goes on answering the game. To start again, close that one first.")
        try:
            input("Press Enter to close this window.")
        except EOFError:
            pass
        return 1
    except Exception as e:
        logger.error("".join(traceback.format_exception(e)))
        input("Press Enter to exit.")

if __name__ == '__main__':
    main()
