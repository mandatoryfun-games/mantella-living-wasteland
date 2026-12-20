from typing import Any
from src.games.equipment import Equipment

class Character:
    """Representation of a character in the game
    """
    def __init__(self, base_id: str, ref_id: str,  name: str, gender: int, race: str, is_player_character: bool, bio: str, is_in_combat: bool, is_enemy: bool, relationship_rank: int, is_generic_npc: bool, ingame_voice_model:str, tts_voice_model: str, csv_in_game_voice_model: str, advanced_voice_model: str, voice_accent: str, voice_language: str, equipment:Equipment, custom_character_values: dict[str, Any], prompt_name: str = None, wiki: str = "", game_name: str = None):
        self.__base_id: str = base_id
        self.__ref_id: str = ref_id
        self.__name: str = name
        self.__game_name: str = game_name if game_name else name  # Original game name for Papyrus communication
        self.__prompt_name: str = prompt_name if prompt_name else name  # Name used in LLM prompt, defaults to actual name
        self.__gender: int = gender
        self.__race: str = race
        self.__is_player_character: bool = is_player_character
        self.__bio: str = bio
        self.__wiki: str = wiki
        self.__is_in_combat: bool = is_in_combat
        self.__is_enemy: bool = is_enemy
        self.__relationship_rank: int = relationship_rank
        self.__is_generic_npc: bool = is_generic_npc
        self.__ingame_voice_model: str = ingame_voice_model
        self.__tts_voice_model: str = tts_voice_model
        self.__csv_in_game_voice_model = csv_in_game_voice_model # info['skyrim_voice_folder'] if 'skyrim' in game.lower() else info['fallout4_voice_folder']
        self.__advanced_voice_model = advanced_voice_model
        self.__voice_accent = voice_accent #info.get('voice_accent', None)
        self.__voice_language = voice_language #info.get('voice_language', None)
        self.__equipment = equipment
        self.__custom_character_values: dict[str, Any] = custom_character_values

    @property
    def base_id(self) -> str:
        return self.__base_id
    
    @base_id.setter
    def base_id(self, value: str):
        self.__base_id = value

    @property
    def ref_id(self) -> str:
        return self.__ref_id
    
    @ref_id.setter
    def ref_id(self, value: str):
        self.__ref_id = value

    @property
    def name(self) -> str:
        return self.__name
    
    @name.setter
    def name(self, value: str):
        self.__name = value

    @property
    def game_name(self) -> str:
        """Original game name for Papyrus communication (e.g. 'Resident' even when name is 'Earnest Todd')"""
        return self.__game_name

    @game_name.setter
    def game_name(self, value: str):
        self.__game_name = value

    @property
    def prompt_name(self) -> str:
        """Name used in LLM prompts (can be overridden while keeping original name for matching)"""
        return self.__prompt_name
    
    @prompt_name.setter
    def prompt_name(self, value: str):
        self.__prompt_name = value

    @property
    def gender(self) -> int:
        return self.__gender
    
    @gender.setter
    def gender(self, value: int):
        self.__gender = value
    
    @property
    def personal_pronoun_subject(self) -> str:
        return ["he", "she"][self.__gender]
    
    @property
    def personal_pronoun_object(self) -> str:
        return ["him", "her"][self.__gender]
    
    @property
    def possesive_pronoun(self) -> str:
        return ["his", "hers"][self.__gender]

    @property
    def race(self) -> str:
        return self.__race
    
    @race.setter
    def race(self, value: str):
        self.__race = value

    @property
    def is_player_character(self) -> bool:
        return self.__is_player_character
    
    @is_player_character.setter
    def is_player_character(self, value: bool):
        self.__is_player_character = value

    @property
    def bio(self) -> str:
        return self.__bio
    
    @bio.setter
    def bio(self, value: str):
        self.__bio = value
    
    @property
    def wiki(self) -> str:
        return self.__wiki

    @property
    def distance_to_player(self):
        """Game units (78.74/metre) from the per-actor payload; None when
        the flag never arrived."""
        from src.http.communication_constants import communication_constants as _cc
        value = self.get_custom_character_value(_cc.KEY_ACTOR_DISTANCE)
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @property
    def is_in_power_armor(self):
        """Whether this character is sealed in power armour.

        Read from WORN GEAR, because Actor.IsInPowerArmor() is unreliable in
        FO4VR - measured, it fails in both directions: it flickered true and
        false for a companion standing there in a trench coat (the FRIK
        power-armour state flicker), and reported a flat false for a companion
        sitting in a Powered Armor Frame in Hellfire plate. The worn string is built from actually
        equipped items and was right in both cases.

        The flag is still the fallback for when worn data is absent (an actor
        that has only just loaded), and None survives as None so a missing
        payload can never radio-ize a normal conversation.
        """
        from src.http.communication_constants import communication_constants as _cc
        worn = self.get_custom_character_value(_cc.KEY_ACTOR_WORN)
        if worn and str(worn).strip() not in ("", "body:"):
            worn_l = str(worn).lower()
            # "power_armor:1" is how the player's suit arrives; an NPC's
            # arrives as the frame occupying the body slot ("Powered Armor
            # Frame AtomCat", "Power Armor Frame").
            if "power_armor:1" in worn_l:
                return True
            body = ""
            for part in worn_l.split("|"):
                if part.startswith("body:"):
                    body = part[len("body:"):]
                    break
            # The FRAME occupies the body slot whatever model is bolted to it
            # (T-45 ... X-01, Hellfire) and however it is painted - observed
            # as "Powered Armor Frame" and "Powered Armor Frame AtomCat", so
            # the paint is a suffix. Matching "armor frame" also covers a
            # renamed frame; no ordinary clothing carries that phrase.
            return "armor frame" in body

        # A bare body slot from an actor whose pack the game has scanned is
        # a LOADED, unclothed actor, not an unloaded one: a frame would occupy
        # that slot. The flag has read true for an unclothed companion after a
        # change of clothes and sealed them into a frame that was not there.
        if worn is not None and self.get_custom_character_value(_cc.KEY_ACTOR_INVENTORY) is not None:
            return False
        value = self.get_custom_character_value(_cc.KEY_ACTOR_INPOWERARMOR)
        if value is None:
            return None
        return bool(value)

    @property
    def is_teammate(self) -> bool:
        """IsPlayerTeammate from the per-actor payload. Missing must read as
        NOT a teammate - an old Papyrus build can never make anyone dialable."""
        from src.http.communication_constants import communication_constants as _cc
        return bool(self.get_custom_character_value(_cc.KEY_ACTOR_ISTEAMMATE))

    @property
    def is_in_combat(self) -> bool:
        return self.__is_in_combat
    
    @is_in_combat.setter
    def is_in_combat(self, value: bool):
        self.__is_in_combat = value
    
    @property
    def is_enemy(self) -> bool:
        return self.__is_enemy
    
    @is_enemy.setter
    def is_enemy(self, value: bool):
        self.__is_enemy = value

    @property
    def relationship_rank(self) -> int:
        return self.__relationship_rank
    
    @relationship_rank.setter
    def relationship_rank(self, value: int):
        self.__relationship_rank = value

    @property
    def is_generic_npc(self) -> bool:
        return self.__is_generic_npc
    
    @is_generic_npc.setter
    def is_generic_npc(self, value: bool):
        self.__is_generic_npc = value

    @property
    def in_game_voice_model(self) -> str:
        return self.__ingame_voice_model
    
    @in_game_voice_model.setter
    def in_game_voice_model(self, value: str):
        self.__ingame_voice_model = value

    @property
    def tts_voice_model(self) -> str:
        return self.__tts_voice_model
    
    @tts_voice_model.setter
    def tts_voice_model(self, value: str):
        self.__tts_voice_model = value

    @property
    def csv_in_game_voice_model(self) -> str:
        return self.__csv_in_game_voice_model
    
    @csv_in_game_voice_model.setter
    def csv_in_game_voice_model(self, value: str):
        self.__csv_in_game_voice_model = value

    @property
    def advanced_voice_model(self) -> str:
        return self.__advanced_voice_model
    
    @advanced_voice_model.setter
    def advanced_voice_model(self, value: str):
        self.__advanced_voice_model = value

    @property
    def voice_accent(self) -> str:
        return self.__voice_accent
    
    @voice_accent.setter
    def voice_accent(self, value: str):
        self.__voice_accent = value

    @property
    def voice_language(self) -> str:
        return self.__voice_language
    
    @voice_language.setter
    def voice_language(self, value: str):
        self.__voice_language = value

    @property
    def custom_character_values(self) -> dict[str, Any]:
        return self.__custom_character_values
    
    @custom_character_values.setter
    def custom_character_values(self, value: dict[str, Any]):
        self.__custom_character_values = value
    
    @property
    def equipment(self) -> Equipment:
        return self.__equipment

    def get_custom_character_value(self, key: str) -> Any:
        if self.__custom_character_values and key in self.__custom_character_values:
            return self.__custom_character_values[key]
        return None
    
    def set_custom_character_value(self, key: str, value: Any):
        # The getter tolerates a missing dict; this did not, so setting a value on
        # a character built without custom values raised TypeError.
        if self.__custom_character_values is None:
            self.__custom_character_values = {}
        self.__custom_character_values[key] = value

    def __eq__(self, other):
        if isinstance(self, type(other)):
            return self.name == other.name and self.base_id == other.base_id and self.ref_id == other.ref_id and self.race == other.race
        return NotImplemented
    
    def __hash__(self):
        return hash(tuple(sorted(self.__dict__.items())))
    
    