from abc import ABC, abstractmethod
import json
import os
from pathlib import Path
from typing import Any, TYPE_CHECKING
import yaml
import pandas as pd
from src.conversation.conversation_log import conversation_log
if TYPE_CHECKING:
    from src.conversation.context import Context
from src.config.config_loader import ConfigLoader
from src.llm.sentence import Sentence
from src.games.external_character_info import external_character_info
import src.utils as utils
import sounddevice as sd
import soundfile as sf
import threading
import time
import wave
import shutil

logger = utils.get_logger()

# Handle to the most recently constructed game instance so UI components
# (e.g. the diary dashboard) can read/edit live character data.
_active_game: "Gameable | None" = None


def get_active_game() -> "Gameable | None":
    return _active_game


class _PlaybackStream:
    """Stands in for the global output stream while a line is playing.

    sd.play() has no object to register, so this represents it: asked to
    make way for a backend restart it stops playback, which releases the
    sd.wait() the playing thread is sitting in. The line is lost, which is
    the right outcome - it was already being played through a backend that
    is about to be torn down.
    """

    def close_for_restart(self) -> None:
        try:
            sd.stop()
        except Exception:
            pass

    def reopen_after_restart(self) -> None:
        # Nothing to reopen: the line is gone and the next one opens its own.
        pass


class Gameable(ABC):
    """Abstract class for different implementations of games to support. 
    Make a subclass for every game that Mantella is supposed to support and implement this interface
    Anything that is specific to a certain game should end up in one of these subclasses.
    If there are new areas where a game specific handling is required, add new methods to this and implement them in all of the subclasses

    Args:
        ABC (_type_): _description_
    """

    # One in-ear line at a time - see play_audio_blocking.
    # Not the audio coordinator's shared RLock: sharing it serialised
    # playback, mic and restarts together, but sd.wait() can wedge and
    # never return - a documented, previously SURVIVABLE fault that only
    # silenced playback - and holding the shared lock through it deadlocked
    # the whole pipeline: mic could not open, no sentence could play, every
    # turn timed out. A private
    # lock restores last-known-good: a wedged line degrades playback only.
    # The rare restart-vs-play native race returns with it - accepted,
    # until a fix can be tested safely.
    _audio_lock = threading.Lock()
    MANTELLA_VOICE_FOLDER = "MantellaVoice00"

    @utils.time_it
    def __init__(self, config: ConfigLoader, path_to_character_df: str, mantella_game_folder_path: str):
        try:
            self.__character_df: pd.DataFrame = self.__get_character_df(path_to_character_df)
        except:
            logger.error(f'Unable to read / open {path_to_character_df}. If you have recently edited this file, please try reverting to a previous version. This error is normally due to using special characters, or saving the CSV in an incompatible format.')
            input("Press Enter to exit.")
        
        self._is_vr: bool = config.game.is_vr
        #Apply character overrides
        mod_overrides_folder = os.path.join(*[config.mod_path_base, self.extender_name, "Plugins","MantellaSoftware","data",f"{mantella_game_folder_path}","character_overrides"])
        self.__apply_character_overrides(mod_overrides_folder, self.__character_df.columns.values.tolist())
        # The player's own changes: stored with the settings and edited on the Characters page. Files written
        # by hand before that page are read in once, and their folder set aside.
        from src import character_store
        self.__shipped_df: pd.DataFrame = self.__character_df.copy()     # as they ship, before any change of the player's
        self.__changes_from = (config.save_folder, mantella_game_folder_path)
        personal_overrides_folder = os.path.join(config.save_folder, f"data/{mantella_game_folder_path}/character_overrides")
        character_store.read_in_folder(config.save_folder, mantella_game_folder_path, personal_overrides_folder,
                                       known_fields=set(self.__character_df.columns.values.tolist()))
        self._use_character_changes(None)

        self.__conversation_folder_path = os.path.join(config.save_folder, "data", mantella_game_folder_path, "conversations")
        conversation_log.game_path = self.__conversation_folder_path

        from src.conversation.conversation_db import ConversationDB
        db_path = os.path.join(self.__conversation_folder_path, "conversations.db")
        self.__conversation_db = ConversationDB(db_path)

        global _active_game
        _active_game = self

    @property
    def character_df(self) -> pd.DataFrame:
        return self.__character_df

    def __character_name_matcher(self, character_name: str) -> pd.Series:
        return self.__character_df['name'].astype(str).str.strip().str.lower() == character_name.strip().lower()

    @utils.time_it
    def get_character_bio(self, character_name: str) -> str | None:
        """Return the background text that would be sent to the LLM for this
        character (wiki override if set, else bio). None if not found."""
        matches = self.__character_df.loc[self.__character_name_matcher(character_name)]
        if matches.shape[0] == 0:
            return None
        row = matches.iloc[0]
        wiki = row.get('wiki', '')
        if not pd.isna(wiki) and str(wiki).strip():
            return str(wiki)
        bio = row.get('bio', '')
        return '' if pd.isna(bio) else str(bio)

    @utils.time_it
    def update_character_bio(self, character_name: str, new_bio: str) -> bool:
        """Update the live character background; takes effect from the next
        conversation start. Returns False if the character is not found."""
        matcher = self.__character_name_matcher(character_name)
        if not matcher.any():
            return False
        self.__character_df.loc[matcher, 'bio'] = new_bio
        # A non-empty wiki takes priority over bio in the prompt, so keep it in
        # sync with the edited text to make the edit stick.
        wiki_set = self.__character_df['wiki'].fillna('').astype(str).str.strip() != ''
        self.__character_df.loc[matcher & wiki_set, 'wiki'] = new_bio
        return True
    
    @property
    def characters_world(self) -> str:
        """The playthrough whose changed characters are in the live table."""
        return self.__characters_world

    def _use_character_changes(self, world: str | None) -> None:
        """The live table: every character as they ship, with the player's own changes in this playthrough (None:
        the one played last, until the game has said which is loaded)."""
        from src import character_store, worlds
        save_folder, game_folder = self.__changes_from
        world = worlds.clean(world or "") or worlds.current(save_folder)
        changes = character_store.load(save_folder, game_folder, world)
        self.__character_df = self.__shipped_df.copy()
        for content in changes:
            try:
                self.apply_character_change(content)
            except Exception as e:
                logger.warning(f"The stored change to '{content.get('name')}' could not be applied: {e}")
        self.__characters_world = world
        logger.log(23, f"Characters of playthrough {world}: {len(changes)} changed by the player")

    def use_characters_of(self, world: str | None) -> None:
        """This playthrough is loaded: its own changed characters, and nobody else's."""
        from src import worlds
        if worlds.clean(world or "") not in ("", self.__characters_world):
            self._use_character_changes(world)

    def character_changes_stored(self, world: str) -> None:
        """Changes were saved or undone on a page: used from the next conversation, when this is the playthrough
        loaded."""
        if world == self.__characters_world:
            self._use_character_changes(world)

    def apply_character_change(self, content: dict) -> None:
        """One of the player's own changes, into the live table: used from the next conversation start."""
        self.__apply_single_override(content, self.__character_df.columns.values.tolist(), "stored")
        # a background written by the player goes before a longer text a mod gave the character
        if content.get("bio") and content.get("name") and not content.get("base_id") and not content.get("wiki"):
            self.update_character_bio(str(content["name"]), str(content["bio"]))

    def character_names(self) -> list[str]:
        """Every named character's name, for a page to offer while typing."""
        names = self.__character_df["name"].dropna().astype(str).str.strip()
        return sorted({n for n in names if n})

    @property
    def is_vr(self) -> bool:
        return self._is_vr
    
    @property
    @abstractmethod
    def game_name_in_filepath(self) -> str:
        """ Return the appropriate game name """
        pass
    
    @property
    @abstractmethod
    def extender_name(self) -> str:
        """ Return name of the appropriate script extender (SKSE/F4SE) """
        pass

    @abstractmethod
    def modify_sentence_text_for_game(self, text:str) -> str:
        """Modifies the text of a sentence before it is sent to the game."""
        pass

    @property
    def conversation_folder_path(self) -> str:
        return self.__conversation_folder_path

    @property
    def conversation_db(self):
        return self.__conversation_db
    
    @property
    @abstractmethod
    def image_path(self) -> str:
        """ Return the path to the image file created by in-game screenshots"""
        pass
    
    @utils.time_it
    def __get_character_df(self, file_name: str) -> pd.DataFrame:
        encoding = utils.get_file_encoding(file_name)
        character_df = pd.read_csv(file_name, engine='python', encoding=encoding)
        character_df['wiki'] = ""
        return character_df
    
    @abstractmethod
    def load_external_character_info(self, base_id: str, name: str, race: str, gender: int, actor_voice_model_name: str, ref_id: str = "")-> external_character_info:
        """This loads extra information about a character that can not be gained from the game. i.e. bios or voice_model_names for TTS

        Args:
            id (str): the id of the character to get the extra information from
            name (str): the name of the character to get the extra information from
            race (str): the race of the character to get the extra information from
            gender (int): the gender of the character to get the extra information from
            actor_voice_model_name (str): the ingame voice model name of the character to get the extra information from

        Returns:
            external_character_info: the missing information
        """
        pass    

    @abstractmethod
    def prepare_sentence_for_game(self, queue_output: Sentence, context_of_conversation: 'Context', config: ConfigLoader, topicID: int, isFirstLine: bool):
        """Does what ever is needed to play a sentence ingame

        Args:
            queue_output (sentence): the sentence to play
            context_of_conversation (context): the context of the conversation
            config (ConfigLoader): the current config
            topicID (int): the Mantella dialogue line to write to
            isFirstLine (bool): whether this is the first voiceline of a given response
        """
        pass

    def get_corrected_topic_id(self, requested_topic_id: int) -> int:
        """Returns the topicID to use, forcing alternation if needed. Override in subclasses."""
        return requested_topic_id

    @abstractmethod
    def is_sentence_allowed(self, text: str, count_sentence_in_text: int) -> bool:
        """Checks a sentence generated by the LLM for game specific stuff

        Args:
            text (str): the sentence text to check
            count_sentence_in_text (int): count of sentence in text

        Returns:
            bool: True if sentence is allowed, False otherwise
        """
        pass

    @abstractmethod
    def load_unnamed_npc(self, name: str, actor_race: str, actor_sex: int, ingame_voice_model:str) -> dict[str, Any]:
        """Loads a generic NPC if the NPC is not found in the CSV file

         Args:
            name (str): the name of the character
            race (str): the race of the character
            gender (int): the gender of the character
            ingame_voice_model (str): the ingame voice model name of the character

        Returns:
            dict[str, Any]: A dictionary containing NPC info (name, bio, voice_model, advanced_voice_model, voice_folder)
        """
        pass

    @abstractmethod
    def get_weather_description(self, weather_attributes: dict[str, Any]) -> str:
        """Returns a description of the current weather that can be used in the prompts

        Args:
            weather_attributes (dict[str, Any]): The json of weather attributes as transferred by the respective game

        Returns:
            str: A prose description of the weather for the LLM
        """
        pass

    @abstractmethod
    def find_best_voice_model(self, actor_race: str, actor_sex: int, ingame_voice_model: str, library_search:bool = True) -> str:
        """Returns the voice model which most closely matches the NPC

        Args:
            actor_race (str): The race of the NPC
            actor_sex (int): The sex of the NPC
            ingame_voice_model (str): The in-game voice model provided for the NPC

        Returns:
            str: The voice model which most closely matches the NPC
        """
        pass

    def resolve_npc_refid_by_name(self, name: str) -> str | None:
        """Resolve an NPC name to their ref_id
        
        Only returns a result if exactly one NPC with that name exists in the character CSV
        This prevents ambiguity when multiple NPCs share the same name (eg guards)
        
        Args:
            name: The name of the NPC to look up
            
        Returns:
            str | None: ref_id if exactly one match found, None otherwise
        """
        ref_id = None
        name_lower = name.lower()
        name_match = self.character_df['name'].astype(str).str.lower() == name_lower
        matching_rows = self.character_df.loc[name_match]
        
        if matching_rows.shape[0] == 1:
            row = matching_rows.iloc[0]
            ref_id = str(row.get('ref_id', ''))
            if ref_id:
                logger.info(f"Resolved NPC '{name}' to ref_id '{ref_id}'")
            else:
                logger.warning(f"NPC '{name}' found but has no ref_id in CSV")
        elif matching_rows.shape[0] > 1:
            logger.warning(f"Multiple NPCs found with name '{name}' ({matching_rows.shape[0]} matches) - cannot resolve unambiguously")
        else:
            logger.warning(f"No NPC found with name '{name}' in character CSV")
        
        return ref_id

    @utils.time_it
    def _get_matching_df_rows_matcher(self, base_id: str, character_name: str, race: str) -> pd.Series | None:
        character_name_lower = character_name.lower()
        race_lower = race.lower()
        
        full_id_len = 6
        full_id_search = base_id[-full_id_len:].lstrip('0')  # Strip leading zeros from the last 6 characters

        # Function to remove leading zeros from hexadecimal ID strings
        def vectorized_remove_zeros(series):
            return series.fillna('').astype(str).str.lstrip('0')
        
        def vectorized_partial_id_match(series, length):
            str_series = series.fillna('').astype(str)
            # Create mask for strings long enough
            length_mask = str_series.str.len() >= length
            # Apply different logic based on length
            result = pd.Series('', index=series.index)  # Default to empty string
            result[length_mask] = str_series[length_mask].str[-length:].str.lstrip('0')
            result[~length_mask] = str_series[~length_mask].str.lstrip('0')
            return result.str.lower()

        df_id_cleaned = vectorized_remove_zeros(self.character_df['base_id']).str.lower()
        id_match = df_id_cleaned == full_id_search.lower()
        name_match = self.character_df['name'].astype(str).str.lower() == character_name_lower

        race_match = self.character_df['race'].astype(str).str.lower() == race_lower
        
        logger.info(f"[MATCH] base_id='{full_id_search}', name='{character_name_lower}', race='{race_lower}' → ID:{id_match.sum()}, Name:{name_match.sum()}, Race:{race_match.sum()}")

        # Partial ID match with decreasing lengths
        partial_id_match = pd.Series(False, index=self.character_df.index)
        for length in [5, 4, 3]:
            if partial_id_match.any():
                break
            partial_id_search = base_id[-length:].lstrip('0').lower()  # strip leading zeros from partial ID search
            partial_id_match = vectorized_partial_id_match(self.character_df['base_id'], length) == partial_id_search

        ordered_matchers = {
            'name, ID, race': name_match & id_match & race_match, # match name, full ID, race (needed for Fallout 4 NPCs whose name is shared across races)
            'name, ID': name_match & id_match, # match name and full ID
            'name, partial ID, race': name_match & partial_id_match & race_match, # match name, partial ID, and race
            'name, partial ID': name_match & partial_id_match, # match name and partial ID
            'name, race': name_match & race_match, # match name and race
            'name': name_match, # match just name
            'ID': id_match # match just ID
        }

        for matcher in ordered_matchers:
            view = self.character_df.loc[ordered_matchers[matcher]]
            if view.shape[0] == 1: #If there is exactly one match
                logger.info(f'Matched {character_name} in CSV by {matcher}')
                return ordered_matchers[matcher]
            
        return None

    @utils.time_it
    def find_character_info(self, base_id: str, character_name: str, race: str, gender: int, ingame_voice_model: str):
        # Guarded like game_manager and fallout4.py already are: a race of
        # "None" made this IndexError and the actor silently vanished from
        # the conversation.
        if '<' in race:
            character_race = race.split('<')[1].split('Race')[0].strip().rstrip('>')
        else:
            character_race = race.split('Race')[0].strip()
        logger.info(f"[FIND] name='{character_name}', base_id='{base_id}', race='{character_race}'")
        matcher = self._get_matching_df_rows_matcher(base_id, character_name, character_race)
        if isinstance(matcher, type(None)):
            logger.info(f"Could not find {character_name} in {self.game_name_in_filepath}_characters.csv. Loading as a generic NPC. race: {character_race} gender: {gender} ingame_voice_model: {ingame_voice_model}")
            character_info = self.load_unnamed_npc(character_name, character_race, gender, ingame_voice_model)
            is_generic_npc = True
        else:
            result = self.character_df.loc[matcher]
            character_info = result.to_dict('records')[0]
            if (character_info['voice_model'] is None) or (pd.isnull(character_info['voice_model'])) or (character_info['voice_model'] == ''):
                character_info['voice_model'] = self.find_best_voice_model(race, gender, ingame_voice_model) 
            is_generic_npc = False
        
        # Convert NaN values to None to prevent JSON serialization errors in TTS
        for key, value in character_info.items():
            if pd.isna(value):
                character_info[key] = None

        return character_info, is_generic_npc
    
    # Fields that should never be overwritten (used for matching/identity)
    PROTECTED_OVERRIDE_FIELDS = ['base_id', 'ref_id', 'baseid_int', 'refid_int', 'name']

    @utils.time_it
    def __apply_character_overrides(self, overrides_folder: str, character_df_column_headers: list[str]):
        """Load and apply all character override files from the overrides folder."""
        os.makedirs(overrides_folder, exist_ok=True)
        
        for file in os.listdir(overrides_folder):
            try:
                full_path = os.path.join(overrides_folder, file)
                extension = os.path.splitext(file)[1].lower()
                
                if extension == ".json":
                    self.__apply_json_override(full_path, character_df_column_headers)
                elif extension in [".yaml", ".yml"]:
                    self.__apply_yaml_override(full_path, character_df_column_headers)
                elif extension == ".csv":
                    self.__apply_csv_override(full_path, character_df_column_headers)
                    
            except Exception as e:
                logger.warning(f"Could not load character override file '{file}' in '{overrides_folder}'. Most likely there is an error in the formating of the file. Error: {e}")

    def __apply_json_override(self, file_path: str, column_headers: list[str]):
        """Apply overrides from a JSON file."""
        with open(file_path, encoding='utf-8') as fp:
            data = json.load(fp)
            entries = [data] if isinstance(data, dict) else data
            for content in entries:
                self.__apply_single_override(content, column_headers, "JSON")

    def __apply_yaml_override(self, file_path: str, column_headers: list[str]):
        """Apply overrides from a YAML file (supports multi-line bios and structured content)."""
        with open(file_path, 'r', encoding='utf-8') as fp:
            data = yaml.safe_load(fp)
            entries = [data] if isinstance(data, dict) else data
            for content in entries:
                self.__apply_single_override(content, column_headers, "YAML")

    def __apply_csv_override(self, file_path: str, column_headers: list[str]):
        """Apply overrides from a CSV file."""
        extra_df = self.__get_character_df(file_path)
        for i in range(extra_df.shape[0]):
            row_data = extra_df.iloc[i]
            name = self.get_string_from_df(row_data, "name")
            base_id = self.get_string_from_df(row_data, "base_id")
            race = self.get_string_from_df(row_data, "race")
            
            matcher = self._get_matching_df_rows_matcher(base_id, name, race)
            if matcher is None:
                # Add new character
                row = [self.get_string_from_df(row_data, col) for col in column_headers]
                self.character_df.loc[len(self.character_df.index)] = row
            else:
                # Update existing character
                for col in column_headers:
                    value = row_data.get(col, None)
                    if value and not pd.isna(value) and value != "":
                        self.character_df.loc[matcher, col] = value

    def __apply_single_override(self, content: dict, column_headers: list[str], source_type: str):
        """Apply a single character override to the DataFrame."""
        name = content.get("name", "")
        base_id = content.get("base_id", "")
        race = content.get("race", "")
        
        matcher = self._get_matching_df_rows_matcher(base_id, name, race)
        
        if matcher is None:
            # Character not in CSV - add as new row
            self.__add_new_character(content, column_headers)
        else:
            # Character exists - update row
            self.__update_existing_character(content, column_headers, matcher, base_id, source_type)

    def __add_new_character(self, content: dict, column_headers: list[str]):
        """Add a new character row to the DataFrame."""
        row = [content.get(col, "") for col in column_headers]
        self.character_df.loc[len(self.character_df.index)] = row
        logger.info(f"[OVERRIDE] Added new character: {content.get('name', 'Unknown')}")

    def __update_existing_character(self, content: dict, column_headers: list[str], matcher, base_id: str, source_type: str):
        """Update an existing character in the DataFrame."""
        logger.info(f"[OVERRIDE {source_type}] Updating character base_id={base_id}")
        
        # Handle 'name' specially - use it as 'prompt_name' instead of overwriting the internal name
        if content.get('name'):
            logger.info(f"[OVERRIDE {source_type}] Setting prompt_name='{content['name']}'")
            self.character_df.loc[matcher, 'prompt_name'] = content['name']
        
        # Update all fields including wiki
        for col in column_headers + ['wiki']:  # Include wiki even if not in CSV headers
            if col in self.PROTECTED_OVERRIDE_FIELDS:
                continue
            value = content.get(col)
            # Skip None values (YAML null) and empty strings
            if value is None or value == "":
                continue
            preview = str(value)[:50] + "..." if len(str(value)) > 50 else str(value)
            logger.info(f"[OVERRIDE {source_type}] Setting {col}='{preview}'")
            self.character_df.loc[matcher, col] = value

    @utils.time_it
    def _create_all_voice_folders(self, mod_path: str, voice_folder_col: str):
        all_voice_folders = self.character_df[voice_folder_col]
        all_voice_folders = all_voice_folders.loc[all_voice_folders.notna()]
        example_folder = os.path.join(mod_path, self.MANTELLA_VOICE_FOLDER)
        set_of_voice_folders = set()
        for voice_folder in all_voice_folders:
            voice_folder = str.strip(voice_folder)
            if voice_folder and not set_of_voice_folders.__contains__(voice_folder):
                set_of_voice_folders.add(voice_folder)
                in_game_voice_folder_path = os.path.join(mod_path, voice_folder)
                if not os.path.exists(in_game_voice_folder_path):
                    os.mkdir(in_game_voice_folder_path)
                    for file_name in os.listdir(example_folder):
                        source_file_path = os.path.join(example_folder, file_name)
                        if os.path.isfile(source_file_path):
                            shutil.copy(source_file_path, in_game_voice_folder_path)

    @staticmethod
    @utils.time_it
    def get_string_from_df(iloc, column_name: str) -> str:
        entry = iloc.get(column_name, "")
        if pd.isna(entry): entry = ""
        elif not isinstance(entry, str): entry = str(entry)
        return entry        

    @staticmethod
    @utils.time_it
    def play_audio_blocking(filename: str, volume: float = 0.5):
        """Play one line in the player's ears, start to finish.

        Serialized and error-logged deliberately. sd.play() drives a single
        GLOBAL PortAudio stream: called from overlapping threads it both cuts
        the previous line off mid-word and eventually wedges the stream, at
        which point every later line is silent with nothing logged (seen after
        ~200 lines - a fresh process played the same files perfectly). A faulted backend is restarted once and retried.
        """
        with Gameable._audio_lock:
            try:
                data, samplerate = sf.read(filename)
            except Exception as e:
                logger.warning(f"In-ear playback failed to read {filename}: {e}")
                return
            try:
                import numpy as _np
                data = _np.asarray(data, dtype=_np.float32) * float(volume)
            except Exception as e:
                # Never fall through at FULL volume - this plays directly in
                # the player's ears, and the whole point of the parameter is
                # that the radio is too loud otherwise.
                logger.warning(f"In-ear playback could not scale {filename} "
                               f"to volume {volume}: {e}; not playing it")
                return
            # Declared for the duration of the line. Coordination ran one
            # way only: a mic rescan restarts PortAudio from the speech
            # recognition side (the headset-drop case), and playback was
            # holding an unregistered stream straight through it.
            from src import audio_backend
            owner = _PlaybackStream()
            audio_backend.register_stream_owner(owner)
            try:
                for attempt in (1, 2):
                    try:
                        sd.play(data, samplerate)
                        sd.wait()      # hold the line - the game is waiting on it too
                        return
                    except Exception as e:
                        if attempt == 1:
                            logger.warning(f"In-ear playback faulted ({e}); restarting audio backend")
                            # Through the coordinator: PortAudio is global,
                            # and this runs on a daemon thread while the
                            # microphone stream is live. Tearing it down here
                            # killed speech input for the session, silently.
                            if not audio_backend.restart():
                                return
                        else:
                            logger.warning(f"In-ear playback failed after restart: {e}")
            finally:
                audio_backend.unregister_stream_owner(owner)

    @staticmethod
    def play_audio_until(filename: str, volume: float, cut: threading.Event):
        """Like play_audio_blocking, but stops as soon as `cut` is set. For the incoming-call
        ring: played to its end it held the in-ear line ~8 s after the
        player answered, and the static and the caller's lines queued behind it."""
        with Gameable._audio_lock:
            if cut.is_set():
                return
            try:
                import numpy as _np
                data, samplerate = sf.read(filename)
                data = _np.asarray(data, dtype=_np.float32) * float(volume)
            except Exception as e:
                logger.warning(f"In-ear playback failed to read {filename}: {e}")
                return
            from src import audio_backend
            owner = _PlaybackStream()
            audio_backend.register_stream_owner(owner)
            try:
                sd.play(data, samplerate)
                end = time.monotonic() + len(data) / float(samplerate) + 0.5
                while time.monotonic() < end:
                    if cut.wait(0.05):
                        sd.stop()
                        return
                sd.wait()
            except Exception as e:
                logger.warning(f"In-ear playback of {filename} failed: {e}")
            finally:
                audio_backend.unregister_stream_owner(owner)

    @staticmethod
    def play_audio_async(filename: str, volume: float = 0.5):
        """
        Play audio file asynchronously with volume control

        Args:
            filename (str): Path to audio file
            volume (float): Volume multiplier (0.0 to 1.0)
        """
        threading.Thread(target=Gameable.play_audio_blocking,
                         args=(filename, volume), daemon=True).start()

    @staticmethod
    @utils.time_it
    def send_muted_voiceline_to_game_folder(audio_file: str, filename: str, voice_folder_path: str):
        """
        Save muted voiceline to game folder, keeping the audio duration of the original file
        
        Args:
            audio_file (str): Path to the audio file
            filename (str): Name of the audio file to save in the game folder
            voice_folder_path (str): Game path to save the muted audio file to
        """
        # Create a muted version of the wav file
        with wave.open(audio_file, 'rb') as wav_file:
            params = wav_file.getparams()
            frames = wav_file.readframes(wav_file.getnframes())
        
        # Create muted frames (all zeros) with same length as original
        muted_frames = b'\x00' * len(frames)

        # Save muted wav file to game folder
        with wave.open(os.path.join(voice_folder_path, f"{filename}.wav"), 'wb') as muted_wav:
            muted_wav.setparams(params)
            muted_wav.writeframes(muted_frames)

