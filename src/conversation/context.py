import time
from typing import Any, Hashable
from src.conversation.action import Action
from src.http.communication_constants import communication_constants
from src.characters_manager import Characters
from src.remember.remembering import Remembering
from src import utils
from src.utils import get_time_group
from src.character_manager import Character
from src.config.config_loader import ConfigLoader
from src.llm.llm_client import LLMClient
from src.config.definitions.game_definitions import GameEnum
from src.wiki.wiki_loader import load_character_wiki

logger = utils.get_logger()



# Worldspace -> how an inhabitant would name the region. Only the location
# name reaches the prompt otherwise, so at a Far Harbor location nobody
# knew they were on the island - NPCs made Commonwealth small talk, and the
# summarizer invented names for places it could not place.
_REGION_QUALIFIER = {
    "far harbor": "on the island of Far Harbor, Maine",
    "island": "on the island of Far Harbor, Maine",
    "nuka-world": "in the Nuka-World amusement park",
    "nukaworld": "in the Nuka-World amusement park",
}


def qualify_location(location: str, worldspace: str | None) -> str:
    """Append the region when the player is outside the Commonwealth."""
    if not location or not worldspace:
        return location
    qualifier = _REGION_QUALIFIER.get(worldspace.strip().lower())
    if not qualifier:
        return location
    if worldspace.strip().lower() in location.lower():
        return location
    return f"{location} ({qualifier})"


def _is_radio_relay(npc) -> bool:
    """The handset's stand-in actor, which changes identity mid-call (the
    channel default, then the switchboard, then whoever is dialled).

    Those swaps are plumbing, not events: narrated as "X has joined" /
    "Y has left" they read to the callee as people barging in and out, and
    the callee complained about interruptions on a two-person call.
    """
    return getattr(npc, "game_name", None) == "Mantella Radio"


# Talk, not a Q&A full of hooks. A stronger five-rule version ("Yeah. Hm.", half-answers,
# others stay quiet) made the lines flat.
# Settlers talking among themselves announced plans and reported work ("I was reviewing the storage
# crates", "I shall assist with the transport of the materials") that no settler can do in the game.
RADIANT_TALK_RULES = """=== TALKING AMONG YOURSELVES ===
- Nothing said here makes anything happen: nobody can go and fetch, fix, build, carry, cook, count stores or set off anywhere during this talk. Never say you will, that you are about to, or that you have just been doing such a thing.
- Talk about what is in front of you both: the weather, the work you can see, the other person, an ache, the food, a bit of gossip. A sentence or two at a time, the way people talk over a fence.
- A greeting is a whole thing to say on its own: "Morning.", "You all right?", "Hey." - and a nod back is an answer."""

TALK_RULES = """=== HOW PEOPLE TALK ===
- Don't end a line on a question, or hand the turn to someone by name, unless you really want an answer.
- When someone says something, react to it the way a person would rather than quizzing them back."""

class Context:
    """Holds the context of a conversation
    """
    TOKEN_LIMIT_PERCENT: float = 0.45
    
    # Language code to full name mapping for LLM prompts
    LANGUAGE_CODE_TO_NAME = {
        'en': 'English', 'ar': 'Arabic', 'cs': 'Czech', 'da': 'Danish', 'de': 'German',
        'el': 'Greek', 'es': 'Spanish', 'fi': 'Finnish', 'fr': 'French', 'hi': 'Hindi',
        'hu': 'Hungarian', 'it': 'Italian', 'ja': 'Japanese', 'ko': 'Korean', 'nl': 'Dutch',
        'pl': 'Polish', 'pt': 'Portuguese', 'ro': 'Romanian', 'ru': 'Russian', 'sv': 'Swedish',
        'sw': 'Swahili', 'uk': 'Ukrainian', 'ha': 'Hausa', 'tr': 'Turkish', 'vi': 'Vietnamese',
        'yo': 'Yoruba', 'zh': 'Chinese', 'zh-cn': 'Chinese', 'sk': 'Slovak'
    }

    @utils.time_it
    def __init__(self, world_id: str, config: ConfigLoader, client: LLMClient, rememberer: Remembering, language: dict[Hashable, str], conversation_db=None) -> None:
        self.__world_id = world_id
        self.__hourly_time = config.hourly_time
        self.__prev_game_time: tuple[str | None, str] | None = None
        self.__npcs_in_conversation: Characters = Characters()
        self.__config: ConfigLoader = config
        self.__client: LLMClient = client
        self.__rememberer: Remembering = rememberer
        self.__conversation_db = conversation_db
        self.__language: dict[Hashable, str] = language
        self.__weather: str = ""
        self.__config_settings: dict[str, Any] = {}
        self.__custom_context_values: dict[str, Any] = {}
        self.__ingame_time: int = 12
        self.__game_days: float = 1.0  # Full game timestamp (days.fraction)
        self.__ingame_events: list[str] = []
        # who left the conversation and has not come back: named in every prompt after
        self.__gone: list[str] = []
        # Overheard vanilla lines gathered since the last player turn. They
        # arrive per poll, and the game polls several times between turns.
        self.__overheard_lines: list[str] = []
        self.__vision_hints: str = ''
        self.__have_actors_changed: bool = False
        self.__game_context_changed: bool = False
        self.__game: GameEnum = config.game
        self.__prev_nearby_npc_names: list[str] = []  # Cache for nearby NPC names
        self.__cached_player_character: Character | None = None

        self.__prev_location: str | None = None
        from src.location_settle import LocationSettle
        self.__location_settle = LocationSettle()     # one settled place, see src/location_settle.py
        if self.__game.base_game == GameEnum.FALLOUT4:
            self.__location: str = 'the Commonwealth'
        else:
            self.__location: str = "Skyrim"

    @property
    def world_id(self) -> str:
        return self.__world_id

    @property
    def cached_player_character(self) -> 'Character | None':
        return self.__cached_player_character

    def seed_cached_player_character(self, player: 'Character | None'):
        """Carries the player over from an earlier conversation.

        A Context is built fresh for every conversation, and the player is only
        cached when the game sends them as a participant. A radiant conversation
        is two NPCs and nobody else, so without this there is never a player to
        add when one speaks into it, and joining one silently does nothing.

        Never overwrites a player the game has actually sent for this
        conversation — that one is current, this one is only remembered.
        """
        if player and not self.__cached_player_character:
            self.__cached_player_character = player

    @property
    def npcs_in_conversation(self) -> Characters:
        return self.__npcs_in_conversation
    
    @property
    def config(self) -> ConfigLoader:
        return self.__config

    @property
    def prompt_multinpc(self) -> str:
        return self.__config.multi_npc_prompt
    
    @property
    def location(self) -> str:
        return self.__location
    
    @property
    def language(self) -> dict[Hashable, str]:
        return self.__language
    
    @location.setter
    def location(self, value: str):
        self.__location = value

    @property
    def ingame_time(self) -> int:
        return self.__ingame_time
    
    @ingame_time.setter
    def ingame_time(self, value: int):
        self.__ingame_time = value

    @property
    def game_days(self) -> float:
        return self.__game_days

    @property
    def have_actors_changed(self) -> bool:
        return self.__have_actors_changed
    
    @have_actors_changed.setter
    def have_actors_changed(self, value: bool):
        self.__have_actors_changed = value

    @property
    def game_context_changed(self) -> bool:
        return self.__game_context_changed
    
    @game_context_changed.setter
    def game_context_changed(self, value: bool):
        self.__game_context_changed = value

    def get_config_setting(self, key: str) -> Any | None:
        if self.__config_settings.__contains__(key):
            return self.__config_settings[key]
        return None
    @property
    def vision_hints(self) -> dict[Hashable, str]:
        return self.__vision_hints
    
    @utils.time_it
    def set_vision_hints(self, names: str, distances: str):
        def get_category(distance):
            if distance < 150:
                return "very close"
            elif distance < 500:
                return "close"
            elif distance < 1000:
                return "medium distance"
            elif distance < 2500:
                return "far"
            else:
                return "very far"
        
        # Wire strings: "[]" splits to [""], and float("") took the whole
        # conversation down with reply_type: error. Keep
        # only the pairs whose distance actually parses.
        raw_names = [x.strip('[]').strip() for x in (names or "").split(',')]
        pairs = []
        for name, raw in zip(raw_names, (distances or "").split(',')):
            try:
                if name:
                    pairs.append((float(raw.strip('[]')), name))
            except (TypeError, ValueError):
                continue
        if not pairs:
            self.__vision_hints = ""
            return
        pairs.sort()
        descriptions = [f"{name} ({get_category(dist)})" for dist, name in pairs]
        self.__vision_hints = "Characters currently in view: " + ", ".join(descriptions)

    @utils.time_it
    def set_call_aircraft(self, text: str) -> None:
        """What the pilot on the radio is told of her aircraft, set as the call connects: it came with the first
        request after the connection, and her first answer had none of it."""
        if self.__custom_context_values is None:
            self.__custom_context_values = {}
        self.__custom_context_values["mantella_call_aircraft"] = text
        self.__game_context_changed = True

    def set_flight_line(self, line: str) -> None:
        """The standing flight line, replaced within a turn: the word was given after this request's line was made."""
        if self.__custom_context_values is None:
            self.__custom_context_values = {}
        self.__custom_context_values[communication_constants.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE] = line
        self.__game_context_changed = True

    def get_custom_context_value(self, key: str) -> Any | None:
        if self.__custom_context_values and key in self.__custom_context_values:
            return self.__custom_context_values[key]
        return None

    def get_game_context(self, days_since_last_spoke: float | None = None,
                         radiant: bool = False) -> str:
        """Build complete game context string from custom context values.

        Includes: situation, danger, player state, NPC state, nearby NPCs, settlement, quests.
        Returns content WITHOUT wrapper tags - the prompt template provides those.
        """
        sections = []

        # === TIME SINCE LAST CONVERSATION ===
        if days_since_last_spoke is not None and days_since_last_spoke >= 7:
            days = int(days_since_last_spoke)
            if not radiant:
                sections.append(f"You last spoke to the player {days} days ago.")
        
        # Everything Papyrus reports about the surroundings is the PLAYER's:
        # their location, danger, hazards, settlement, who is standing near
        # them, what they are wearing. On a handset call the other party is
        # somewhere else and can see none of it. The events were filtered
        # for calls long ago (src/radio_isolation.py); these sections were
        # not, and a callee was told "You are at <player's location> ... trust
        # this over anything your memories suggest" while their contact entry
        # named somewhere else. Time of day is the one thing the
        # two ends share.
        on_a_call = self.__is_radio_call()

        # === WHERE YOU ARE === (calls only: the callee's own whereabouts)
        if on_a_call:
            from src.callee_context import describe_callee
            raw_callee = self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE)
            where = describe_callee(raw_callee, fallback_location=self.__callee_last_seen())
            try:
                state_now = int(self.get_custom_context_value(
                    communication_constants.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE))
            except (TypeError, ValueError):
                state_now = -1
            if self.get_custom_context_value("mantella_call_aircraft") and 1 <= state_now <= 4:
                # the pilot on the radio, her aircraft up: the game places her by the ground below ("You are at
                # The Slog") - she answered "I'm at The Slog, just hanging around" while she patrolled
                from src.callee_context import parse_callee_state
                below = parse_callee_state(raw_callee)
                over = below.get("at") or below.get("near") or ""
                where = (f"You are aboard your vertibird, in the air{' over ' + over if over else ''}, flying it. "
                         f"The player is somewhere else, on the other end of the radio. Asked where you are, you are "
                         f"in the air - not on the ground.")
            if where:
                sections.append("=== WHERE YOU ARE ===\n" + where)

        # === SITUATION ===
        situation_parts = []

        # Location info (from location type context or fallback to regular location)
        loc_context = self.get_custom_context_value(communication_constants.KEY_CONTEXT_LOCATION_TYPE)
        if loc_context and not on_a_call:
            loc_info = self._parse_location_context(loc_context)
            if loc_info:
                situation_parts.append(f"Location: {loc_info}")

        # Time
        if self.__ingame_time:
            time_str = self._format_time(self.__ingame_time)
            situation_parts.append(f"Time: {time_str}")

        # Danger context
        danger_context = self.get_custom_context_value(communication_constants.KEY_CONTEXT_DANGER)
        if on_a_call:
            pass
        elif danger_context:
            danger_info = self._parse_danger_context(danger_context)
            if danger_info:
                situation_parts.append(f"Danger: {danger_info}")
        else:
            situation_parts.append("Danger: None")

        # Environment context (hazards)
        env_context = self.get_custom_context_value(communication_constants.KEY_CONTEXT_ENVIRONMENT)
        if env_context and not on_a_call:
            env_info = self._parse_environment_context(env_context)
            if env_info:
                situation_parts.append(f"Hazards: {env_info}")

        # Who is in the room. An NPC answered a companion who was not there:
        # their memories and the companion gossip named that companion, and
        # nothing said they were absent. Absence has to be stated.
        if not on_a_call:
            singing = self.singing_names()
            present = [c.name for c in self.npcs_in_conversation.get_all_characters()
                       if c.name and c.name not in singing]
            if present:
                if len(present) == 1:
                    who = present[0]
                else:
                    who = ", ".join(present[:-1]) + " and " + present[-1]
                situation_parts.append(
                    f"Present: {who}, and no one else. Anyone else you know of is "
                    "elsewhere and cannot hear you - do not address them, answer "
                    "them, or put words in their mouth.")

        if situation_parts:
            sections.append("=== SITUATION ===\n" + "\n".join(situation_parts))

        # === PLAYER STATE ===
        player_state = self.get_custom_context_value(communication_constants.KEY_CONTEXT_PLAYER_STATE)
        if on_a_call:
            player_state = None
        state_info = self._parse_player_state(player_state) if player_state else ""
        # this game reports the state as an event, not as that value: the whisper
        # line comes from the flag the event set (set_player_sneaking)
        if self.player_sneaking and not on_a_call and self.WHISPER_LINE not in state_info:
            state_info = (state_info + "\n" if state_info else "") + self.WHISPER_LINE
        if state_info:
            # Add player effects if available
            effects = self.get_custom_context_value(communication_constants.KEY_CONTEXT_PLAYER_EFFECTS)
            if effects:
                effects_info = self._parse_player_effects(effects)
                if effects_info:
                    state_info += f"\nActive effects: {effects_info}"
            if not radiant:
                sections.append("=== PLAYER STATE ===\n" + state_info)
        
        # === SETTLEMENT ===
        settlement_context = self.get_custom_context_value(communication_constants.KEY_CONTEXT_SETTLEMENT)
        if settlement_context and not on_a_call:
            logger.debug(f"Raw settlement data: {settlement_context}")
            settlement_info = self._parse_settlement_context(settlement_context)
            if settlement_info:
                sections.append("=== SETTLEMENT ===\n" + settlement_info)

        # === RADIO ===
        # A workshop-built radio the NPC can actually hear from where they are
        # standing. Papyrus reports the nearest one that is switched on; both the
        # station and the on/off state come from the base object, since Fallout 4
        # swaps a radio between paired ON/OFF activators when it is toggled.
        # Everything from here describes the PLAYER's surroundings. Someone on
        # the radio cannot hear the set playing next to the player, yet a
        # callee asked them to turn it off from miles away - the events were filtered for calls, but these prompt sections were
        # not.
        raw_radio = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NEARBY_RADIO)
        if raw_radio:
            from src.radio_context import (describe_radio, institute_is_destroyed,
                                            favourite_listener)
            from src.quest_snapshot import get_quest_snapshot
            snap = get_quest_snapshot()
            gone = institute_is_destroyed(snap.get_completed_milestones()) if snap else False
            # Your own favourite song cuts through the distance taper: the
            # registry gives each settler one and writes it into their bio,
            # which is the only place it is recorded.
            listeners = [(c.name, c.bio)
                         for c in self.npcs_in_conversation.get_all_characters()
                         if not c.is_player_character and c.bio]
            radio_info = describe_radio(
                raw_radio, institute_destroyed=gone,
                radio_call=self.__is_radio_call(),
                favourite_of=favourite_listener(raw_radio, listeners))
            if radio_info:
                sections.append("=== RADIO ===\n" + radio_info)

        # === IN FLIGHT ===
        # Where the aircraft is taking the player, set by game_manager while
        # they are aboard (src/flight_events.journey_line). A standing fact
        # in every prompt, prompted or not: as an event it reached the model
        # once per flight at most and the pilot announced touchdown halfway
        # there. Not on a radio call - the far end
        # is not in the aircraft.
        flight_line = self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE)
        if flight_line and not self.__is_radio_call():
            from src.flight_events import is_ground_line
            heading = "=== THE VERTIBIRD ===" if is_ground_line(str(flight_line)) else "=== IN FLIGHT ==="
            sections.append(heading + "\n" + str(flight_line).strip())

        # === ON STAGE ===
        # A bar singer (src/bar_singers.py) on the microphone near the player: the
        # talk goes on around the show and knows who is singing what.
        # Not on a radio call - the caller is somewhere else.
        if not self.__is_radio_call():
            from src.bar_singers import describe_stage
            stage_info = describe_stage()
            if stage_info:
                sections.append("=== ON STAGE ===\n" + stage_info)

        # === SCREEN ===
        # A Videos of the Wasteland display playing near the NPC. VOTW does not
        # expose which video is on - it lives in a script variable - so this only
        # reports that a screen is running, and what kind.
        raw_screen = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NEARBY_SCREEN)
        if raw_screen and not self.__is_radio_call():
            from src.screen_context import describe_screen
            screen_info = describe_screen(raw_screen)
            if screen_info:
                sections.append("=== SCREEN ===\n" + screen_info)

        # === WHO IS ABOARD === (scripts v120) everyone in the conversation, in or out of the
        # vertibird, and whether it is up; without it a pilot circling with the player on the ground
        # said they had landed. Not on a radio call - the far end is somewhere else.
        if not self.__is_radio_call():
            from src.flight_events import aboard_line, KEY_ACTOR_ABOARD, riders
            npcs_now = self.get_characters_excluding_player().get_all_characters()
            carried = riders(self.__custom_context_values)
            if carried is not None:
                # (scripts v199) asked of the aircraft with this request; each person's flag came with the last full
                # rebuild only
                flags = {c.prompt_name or c.name: (str(getattr(c, "game_name", "") or "").lower() in carried
                                                   or str(c.name or "").lower() in carried) for c in npcs_now}
            else:
                flags = {c.prompt_name or c.name: c.get_custom_character_value(KEY_ACTOR_ABOARD) for c in npcs_now}
            if any(v is not None for v in flags.values()):
                line = aboard_line(
                    bool(self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE)),
                    # seated in it on the pad is aboard too: the flight line is set whenever they sit in it
                    self.player_aboard(),
                    [n for n, v in flags.items() if v in (True, 1, "1", "true", "True")],
                    [n for n, v in flags.items() if v not in (True, 1, "1", "true", "True")])
                if line:
                    sections.append("=== WHO IS ABOARD ===\n" + line)

        # === THE AIRCRAFT ===
        # The pilot's chart: fuel, hull, cargo and the settlements the aircraft can set down at. The game sends it
        # only when the pilot is in the conversation or the player is seated aboard, so its presence is the gate.
        # Whether she flies is the aircraft's state as this request carries it, never the chart's.
        raw_chart = self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VB_CHART)
        if raw_chart and not self.__is_radio_call():
            from src.pilot_chart import describe_chart
            try:
                raw_state = self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE)
                flying_state = int(raw_state) if raw_state is not None else None
            except (TypeError, ValueError):
                flying_state = None
            if flying_state is not None and flying_state < 0:
                flying_state = None
            chart_info = describe_chart(raw_chart, flying_state=flying_state)
            if chart_info:
                sections.append("=== THE AIRCRAFT ===\n" + chart_info)
        elif self.__is_radio_call():
            call_aircraft = self.get_custom_context_value("mantella_call_aircraft")
            if call_aircraft:
                sections.append("=== THE AIRCRAFT ===\n" + str(call_aircraft))
            # an answered call for help: who comes to whom
            call_help = self.get_custom_context_value("mantella_call_for_help")
            if call_help:
                sections.append("=== THE CALL FOR HELP ===\n" + str(call_help))

        # === WHAT YOU ARE WEARING ===
        # Per NPC, so in a group each one knows their own outfit rather than
        # sharing a description. Without this they invent one.
        from src.worn_context import describe_worn
        worn_lines = []
        npcs_present = self.get_characters_excluding_player().get_all_characters()
        # One system message serves every NPC in a group, so "You are wearing" is
        # ambiguous there - one NPC would read a line meant for another as their own. Second
        # person only when there is exactly one of them to address.
        in_a_group = len(npcs_present) > 1
        for npc in npcs_present:
            raw_worn = npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)
            if not raw_worn:
                continue
            worn_info = describe_worn(raw_worn, subject=npc.prompt_name if in_a_group else None)
            if worn_info:
                # Under a roof or out in the open (the game's roof check,
                # scripts v77), as the game last reported it. Not the reading
                # that has held 30 s - that one is for the clothing triggers:
                # an NPC who had just walked out into the rain said "it's good
                # to be indoors", the line still waiting for the hold.
                try:
                    cover = int(npc.get_custom_character_value("mantella_actor_under_cover"))
                except (TypeError, ValueError):
                    cover = -1
                if cover in (0, 1):
                    who = f"{npc.prompt_name} is" if in_a_group else "You are"
                    worn_info += f" {who} indoors, under a roof." if cover == 1 else f" {who} outdoors, in the open."
                worn_lines.append(worn_info)
        if worn_lines:
            sections.append("=== WHAT YOU ARE WEARING ===\n" + "\n".join(worn_lines))

        # === WHAT YOU ARE CARRYING === (companions only; the game sends
        # nothing for anyone else). Same second/third-person rule as worn.
        from src.inventory_context import describe_inventory, WEAR_RULE, ITEM_RULE, POWER_ARMOUR_NOTE, in_power_armour_frame
        from src.inventory_context import move_rule, KEY_ACTOR_FRAME_NEAR, KEY_ACTOR_SITTING, SEATED
        from src.inventory_context import drunk_line, FOLLOW_RULE, KEY_ACTOR_DRINKS, KEY_ACTOR_PASSED_OUT
        carrying_lines: list[str] = []
        anyone_free_to_change = False
        anyone_sealed_in = False
        a_frame_near = False
        sealed_names: list[str] = []       # whose way out / way in the move rule names
        frame_near_names: list[str] = []
        sitting_names: list[str] = []      # (scripts v139) posture as the game reports it
        standing_names: list[str] = []
        condition_lines: list[str] = []    # drink and posture: for everyone, a pack or not
        for npc in npcs_present:
            # (v105) what they have had, when it shows; (v139) sitting or standing. Built for anyone the
            # game reports it for: inside the pack's branch, an NPC with no pack was never told they were
            # out cold, and mumbled nothing
            sit_state = npc.get_custom_character_value(KEY_ACTOR_SITTING)
            if sit_state is not None and str(sit_state) != "":
                try:
                    (sitting_names if int(sit_state) == SEATED else standing_names).append(npc.prompt_name)
                except (TypeError, ValueError):
                    pass
            had = drunk_line(npc.get_custom_character_value(KEY_ACTOR_DRINKS),
                             npc.get_custom_character_value(KEY_ACTOR_PASSED_OUT),
                             subject=npc.prompt_name if in_a_group else None)
            if had:
                condition_lines.append(had)
            raw_inv = npc.get_custom_character_value(communication_constants.KEY_ACTOR_INVENTORY)
            if not raw_inv:
                continue
            inv_info = describe_inventory(raw_inv, subject=npc.prompt_name if in_a_group else None)
            if inv_info:
                carrying_lines.append(inv_info)
                # The frame locks the outfit: no wear rule
                # for someone sealed in, a note instead. By the worn gear,
                # never the flag - see in_power_armour_frame.
                if in_power_armour_frame(npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)):
                    carrying_lines.append((f"{npc.prompt_name}: " if in_a_group else "") + POWER_ARMOUR_NOTE)
                    anyone_sealed_in = True
                    sealed_names.append(npc.prompt_name)
                else:
                    anyone_free_to_change = True
                    # (v104) a free frame within reach, as the game last reported it
                    try:
                        if int(npc.get_custom_character_value(KEY_ACTOR_FRAME_NEAR) or 0) == 1:
                            a_frame_near = True
                            frame_near_names.append(npc.prompt_name)
                    except (TypeError, ValueError):
                        pass
        if carrying_lines:
            carrying_lines.extend(condition_lines)
            # (v86) eating, drinking, a stimpak or handing something over: power armour
            # locks the outfit, not the hands
            sections.append("=== WHAT YOU ARE CARRYING ===\n" + "\n".join(carrying_lines)
                            + ("\n" + WEAR_RULE if anyone_free_to_change else "")
                            + "\n" + ITEM_RULE
                            + ("\n" + move_rule(a_frame_near, anyone_sealed_in,
                                                 enter_names=frame_near_names if in_a_group else (),
                                                 exit_names=sealed_names if in_a_group else (),
                                                 sitting_names=sitting_names, standing_names=standing_names,
                                                 you=not in_a_group)
                               if outfit_orders_items_supported() else ""))
        elif condition_lines or sitting_names or standing_names:
            from src.inventory_context import posture_line
            posture = posture_line(sitting_names, standing_names, not in_a_group)
            sections.append("=== HOW YOU ARE ===\n" + "\n".join(condition_lines + ([posture] if posture else [])))

        # === WHAT YOU HAVE FOR SALE === (scripts v179) a trader whose stock lockers the game knows from a trade
        from src.inventory_context import describe_stock, STOCK_RULE
        stock_lines = [s for s in (describe_stock(npc.get_custom_character_value(communication_constants.KEY_ACTOR_STOCK),
                                                  subject=npc.prompt_name if in_a_group else None)
                                   for npc in npcs_present) if s]
        if stock_lines:
            sections.append("=== WHAT YOU HAVE FOR SALE ===\n" + "\n".join(stock_lines) + "\n" + STOCK_RULE)

        # === YOUR FACE === (scripts v88, src/face_mood.py) - not on a radio call: nobody sees it
        if not on_a_call:
            from src.face_mood import MOOD_RULE
            sections.append("=== YOUR FACE ===\n" + MOOD_RULE)

        # === COMING ALONG === (scripts v105) [follow] / [stay]: anyone with MantellaFollow.esp
        # installed (the game reports it), companions without it - they go through the game's
        # own Followers script. Not on a call, not in a radiant chat between NPCs.
        if not on_a_call and not radiant and outfit_orders_items_supported():
            follow_ok = bool(self.get_custom_context_value("mantella_follow_ok"))
            if follow_ok or any(getattr(npc, "is_teammate", False) for npc in npcs_present):
                # someone with a job is not pulled off it: they are told so in place of the way to come along
                from src.work_context import job_that_keeps, stays_at_work_rule
                kept = [npc.prompt_name for npc in npcs_present if job_that_keeps(npc)]
                lines = [FOLLOW_RULE] if len(kept) < len(npcs_present) else []
                if kept:
                    lines.append(stays_at_work_rule(kept))
                from src.inventory_context import companion_rule, following_rule, is_companion
                following = following_rule([npc.prompt_name for npc in npcs_present
                                            if getattr(npc, "is_teammate", False) and not is_companion(npc)])
                if following:
                    lines.append(following)
                companions = companion_rule([npc.prompt_name for npc in npcs_present if is_companion(npc)])
                if companions:
                    lines.append(companions)
                sections.append("=== COMING ALONG ===\n" + "\n".join(lines))

        # === WHAT THE PLAYER IS WEARING ===
        # Sent all along - buildActorSetting runs for the player too - but only ever
        # rendered for NPCs. What someone has turned up in is the most visible thing
        # about them, and NPCs could not see it.
        player_char = self.cached_player_character
        if player_char and not on_a_call:
            raw_player_worn = player_char.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)
            if raw_player_worn:
                from src.worn_context import describe_worn as _dw
                player_worn = _dw(raw_player_worn, subject="The player")
                if player_worn:
                    sections.append("=== WHAT THE PLAYER IS WEARING ===\n" + player_worn)
        
        # === NPC STATE ===
        npc_state = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NPC_STATE)
        if npc_state and not on_a_call:
            sections.append("=== NPC STATE ===\n" + npc_state)

        # === NEARBY NPCS ===
        nearby_npcs = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NEARBY_NPCS)
        if nearby_npcs and not on_a_call:
            npcs_info = self._parse_nearby_npcs(nearby_npcs)
            if npcs_info:
                sections.append("=== NEARBY NPCS ===\n" + npcs_info)
        
        # === WHO HAS GONE ===
        # "X has left the conversation" goes out once; their lines stay in the conversation, and a minute later
        # the others asked them questions again
        if self.__gone:
            who = ", ".join(self.__gone)
            sections.append("=== WHO HAS GONE ===\n"
                            f"{who} left this conversation and can no longer hear it: nobody speaks to them or "
                            f"asks them anything, and nobody waits for them to answer. They can be talked about.")

        # === NPC RELATIONSHIP ===
        npc_role = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NPC_ROLE)
        if npc_role:
            role_info = self._parse_npc_role(npc_role)
            if role_info:
                if not radiant:
                    sections.append("=== YOUR RELATIONSHIP WITH PLAYER ===\n" + role_info)
        
        # === COMPANION AFFINITY ===
        affinity_lines = []
        for npc in self.get_characters_excluding_player().get_all_characters():
            affinity = npc.get_custom_character_value("mantella_actor_affinity")
            if affinity is not None:
                affinity = float(affinity)
                if affinity >= 1000:
                    affinity_lines.append(f"You and the player share a profound bond — deep mutual trust and loyalty.")
                elif affinity >= 750:
                    affinity_lines.append(f"You trust the player deeply. You're willing to open up about personal matters.")
                elif affinity >= 500:
                    affinity_lines.append(f"You respect the player and consider them a reliable ally.")
                elif affinity >= 250:
                    affinity_lines.append(f"You're getting to know the player. You're cautiously warming up to them.")
                elif affinity >= 0:
                    affinity_lines.append(f"You and the player are still feeling each other out. You keep things professional.")
                else:
                    affinity_lines.append(f"You're frustrated with the player's recent choices. Your patience is wearing thin.")
        if affinity_lines and not radiant:
            sections.append("=== YOUR BOND WITH THE PLAYER ===\n" + "\n".join(affinity_lines))

        # === SETTLER JOBS ===
        job_lines = []
        for npc in self.get_characters_excluding_player().get_all_characters():
            job = npc.get_custom_character_value("mantella_actor_job")
            if job:
                job_lines.append(f"{npc.prompt_name} works as a {job} at this settlement.")
                # Having a job says nothing about standing at it. A bartender who
                # walks away is still in the same settlement, so the location never
                # changes and they carry on as though still behind the bar.
                from src.work_context import describe_post
                post_line = describe_post(
                    npc.prompt_name,
                    npc.get_custom_character_value(communication_constants.KEY_ACTOR_POST))
                if post_line:
                    job_lines.append("    " + post_line)
        if job_lines:
            # A settler's only framing was the job line, so the model reached
            # for the most natural conversational move - a plan: drills at the
            # old warehouse, a run to Starlight, riding shotgun on the next
            # supply trip. The game never makes any of it happen. Say WHY they
            # stay, in their own terms, so it needs no explaining in character.
            # Companions and the pilot travel with the player; a provisioner
            # walks the routes - all excluded.
            rooted = [npc for npc in self.get_characters_excluding_player().get_all_characters()
                      if npc.get_custom_character_value("mantella_actor_job")
                      and not npc.is_teammate
                      and "provisioner" not in str(npc.get_custom_character_value("mantella_actor_job")).lower()]
            if rooted:
                job_lines.append(
                    "Settlers live here and never leave the settlement. The wasteland outside is "
                    "dangerous and they are content where they are, with work, walls and people "
                    "they know. They do not propose trips, runs, errands or expeditions anywhere "
                    "else, and never offer to come along with the player. Anything a settler plans "
                    "or does happens inside this settlement, in view of where they are standing now.")
            sections.append("=== SETTLER JOBS ===\n" + "\n".join(job_lines))

        # === NPC-TO-NPC FAMILIARITY ===
        npc_familiarity = self._get_npc_familiarity()
        if npc_familiarity:
            sections.append("=== NPC RELATIONSHIPS ===\n" + npc_familiarity)

        # === STATE OF THE COMMONWEALTH ===
        # World facts from completed milestone quests — common knowledge every
        # NPC has, settlers included.
        from src.quest_snapshot import get_quest_snapshot
        from src.world_facts import build_world_facts
        snapshot = get_quest_snapshot()
        if snapshot:
            world_facts = build_world_facts(snapshot.get_completed_milestones(),
                                            exclude_player=radiant)
            if world_facts:
                sections.append(
                    "=== STATE OF THE COMMONWEALTH ===\n"
                    "Major events everyone in the region knows about:\n" + world_facts)

        # === QUESTS ===
        quest_context = self.get_custom_context_value(communication_constants.KEY_CONTEXT_NPC_QUESTS)
        if quest_context and not radiant:
            from src.wiki.quest_context import build_quest_context
            parsed = build_quest_context(quest_context)
            if parsed:
                # "Mission" is the word in the Commonwealth; "quest" is Skyrim's, and
                # the model says whatever the prompt says.
                sections.append("=== MISSIONS ===\n"
                                "(Call these missions or jobs. Nobody here says 'quest'.)\n" + parsed)

        sections.append(TALK_RULES)
        if radiant:
            sections.append(RADIANT_TALK_RULES)
            # settlers chatting kept returning to the same few topics: what each
            # has said lately, so they move on
            try:
                from src.remember.recent_lines import recent_lines, section
                names = [c.name for c in self.get_characters_excluding_player().get_all_characters()]
                said = section(recent_lines(self.__conversation_db, self.__world_id, names))
                if said:
                    sections.append(said)
            except Exception as e:
                logger.debug(f"Recent lines skipped: {e}")

        return "\n\n".join(sections)
    
    def _parse_player_state(self, raw: str) -> str:
        """Parse player state from Papyrus format.
        
        Input: "level:15|weapon:10mm Pistol|weapon_drawn|power_armor|sneaking|in_combat|caps:1250_moderate"
        Output: Formatted player state info.
        """
        if not raw:
            return ""
        
        parts = raw.split("|")
        level = ""
        weapon = ""
        weapon_state = ""
        caps = ""
        flags = []
        
        for part in parts:
            if part.startswith("level:"):
                level = part.split(":", 1)[1]
            elif part.startswith("weapon:"):
                weapon = part.split(":", 1)[1]
            elif part == "weapon_drawn":
                weapon_state = "Drawn"
            elif part == "weapon_holstered":
                weapon_state = "Holstered"
            elif part.startswith("caps:"):
                caps_data = part.split(":", 1)[1]
                # Parse caps amount and wealth indicator
                if "_" in caps_data:
                    caps_amount, wealth = caps_data.rsplit("_", 1)
                    caps = f"{caps_amount} ({wealth})"
                else:
                    caps = caps_data
            elif part == "power_armor":
                flags.append("In Power Armor")
            elif part == "sneaking":
                flags.append("Sneaking")
            elif part == "sneaking_detected":
                flags.append("Sneaking (DETECTED!)")
            elif part == "in_combat":
                flags.append("In Combat")
            elif part == "searching":
                flags.append("Searching for enemies")
        
        lines = []
        if weapon:
            lines.append(f"Equipped: {weapon}")
        if weapon_state:
            lines.append(f"Weapon: {weapon_state}")
        
        # Level, caps and exact health/radiation are UI numbers, not observable
        # facts - an NPC reporting them knows your bank balance and can read your
        # health bar. The wounded/irradiated wording NPCs SHOULD notice is derived
        # on the Papyrus side from real thresholds instead.
        if flags:
            lines.append("Status: " + ", ".join(flags))
        if any(f.startswith("Sneaking") for f in flags):
            lines.append(self.WHISPER_LINE)

        return "\n".join(lines)

    # the voice is whispered too (src/hush.py); the words have to fit it
    WHISPER_LINE = ("The player is crouched and sneaking. Everyone here WHISPERS: a few clipped words at a time, "
                    "urgent and low - 'Quiet.' 'Over there.' 'Stay down.' - never a full, easy sentence, nothing "
                    "shouted, no exclamation marks, nothing that would give the player away.")

    def set_player_sneaking(self, value: bool) -> None:
        """Read from the game's prose state event with each player line (src/hush.py)."""
        value = bool(value)
        if value != getattr(self, "_Context__player_sneaking", False):
            self.__game_context_changed = True
        self.__player_sneaking = value

    @property
    def player_sneaking(self) -> bool:
        return bool(getattr(self, "_Context__player_sneaking", False))
    
    def _parse_nearby_npcs(self, raw: str) -> str:
        """Parse nearby NPCs. Format: name=X;distance=Y;faction=Z|name=A;distance=B"""
        if not raw:
            return ""
        
        lines = []
        for entry in raw.split("|"):
            # Parse key=value pairs
            npc = {}
            for pair in entry.split(";"):
                if "=" in pair:
                    key, value = pair.split("=", 1)
                    npc[key] = value
            
            name = npc.get("name", "")
            distance = npc.get("distance", "")
            if not name or not distance:
                continue
            
            faction = npc.get("faction", "NPC")
            line = f"- {name} ({distance} units) - {faction}"
            
            status = []
            activity = npc.get("activity", "idle").replace("_", " ")
            status.append(activity)
            
            health = npc.get("health", "healthy")
            status.append(health)
            
            if npc.get("weapon") == "drawn":
                status.append("weapon drawn")
            
            armed = npc.get("armed", "")
            if armed:
                status.append(f"armed with {armed}")
            
            line += " - " + ", ".join(status)
            
            lines.append(line)
        
        return "\n".join(lines)
    
    def _parse_npc_role(self, raw: str) -> str:
        """Parse NPC role/relationship from Papyrus format.
        
        Input: "companion|relationship:3|faction:settler|essential"
        Output: Formatted relationship info.
        """
        if not raw:
            return ""
        
        parts = raw.split("|")
        lines = []
        
        is_companion = False
        relationship = 0
        faction = ""
        flags = []
        
        for part in parts:
            if part == "companion":
                is_companion = True
            elif part.startswith("relationship:"):
                try:
                    relationship = int(part.split(":", 1)[1])
                except (TypeError, ValueError):
                    pass  # an unparseable rank is no rank

            elif part.startswith("faction:"):
                faction = part.split(":", 1)[1]
            elif part == "essential":
                flags.append("Essential")
            elif part == "bleeding_out":
                flags.append("Bleeding Out")
        
        # Relationship rank meanings
        rel_names = {
            -4: "Archnemesis", -3: "Enemy", -2: "Foe", -1: "Rival",
            0: "Acquaintance", 1: "Friend", 2: "Confidant", 3: "Ally", 4: "Lover"
        }
        
        if is_companion:
            lines.append("Role: Companion (following player)")
        
        rel_name = rel_names.get(relationship, "Unknown")
        lines.append(f"Affinity: {rel_name} ({relationship})")
        
        if faction:
            lines.append(f"Faction: {faction.title()}")
        
        if flags:
            lines.append("Status: " + ", ".join(flags))
        
        return "\n".join(lines)
    
    def _parse_location_context(self, raw: str) -> str:
        """Parse location context from Papyrus format.
        
        Input: "name:Sanctuary Hills|interior" or "exterior"
        Output: Formatted location string.
        """
        if not raw:
            return ""
        
        parts = raw.split("|")
        name = ""
        loc_type = ""
        
        for part in parts:
            if part.startswith("name:"):
                name = part.split(":", 1)[1]
            elif part in ("interior", "exterior"):
                loc_type = part
        
        result = name if name else self.__location
        if loc_type:
            result += f" ({loc_type})"
        
        return result
    
    def _format_time(self, hour: int) -> str:
        """Format hour into readable time string."""
        if hour == 0:
            return "midnight"
        elif hour == 12:
            return "noon"
        elif hour < 12:
            return f"{hour} in the morning"
        else:
            return f"{hour - 12} in the afternoon" if hour < 18 else f"{hour - 12} in the evening"
    
    def _parse_danger_context(self, raw: str) -> str:
        """Parse danger context from Papyrus format.
        
        Input: "hostiles:3|in_combat|dead_bodies:5"
        Output: Human-readable danger description.
        """
        if not raw:
            return ""
        
        parts = raw.split("|")
        danger_parts = []
        
        for part in parts:
            if part.startswith("hostiles:"):
                count = part.split(":", 1)[1]
                danger_parts.append(f"{count} hostiles nearby")
            elif part == "in_combat":
                danger_parts.append("player in combat")
            elif part == "searching":
                danger_parts.append("enemies searching")
            elif part.startswith("dead_bodies:"):
                count = part.split(":", 1)[1]
                danger_parts.append(f"{count} dead bodies nearby")
        
        return ", ".join(danger_parts) if danger_parts else ""
    
    def _parse_environment_context(self, raw: str) -> str:
        """Parse environment context from Papyrus format.
        
        Input: "radiation_high|health_low"
        Output: Human-readable environment description.
        """
        if not raw:
            return ""
        
        parts = raw.split("|")
        env_parts = []
        
        for part in parts:
            if part == "radiation_high":
                env_parts.append("High radiation zone")
            elif part == "radiation_moderate":
                env_parts.append("Moderate radiation")
            elif part == "health_low":
                env_parts.append("Player health critical")
        
        return ", ".join(env_parts) if env_parts else ""
    
    def _parse_settlement_context(self, raw: str) -> str:
        """Parse settlement context from Papyrus format into natural language.

        Input: "name:Sanctuary Hills|population:12|food:16|water:14|defense:87|power:22|beds:14|happiness:78"
        Output: Natural language description of settlement conditions.
        """
        if not raw:
            return ""

        # Parse key:value pairs
        state: dict[str, str] = {}
        for part in raw.split("|"):
            if ":" in part:
                key, val = part.split(":", 1)
                state[key] = val

        if not state:
            return ""

        def safe_int(val: str, default: int = 0) -> int:
            try:
                return int(val)
            except (ValueError, TypeError):
                return default

        name = state.get("name", "this settlement")

        # Locations that are technically settlements but shouldn't show settlement stats
        # (military bases, robot lairs, etc.)
        skip_settlement_entirely = {
            "the mechanist's lair", "mechanist's lair",
            "boston airport",
            "home plate",
        }
        if name.lower() in skip_settlement_entirely:
            return ""

        pop = safe_int(state.get("population", "0"))
        food = safe_int(state.get("food", "0"))
        water = safe_int(state.get("water", "0"))
        defense = safe_int(state.get("defense", "0"))
        beds = safe_int(state.get("beds", "0"))
        happiness = safe_int(state.get("happiness", "0"))
        power = safe_int(state.get("power", "0"))

        lines = [f"You are at {name}, a settlement owned and built by the player."]
        lines.append(f"The settlement has {pop} residents.")

        # Food assessment
        if pop > 0:
            food_ratio = food / pop
            if food_ratio >= 1.5:
                lines.append("Food is abundant — more than enough for everyone.")
            elif food_ratio >= 1.0:
                lines.append("Food supply is adequate, meeting everyone's needs.")
            elif food_ratio >= 0.5:
                lines.append("Food is tight — not quite enough to go around.")
            else:
                lines.append("Food is critically low. People are going hungry.")

        # Water assessment
        if pop > 0:
            water_ratio = water / pop
            if water_ratio >= 1.5:
                lines.append("Clean water is plentiful.")
            elif water_ratio >= 1.0:
                lines.append("Water supply is sufficient.")
            elif water_ratio >= 0.5:
                lines.append("Water is scarce — rationing may be necessary.")
            else:
                lines.append("Water is critically short.")

        # Defense assessment
        if pop > 0:
            if defense >= pop * 3:
                lines.append("The settlement is heavily fortified. Residents feel very safe.")
            elif defense >= pop:
                lines.append("Defenses are solid — enough to deter most threats.")
            elif defense >= pop * 0.5:
                lines.append("Defenses are thin. Attacks are a real concern.")
            else:
                lines.append("The settlement is barely defended. Residents are anxious about raids.")

        # Beds (workshop bed count can be unreliable — only flag major shortages)
        if pop > 0:
            if beds >= pop:
                lines.append("Everyone has a place to sleep.")
            elif beds >= pop - 2:
                pass  # Minor discrepancy, likely workshop counting error — don't mention
            else:
                lines.append("Some settlers don't have proper beds.")

        # Happiness
        if happiness >= 80:
            lines.append("Morale is high. People are content with life here.")
        elif happiness >= 60:
            lines.append("Morale is decent, though there are grumbles.")
        elif happiness >= 40:
            lines.append("Morale is low. People are unhappy with conditions.")
        else:
            lines.append("Morale is terrible. Residents are miserable and may leave.")

        # Recent attack
        last_attack_days = safe_int(state.get("last_attack_days", "-1"), -1)
        attacker = state.get("last_attack_by", "")
        by_whom = f" by {attacker}" if attacker else ""
        if last_attack_days == 0:
            lines.append(f"The settlement was attacked{by_whom} today. People are shaken and on edge.")
        elif last_attack_days == 1:
            lines.append(f"The settlement was attacked{by_whom} yesterday. Residents are still rattled.")
        elif 2 <= last_attack_days <= 3:
            lines.append(f"The settlement was attacked{by_whom} just a few days ago. Tension is still high.")
        elif 4 <= last_attack_days <= 7:
            lines.append(f"There was an attack{by_whom} on the settlement recently, within the past week.")

        # Power (only mention if notable)
        if power > 0:
            lines.append(f"The settlement has {power} units of power generation.")

        # Supply lines. Papyrus works out the direction and holds the
        # provisioner Actor itself, then used to collapse both into
        # "supply_lines:1" - so a settler was told "connected to a supply
        # network", an abstraction, rather than who hauls their surplus
        # to which settlement. Direction matters to someone living
        # here: outgoing is where their surplus goes, incoming is where
        # their food comes from, and the provisioner is a person (or a
        # robot) they watch come and go.
        #
        # "supply_out:<provisioner>><settlement>,<provisioner>><settlement>"
        # "supply_in:<provisioner><<settlement>"
        # The older boolean is still understood, so an older Papyrus build
        # keeps working.
        def routes(raw_value: str, separator: str) -> list[tuple[str, str]]:
            found = []
            for chunk in (raw_value or "").split(","):
                chunk = chunk.strip()
                if not chunk or separator not in chunk:
                    continue
                who, _, where = chunk.partition(separator)
                who, where = who.strip()[:60], where.strip()[:60]
                # Both halves required: a name with nowhere to go, or a
                # destination with nobody running it, says nothing useful.
                if who and where:
                    found.append((who, where))
            return found

        outgoing = routes(state.get("supply_out", ""), ">")
        incoming = routes(state.get("supply_in", ""), "<")
        has_detail = "supply_out" in state or "supply_in" in state

        for who, where in outgoing:
            lines.append(f"{who} runs a supply route from here to {where}, "
                         f"hauling the settlement's surplus.")
        for who, where in incoming:
            lines.append(f"{who} brings supplies here from {where}.")

        if not outgoing and not incoming:
            if has_detail:
                if pop > 5:
                    lines.append("The settlement is isolated — no supply lines connect it to other settlements.")
            else:
                supply_lines = safe_int(state.get("supply_lines", "0"))
                if supply_lines > 0:
                    lines.append("The settlement is connected to a supply network with other settlements, sharing resources.")
                elif pop > 5:
                    lines.append("The settlement is isolated — no supply lines connect it to other settlements.")

        # Recruitment beacon. Never called a "radio": the music radio is a
        # separate feature with its own proximity rules, and both appear in
        # the same prompt - "A radio beacon is broadcasting" sat a few lines
        # from what was actually playing on Diamond City Radio. Nor is it
        # called Minutemen kit, which would have settlers claiming an
        # allegiance they may not have.
        beacon = safe_int(state.get("radio", "0"))
        if beacon > 0 and pop < 5:
            lines.append("A recruitment beacon is broadcasting here, drawing new settlers to the place.")
        elif beacon == 0 and pop < 3:
            lines.append("No recruitment beacon is broadcasting — the settlement isn't drawing newcomers.")

        lines.append(
            "Use this information naturally — don't recite statistics, and don't make it the topic: "
            "mention conditions here only when they matter to what is being said."
        )

        return "\n".join(lines)
    
    def _parse_player_effects(self, raw: str) -> str:
        """Parse player effects from Papyrus format.
        
        Input: "Jet|Psycho|Well Rested"
        Output: Comma-separated effects.
        """
        if not raw:
            return ""
        
        effects = raw.split("|")
        return ", ".join(effects) if effects else ""

    @utils.time_it
    def get_context_ingame_events(self) -> list[str]:
        # Filtered HERE rather than at each of the nineteen append sites:
        # events describing the player's surroundings are generated in this
        # class too (combat state, interruptions, weather, location), not
        # only received from the game, so filtering the incoming list alone
        # still leaked them to someone on the radio, who then asked about
        # the player's fight during a call.
        # Memoised against the raw list. Reading is not supposed to change
        # anything, but the radio filter spends a 60s cooldown to emit its
        # "you can hear gunfire" line - and this is called twice in a turn,
        # once only to ask whether anything is pending. The asking call was
        # consuming the line and the building call got nothing.
        snapshot = tuple(self.__ingame_events)
        cache = getattr(self, "_Context__ingame_events_cache", None)
        if cache is not None and cache[0] == snapshot:
            return list(cache[1])
        from src.radio_isolation import events_for_radio_call
        filtered = list(events_for_radio_call(list(self.__ingame_events),
                                              self.__is_radio_call()) or [])
        self.__ingame_events_cache = (snapshot, filtered)
        # A copy: the caller appends "Interrupting..." to what it is given.
        return list(filtered)

    def is_radio_call(self) -> bool:
        """Whether this conversation is happening over the handset."""
        from src.http.communication_constants import communication_constants as _cc
        return bool(self.get_custom_context_value(
            _cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL))

    def __is_radio_call(self) -> bool:
        return self.is_radio_call()

    def player_aboard(self) -> bool:
        """The player is in the vertibird: flying, or seated in it on the pad (a flight's line is set as they sit)."""
        return bool(self.get_custom_context_value(communication_constants.KEY_CONTEXT_IS_FLYING)
                    or self._aboard_flight_line())

    def _aboard_flight_line(self) -> bool:
        """The flight line is set on the ground too (the ground line): only a flight's line means aboard."""
        from src.flight_events import is_ground_line
        line = self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE)
        return bool(line) and not is_ground_line(str(line))

    def __callee_last_seen(self) -> str:
        """The dialled contact's last sighting, recorded on the relay when
        the call was put through - the fallback for where they are until
        the game reports it."""
        from src.radio_contacts import CALLEE_LAST_SEEN_KEY
        for character in self.get_characters_excluding_player().get_all_characters():
            seen = character.get_custom_character_value(CALLEE_LAST_SEEN_KEY)
            if seen:
                return str(seen)
        return ""
    
    def add_overheard(self, lines) -> None:
        """Fold overheard vanilla dialogue into ONE background-chatter event
        for the turn.

        The capture is handed over on every poll, and the game polls several
        times between two player lines, so each batch used to become its own
        framed event: several "Background chatter..." notices in one prompt,
        each eating one of the five event slots.
        New lines are merged into the notice already pending; lines seen this
        turn are not repeated.
        """
        from src.subtitle_feed import frame_overheard
        # Lazily: tests build a Context without __init__.
        if getattr(self, "_Context__overheard_lines", None) is None:
            self.__overheard_lines = []
        new_lines = [str(l) for l in (lines or []) if l and str(l) not in self.__overheard_lines]
        if not new_lines:
            return
        previous = frame_overheard(self.__overheard_lines) if self.__overheard_lines else None
        self.__overheard_lines.extend(new_lines)
        framed = frame_overheard(self.__overheard_lines)
        if previous is not None and previous in self.__ingame_events:
            self.__ingame_events[self.__ingame_events.index(previous)] = framed
        else:
            self.__ingame_events.append(framed)

    @utils.time_it
    def clear_context_ingame_events(self):
        self.__ingame_events.clear()
        overheard = getattr(self, "_Context__overheard_lines", None)
        if overheard is not None:
            overheard.clear()
        # Everything the game had accumulated by now has been handed to the
        # model; the same array coming back on the next poll is not news.
        self.__game_events_delivered = list(getattr(self, "_Context__game_events_latest", None) or [])
        self.__ingame_events_cache = None

    def add_ingame_event(self, text: str):
        """An event raised on this side - the pilot's flight read-back,
        for one - rides out with the next prompt like the game's own."""
        if text and str(text).strip():
            self.__ingame_events.append(str(text).strip())
            self.__ingame_events_cache = None

    @utils.time_it
    def add_or_update_characters(self, new_list_of_npcs: list[Character]) -> list[Character]:
        removed_npcs = []
        for npc in new_list_of_npcs:
            if npc.is_player_character:
                self.__cached_player_character = npc
            if not self.__npcs_in_conversation.contains_character(npc):
                self.__npcs_in_conversation.add_or_update_character(npc)
                if npc.name in self.__gone:
                    self.__gone.remove(npc.name)
                if not npc.is_player_character and not _is_radio_relay(npc):
                    if npc.is_generic_npc and npc.game_name != npc.prompt_name:
                        self.__ingame_events.append(f"The {npc.game_name} nearby is named {npc.prompt_name}. {npc.prompt_name} has joined the conversation.")
                    else:
                        self.__ingame_events.append(f"{npc.prompt_name} has joined the conversation.")
                self.__have_actors_changed = True
            else:
                #check for updates in the transient stats and generate update events
                self.__update_ingame_events_on_npc_change(npc)
                self.__npcs_in_conversation.add_or_update_character(npc)
        for npc in self.__npcs_in_conversation.get_all_characters():
            if npc.is_player_character:
                # The game decides who is in a conversation, and it does not know
                # the player joined a radiant one — that happens entirely on this
                # side. It therefore keeps sending only the NPCs, and taking that
                # as the player having left dropped them again seconds after they
                # spoke, reverting the conversation to radiant mid-reply. Once in,
                # the player stays until the conversation ends.
                continue
            if not npc in new_list_of_npcs:
                removed_npcs.append(npc)
                self.__remove_character(npc)
        return removed_npcs
    
    @utils.time_it
    def remove_character(self, npc: Character):
        if self.__npcs_in_conversation.contains_character(npc):
            self.__remove_character(npc)
    
    @utils.time_it
    def __remove_character(self, npc: Character):
        self.__npcs_in_conversation.remove_character(npc)
        if not _is_radio_relay(npc):
            self.__ingame_events.append(f"{npc.name} has left the conversation.")
            if not npc.is_player_character and npc.name not in self.__gone:
                self.__gone.append(npc.name)
        self.__have_actors_changed = True

    @utils.time_it
    def get_time_group(self) -> str:
        return get_time_group(self.__ingame_time)
    
    @utils.time_it
    def update_context(self, location: str | None, in_game_time: int | None, custom_ingame_events: list[str] | None, weather: str | None, npcs_nearby: list[dict[str, Any]] | None, custom_context_values: dict[str, Any], config_settings: dict[str, Any] | None, game_days: float | None = None, airborne: bool = False):
        # `airborne` is game_manager's DECIDED flight gate (debounced aboard
        # flag, no radio call), not the raw per-poll value. The events this
        # method generates itself - radio, screen, location changes - are
        # created after game_manager's airborne filter has run, so they took
        # a side door past it: a settlement radio heard on the pad went out
        # 90 s later mid-flight beside the flight line, and NPCs discussed
        # the song. Aboard, none
        # of that is audible or visible; the radio/screen the crew heard on
        # the ground is forgotten silently, so the next ground poll neither
        # announces a phantom "switched off" nor misses a real radio there.
        # Remembered for the combat-state events, which are generated when
        # the actor list is refreshed rather than here.
        self.__airborne = bool(airborne)
        if airborne and custom_context_values:
            custom_context_values = dict(custom_context_values)
            for key in (communication_constants.KEY_CONTEXT_NEARBY_RADIO,
                        communication_constants.KEY_CONTEXT_NEARBY_SCREEN):
                if key in custom_context_values:
                    custom_context_values[key] = ""
        # Check if game context (quests, settlement, etc.) is newly available
        old_quest_context = self.__custom_context_values.get(communication_constants.KEY_CONTEXT_NPC_QUESTS) if self.__custom_context_values else None
        new_quest_context = custom_context_values.get(communication_constants.KEY_CONTEXT_NPC_QUESTS) if custom_context_values else None
        if new_quest_context and new_quest_context != old_quest_context:
            self.__game_context_changed = True
            logger.info(f"Game context updated with quest info: {new_quest_context}")

        # Player state carries things anyone standing there would notice - power
        # armour, a drawn weapon, sneaking - alongside things they would not, like
        # caps and level. It was read when building a prompt but never compared, so
        # climbing into power armour never reached an NPC mid-conversation. Compare
        # only the noticeable flags, or caps ticking up would rebuild constantly.
        def _visible_state(raw):
            if not raw:
                return frozenset()
            ignored = ("caps:", "level:")
            return frozenset(p for p in str(raw).split("|")
                             if p and not p.startswith(ignored))
        old_state = self.__custom_context_values.get(communication_constants.KEY_CONTEXT_PLAYER_STATE) if self.__custom_context_values else None
        new_state = custom_context_values.get(communication_constants.KEY_CONTEXT_PLAYER_STATE) if custom_context_values else None
        if new_state is not None and _visible_state(new_state) != _visible_state(old_state):
            self.__game_context_changed = True

        # A radio going off has to be ANNOUNCED, not merely un-mentioned. Dropping
        # the section leaves the prompt silent on the subject, which reads exactly
        # like nothing having changed - NPCs kept discussing the track that had been
        # playing long after it stopped. But only a set BESIDE the player counts,
        # and only once in five minutes: a bare station comparison turned every
        # walk across the 20 m sweep edge into "switched off" / "switched on"
        # (dozens of times a session; see RadioSwitchWatch).
        old_radio = self.__custom_context_values.get(communication_constants.KEY_CONTEXT_NEARBY_RADIO) if self.__custom_context_values else None
        new_radio = custom_context_values.get(communication_constants.KEY_CONTEXT_NEARBY_RADIO) if custom_context_values else None
        from src.radio_context import RadioSwitchWatch, prompt_reading
        watch = getattr(self, "_radio_switch_watch", None)
        if watch is None:
            watch = self._radio_switch_watch = RadioSwitchWatch()
        if airborne:
            # The reading was blanked above. Whatever is playing where the
            # aircraft sets down is a baseline, not something switched on.
            watch.reset()
        elif new_radio is not None:
            event = watch.observe(old_radio, new_radio, now=time.monotonic())
            if event:
                self.__ingame_events.append(event)

        old_screen = self.__custom_context_values.get(communication_constants.KEY_CONTEXT_NEARBY_SCREEN) if self.__custom_context_values else None
        new_screen = custom_context_values.get(communication_constants.KEY_CONTEXT_NEARBY_SCREEN) if custom_context_values else None
        if new_screen is not None and not airborne:
            # A film starting or stopping (scripts v49: only a placed video
            # counts, see screen_context). Naming the new tape matters: without
            # it an NPC told the last one was Nosferatu carries that belief
            # across the tape change.
            from src.screen_context import screen_change_event
            event = screen_change_event(old_screen, new_screen)
            if event:
                self.__ingame_events.append(event)

        # A companion changing clothes unasked: arriving at / leaving a
        # settlement, the weather turning while there. One event per
        # companion with a pack, naming what would fit; they decide in
        # character (src/outfit_triggers.py). Never in power armour.
        from src.outfit_triggers import shared_watch, Companion
        new_settle = (custom_context_values or {}).get(communication_constants.KEY_CONTEXT_IS_PLAYER_SETTLEMENT)
        from src.inventory_context import in_power_armour_frame as _in_frame
        from src import outfit_orders
        from src import addons
        if new_settle is not None:
            # Scripts v77 say so in every context; older ones never do.
            outfit_orders.set_supported(bool((custom_context_values or {}).get(outfit_orders.KEY_SUPPORTED)))
            outfit_orders.set_items_supported(bool((custom_context_values or {}).get(outfit_orders.KEY_ITEMS_SUPPORTED)))

        def _under_cover(npc) -> bool | None:
            # The game's roof check (v77): 1 under a roof, 0 open sky, else not known.
            raw = npc.get_custom_character_value(outfit_orders.KEY_ACTOR_UNDER_COVER)
            try:
                value = int(raw)
            except (TypeError, ValueError):
                return None
            return True if value == 1 else False if value == 0 else None

        companions = [Companion(npc.prompt_name,
                                npc.get_custom_character_value(communication_constants.KEY_ACTOR_INVENTORY),
                                _in_frame(npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)),
                                npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN),
                                _under_cover(npc))
                      for npc in self.__npcs_in_conversation.get_all_characters()
                      # Travelling companions only: since scripts v63 a companion
                      # at home sends their pack too, and "you have just arrived"
                      # is wrong for someone who lives there.
                      if not npc.is_player_character and npc.is_teammate]
        # Someone an add-on activity is busy with is left to it.
        busy = addons.busy_actors([c.name for c in companions])
        # Deterministic changes (re-arming on the road, covering up) need a
        # way to reach one actor: addressed orders (scripts v77), or a
        # one-on-one, where a queued action lands on the only NPC who speaks.
        # one NPC in the conversation, not one companion: with a settler
        # there too, a queued action rode on whoever spoke next
        can_act = outfit_orders.supported() or (
            len(companions) == 1
            and sum(1 for npc in self.__npcs_in_conversation.get_all_characters() if not npc.is_player_character) == 1)
        # Gone indoors or come out: the prompt's "indoors / outdoors" line is
        # stale until the prompt is rebuilt, so the game's reading changing
        # rebuilds it (the game takes a new reading every 8 s at most).
        seen = getattr(self, "_cover_seen", None)
        if seen is None:
            seen = self._cover_seen = {}
        for c in companions:
            if c.under_cover is not None:
                if seen.get(c.name) not in (None, c.under_cover):
                    logger.log(23, f"Roof check: {c.name} is now {'under a roof' if c.under_cover else 'out in the open'}")
                    self.__game_context_changed = True
                seen[c.name] = c.under_cover
        for event in shared_watch().observe(
                in_settlement=None if new_settle is None else bool(new_settle),
                weather=weather,
                in_combat=any(npc.is_in_combat for npc in self.__npcs_in_conversation.get_all_characters()),
                airborne=bool(airborne), now=time.monotonic(),
                # the settlement the player stands in by its own name (v77):
                # the map location reads "Commonwealth" in parts of one
                location=str((custom_context_values or {}).get("mantella_settlement_name") or "")
                         or location or self.__location,
                companions=companions, deterministic=can_act, busy=busy):
            logger.log(23, f"Outfit offer: {event[:90]}")
            self.__ingame_events.append(event)
        watch = shared_watch()
        if watch.pending_actions:
            from src.pending_actions import queue_action as _queue
            from src.radio_contacts import FULL_REF_ID_KEY as _full_ref
            by_name = {npc.prompt_name: npc for npc in self.__npcs_in_conversation.get_all_characters()}
            for who, action in watch.pending_actions:
                logger.log(23, f"Outfit trigger: {who} -> {action}")
                npc = by_name.get(who)
                ref = npc.get_custom_character_value(_full_ref) if npc else None
                if not outfit_orders.file_orders(ref if isinstance(ref, str) else None, [action], who):
                    # older scripts: rides on the next spoken line (one-on-one only, see can_act)
                    outfit_orders.state_for(who).last_change_at = time.monotonic()
                    _queue(action)
            watch.pending_actions.clear()
        # What a companion's own [wear: ...] really did (src/outfit_orders.plan_and_send).
        for note in outfit_orders.take_notes():
            self.__ingame_events.append(note)
        # An add-on pack following each poll's picture (who is here, where), with events for the prompt.
        for event in addons.context_update(
                [npc for npc in self.__npcs_in_conversation.get_all_characters()
                 if not npc.is_player_character and not _is_radio_relay(npc)],
                None if new_settle is None else bool(new_settle), location or self.__location):
            self.__ingame_events.append(event)

        # Radio and screen change on their own while a conversation is running -
        # Diamond City Radio moves to the next track every few minutes, and either
        # can be switched off. Unlike settlement stats these are things the NPC can
        # hear and see right now, so a stale prompt gets contradicted out loud: asked
        # what is playing, the LLM answers from an old line or invents a song.
        # The pilot's chart too: it arrives a poll or two after the prompt
        # was built, and without a rebuild the pilot never saw it.
        # Compared on what the PROMPT would show, not the raw string: the
        # radio reading carries a distance that changes with every step (most
        # context-only rebuilds came from it), and the callee's
        # state a distance that changes as either party moves.
        from src.callee_context import normalise_for_regen
        from src.incoming_calls import aircraft_on_call_key
        _same = lambda v: v
        for key, fold in ((communication_constants.KEY_CONTEXT_NEARBY_RADIO, prompt_reading),
                          (communication_constants.KEY_CONTEXT_NEARBY_SCREEN, _same),
                          (communication_constants.KEY_CONTEXT_CUSTOMVALUES_VB_CHART, _same),
                          (communication_constants.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE, _same),
                          # the reading's age ticks every minute; only the figures count
                          ("mantella_call_aircraft", aircraft_on_call_key),
                          # set once the ring is over: a prompt built during the ring never had it
                          ("mantella_call_for_help", _same),
                          (communication_constants.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE, normalise_for_regen)):
            old_val = self.__custom_context_values.get(key) if self.__custom_context_values else None
            new_val = custom_context_values.get(key) if custom_context_values else None
            if fold(new_val) != fold(old_val) and (new_val or old_val):
                self.__game_context_changed = True

        old_settlement = self.__custom_context_values.get(communication_constants.KEY_CONTEXT_SETTLEMENT) if self.__custom_context_values else None
        new_settlement = custom_context_values.get(communication_constants.KEY_CONTEXT_SETTLEMENT) if custom_context_values else None
        if new_settlement and not old_settlement:
            # Only regenerate prompt when settlement data first arrives, not on minor stat changes
            self.__game_context_changed = True
            logger.info(f"Game context updated with settlement info: {new_settlement}")
        elif new_settlement and new_settlement != old_settlement:
            # Silently update stored values without triggering expensive prompt regeneration
            logger.debug(f"Settlement stats updated (no prompt regen): {new_settlement}")
        
        self.__custom_context_values = custom_context_values

        # Store game_days if provided
        if game_days is not None:
            self.__game_days = game_days

        is_flying = custom_context_values.get(communication_constants.KEY_CONTEXT_IS_FLYING, False) if custom_context_values else False

        worldspace = custom_context_values.get(
            communication_constants.KEY_CONTEXT_WORLDSPACE, "") if custom_context_values else ""
        if location:
            location = qualify_location(location, worldspace)
            if location != '':
                self.__location = location
            else:
                if self.__game.base_game == GameEnum.FALLOUT4:
                    self.__location: str = 'the Commonwealth'
                else:
                    self.__location: str = "Skyrim"
            # told once it has settled, with what was walked past on the way - a dense city area
            # sends a new place every few seconds, from two sources, and NPCs took it for
            # teleporting. The game's own "Current location is now" events no longer reach the model.
            from src.location_settle import KEY_PLAYER_INTERIOR
            raw_interior = (custom_context_values or {}).get(KEY_PLAYER_INTERIOR)
            # "0" / "false" as text are not True
            interior = None if raw_interior is None else str(raw_interior).strip().lower() in ("1", "true", "yes")
            settled = self.__location_settle.observe(self.__location, time.time(),
                                                     airborne=bool(is_flying or airborne), interior=interior)
            self.__prev_location = self.__location
            if settled:
                self.__ingame_events.append(settled)
        
        if in_game_time:
            self.__ingame_time = in_game_time
            in_game_time_twelve_hour = in_game_time - 12 if in_game_time > 12 else in_game_time
            if self.__hourly_time:
                current_time: tuple[str | None, str] = str(in_game_time_twelve_hour), get_time_group(in_game_time)
            else:
                current_time: tuple[str | None, str] = None, get_time_group(in_game_time)

            if (current_time != self.__prev_game_time) and (self.__prev_game_time != None):
                self.__prev_game_time = current_time
                if self.__hourly_time:
                    self.__ingame_events.append(f"The time is {current_time[0]} {current_time[1]}.")
                else:
                    self.__ingame_events.append(f"The conversation now takes place {current_time[1]}.")

        if weather != self.__weather and weather is not None:
            if self.__weather != "":
                self.__ingame_events.append(weather)
            self.__weather = weather

        # Update nearby NPCs in the Characters manager
        self.__npcs_in_conversation.set_nearby_npcs(npcs_nearby)
        
        # Add vision hints to in-game events
        self.__vision_hints = ''
        if self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSNAMEARRAY) and self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSDISTANCEARRAY):
            self.set_vision_hints(
                str(self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSNAMEARRAY)), 
                str(self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSDISTANCEARRAY)))
            self.__ingame_events.append(self.__vision_hints)
        elif npcs_nearby:
            # Sort by distance and list names (nearest to furthest)
            sorted_npcs = sorted(npcs_nearby, key=lambda x: float(x.get('distance', 0)))
            nearby_names = [npc['name'] for npc in sorted_npcs if 'name' in npc]
            # Only add event if the set of nearby NPCs has changed (not just order)
            if nearby_names and set(nearby_names) != set(self.__prev_nearby_npc_names):
                self.__vision_hints = "Characters nearby (from nearest to furthest): " + ", ".join(nearby_names)
                self.__ingame_events.append(self.__vision_hints)
                self.__prev_nearby_npc_names = nearby_names

        if custom_ingame_events:
            # Filter out noise events that are just game mechanics
            _NOISE_KEYWORDS = ['power armor', 't-45', 't-51', 't-60', 'x-01', 'raider power',
                               'fusion core', 'power armor frame']
            # The game re-sends its WHOLE accumulated event array on every
            # poll and only clears it when the player speaks. Between two
            # player lines that array came back on every poll and every
            # unprompted NPC turn saw "The player stood up from a Chair"
            # again - the characters would not stop remarking on the chair.
            # Only what the array has grown by
            # since the last time it was handed to the model is new.
            raw = [str(e) for e in custom_ingame_events]
            delivered = getattr(self, "_Context__game_events_delivered", None) or []
            if delivered and raw[:len(delivered)] == delivered:
                fresh = raw[len(delivered):]
            else:
                fresh = raw
            self.__game_events_latest = raw
            from src import game_facts
            for event in fresh:
                if game_facts.is_fact(event):
                    # (scripts v178) a fact in the game's fixed shape: worded here, or left out
                    game_facts.add_worded(self.__ingame_events, event)
                    continue
                event_lower = event.lower()
                if any(kw in event_lower for kw in _NOISE_KEYWORDS):
                    continue
                if event in self.__ingame_events:
                    # The same furniture event twice in one poll carries nothing.
                    continue
                self.__ingame_events.append(event)

        if config_settings:
            self.__config_settings = config_settings
    
    @utils.time_it
    def __update_ingame_events_on_npc_change(self, npc: Character):
        current_stats: Character = self.__npcs_in_conversation.get_character_by_name(npc.name)
        #Is in Combat
        if current_stats.is_in_combat != npc.is_in_combat:
            name = 'The player' if npc.is_player_character else npc.name
            if getattr(self, "_Context__airborne", False):
                # Aboard, an actor's combat flag only means the pilot's AI has
                # noticed a creature on the ground - nothing fired, and the
                # crew still narrated hostiles on their tail and a firefight.
                # It is not an event the people
                # in the cabin can perceive, so nothing is said either way.
                pass
            elif npc.is_in_combat:
                self.__ingame_events.append(f"{name} is now in combat!")
            else:
                self.__ingame_events.append(f"{name} is no longer in combat.")
        # Worn gear is copied onto the character every poll but was never
        # compared, so an NPC changing clothes or climbing out of a suit
        # mid-conversation kept the outfit the prompt was built with. Same
        # shape as the player-state diff in update_context. A blank string
        # means the actor is not loaded, not that they are unclothed: it never
        # counts as a change, and the first real value after a blank does.
        old_worn = current_stats.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)
        new_worn = npc.get_custom_character_value(communication_constants.KEY_ACTOR_WORN)
        if new_worn and str(new_worn) != str(old_worn or ""):
            self.__game_context_changed = True
        # Carried items: by NAME only. Counts tick (ammo spent, a stimpak
        # used) and would rebuild the prompt on every scan; a new item or
        # one gone is what changes what the NPC can say or wear.
        from src.inventory_context import inventory_names
        old_inv = current_stats.get_custom_character_value(communication_constants.KEY_ACTOR_INVENTORY)
        new_inv = npc.get_custom_character_value(communication_constants.KEY_ACTOR_INVENTORY)
        if new_inv and inventory_names(new_inv) != inventory_names(old_inv):
            self.__game_context_changed = True
        # (v104) a free power armour frame coming within reach, or going: the rule offering
        # it is in the prompt. Scripts without the value never set it, and the first value
        # after none is not a change.
        from src.inventory_context import KEY_ACTOR_FRAME_NEAR
        old_frame = current_stats.get_custom_character_value(KEY_ACTOR_FRAME_NEAR)
        new_frame = npc.get_custom_character_value(KEY_ACTOR_FRAME_NEAR)
        if old_frame is not None and new_frame is not None and str(new_frame) != str(old_frame):
            logger.log(23, f"Power armour frame {'within reach of' if str(new_frame) == '1' else 'gone from'} {npc.name}")
            self.__game_context_changed = True
        # boarding or leaving the vertibird changes the WHO IS ABOARD section
        old_aboard = current_stats.get_custom_character_value("mantella_actor_aboard")
        new_aboard = npc.get_custom_character_value("mantella_actor_aboard")
        if new_aboard is not None and str(new_aboard) != str(old_aboard):
            self.__game_context_changed = True
        # (v105) sobering up or getting drunker: the line in the prompt changes by tier
        from src.inventory_context import drunk_tier, KEY_ACTOR_DRINKS, KEY_ACTOR_PASSED_OUT
        old_tier = drunk_tier(current_stats.get_custom_character_value(KEY_ACTOR_DRINKS),
                              current_stats.get_custom_character_value(KEY_ACTOR_PASSED_OUT))
        new_tier = drunk_tier(npc.get_custom_character_value(KEY_ACTOR_DRINKS),
                              npc.get_custom_character_value(KEY_ACTOR_PASSED_OUT))
        if new_tier != old_tier:
            # five tiers since blind drunk was split from out cold; a tuple index out of
            # range here kills every continue request
            logger.log(23, f"Drink: {npc.name} is now {('sober', 'tipsy', 'drunk', 'blind drunk', 'out cold')[new_tier]}")
            self.__game_context_changed = True
        #update custom  values
        try:
            if (current_stats.get_custom_character_value("mantella_actor_pos_x") is not None and
                npc.get_custom_character_value("mantella_actor_pos_x") is not None and
                current_stats.get_custom_character_value("mantella_actor_pos_x") != npc.get_custom_character_value("mantella_actor_pos_x")):
                current_stats.set_custom_character_value("mantella_actor_pos_x", npc.get_custom_character_value("mantella_actor_pos_x"))

            if (current_stats.get_custom_character_value("mantella_actor_pos_y") is not None and
                npc.get_custom_character_value("mantella_actor_pos_y") is not None and
                current_stats.get_custom_character_value("mantella_actor_pos_y") != npc.get_custom_character_value("mantella_actor_pos_y")):
                current_stats.set_custom_character_value("mantella_actor_pos_y", npc.get_custom_character_value("mantella_actor_pos_y"))
        except Exception as e:
            logger.error(f"Updating custom values failed: {e}")
        if not npc.is_player_character:
            player_name = "the player"
            player = self.__npcs_in_conversation.get_player_character()
            if player:
                player_name = player.name
            #Is attacking player
            if current_stats.is_enemy != npc.is_enemy:
                if npc.is_enemy: 
                    # TODO: review if pronouns can be replaced with "they"
                    self.__ingame_events.append(f"{npc.name} is attacking {player_name}. This is either because {npc.personal_pronoun_subject} is an enemy or {player_name} has attacked {npc.personal_pronoun_object} first.")
                else:
                    self.__ingame_events.append(f"{npc.name} is no longer attacking {player_name}.")
            #Relationship rank
            if current_stats.relationship_rank != npc.relationship_rank:
                trust = self.__get_trust(npc)
                self.__ingame_events.append(f"{player_name} is now {trust} to {npc.name}.")
    
    @staticmethod
    def format_listing(listing: list[str]) -> str:
        """Returns a list of string concatenated by ',' and 'and' to be used in a text

        Args:
            listing (list[str]): the list of strings

        Returns:
            str: A natural language listing. Returns an empty string if listing is empty, returns the the string if length of listing is 1
        """
        if len(listing) == 0:
            return ""
        elif len(listing) == 1:
            return listing[0]
        else:
            return ', '.join(listing[:-1]) + ' and ' + listing[-1]
       
    @utils.time_it
    def __get_trust(self, npc: Character) -> str:
        """Calculates the trust of a NPC towards the player

        Args:
            npc (Character): the NPC to calculate the trust for

        Returns:
            str: a natural text representing the trust
        """
        trust_level = 0
        if self.__conversation_db:
            base_name = utils.remove_trailing_number(npc.name)
            trust_level = self.__conversation_db.get_message_count(self.__world_id, base_name, npc.ref_id)
        trust = 'a stranger'
        if npc.relationship_rank == 0:
            if trust_level < 1:
                trust = 'a stranger'
            elif trust_level < 10:
                trust = 'an acquaintance'
            elif trust_level < 50:
                trust = 'a friend'
            elif trust_level >= 50:
                trust = 'a close friend'
        elif npc.relationship_rank == 4:
            trust = 'a lover'
        elif npc.relationship_rank > 0:
            trust = 'a friend'
        elif npc.relationship_rank < 0:
            trust = 'an enemy'
        return trust
    
    @utils.time_it
    def __get_trusts(self) -> str:
        """Calculates the trust towards the player for all NPCs in the conversation

        Args:
            player_name (str, optional): _description_. Defaults to "". The name of the player, if empty string treated as if the player is not in the conversation

        Returns:
            str: A combined natural text describing their relationship towards the player, empty if there is no player 
        """
        # if player_name == "" or len(self.__npcs_in_conversation) < 1:
        #     return ""
        
        relationships = []
        for npc in self.get_characters_excluding_player().get_all_characters():
            trust = self.__get_trust(npc)
            relationships.append(f"{npc.prompt_name}'s {trust}")
        
        return Context.format_listing(relationships)

    def _get_npc_familiarity(self) -> str:
        """Build NPC-to-NPC relationship text based on shared conversation history."""
        if not self.__conversation_db:
            return ""

        npcs = [npc for npc in self.get_characters_excluding_player().get_all_characters() if not npc.is_player_character]
        if len(npcs) < 2:
            return ""

        lines = []
        seen_pairs = set()
        for i, npc_a in enumerate(npcs):
            name_a = utils.remove_trailing_number(npc_a.name)
            for npc_b in npcs[i+1:]:
                name_b = utils.remove_trailing_number(npc_b.name)
                pair_key = tuple(sorted([name_a, name_b]))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)

                count = self.__conversation_db.get_shared_conversation_count(
                    self.__world_id, name_a, name_b
                )
                prompt_a = npc_a.prompt_name or name_a
                prompt_b = npc_b.prompt_name or name_b
                if count >= 10:
                    lines.append(f"{prompt_a} and {prompt_b} know each other well — they've talked many times.")
                elif count >= 5:
                    lines.append(f"{prompt_a} and {prompt_b} are familiar with each other.")
                elif count >= 2:
                    lines.append(f"{prompt_a} and {prompt_b} have spoken a few times before.")
                # count 0-1: strangers, don't mention

        return "\n".join(lines)

    @utils.time_it
    def get_character_names_as_text(self, include_player: bool, include_nearby: bool = False, nearby_only: bool = False) -> str:
        """Gets the names of the NPCs in the conversation as a natural language list

        Args:
            include_player (bool): If True, includes the player in the list
            include_nearby (bool): If True, includes nearby NPCs in the list
            nearby_only (bool): If True, only includes nearby NPCs (not in conversation)

        Returns:
            str: text containing the names concatenated by ',' and 'and'
        """
        names = self.__npcs_in_conversation.get_all_names_w_nearby(
            include_player=include_player,
            include_nearby=include_nearby,
            nearby_only=nearby_only
        )
        # A participant up on the microphone is not one the model may speak
        # as while the song plays (the game refuses those lines); they stay
        # in the cast for when it ends. Never emptied: a singer alone with
        # the player is still the one to answer once the song is over.
        singing = self.singing_names()
        if singing:
            kept = [n for n in names if n not in singing]
            by_name = {c.name: c for c in self.__npcs_in_conversation.get_all_characters()}
            if any(n in by_name and not by_name[n].is_player_character for n in kept):
                names = kept
        return Context.format_listing(names)

    def singing_names(self) -> set[str]:
        """Names of the conversation's characters who are singing on the bar
        microphone right now (src/bar_singers.py); empty on a radio call."""
        if self.__is_radio_call():
            return set()
        from src.bar_singers import singing_ref_id
        ref = singing_ref_id()
        if not ref:
            return set()
        # both are the load-order-free form (the last six hex digits), compared
        # without leading zeros
        norm = lambda s: str(s or "").upper().lstrip("0") or "0"
        return {c.name for c in self.__npcs_in_conversation.get_all_characters()
                if c.name and not c.is_player_character and norm(c.ref_id) == norm(ref)}
    
    @utils.time_it
    def __get_bios_text(self) -> str:
        """Gets the bios of all characters in the conversation

        Returns:
            str: the bios concatenated together into a single string
        """
        bio_descriptions = []
        npcs_only = self.get_characters_excluding_player()
        for character in npcs_only.get_all_characters():
            if len(npcs_only) == 1:
                bio_descriptions.append(character.bio)
            else:
                bio_descriptions.append(f"{character.prompt_name}: {character.bio}")
        return "\n".join(bio_descriptions)
    
    @utils.time_it
    def __get_npc_equipment_text(self) -> str:
        """Gets the equipment description of all npcs in the conversation

        Returns:
            str: the equipment descriptions concatenated together into a single string
        """
        equipment_descriptions = []
        for character in self.get_characters_excluding_player().get_all_characters():
                equipment_descriptions.append(character.equipment.get_equipment_description(character.name))
        return " ".join(equipment_descriptions)
    
    @utils.time_it
    def __get_action_texts(self, actions: list[Action]) -> str:
        """Generates the prompt text for the available actions

        Args:
            actions (list[Action]): the list of possible actions. Already filtered for conversation type and config choices

        Returns:
            str: the text for the {actions} variable
        """
        result = ""
        for a in actions:
            if a.prompt_text:
                result += a.prompt_text.format(key=a.keyword) + "\n"
        return result
    
    @utils.time_it
    def generate_system_message(self, prompt: str, actions_for_prompt: list[Action],
                                radiant: bool = False) -> str:
        """Fills the variables in the prompt with the values calculated from the context

        Args:
            prompt (str): The conversation specific system prompt to fill
            actions_for_prompt (list[Action]): the list of possible actions

        Returns:
            str: the filled prompt
        """
        player: Character | None = self.__npcs_in_conversation.get_player_character()
        player_name = ""
        player_description = self.__config.player_character_description
        player_equipment = ""
        if player:
            player_name = player.name
            player_equipment = player.equipment.get_equipment_description('')
            game_sent_description = player.get_custom_character_value(communication_constants.KEY_ACTOR_PC_DESCRIPTION)
            if game_sent_description and game_sent_description != "":
                player_description = game_sent_description
            # the game sends the player's sex; without it the model guessed, and a woman was called "sir"
            sex = "a woman" if player.gender == 1 else "a man"
            player_description = f"{player_name} is {sex}. {player_description or ''}".strip()
        if self.npcs_in_conversation.last_added_character:
            name: str = self.npcs_in_conversation.last_added_character.prompt_name
        else:
            name = self.get_character_names_as_text(False)
        names = self.get_character_names_as_text(False)
        names_w_player = self.get_character_names_as_text(True)
        bios = self.__get_bios_text()
        trusts = self.__get_trusts()
        equipment = self.__get_npc_equipment_text()
        location = self.__location
        # Settlement context is now handled by the === SETTLEMENT === section in get_game_context()
        # Only add the simple suffix if no rich settlement data was received
        is_player_settlement = self.get_custom_context_value(communication_constants.KEY_CONTEXT_IS_PLAYER_SETTLEMENT)
        has_settlement_data = self.get_custom_context_value(communication_constants.KEY_CONTEXT_SETTLEMENT)
        if is_player_settlement and not has_settlement_data:
            location = f"{self.__location}, the player's settlement"
        self.__prev_location = self.__location
        weather = self.__weather
        if self.__is_radio_call():
            # "Your current location is {location} - trust this over anything
            # your memories suggest" went to the callee with the PLAYER's
            # location in it. On a call the placeholder is the callee's own
            # whereabouts, and the weather is the player's, so none.
            from src.callee_context import callee_location
            location = callee_location(
                self.get_custom_context_value(communication_constants.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE),
                self.__callee_last_seen())
            weather = ""
        time = self.__ingame_time - 12 if self.__ingame_time > 12 else self.__ingame_time
        time_group = get_time_group(self.__ingame_time)
        
        # Calculate current day number from game_days
        current_day = int(self.__game_days) if self.__game_days > 1 else 1
        
        if self.__hourly_time:
            self.__prev_game_time = str(time), time_group
        else:
            self.__prev_game_time = None, time_group
        # Build context hint for relevance-based memory filtering
        context_hint = " ".join(p for p in [location, names, bios] if p)

        conversation_summaries = self.__rememberer.get_prompt_text(self.get_characters_excluding_player(), self.__world_id, current_game_days=self.__game_days, context_hint=context_hint)
        
        # Only include legacy action prompts if advanced actions are disabled
        if self.get_custom_context_value("mantella_call_for_help"):
            # the caller of a call for help is not offered the way to the player
            actions_for_prompt = [a for a in actions_for_prompt if getattr(a, "identifier", "") != "mantella_npc_summon"]
        actions = self.__get_action_texts(actions_for_prompt) if not self.__config.advanced_actions_enabled else ""
        
        # Calculate days since last conversation with this NPC
        days_since = None
        if self.__game_days > 1 and self.__conversation_db:
            for char in self.get_characters_excluding_player().get_all_characters():
                base_name = utils.remove_trailing_number(char.name)
                # on a call the speaker is the relay: by name - with its ref, a pilot was
                # "last spoken to 672 days ago" although they had flown the player days before
                relay = getattr(char, "game_name", "") == "Mantella Radio"
                last_days = self.__conversation_db.get_last_conversation_game_days(
                    self.__world_id, base_name, None if relay else char.ref_id)
                if last_days is not None:
                    days_since = self.__game_days - last_days
                    break

        # Get game context (quests, etc.) from Papyrus
        game_context = self.get_game_context(days_since_last_spoke=days_since,
                                             radiant=radiant)
        has_quest_context = bool(game_context.replace(TALK_RULES, "").strip())   # the talk rules are always there
        logger.info(f"generate_system_message: game_context length = {len(game_context)}, has content = {has_quest_context}")
        
        # Character background: wiki → bio (simple priority)
        # TODO:: make it  as function? maybe only fallout4 ???
        if self.npcs_in_conversation.last_added_character:
            char = self.npcs_in_conversation.last_added_character
            char_name = char.name
            
            # Priority 1: Wiki from override file
            if char.wiki and char.wiki.strip():
                bios = char.wiki
                logger.info(f"Using wiki from override ({len(bios)} chars)")
            else:
                # Priority 2: Wiki from wiki_loader
                game_name = self.__config.game.base_game.display_name
                wiki_content = load_character_wiki(
                    char_name, game_name, 
                    strip_quests=has_quest_context, 
                    player_name=player_name
                )
                if wiki_content:
                    bios = wiki_content
                    logger.info(f"Using wiki from loader ({len(bios)} chars)")
                elif char.bio and char.bio.strip():
                    # Priority 3: Bio (fallback)
                    bios = char.bio
                    logger.info(f"Using bio as fallback ({len(bios)} chars)")

        # Wiki/bio text narrates full questlines as fact; without this caution NPCs
        # claim quest events (trips, meetings) the player hasn't reached yet.
        if bios and bios.strip():
            bios = (f"{bios}\n(Note: this background may describe missions or events that have NOT happened yet "
                    f"in this playthrough. Only treat events as having occurred if the game context, your "
                    f"memories of past conversations, or the player confirms them.)")



        # Determine conversation language - use NPC's language if set, otherwise global language
        conversation_language = self.__language['language']
        if self.npcs_in_conversation.last_added_character and self.npcs_in_conversation.last_added_character.voice_language:
            conversation_language = self.npcs_in_conversation.last_added_character.voice_language
        
        # Convert language code to full name for LLM prompt
        conversation_language_name = Context.LANGUAGE_CODE_TO_NAME.get(conversation_language, conversation_language)

        removal_content: list[tuple[str, str]] = [(bios, conversation_summaries),(bios,""),("","")]
        have_bios_been_dropped = False
        have_summaries_been_dropped = False
        logger.log(23, f'Maximum size of prompt is {self.__client.token_limit} x {self.TOKEN_LIMIT_PERCENT} = {int(round(self.__client.token_limit * self.TOKEN_LIMIT_PERCENT, 0))} tokens.')
        for content in removal_content:
            result = prompt.format(
                player_name = player_name,
                player_description = player_description,
                player_equipment = player_equipment,
                name=name,
                names=names,
                names_w_player = names_w_player,
                bio=content[0],
                bios=content[0], 
                trust=trusts,
                equipment = equipment,
                location=location,
                weather = weather,
                time=time,
                current_day=current_day,
                time_group=time_group, 
                language=conversation_language_name, 
                conversation_summary=content[1],
                conversation_summaries=content[1],
                actions = actions,
                wiki = "",  # Deprecated: kept for backwards compatibility, content now in {bio}
                game_context = game_context
                )
            if self.__client.is_too_long(result, self.TOKEN_LIMIT_PERCENT):
                if content[0] != "":
                    have_summaries_been_dropped = True
                else:
                    have_bios_been_dropped = True
            else:
                break
        
        # the whole prompt only with advanced logs: written every turn, it was most of a log
        # file that grew by tens of MB a week on a player's disk
        logger.log(23, f'Prompt sent to LLM ({self.__client.get_count_tokens(result)} tokens)')
        if logger.isEnabledFor(10):         # DEBUG: only then is the whole prompt copied for the log
            logger.debug('Prompt sent to LLM: %s', result.strip())
        if have_summaries_been_dropped and have_bios_been_dropped:
            logger.warning(f'Both the bios and summaries of the NPCs selected could not fit into the maximum prompt size of {int(round(self.__client.token_limit * self.TOKEN_LIMIT_PERCENT, 0))} tokens. NPCs will not remember previous conversations and will have limited knowledge of who they are.')
        elif have_summaries_been_dropped:
            logger.warning(f'The summaries of the NPCs selected could not fit into the maximum prompt size of {int(round(self.__client.token_limit * self.TOKEN_LIMIT_PERCENT, 0))} tokens. NPCs will not remember previous conversations.')
        return result
    
    @utils.time_it
    def get_characters_excluding_player(self) -> Characters:
        new_characters = Characters()
        for actor in self.__npcs_in_conversation.get_all_characters():
            if not actor.is_player_character:
                new_characters.add_or_update_character(actor)
        return new_characters


def outfit_orders_items_supported() -> bool:
    """(v104) whether the game's scripts take addressed item orders - a move is one."""
    from src import outfit_orders
    return outfit_orders.items_supported()
