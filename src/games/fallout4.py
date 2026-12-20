import os
import shutil
from typing import Any, TYPE_CHECKING
import pandas as pd
from src import voice_folders
from src.http.file_communication_compatibility import file_communication_compatibility
if TYPE_CHECKING:
    from src.conversation.context import Context
#from src.audio.audio_playback import audio_playback
from src.character_manager import Character
from src.config.config_loader import ConfigLoader
from src.llm.sentence import Sentence
from src.games.external_character_info import external_character_info
from src.games.gameable import Gameable
import src.utils as utils
from src.config.definitions.game_definitions import GameEnum
from src.generic_npc_registry import GenericNPCRegistry, is_generic_name

logger = utils.get_logger()


def voice_model_name_from(raw) -> str:
    """The voice type's name, out of whatever Papyrus actually sent.

    The usual form is "[VoiceType <NPCFCait (0007924A)>]", but not always:
    a disabled actor - the radio relay among them - reports "None", and an
    unguarded split on '<' then raised IndexError. That was caught several
    frames up and logged as "Error loading character: list index out of
    range", dropping the whole character and leaving the conversation with
    nobody in it.

    Returns "" when there is nothing usable, which callers already handle:
    the voice falls back rather than the character disappearing.
    """
    text = str(raw or "").strip()
    if not text or text.lower() == "none":
        return ""
    if "<" in text:
        text = text.split("<", 1)[1]
    return text.strip("[]<>").split(" ")[0].strip()


class Fallout4(Gameable):
    DIALOGUELINE1_FILENAME = "00001ED2_1"
    DIALOGUELINE2_FILENAME = "0005E7AC_1"
    FO4_XVASynth_file: str =f"data/Fallout4/FO4_Voice_folder_XVASynth_matches.csv"
    KEY_CONTEXT_CUSTOMVALUES_PLAYERPOSX: str  = "mantella_player_pos_x"
    KEY_CONTEXT_CUSTOMVALUES_PLAYERPOSY: str  = "mantella_player_pos_y"
    KEY_CONTEXT_CUSTOMVALUES_PLAYERROT: str  = "mantella_player_rot"
    KEY_ACTOR_CUSTOMVALUES_POSX: str  = "mantella_actor_pos_x"
    KEY_ACTOR_CUSTOMVALUES_POSY: str  = "mantella_actor_pos_y"
    DIALOGUELINE1_FILENAME = "00001ED2_1"

    def __init__(self, config: ConfigLoader):
        super().__init__(config, 'data/Fallout4/fallout4_characters.csv', "Fallout4")
        if config.game == GameEnum.FALLOUT4_VR:
            self.__compatibility = file_communication_compatibility(config.game_path, int(config.port))# <- creating an object of this starts the listen thread
        encoding = utils.get_file_encoding(Fallout4.FO4_XVASynth_file)
        self.__FO4_Voice_folder_and_models_df = pd.read_csv(Fallout4.FO4_XVASynth_file, engine='python', encoding=encoding)
        #self.__playback: audio_playback = audio_playback(config)
        self.__last_played_voiceline: str | None = None
        self.__last_fuz_topic_id: int = 0
        self.__image_analysis_filepath = config.game_path

        self._mod_path_for_singers = getattr(config, "mod_path", "")
        registry_path = os.path.join(config.save_folder, "generic_npc_registry.json")
        # a settler's editable text (profile, rewritten bio) - src/settler_texts.py
        from src.settler_texts import db_path_for
        self._settler_db = db_path_for(config.save_folder)
        self._generic_npc_registry = GenericNPCRegistry(registry_path)
        from src.quest_snapshot import init_quest_snapshot
        init_quest_snapshot(config.save_folder)
        self._generic_npc_voice_pool: dict[str, list[str]] | None = None
        # monotonic time before which a failed speaker fetch is not retried
        self._voice_pool_next_attempt: float = 0.0
        self._xtts_url = config.xtts_url
        # which TTS the pool comes from: OmniVoice has no listing endpoint
        self._tts_service = getattr(config, "tts_service", None)

    @property
    def extender_name(self) -> str:
        return 'F4SE'

    @property
    def game_name_in_filepath(self) -> str:
        return 'fallout4'
    
    @property
    def image_path(self) -> str:
        return self.__image_analysis_filepath
        
    def modify_sentence_text_for_game(self, text:str) -> str:
        """Modifies the text of a sentence before it is sent to the game.
            148 bytes is max for Fallout 4."""
        byte_string: bytes = text.encode('utf-8')
        count_bytes_in_string = len(byte_string)			# Count bytes and not chars
        if count_bytes_in_string < 148:
            return text
        
        cut_length:int = 144
        cut_bytes:bytes = byte_string[0:cut_length]
        if cut_bytes[-1] & 0b10000000:
            last_11xxxxxx_index = 0
            for i in range(-1, -5, -1):
                if cut_bytes[i] & 0b11000000 == 0b11000000:
                    last_11xxxxxx_index = i
                    break
            cut_bytes = cut_bytes[0:len(cut_bytes)+last_11xxxxxx_index]

        result = cut_bytes.decode('utf-8')
        return result + "..." #Dots should be part of ASCII and thus only 1 byte long 

    @staticmethod
    def build_voice_pool(speakers: list[str], every_speaker_fallback: bool = True) -> dict[str, list[str]]:
        """Gendered voice pools for unnamed settlers out of the speaker names the TTS holds.

        Per gender: the settler voices (src/settler_voices.py: game and Settlers of the
        Commonwealth voice types, built on the player's own PC) when the TTS has any of them,
        else the rand_ voices. With neither for either gender, every adult speaker - a last
        resort for a TTS with a short speaker list, off (every_speaker_fallback=False) for the
        OmniVoice manifest, which names every character and no named character may voice a
        settler. Ghouls get the ghoul voices only ("male_ghoul" / "female_ghoul"), children the
        child voices. "male_extra" / "female_extra": the rand_ voices of a gender whose settler
        voices are the default - never handed out, still offered on the roster."""
        from src.settler_voices import GHOUL_VOICES, handed_out
        have = set(speakers)
        rand_male = [s for s in speakers if s.startswith("rand_m")]
        rand_female = [s for s in speakers if s.startswith("rand_f")]
        # without the ones the player switched off for new settlers (src/settler_voices.py)
        settler_male = [s for s in handed_out("male") if s in have]
        settler_female = [s for s in handed_out("female") if s in have]
        # decided per gender: a build with only one gender's settler voices keeps the other's rand_ voices
        male = settler_male or rand_male
        female = settler_female or rand_female
        # and the player's own voices they ticked for new settlers (src/voice_library.py)
        from src import voice_library
        male = male + [v for v in voice_library.for_new_settlers("male") if v not in male]
        female = female + [v for v in voice_library.for_new_settlers("female") if v not in female]
        extras = {"male_extra": rand_male if settler_male else [],
                  "female_extra": rand_female if settler_female else []}
        ghouls = {"male_ghoul": [s for s in GHOUL_VOICES["male"] if s in have],
                  "female_ghoul": [s for s in GHOUL_VOICES["female"] if s in have]}
        # The game's own child voices, when the reference library has them:
        # the generic malechild/femalechild, plus the named child voice types
        # (NPCFJuliaThompsonChild - an Institute child, confirmed against
        # data/Fallout4/fallout4_characters.csv). "childrenofatom*" contains
        # the word child and is a pack of adult cultists, so the match is on
        # the END of the name, not anywhere in it.
        import re as _re
        male_child = [s for s in speakers
                      if s.lower() == "malechild" or _re.fullmatch(r"npcm.*child", s.lower())]
        female_child = [s for s in speakers
                        if s.lower() == "femalechild" or _re.fullmatch(r"npcf.*child", s.lower())]
        if not male and not female and every_speaker_fallback:
            # Fallback for a speaker list with no rand_ voices at all. A child
            # voice must never land on an adult settler, so it is excluded
            # here as well as being its own pool.
            children = set(male_child) | set(female_child)
            adults = [s for s in speakers if s not in children]
            return {"male": list(adults), "female": list(adults),
                    "male_child": male_child, "female_child": female_child, **ghouls, **extras}
        return {"male": male, "female": female,
                "male_child": male_child, "female_child": female_child, **ghouls, **extras}

    # A failed fetch is retried, but not on every conversation turn.
    VOICE_POOL_RETRY_SECONDS = 30.0

    def _ensure_voice_pool(self):
        """Lazily fetch the TTS speakers and build the voice pool.

        A failure leaves the pool UNKNOWN (None) so a later lookup retries,
        bounded by VOICE_POOL_RETRY_SECONDS. It used to cache the failure as
        an empty pool for the life of the process: every settler registered
        after one slow TTS start was voiceless for good, and the registry's
        repair_voice could never repair anything. An answer with no speakers is the same situation as no
        answer - the TTS is still loading - and is treated the same way.
        """
        import time
        if self._generic_npc_voice_pool is not None:
            return
        now = time.monotonic()
        if now < self._voice_pool_next_attempt:
            return
        from src.config.definitions.tts_definitions import TTSEnum
        if self._tts_service == TTSEnum.OMNIVOICE:
            # OmniVoice has no speaker listing; the names verified to exist
            # on its server are the reference manifest, which holds the
            # settler voices. Fetching the XTTS list here
            # instead failed every 30 s for a whole session and left every
            # settler on the game's stock voice type.
            from src.tts.omnivoice import Omnivoice
            pool = self.build_voice_pool(sorted(Omnivoice._load_manifest()), every_speaker_fallback=False)
            if pool["male"] or pool["female"]:
                self._generic_npc_voice_pool = pool
                logger.info(f"[VOICE POOL] Built from the OmniVoice manifest: "
                            f"{len(pool['male'])} male, {len(pool['female'])} female, "
                            f"{len(pool['male_child']) + len(pool['female_child'])} child")
                self._generic_npc_registry.repair_children(pool)
            else:
                logger.warning("[VOICE POOL] OmniVoice manifest has no settler voices (nor rand_ ones); will retry")
                self._voice_pool_next_attempt = now + self.VOICE_POOL_RETRY_SECONDS
            return
        try:
            import requests
            response = requests.get(f"{self._xtts_url}/speakers_list", timeout=5)
            if response.status_code == 200:
                all_speakers = response.json()
                en_speakers = all_speakers.get("en", {}).get("speakers", [])
                sanitized = [s.replace(" ", "").lower() for s in en_speakers]
                pool = self.build_voice_pool(sanitized)
                if pool["male"] or pool["female"]:
                    self._generic_npc_voice_pool = pool
                    logger.info(f"[VOICE POOL] Built: {len(pool['male'])} male, {len(pool['female'])} female")
                    self._generic_npc_registry.repair_children(pool)
                    return
                logger.warning("[VOICE POOL] TTS answered with no speakers; will retry")
            else:
                logger.warning(f"[VOICE POOL] speakers_list returned {response.status_code}; will retry")
        except Exception as e:
            logger.warning(f"[VOICE POOL] Could not fetch TTS speakers: {e}; will retry")
        self._voice_pool_next_attempt = now + self.VOICE_POOL_RETRY_SECONDS

    def bar_singers(self):
        """The bar singers (src/bar_singers.py), made on first use. Song files go to the
        MantellaSingerVoice folder of whichever mod holds MantellaBarSingers.esp, found
        next to Mantella's own mod folder, as its MantellaBarSingers_songlines.json lists
        them; Singing Settler's own recordings (for lines and singers without a pack)
        come from the mod holding AkaSinger.esp. No singer mod = packs are still given,
        but no song files are written."""
        if getattr(self, "_bar_singers", None) is None:
            import json as _json
            from src import bar_singers as _bar_singers_module
            from src.bar_singers import BarSingers, SONGLINES_FILE
            made_at_start = _bar_singers_module._startup_instance
            if made_at_start is not None:
                # main.py made it when the server started (the last singer's song back in the
                # folder, the reset for the shutdown): the same object goes on, with our registry
                made_at_start.attach_registry(self._generic_npc_registry)
                self._bar_singers = made_at_start
                return self._bar_singers
            from src.singer_packs import default_root
            voice_root, songlines, fallback = None, None, None
            folder = self.find_singer_mod(self._config_mod_path())
            ss = self.find_singer_mod(self._config_mod_path(), "AkaSinger.esp")
            if ss:
                fallback = os.path.join(ss, "Sound", "Voice", "AkaSinger.esp")
            if folder:
                voice_root = os.path.join(folder, "Sound", "Voice", "AkaSinger.esp")
                try:
                    with open(os.path.join(folder, SONGLINES_FILE), encoding="utf-8") as f:
                        songlines = _json.load(f)
                except (OSError, ValueError):
                    songlines = None
            logger.log(23, f"Bar singers: singer mod {folder or 'NOT FOUND'}, song lines "
                           f"{'loaded' if songlines else 'missing'}, Singing Settler {ss or 'NOT FOUND'}")
            state = os.path.join(os.path.dirname(self._generic_npc_registry._path), "singers_state.json")
            self._bar_singers = BarSingers(self._generic_npc_registry, default_root(), state, voice_root, songlines,
                                           fallback_root=fallback)
        return self._bar_singers

    @staticmethod
    def find_singer_mod(mod_path: str, plugin: str = "") -> str | None:
        """The mod folder holding plugin (default MantellaBarSingers.esp), a sibling of
        Mantella's own mod folder. mod_path may point inside that folder (a voice
        subfolder), so each parent is tried in turn - one level up alone found no
        song files."""
        from src.bar_singers import SINGER_PLUGIN
        plugin = plugin or SINGER_PLUGIN
        if not mod_path:
            return None
        here = os.path.normpath(mod_path)
        for _ in range(6):
            parent = os.path.dirname(here)
            if parent == here:
                break
            try:
                for m in os.listdir(parent):
                    if os.path.exists(os.path.join(parent, m, plugin)):
                        return os.path.join(parent, m)
            except OSError:
                pass
            here = parent
        return None

    def _config_mod_path(self) -> str:
        return getattr(self, "_mod_path_for_singers", "")

    def register_generic_for_singer(self, ref_id: str, name: str, race: str, gender: int) -> bool:
        """A settler assigned to a microphone before anyone talked to them is not in
        the registry yet: registered here the way a first conversation would.
        False for a named NPC."""
        if not ref_id or not is_generic_name(name):
            return False
        if self._generic_npc_registry.lookup(ref_id):
            return True
        self._ensure_voice_pool()
        pool = self._generic_npc_voice_pool or {"male": [], "female": []}
        char_race = race.split('<')[1].split('Race')[0].strip().rstrip('>') if '<' in race else race
        self._generic_npc_registry.register(ref_id, gender, char_race, name, pool)
        return True

    def set_world(self, world_id: str | None) -> None:
        """The playthrough now loaded: settlers are looked up and registered in that world only, and named
        characters are as the player changed them there."""
        self._generic_npc_registry.set_world(world_id)
        from src.quest_snapshot import get_quest_snapshot
        snapshot = get_quest_snapshot()
        if snapshot:
            snapshot.set_world(world_id)
        self.use_characters_of(world_id)

    def record_console_ref(self, ref_id: str, full_ref_id: str) -> None:
        """Settlers only: the full in-game reference, shown on the roster details page."""
        self._generic_npc_registry.record_console_ref(ref_id, full_ref_id)

    @utils.time_it
    def load_external_character_info(self, base_id: str, name: str, race: str, gender: int, ingame_voice_model: str, ref_id: str = "") -> external_character_info:
        character_info, is_generic_npc = self.find_character_info(base_id, name, race, gender, ingame_voice_model)
        actor_voice_model_name = voice_model_name_from(ingame_voice_model)

        # DEBUG: Log what's in character_info to track override issues
        logger.info(f"[LOAD CHAR DEBUG] character_info keys: {list(character_info.keys())}")
        logger.info(f"[LOAD CHAR DEBUG] name='{character_info.get('name')}', prompt_name='{character_info.get('prompt_name', 'NOT SET')}'")

        # Assign persistent identity to generic NPCs via registry
        # Faction NPCs ("Gunner", "Raider Scum", "Courser") are generic too, and
        # the game supplies variants, so this is a substring test rather than
        # the exact-match set it used to be.
        # a caravan's carrier with a pack brahmin's name (a person, in lists where a mod makes them so): the name
        # stays as a nickname, the profile is made like any generic NPC's
        from src.generic_npc_registry import is_carrier_nickname
        carrier = is_carrier_nickname(character_info.get("name", "")) and "human" in str(race).lower()
        if is_generic_npc and ref_id and (carrier or is_generic_name(character_info.get("name", ""))):
            self._ensure_voice_pool()
            # None = pool still unknown (TTS not up yet); register without a
            # voice and let repair_voice fill it on a later lookup.
            voice_pool = self._generic_npc_voice_pool or {"male": [], "female": []}
            character_race = race.split('<')[1].split('Race')[0].strip().rstrip('>') if '<' in race else race
            # voice edits made on the /roster page (UI process) take effect here
            self._generic_npc_registry.apply_voice_overrides()
            identity = self._generic_npc_registry.lookup(ref_id)
            if not identity:
                identity = self._generic_npc_registry.register(
                    ref_id, gender, character_race, character_info["name"], voice_pool, keep_name=carrier
                )
            else:
                # Registered while the voice pool was empty (TTS speaker list
                # unavailable at that moment) means a blank voice persisted for
                # good and a random fallback voice every conversation. Repair
                # it the first time a pool is available.
                self._generic_npc_registry.repair_voice(ref_id, voice_pool)
                # A child registered with an adult's name, voice and bio.
                self._generic_npc_registry.repair_child(ref_id, voice_pool)
            character_info["name"] = identity.assigned_name
            # the rewritten bio and the profile from the db (src/settler_texts.py; edited on
            # /roster/settler/<ref_id>); no profile yet: written in the background, used next time
            from src import settler_texts as _texts
            texts = _texts.get(self._settler_db, self._generic_npc_registry.key(ref_id))
            character_info["bio"] = _texts.full_bio(identity.bio, texts)
            if not texts["profile"]:
                from src.settler_profiles import writer as _profile_writer
                _profile_writer().configure(registry=self._generic_npc_registry, db_path=self._settler_db)
                _profile_writer().request(ref_id)
            if identity.voice_model:
                character_info["voice_model"] = identity.voice_model
                # a settler or ghoul voice is also a game voice type name: without this the TTS
                # took the settler's own in-game voice type first and the pick was never heard
                # (rand_ and singer_ voices already win by their prefix)
                from src.settler_voices import chosen_voice
                # a child's voice too: else the adult voice type the game gives child settlers was heard
                child_voices = voice_pool.get("male_child", []) + voice_pool.get("female_child", [])
                if chosen_voice(identity.voice_model) or identity.voice_model in child_voices:
                    character_info["advanced_voice_model"] = identity.voice_model
            if identity.voice_accent:
                character_info["voice_accent"] = identity.voice_accent
            is_generic_npc = False
            logger.info(f"[GENERIC NPC] ref_id={ref_id} → {identity.assigned_name} (voice={identity.voice_model}, accent={identity.voice_accent or 'none'})")

        bio = character_info.get("bio", "")
        wiki = character_info.get("wiki", "")

        return external_character_info(
            character_info["name"], is_generic_npc, bio, actor_voice_model_name,
            character_info['voice_model'], character_info['fallout4_voice_folder'],
            character_info['advanced_voice_model'], character_info.get('voice_accent', None),
            character_info.get('voice_language', None), character_info.get('prompt_name', None),
            wiki=wiki
        ) 
    
    @utils.time_it
    def find_best_voice_model(self, actor_race: str, actor_sex: int, ingame_voice_model: str, library_search:bool = True) -> str:
        voice_model = ''

        actor_voice_model = ingame_voice_model
        if '(' in actor_voice_model and ')' in actor_voice_model:
            actor_voice_model_id = actor_voice_model.split('(')[1].split(')')[0]
        else:
            actor_voice_model_id = actor_voice_model  
        # One parser for both callers. Falls back to the raw string when
        # there is no name in it, which is what this did before.
        actor_voice_model_name = voice_model_name_from(actor_voice_model) or actor_voice_model
        #Filtering out endsdiwth Race because depending on the source of the method call it may be present.
        if 'Race <' in actor_race:
            actor_race = actor_race.split('Race <', 1)[1].split(' ')[0]

            if actor_race.endswith('Race'):
                actor_race = actor_race[:actor_race.rfind('Race')].strip()
        else:
            actor_race = actor_race

        male_voice_model_dictionary=Fallout4.MALE_VOICE_MODELS_NONXVASYNTH
        female_voice_model_dictionary = Fallout4.FEMALE_VOICE_MODELS_NONXVASYNTH


        # Search for the Matching 'voice_ID'
        if library_search:
            matching_row_by_id = self.__FO4_Voice_folder_and_models_df[self.__FO4_Voice_folder_and_models_df['voice_ID'] == actor_voice_model_id]

            # Return the Matching Row's Values
            if not matching_row_by_id.empty:
                # Assuming there's only one match, get the value from the 'voice_model' column
                voice_model = matching_row_by_id['voice_model'].iloc[0]
            else:
                logger.log(23, "No matching voice ID found. Attempting voice_file_name match.")

                matching_row_by_name = self.__FO4_Voice_folder_and_models_df[self.__FO4_Voice_folder_and_models_df['voice_file_name'].str.lower() == actor_voice_model_name.lower()]
                if not matching_row_by_name.empty:
                    # If there is a match, set 'voice_model' to 'actor_voice_model_name'
                    voice_model = matching_row_by_name['voice_model'].iloc[0]
                else:
                    try:
                        voice_model = self.character_df.loc[self.character_df['fallout4_voice_folder'].astype(str).str.lower()==actor_voice_model_name.lower(), 'voice_model'].values[0]
                    except:
                        pass
      
        if voice_model == '':
            voice_model = self.dictionary_match(female_voice_model_dictionary, male_voice_model_dictionary, actor_race, actor_sex)
        
        return voice_model

    def dictionary_match(self, female_voice_model_dictionary:dict, male_voice_model_dictionary:dict, actor_race:str, actor_sex:int) -> str:
        if actor_race is None:
            actor_race = "Human"
        if actor_sex is None:
            actor_sex = 0
        modified_race_key = actor_race + "Race"

        if actor_sex == 1:
            voice_model = female_voice_model_dictionary.get(modified_race_key, 'femaleboston')
        else:
            voice_model = male_voice_model_dictionary.get(modified_race_key, 'maleboston')

        return voice_model

    @utils.time_it
    def load_unnamed_npc(self, name: str, actor_race: str, actor_sex: int, ingame_voice_model:str) -> dict[str, Any]:
        """Load generic NPC if character cannot be found in fallout4_characters.csv"""
        # unknown == I couldn't find the IDs for these voice models

        voice_model = self.find_best_voice_model(actor_race, actor_sex, ingame_voice_model)

        try: # search for relevant FO4_Voice_folder_and_models_df for voice_model
            matching_row_by_voicemodel = self.__FO4_Voice_folder_and_models_df[self.__FO4_Voice_folder_and_models_df['voice_model'].str.lower() == voice_model.lower()]
            if not matching_row_by_voicemodel.empty:
                # FO4_voice_folder becomes the matching row of FO4_Voice_folder_XVASynth_matches.csv
                FO4_voice_folder = matching_row_by_voicemodel['voice_file_name'].iloc[0]
            else:
                FO4_voice_folder = voice_model.replace(' ','')
        except: # assume it is simply the voice_model name without spaces
            FO4_voice_folder = voice_model.replace(' ','')
        
        character_info = {
            'name': name,
            'bio': f'You are a {"male" if actor_sex==0 else "female"} {actor_race if actor_race.lower() != name.lower() else ""} {name}.',
            'voice_model': voice_model,
            'advanced_voice_model': '',
            'voice_accent': None,
            'voice_language': None,
            'fallout4_voice_folder': FO4_voice_folder,
        }

        return character_info
    
    @staticmethod
    def _strip_voice_folder_formid(voice_model: str) -> str:
        """Strip parenthetical form ID from voice model name for folder path.

        FO4 sends voice types like 'RobotMrHandy (00019FE3)' but the game
        engine looks up voice files in folders named just 'RobotMrHandy'.
        """
        import re
        return re.sub(r'\s*\([0-9A-Fa-f]+\)$', '', voice_model)

    def get_corrected_topic_id(self, requested_topic_id: int) -> int:
        """Force topicID alternation to prevent FO4 audio caching.

        FO4 caches audio by filename. Two dialogue slots alternate (topicID 1/2)
        so each new line overwrites a different file. Concurrent HTTP requests can
        cause the game to send the same topicID twice; this corrects it.
        """
        if requested_topic_id == self.__last_fuz_topic_id:
            corrected = 1 if requested_topic_id == 2 else 2
            logger.info(f"[TOPIC FIX] Forcing alternation: {requested_topic_id} -> {corrected}")
            requested_topic_id = corrected
        self.__last_fuz_topic_id = requested_topic_id
        return requested_topic_id

    @utils.time_it
    def prepare_sentence_for_game(self, queue_output: Sentence, context_of_conversation: 'Context', config: ConfigLoader, topicID: int, isFirstLine: bool):
        audio_file = queue_output.voice_file or ""
        # under Mod Organizer the lines go to its overwrite folder, not into the mod (src/voice_folders.py)
        mod_folder = voice_folders.write_folder_for(config.mod_path)
        fuz_file = audio_file.replace(".wav",".fuz")
        speaker = queue_output.speaker

        dialogue_file_to_use = self.DIALOGUELINE1_FILENAME
        if topicID == 2:
            dialogue_file_to_use = self.DIALOGUELINE2_FILENAME

        if config.save_audio_data_to_character_folder:
            voice_folder_name = self._strip_voice_folder_formid(queue_output.speaker.in_game_voice_model)
            voice_folder_path = os.path.join(mod_folder, voice_folder_name)
            if not os.path.exists(voice_folder_path):
                logger.warning(f"{voice_folder_path} has been created for the first time. Please restart Fallout 4 to interact with this NPC.")
                logger.info("Creating voice folders...")
                self._create_all_voice_folders(mod_folder, "fallout4_voice_folder")
        else:
            voice_folder_path = os.path.join(mod_folder, self.MANTELLA_VOICE_FOLDER)
        os.makedirs(voice_folder_path, exist_ok=True)
        
        # Copy FaceFX generated FUZ file. A line with no audio at all (a reply too short to voice, a
        # failed synthesis) is the same case: the game plays whatever the slot holds.
        if not audio_file or not os.path.exists(audio_file) or not os.path.exists(fuz_file):
            if not audio_file or not os.path.exists(audio_file):
                logger.warning(f"[NO AUDIO] No voice file for '{queue_output.text.strip()[:60]}'")
            else:
                logger.error(f"[FUZ MISSING] Expected FUZ file not found: {fuz_file} — FUZ generation likely failed")
            # with nothing copied, the game played whatever this slot held
            # before: the previous line again. An empty slot is a silent line, the subtitle still shows.
            stale = os.path.normpath(f"{voice_folder_path}/{dialogue_file_to_use}.fuz")
            if voice_folders.writes_to_overlay(config.mod_path):
                # a slot deleted in overwrite would leave the game the mod's own slot file below it, a real
                # spoken line: the slot holds a silent one instead
                silent = voice_folders.silent_slot(config)
                if silent:
                    try:
                        shutil.copyfile(silent, stale)
                        logger.log(23, f"Voice slot {dialogue_file_to_use} made silent so the previous line is not played again")
                        return
                    except OSError as e:
                        logger.warning(f"Voice slot {dialogue_file_to_use} could not be made silent ({e})")
            try:
                if os.path.exists(stale):
                    os.remove(stale)
                    logger.log(23, f"Voice slot {dialogue_file_to_use} cleared so the previous line is not played again")
            except OSError as e:
                logger.warning(f"Voice slot {dialogue_file_to_use} could not be cleared ({e}) - the previous line may play again")
            return
        try:
            fuz_filepath = os.path.normpath(f"{voice_folder_path}/{dialogue_file_to_use}.fuz")
            logger.info(f"[FUZ COPY] {fuz_file} -> {fuz_filepath} (topicID={topicID})")
            shutil.copyfile(fuz_file, fuz_filepath)
        except Exception as e:
            logger.error(f"[FUZ COPY FAILED] {fuz_file} -> {voice_folder_path}: {e}")

        if getattr(queue_output, "radio_comms", False):
            # PA helmet comms: the fuz just copied is SILENT (lips intact) -
            # the real EQ'd audio plays flat in the headphones instead of
            # positionally at the speaker's helmet.
            logger.log(23, f"PA radio: in-ear playback for {speaker.name}")
            # 1.0 -> 0.75 -> 0.6 -> 0.42, tuned by ear in-game. The telephone
            # band puts everything in the 700-2800Hz range the ear is most
            # sensitive to, so it reads louder than its level suggests and
            # the mid-range grates at parity with normal speech.
            self.play_audio_async(audio_file, volume=0.42)

        self.__last_played_voiceline = queue_output.voice_file
        logger.info(f"{speaker.name}: {queue_output.text}")

    @utils.time_it
    def __delete_last_played_voiceline(self):
        if self.__last_played_voiceline:
            if os.path.exists(self.__last_played_voiceline):
                os.remove(self.__last_played_voiceline)
                self.__last_played_voiceline = None

    @utils.time_it
    def is_sentence_allowed(self, text: str, count_sentence_in_text: int) -> bool:
        return True
    
    # Bethesda's classification enum is shared with Skyrim, where index 3 is
    # snowfall. It never snows in the Commonwealth, and this list was copied
    # across unchanged - so every NPC under a class-3 weather was told it was
    # snowing, and duly talked about the snow.
    #
    # Fallout 4 reuses that slot for irradiated weather. Every weather record
    # carrying the flag, across the base game and both DLCs, is a radstorm or
    # radioactive dust: CommonwealthGSRadstorm, CommonwealthGSFoggy, MQ203Weather,
    # DLC03_RadStorm, DLC03AtomM01_RadStorm, DLC04NukaWorldDust. Five of 69 in
    # Fallout4.esm, two of 16 in DLCCoast, one of 17 in DLCNukaWorld - and no
    # ordinary weather anywhere.
    WEATHER_CLASSIFICATIONS = [
        "The weather is clear and pleasant.",
        "The sky is overcast.",
        "It is raining.",
        "A radstorm is blowing through - the air is thick with rads and the sky "
        "has turned a sick green. People stay inside or find cover.",
    ]

    @utils.time_it
    def get_weather_description(self, weather_attributes: dict[str, Any]) -> str:
        """Returns a description of the current weather that can be used in the prompts

        Args:
            weather_attributes (dict[str, Any]): The json of weather attributes as transferred by the respective game

        Returns:
            str: A prose description of the weather for the LLM
        """
        # Check for radiation storm by weather form name
        weather_name = weather_attributes.get("mantella_weather_name", "")
        if weather_name:
            name_lower = weather_name.lower()
            if "radstorm" in name_lower or "rad_storm" in name_lower or "radiation" in name_lower:
                return "A radiation storm is raging — the sky is green, lightning crackles, and the air is thick with rads. Everyone is anxious."
            if "fog" in name_lower or "mist" in name_lower:
                return "A thick fog has rolled in, reducing visibility."
            if "dust" in name_lower:
                return "A dust storm is blowing through."

        # Fall back to classification
        classification = weather_attributes.get("mantella_weather_classification", -1)
        if isinstance(classification, int) and 0 <= classification < len(self.WEATHER_CLASSIFICATIONS):
            return self.WEATHER_CLASSIFICATIONS[classification]
        return ""

    MALE_VOICE_MODELS_NONXVASYNTH: dict[str, str] = {
        'AssaultronRace':	'robotassaultron',
        'DLC01RoboBrainRace':	'robotmrgutsy',
        'DLC02HandyRace':	'robotmrhandy',
        'DLC02FeralGhoulRace':	'maleghoul',
        'DLC03_SynthGen2RaceDiMa':	'dlc03maledima',
        'DLC03RoboBrainRace':	'robotmrgutsy',
        'EyeBotRace':	'robotassaultron',
        'GhoulRace':	'maleghoul',
        'FeralGhoulRace':	'maleghoul',
        'FeralGhoulGlowingRace':	'maleghoul',
        'HumanRace':	'maleboston',
        'ProtectronRace':	'robotassaultron',
        'SupermutantBehemothRace':	'crsupermutant03',
        'SuperMutantRace':	'crsupermutant',
        'SynthGen1Race':	'synthgen1male01',
        'SynthGen2Race':	'synthgen1male02',
        'TurretBubbleRace':	'dlc03maledima',
        'TurretTripodRace':	'dlc03maledima',
        'TurretWorkshopRace':	'dlc03maledima',
    }
    FEMALE_VOICE_MODELS_NONXVASYNTH: dict[str, str] = {
        'AssaultronRace':	'dlc01robotcompanionfemaleprocessed',
        'DLC01RoboBrainRace':	'dlc01robotcompanionfemaledefault',
        'DLC02HandyRace':	'dlc01robotcompanionfemaledefault',
        'DLC02FeralGhoulRace':	'femaleghoul',
        'DLC03_SynthGen2RaceDiMa':	'dlc01robotcompanionfemaledefault',
        'DLC03RoboBrainRace':	'dlc01robotcompanionfemaledefault',
        'EyeBotRace':	'dlc01robotcompanionfemaleprocessed',
        'GhoulRace':	'femaleghoul',
        'FeralGhoulRace':	'femaleghoul',
        'FeralGhoulGlowingRace':	'femaleghoul',
        'HumanRace':	'femaleboston',
        'ProtectronRace':	'dlc01robotcompanionfemaleprocessed',
        'SupermutantBehemothRace':	'crsupermutant03',
        'SuperMutantRace':	'crsupermutant',
        'SynthGen1Race':	'synthgen1male01',
        'SynthGen2Race':	'synthgen1male02',
        'TurretBubbleRace':	'dlc03maledima',
        'TurretTripodRace':	'dlc03maledima',
        'TurretWorkshopRace':	'dlc03maledima',
    }
