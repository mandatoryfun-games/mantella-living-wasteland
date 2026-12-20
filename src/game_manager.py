from typing import Any, Hashable
import time
# __update_context has a local named `time` (the context time from the
# wire), which shadows the module inside that whole function body.
import time as time_module
import threading
import regex
from src.config.definitions.llm_definitions import NarrationHandlingEnum
from src.config.definitions.game_definitions import GameEnum
from src.games.equipment import Equipment, EquipmentItem
from src.radio_contacts import FULL_REF_ID_KEY
from src.games.external_character_info import external_character_info
from src.games.gameable import Gameable
from src.llm.sentence import Sentence
from src.output_manager import ChatManager
from src.remember.remembering import Remembering
from src.remember.summaries import Summaries
from src.config.config_loader import ConfigLoader
from src.llm.llm_client import LLMClient
from src.conversation.conversation import Conversation
from src.conversation.context import Context
from src.character_manager import Character
import atexit
import src.utils as utils
from src.ingame_events import filter_ingame_events
from src import addons
from src.pending_actions import queue_action, take_pending_actions

# After a transcript is handed back to the game as a TTS reply, the game
# owes it back as a player_input with text. The mic loop can fire an EMPTY
# player_input first (~100 ms after); letting it open the
# mic held the in-progress guard and the text request was skipped - 40 s of
# silence. Inside this window an empty request is answered with a no-op.
TRANSCRIPT_ECHO_WINDOW_SECONDS = 4.0
# After the pilot is told to ask where to, a place the player names within this long is the request.
ASKED_WHERE_SECONDS = 90.0
from src.flight_command import (resolve_destination, parse_settlements, is_ready, is_cancel,
                                is_correction, rules_out, PendingFlight, PlaceMemory, request_event,
                                confirmed_event, cancelled_event, no_course_event, gives_the_word,
                                said_with_the_word, already_under_way_event, still_waiting_event,
                                pilot_answers_event)
from src.subtitle_feed import SubtitleCapture
from src.http.communication_constants import communication_constants as comm_consts
from src.radio_contacts import _COMPANIONS as _RADIO_COMPANIONS
from src.vision_suppression import should_suppress_vision
from src.radio_contacts import deliver_in_head
from src.flight_events import (collapse_combat, rewrite_seat_events, events_while_airborne,
                               FlightTransition)
from src.stt import Transcriber
from src.actions.function_manager import FunctionManager

logger = utils.get_logger()
# one radio call is opened at a time: two batches of one handset answer arrive together
_RADIO_BEGIN_LOCK = threading.Lock()


class CharacterDoesNotExist(Exception):
    """Exception raised when NPC name cannot be found in skyrim_characters.csv/fallout4_characters.csv"""
    pass



# a caller who is with the player mid-call - in the pilot's own cabin, or walked up
_TOGETHER_FRAMING = (" You are right beside the player now - you can see each other and what is around you "
                     "both. You still talk over the radio headsets, but you are together.")
from src.callee_context import TOGETHER_KM

# a chart place a companion named this recently is their choice when the player then leaves it to them
COMPANION_SUGGESTION_SECONDS = 120.0
# the player's previous line named the pilot this recently: an order in this one is his, with others about
PILOT_ADDRESSED_SECONDS = 60.0
# a flight confirmed this recently is the one a second "go", or its place named again, belongs to - and for as
# long as the aircraft is in the air after it, up to the second figure
FLOWN_SECONDS = 45.0
# the aircraft's values of the last request stand in for a request that carries none this long
AIRCRAFT_FRESH_SECONDS = 120.0
# after a landing, the pilot's standing line says she flew here, not that nobody gave her a destination, this long
LANDED_RECENT_SECONDS = 600.0
# where the player last stood on the ground is the departure of a flight already up this long after
LAST_GROUND_FRESH_SECONDS = 600.0
FLOWN_FORGOTTEN_SECONDS = 900.0


class GameStateManager:
    TOKEN_LIMIT_PERCENT: float = 0.45 # not used?
    WORLD_ID_CLEANSE_REGEX: regex.Pattern = regex.compile('[^A-Za-z0-9]+')
    _singer_inbox_lock = threading.Lock()       # singer messages and the game's requests come on different threads

    @utils.time_it
    def __init__(self, game: Gameable, chat_manager: ChatManager, config: ConfigLoader, language_info: dict[Hashable, str], client: LLMClient, stt_api_file: str, api_file: str):        
        # Reports the moment of takeoff and landing; the flight line
        # only states the ongoing condition, which stops being noticed.
        self.__flight_transition = FlightTransition()
        # The bird also flies WITHOUT the player (follow/orbit/travel
        # missions); these fire from the raw airborne flag when the player is
        # not aboard, so the pilot can report arrival over sky-radio.
        # "on its mission" alone let the companions on the ground talk as if they had gone
        # up with it: the lines say who is aboard
        self.__unmanned_flight_transition = FlightTransition(
            takeoff=("The vertibird has taken off on its orders with only the pilot aboard. Nobody else "
                     "here is on it: everyone in this conversation is still on the ground, and the pilot's "
                     "voice comes over the radio."),
            landed="The vertibird has landed nearby, back from its orders. Nobody here was aboard it.")
        # "On its mission" was also said of the bird the player had just
        # called with a smoke grenade; the
        # destination FPV reports is then the player's own location, and
        # flight_events.summons_wording says so instead.
        from src.flight_events import PickupWatch
        self.__pickup_watch = PickupWatch()
        from src.overflight import Overflight
        self.__overflight = Overflight()
        # The radio handset's contact book: pilot + companions are captured
        # from every conversation while they are loaded, so a call can reach
        # them later when they are not.
        from src.radio_contacts import RadioContacts
        from src.radio_contacts import contacts_path_for
        self.__radio_contacts = RadioContacts(
            path=contacts_path_for(config.save_folder))
        # Someone calling the player (scripts v86): the idle game asks, the server picks
        # the caller; an answered offer turns the next handset call into theirs.
        from src.incoming_calls import IncomingCalls
        self.__incoming_calls = IncomingCalls(config.save_folder,
                                              checkin_days=getattr(config, "radio_checkin_days", 3.0),
                                              calls_per_day=getattr(config, "radio_calls_per_day", 1))
        self.__incoming_calls.hooks_for = self._call_hooks
        # (open mic, phase 1) the live link knows settlers by the names given here
        from src import live_link as _live
        _live.live_link.alias_for = lambda ref: _live.registry_alias(
            getattr(self.__game, '_generic_npc_registry', None) if self.__game else None, ref)
        # (open mic, phase 2) between conversations the microphone stays open and what it hears is logged; begun by
        # the plugin's first picture, so without the plugin nothing changes
        from src.idle_mic import IdleMic
        # a manager is built anew when the settings are saved: the one before it must not go on listening
        # beside this one (every sentence was then heard twice)
        for earlier in IdleMic.started():
            earlier.stop()
        self.idle_mic = IdleMic(get_stt=self._open_mic_stt, in_conversation=lambda: self.__talk is not None,
                                link_fresh=_live.live_link.fresh,
                                on_holding=lambda holding: setattr(_live.live_link, "idle_holding", holding),
                                prompt=self._idle_mic_prompt)
        self.__incoming_offer = None        # the answered call of the current conversation, if any
        self.__last_world_id = "default"
        self.__world_known = False          # set by the first request that carries the save's world id
        self.__locked_world: str | None = None      # the playthrough this server serves (_serve_playthrough)
        # True while the current conversation is a handset call - set from the
        # game's context flag and reset with it.
        self.__radio_call_active: bool = False
        # Who the player HAILED on the handset (a persona dict), or None while
        # the channel is open but nobody was named yet. Reset with the call.
        self.__radio_dial_target: dict | None = None
        # The switchboard for the current call: it answers first, connects
        # the caller, and drops the line when nobody matches.
        self.__radio_operator = None
        self.__radio_greeted: bool = False
        # Where the current flight started, and the last place the player
        # stood on the ground - the two ends of "flying from A to B".
        self.__flight_origin: str = ""
        self.__last_ground_location: str = ""
        # The aircraft was airborne at some point of the current framing:
        # a grounded reading after that is the landing, not the pad.
        self.__flight_seen_airborne: bool = False
        # The player's settlements, as the game reports them while seated
        # aboard the vertibird: the candidates for "take us to <settlement>".
        # Empty on the ground, so the phrase can do nothing there.
        self.__vb_settlements: list[str] = []
        # A destination the player asked for, read back by the pilot and
        # waiting for "ready" / "go" before the course is set.
        self.__pending_flight: PendingFlight | None = None
        # the place last flown to on the player's word, and when: (name, time)
        self.__flown: tuple[str, float] | None = None
        # The last place the player named, so "take us there" has a referent.
        self.__place_memory = PlaceMemory()
        # until when a companion's line naming a chart place is the flight request ("you pick where we go"),
        # and whose line, when the player named one ("<companion>, pick a place")
        self.__companion_picks_until: float = 0.0
        self.__companion_picker: str = ""
        # the last chart place a companion named, by whom and when: "you tell the pilot" after a companion
        # named a place means that place, not the next companion line
        self.__companion_suggested: tuple | None = None
        # the player's last line named the pilot ("<pilot>" - "Yeah?" - "circle us"): the next line is to the pilot
        self.__pilot_named_last: bool = False
        self.__pilot_named_at: float = 0.0
        # when the pilot was last told to ask the player where to: the next place named is the answer
        self.__asked_where_at: float = 0.0
        # The player aboard: as the game says, held only while the aircraft is in the air (src/flight_events.py)
        from src.flight_events import AboardWhileUp
        self.__aboard_while_up = AboardWhileUp()
        # the aircraft was in the air at the last request that said: a request held on the ground is overtaken by
        # a take-off (src/flight_command.py PendingFlight) - unless it was held with an order that takes off
        self.__aircraft_was_up: bool = False
        self.__held_with_order = None
        # the aircraft's values as the last request carried them, and when: a request that carries none (a start by
        # voice from older scripts) is completed from them while they are fresh, not read as "got out, landed"
        self.__last_aircraft: tuple[dict, float] | None = None
        # where the player last stood on the ground, and when (a departure place older than a while is unknown)
        self.__last_ground_at: float = 0.0
        # landed and still seated: where, for the next leg's departure
        self.__flight_down_at: str = ""
        # SKK Settlement Attack System's attacks, told to whoever is in the conversation (scripts v84).
        from src.distress_beacon import DistressBeacon
        self.__distress_beacon = DistressBeacon()
        # The same attacks, kept for the radio news (src/radio_news/attack_log.py).
        try:
            from src.radio_news.attack_log import AttackLog, FILE_NAME as _ATTACKS_FILE
            import os as _os
            self.__attack_log = AttackLog(_os.path.join(config.save_folder, _ATTACKS_FILE))
        except Exception as e:
            logger.warning(f"Radio news: the attack log is off: {e}")
            self.__attack_log = None
        # The player hurt: one line per real drop, not a status every turn (src/hurt_notice.py).
        from src.hurt_notice import HurtNotice
        self.__hurt_notice = HurtNotice()
        from src.affinity_events import AffinityTracker
        self.__affinity_tracker = AffinityTracker()
        self.__game: Gameable = game
        self.__config: ConfigLoader = config
        # Built now rather than on the first call: generating a wav while
        # the player is waiting for the handset to ring adds delay to
        # exactly the wrong moment. After __config is assigned, not before.
        from src.dial_tone import prepare_radio_audio
        prepare_radio_audio(config.save_folder)
        self.__language_info: dict[Hashable, str] = language_info 
        self.__client: LLMClient = client
        self.__chat_manager: ChatManager = chat_manager
        self.__rememberer: Remembering = Summaries(game, config, client, language_info['language'])
        # settler profiles are written with the same client (src/settler_profiles.py)
        from src.settler_profiles import writer as _profile_writer
        _profile_writer().configure(client=client, config=config)
        self.__talk: Conversation | None = None
        # WRVR's news, once per server start, in the background (src/radio_news/broadcast.py)
        self._start_radio_news()
        # Outlives any one conversation deliberately. A Context is rebuilt for
        # every conversation, and a radiant one is two NPCs with no player in it,
        # so without a player carried over from earlier there is nobody to add
        # when the player speaks into it.
        self.__last_player_character: Character | None = None
        self.__subtitle_capture: SubtitleCapture | None = None
        self.__mic_input: bool = False
        self.__mic_ptt: bool = False # push-to-talk
        self.__stt_api_file: str = stt_api_file
        self.__api_file: str = api_file
        self.__stt: Transcriber | None = None
        self.__stt_lock = threading.Lock()      # one microphone: the listener between conversations may make it
        self.__input_type_told = False          # the game has named its input type (a conversation's first request)
        self.__first_line: bool = True
        self.__automatic_greeting: bool = config.automatic_greeting
        self.__conv_has_narrator: bool = config.narration_handling == NarrationHandlingEnum.USE_NARRATOR
        self.__should_reload: bool = False
        self.__last_start_time: float = 0
        self.__last_start_actors: set[int] = set()
        self.__last_activity_time: float = 0
        self._player_input_lock = threading.Lock()
        self._player_input_in_progress = False
        self.__last_tts_text: str | None = None  # Track text from last mantella_tts response
        self.__last_tts_generation: int = 0       # Which conversation generation sent the TTS
        self.__transcript_returned_at: float = 0.0  # when that TTS reply went out
        self.__conversation_generation: int = 0   # Incremented on each new conversation
        self.__end_conversation_sent = threading.Event()  # Prevents duplicate end_conversation responses flooding F4SE_HTTP queue
        self.__active_quest_injected = False
        self.__quest_trigger_pending = False
        # one list of goodbyes for all: the open mic ends a conversation on the words set on the settings page
        _live.live_link.set_goodbyes(utils.parse_keywords(getattr(config, "end_conversation_keyword", "") or ""))
        # (open mic) a start by look alone is asked after first - were the words for the one looked at? - and
        # words that were for nobody are answered with the game's short cough (src/said_to_them.py)
        from src.said_to_them import SaidToThem
        self._said_to_them = SaidToThem(self._ask_model_briefly)
        _live.live_link.addressed_check = self._said_to_them
        _live.live_link.on_said_to_nobody = self._cough_for_nobody
        # (open mic) walking away acts: one of several out of earshot leaves the conversation, and one nobody
        # hears any more ends
        _live.live_link.on_left = self._open_mic_left
        _live.live_link.on_walked_away = self._open_mic_walked_away
        # the game took someone out of its conversation: their lines not yet played go (a line of one who had left
        # played half a minute later)
        _live.live_link.on_dropped_out = self._open_mic_dropped_out
        # last: the listener's first round reads the fields set above (it ran before they existed, and failed)
        _live.live_link.when_up(self.idle_mic.start)

    def _ask_model_briefly(self, asked: str) -> str | None:
        """One short question to the model, its reply back. The table's "addressed" entry names the model for
        it; without one it is the dialogue model. No request settings are changed for it: a conversation
        between others may be writing its reply through the same client at this moment."""
        from src import model_table as _model_table
        from src.llm.message_thread import message_thread
        from src.llm.messages import UserMessage
        thread = message_thread(self.__config, "You answer with one word: yes or no.")
        thread.add_message(UserMessage(self.__config, asked))
        model, _params = _model_table.for_task("addressed")
        api, key = _model_table.api_for("addressed")
        routed = {"api_override": api, "key_file_override": key} if api else {}
        return self.__client.request_call(thread, model_override=model, timeout=self._said_to_them.TIMEOUT_SECONDS, **routed)

    OPEN_MIC_LEAVE = "mantella_open_mic_leave"

    def _tell_what_was_overheard(self, talk, actors) -> None:
        """(open mic, phase 5) Whoever in this new conversation stood near while the player spoke on the radio a
        little while ago heard the player's side of the call: they are told, as something overheard, once."""
        try:
            from src.live_link import live_link, overheard_event
            others = [a for a in actors or [] if isinstance(a, dict) and not a.get(comm_consts.KEY_ACTOR_ISPLAYER)]
            heard = live_link.overheard_for([a.get(comm_consts.KEY_ACTOR_REFID) for a in others])
            if not heard or talk is None:
                return
            npcs = talk.context.npcs_in_conversation
            player = npcs.get_player_name() or "the player"
            for given, lines in heard:
                key = self._registry_ref_id(given)
                who = next((c for c in npcs.get_all_characters()
                            if not c.is_player_character and str(c.ref_id) == key), None)
                name = who.name if who is not None else next(
                    (str(a.get(comm_consts.KEY_ACTOR_NAME)) for a in others
                     if a.get(comm_consts.KEY_ACTOR_REFID) == given), "They")
                talk.context.add_ingame_event(overheard_event(name, player, lines))
                logger.log(23, f"Open mic: {name} overheard the player's side of a radio call: '{lines}'")
        except Exception as e:
            logger.debug(f"Open mic: what was overheard of a call could not be told: {e}")

    def _open_mic_left(self, form_id: str) -> None:
        """(open mic) One of several in the conversation has been out of earshot long enough: the game takes
        them out of it, on the order that rides with the next reply (as the orders addressed to one actor
        do). The game's next full request then no longer has them, and they leave Mantella's side too."""
        from src import outfit_orders as _outfit_orders
        if not _outfit_orders.file_orders(str(form_id), [self.OPEN_MIC_LEAVE]):
            logger.info(f"Open mic: {form_id} left, but the game's scripts take no addressed orders - they stay")

    def _open_mic_dropped_out(self, form_ids) -> None:
        """(open mic) The game took these out of its conversation, which goes on: their lines not yet played are
        dropped. The server learns of it otherwise only with the next full rebuild."""
        talk = self.__talk
        if talk is None:
            return
        dropped = talk.drop_lines_of(form_ids)
        if dropped:
            logger.log(23, f"Open mic: {dropped} line(s) not yet played dropped - their speakers are out of the "
                           f"conversation in the game")

    def _open_mic_walked_away(self, wait: bool = False) -> None:
        """(open mic) Nobody in the conversation has heard the player for half a minute and nothing was said:
        it ends as on a goodbye, with a parting word from the one last speaking. Done on a thread of its own
        (the parting word is written and voiced); wait: for the tests."""
        talk = self.__talk
        if talk is None:
            return

        def end():
            try:
                if self.__talk is talk:
                    logger.log(23, "Open mic: the player walked away from the conversation - it ends")
                    talk.end_quietly()
            except Exception as e:
                logger.warning(f"Open mic: the conversation walked away from could not be ended: {e}")

        if wait:
            end()
        else:
            threading.Thread(target=end, daemon=True, name="open-mic-walked-away").start()

    def _cough_for_nobody(self) -> None:
        """The player said something and nobody took it: the cue the game already plays for "no speech heard"
        (the setting that turns that one off turns this off too). Never under the test suite."""
        import os
        if os.environ.get("PYTEST_CURRENT_TEST") or not getattr(self.__config, "play_cough_sound", True):
            return
        utils.play_no_mic_input_detected_sound()

    def loaded_world(self) -> str | None:
        """The playthrough the game has said is loaded this session (a conversation start or an idle call
        check carried its id); None until it has."""
        if getattr(self, "_GameStateManager__world_known", False):
            return self.__last_world_id
        return None

    def _tell_game_world(self, world_id: str, load_check: bool = False) -> None:
        """The game keeps its settlers per playthrough (src/generic_npc_registry.py set_world), and the bar singer
        messages that waited to know which one is loaded are taken in it (src/singer_inbox.py)."""
        self._singer_inbox().world_told(world_id, lambda: self._set_game_world(world_id), load_check=load_check)

    def _singer_inbox(self):
        with self._singer_inbox_lock:
            inbox = getattr(self, "_GameStateManager__singers_waiting", None)
            if inbox is None:
                from src.singer_inbox import SingerInbox
                inbox = self.__singers_waiting = SingerInbox(self._take_singer_event, self._singer_has_act,
                                                             self._singer_gives_act_back)
            return inbox

    def _set_game_world(self, world_id: str) -> None:
        setter = getattr(self.__game, "set_world", None) if self.__game else None
        if callable(setter):
            try:
                # in the register first: what the game keeps per playthrough is looked up there. And a save loaded
                # with nobody spoken to yet is still the playthrough the pages show
                if world_id != getattr(self, "_GameStateManager__told_world", None):
                    from src import worlds
                    worlds.resolve(self.__config.save_folder, world_id)
                    self.__told_world = world_id
            except Exception as e:
                logger.warning(f"World register not updated ({e}) - world {world_id}")
            try:
                setter(world_id)
                contacts = getattr(self, "_GameStateManager__radio_contacts", None)
                if callable(getattr(contacts, "set_world", None)):
                    contacts.set_world(world_id)
            except Exception as e:
                logger.warning(f"World {world_id} not passed to the game: {e}")

    def _follow_playthrough(self, input_json: dict) -> None:
        """The server serves the playthrough loaded last. Every save of a playthrough carries the same world id,
        so a reload changes nothing; a request with no id says nothing about which is loaded."""
        if getattr(getattr(self.__config, "game", None), "base_game", None) != GameEnum.FALLOUT4:
            return
        from src import worlds
        sent = worlds.clean(str(input_json.get(comm_consts.KEY_STARTCONVERSATION_WORLDID) or ""))
        if sent:
            self._serve_playthrough(sent)

    def _serve_playthrough(self, world: str) -> None:
        """From now on this server serves `world`. Moving from another playthrough lets go of everything held in
        memory for that one - the running conversation, the game's own dialogue capture, companion affinity, the
        player's last character, the flight overhead - so none of it is carried into this one."""
        served = getattr(self, "_GameStateManager__locked_world", None)
        if world == served:
            return
        self.__locked_world = world
        if served is None:
            logger.log(23, f"This server now serves playthrough {world}")
            return
        logger.log(23, f"Playthrough {world} is loaded: this server now serves it (was {served})")
        talk = self.__talk
        if talk:
            self.__talk = None  # Null BEFORE stop_listening so player_input's stale guard fires
            if self.__stt:
                self.__stt.stop_listening()
            talk.end(async_save=True)
            from src import outfit_orders as _outfit_orders
            _outfit_orders.drop_pending("another playthrough was loaded")
            self.__last_start_time = 0
            self.__last_start_actors = set()
        capture = getattr(self, "_GameStateManager__subtitle_capture", None)
        if capture:
            # bound to the world it was made for: the next conversation makes one for this playthrough
            self.__subtitle_capture = None
            try:
                self.__chat_manager.subtitle_capture = None
            except Exception:
                pass
            try:
                capture.stop()
            except Exception as e:
                logger.debug(f"Dialogue capture of the previous playthrough not closed cleanly: {e}")
        self.__last_player_character = None
        from src.affinity_events import AffinityTracker
        from src.overflight import Overflight
        self.__affinity_tracker = AffinityTracker()
        self.__overflight = Overflight()

    def _note_player_name(self, actor) -> None:
        """The playthrough's name on the pages. Once per name and world: this runs every context poll."""
        noted = (self.__last_world_id, getattr(actor, "name", ""))
        if noted == getattr(self, "_GameStateManager__noted_player", None):
            return
        self.__noted_player = noted
        try:
            from src import worlds
            worlds.note_player(self.__config.save_folder, *noted)
        except Exception as e:
            logger.debug(f"Player name not noted for the pages: {e}")

    def _world_for(self, input_json: dict) -> str:
        """The save's own world id, as sent (src/worlds.py); a new one when it sent none.
        The register failing never changes which world it is."""
        from src import worlds
        token = str(input_json.get(comm_consts.KEY_STARTCONVERSATION_WORLDID) or "")
        try:
            return worlds.resolve(self.__config.save_folder, token)[0]
        except Exception as e:
            world = worlds.clean(token) or worlds.new_id()
            logger.warning(f"World register not updated ({e}) - world {world}")
            return world

    def _is_same_conversation(self, actor_ids: set) -> bool:
        """Whether these are the characters the running conversation is with.

        Picking the same character again continues what is already going, however
        long the pause. Silence is not a fault: the request that waits for the
        player to speak is held open for up to three minutes, so an ordinary pause
        looked like inactivity and the conversation was thrown away — ending
        abruptly on someone the player was still standing in front of.
        """
        return bool(actor_ids) and actor_ids == self.__last_start_actors

    ###### react to calls from the game #######
    @utils.time_it
    def start_conversation(self, input_json: dict[str, Any]) -> dict[str, Any]:
        self.idle_mic.yield_for_conversation()          # the microphone is the conversation's from here
        # The flight framing is this conversation's: kept from the last, a flight that ended out of anyone's hearing
        # "set down" in the first prompt of a conversation anywhere, any time later.
        self.__flight_origin = ""
        self.__flight_seen_airborne = False
        self.__flight_down_at = ""
        self._flight_total_m = 0
        from src.light_start import unpack as _unpack_light
        _unpack_light(input_json)                       # a start by voice comes packed (scripts v192)
        actors = input_json.get(comm_consts.KEY_ACTORS, [])
        addons.conversation_started(input_json, getattr(self.__config, "save_folder", None))
        self._follow_playthrough(input_json)
        # A singer's act edited on the /singers page reaches their bio before this
        # conversation loads them (BarSingers.packs notices a changed singer.json). Only an
        # instance that exists already: none is made here.
        try:
            from src import bar_singers as _bar_singers_module
            _singers = getattr(self.__game, "_bar_singers", None) or _bar_singers_module._startup_instance
            if _singers is not None:
                _singers.packs()
        except Exception as _singers_error:
            logger.debug(f"bar singers act check skipped: {_singers_error}")
        actor_ids = {a.get(comm_consts.KEY_ACTOR_BASEID, -1) for a in actors}
        same_npc_as_before = self._is_same_conversation(actor_ids)

        # Stale conversation cleanup: if no activity for 30s, the game-side script
        # likely dropped the ball (common in FO4VR). Clean up so this attempt gets a fresh start.
        STALE_SECONDS = 30
        if (self.__talk and not same_npc_as_before and self.__last_activity_time
                and (time.time() - self.__last_activity_time) > STALE_SECONDS):
            logger.warning(f"Cleaning up stale conversation (no activity for {time.time() - self.__last_activity_time:.0f}s)")
            old_talk = self.__talk
            self.__talk = None  # Null BEFORE stop_listening so player_input's stale guard fires
            if self.__stt:
                self.__stt.stop_listening()  # Unblock any STT call from stale conversation
            old_talk.end(async_save=True)
            from src import outfit_orders as _outfit_orders
            _outfit_orders.drop_pending("stale conversation cleaned up")
            self.__last_start_time = 0
            self.__last_start_actors = set()

        # Reuse the running conversation when the same characters are selected.
        # The cooldown used to bound this, which meant re-selecting someone after
        # a longer gap discarded the conversation and everything said in it.
        now = time.time()
        # Not one the server has already ended (a goodbye, before the game's own end arrived): picked
        # again, that was "continued" and nothing ever answered.
        if self.__talk and same_npc_as_before and self.__talk.has_already_ended is not True:
            logger.info("Continuing the running conversation (same actors selected again)")
            self._conv_serial = input_json.get(comm_consts.KEY_CONV_SERIAL)     # the game counts this as a new one
            self.__update_context(input_json)
            response: dict[str, Any] = {
                comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED,
                comm_consts.KEY_STARTCONVERSATION_USENARRATOR: self.__conv_has_narrator
            }
            if self.__config.game.base_game == GameEnum.FALLOUT4:
                quest_ids, quest_plugins = self._get_quest_ids_for_conversation(input_json)
                if quest_ids:
                    response[comm_consts.KEY_QUEST_IDS_TO_CHECK] = quest_ids
                    response[comm_consts.KEY_QUEST_PLUGINS_TO_CHECK] = quest_plugins
                # Papyrus resets its quest/milestone id arrays on every
                # start_conversation_completed reply — resend them or the
                # quest scan and milestone reporting silently break.
                response.update(self._fallout4_quest_payload())
            return response

        # Record this start for future debounce checks
        self.__last_start_time = now
        self.__last_start_actors = actor_ids
        self.__last_activity_time = now
        self.__end_conversation_sent.clear()  # Reset for new conversation
        self.__active_quest_injected = False  # Reset for new conversation
        self.__quest_trigger_pending = False  # Reset for new conversation
        # the pilot's "where to?" was asked in the last conversation: a place named in this one is talk
        self.__asked_where_at = 0.0

        # Reset player_input guard — a previous conversation's STT thread may have
        # hung (e.g. player died mid-speech), leaving the flag stuck True forever.
        with self._player_input_lock:
            self._player_input_in_progress = False

        if self.__talk: #This should only happen if game and server are out of sync due to some previous error -> close conversation and start a new one
            old_talk = self.__talk
            self.__talk = None  # Null BEFORE stop_listening so player_input's stale guard fires
            if self.__stt:
                self.__stt.stop_listening()  # Unblock any STT call from old conversation's player_input
            old_talk.end(async_save=True)

        self.__conversation_generation += 1

        world_id = "default"
        world_reply = None
        if input_json.__contains__(comm_consts.KEY_STARTCONVERSATION_WORLDID):
            if self.__config.game.base_game == GameEnum.FALLOUT4:
                # one memory per playthrough: the id the save made for itself, as sent
                # (src/worlds.py); the reply repeats it, and scripts that sent none keep the new one
                world_id = world_reply = self._world_for(input_json)
            else:
                world_id = input_json[comm_consts.KEY_STARTCONVERSATION_WORLDID]
                world_id = self.WORLD_ID_CLEANSE_REGEX.sub("", world_id)

        if input_json.__contains__(comm_consts.KEY_INPUTTYPE):
            self.process_stt_setup(input_json)
        self.__last_world_id = world_id
        self.__world_known = True
        if self.__config.game.base_game == GameEnum.FALLOUT4:
            self._serve_playthrough(world_id)   # a save that sent no id is the one it was just given
        self._tell_game_world(world_id)

        conversation_db = getattr(self.__game, 'conversation_db', None) if self.__game else None
        self.__setup_subtitle_capture(world_id, conversation_db)
        context_for_conversation = Context(world_id, self.__config, self.__client, self.__rememberer, self.__language_info, conversation_db=conversation_db)
        # Hand over whoever the player was last time. A radiant conversation never
        # includes them, so this is the only way one can be joined by speaking.
        context_for_conversation.seed_cached_player_character(self.__last_player_character)
        # before the conversation exists: a late end for the one before it must not match this one
        self._conv_serial = input_json.get(comm_consts.KEY_CONV_SERIAL)
        self.__talk = Conversation(context_for_conversation, self.__chat_manager, self.__rememberer, self.__client, self.__stt, self.__mic_input, self.__mic_ptt, self.__game)
        # (open mic) started by the player speaking to one of these: what they said is their first line
        try:
            from src.live_link import live_link as _link
            self.__talk.opening_line = _link.opening_line_for(
                [a.get(comm_consts.KEY_ACTOR_REFID) for a in actors if not a.get(comm_consts.KEY_ACTOR_ISPLAYER)])
        except Exception as e:
            logger.debug(f"Open mic: no opening line looked up: {e}")
        # (open mic) a line that calls in someone who is not in it goes to the game first (see _open_mic_join)
        self.__talk.round_trip_wanted = self._line_calls_someone_in
        self._open_mic_join = None
        # Handset dialing: the player's first line on an open radio channel
        # names who they want; the hook checks the flag itself, so it is
        # safe to arm on every conversation.
        # A fresh conversation is a fresh channel: never inherit the last
        # call's switchboard.
        self._reset_radio_call_state()
        # (scripts v88) faces were reset by the game when the last conversation ended
        reset_moods = getattr(self.__chat_manager, "reset_face_moods", None)
        if callable(reset_moods):
            reset_moods()
        self.__talk.radio_dial_hook = self._radio_dial
        self.__talk.radio_cue_wanted = self._radio_awaiting_name
        self.__talk.radio_hang_up_hook = self._radio_hang_up
        self.__talk.radio_contact_names = self.__radio_contacts.names()
        self.__update_context(input_json)
        self._tell_what_was_overheard(self.__talk, actors)
        self.__try_preload_voice_model()

        # Recover any orphaned conversations from previous crashes
        if self.__talk and self.__talk.context.npcs_in_conversation:
            self._recover_orphans_in_background(
                self.__talk.context.npcs_in_conversation, world_id,
                live_conversation_id=self.__talk.conversation_id
            )
            # Kick off diary/arc/rumor consolidation in background thread
            # (non-blocking — prompt generation uses whatever is already in the DB)
            self.__rememberer.run_consolidation_async(
                self.__talk.context.npcs_in_conversation, world_id, self.__talk.context.game_days,
                self.__talk.context.location
            )

        # Build response
        response: dict[str, Any] = {
            comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED,
            comm_consts.KEY_STARTCONVERSATION_USENARRATOR: self.__conv_has_narrator
        }
        if world_reply:
            response[comm_consts.KEY_STARTCONVERSATION_WORLDID] = world_reply
        
        # For Fallout 4: Look up quest FormIDs for the NPC so Papyrus can check their status.
        # Papyrus checks the stages and sends back quest data in the first continue_conversation.
        # The LLM waits for that context before generating the first response.
        if self.__config.game.base_game == GameEnum.FALLOUT4:
            quest_ids, quest_plugins = self._get_quest_ids_for_conversation(input_json)
            if quest_ids:
                logger.info(f"Quest FormIDs for conversation: {quest_ids}")
                response[comm_consts.KEY_QUEST_IDS_TO_CHECK] = quest_ids
                response[comm_consts.KEY_QUEST_PLUGINS_TO_CHECK] = quest_plugins
                # TODO: Enable once Papyrus quest stage reporting is confirmed working
                # self.__talk.waiting_for_game_context = True
            response.update(self._fallout4_quest_payload())

        if not self.__talk:
            return self.error_message("Conversation was ended before it could start (game-side timeout during memory loading).")
        if isinstance(getattr(self.__talk, "opening_line", None), str) and self.__talk.opening_line.strip():
            # the answer is written while the game reads this reply and builds its first request
            threading.Thread(target=self._answer_opening_line, args=(self.__talk,), daemon=True,
                             name="open-mic-opening").start()
        # Nobody here can talk - e.g. a conversation opened on a turret (skipped as not
        # conversational) would otherwise sit with nothing to say. A radio call
        # always has its relay, so it is never caught here.
        everyone = self.__talk.context.npcs_in_conversation.get_all_characters()
        speakers = [c for c in everyone if not c.is_player_character] if isinstance(everyone, list) else None
        if speakers == [] and not self.__radio_call_active:
            logger.info("Conversation ended at once: nobody in it can talk")
            self.__talk.discard()
            self.__talk = None
            return self.error_message("Nobody here to talk to.")
        self.__talk.start_conversation()
        # An answered incoming call connects NOW: the game set the caller before
        # opening the line, so this very request carries its report on them. Waiting for the
        # next request left seconds of dead air.
        if getattr(self, "_GameStateManager__incoming_offer", None) is not None and self.__radio_ringing:
            self.__radio_ring_started = 0.0          # no waiting: resolve on what this request says
            self._resolve_ring(input_json)

        return response
    
    
    @staticmethod
    def _line_calls_someone_in(text: str) -> bool:
        """(open mic) Whether what the player just said calls in someone who is not in the conversation."""
        from src.live_link import live_link
        return bool(live_link.join_wanted(text))

    def _open_mic_join_onto(self, reply: dict, talk, text: str) -> None:
        """(open mic) The player, talking with a companion, called to a man walking past, and the companion
        answered that they were talking to the air: nobody was added to a running conversation by voice. The
        words going back to the game carry who to bring in; the game adds them and sends the words again with
        everyone in it (scripts v189), and the one called answers (_called_one_answers). (v196) Everyone the line
        calls goes at once: one round trip each held "Hey guys" to four people up five seconds."""
        try:
            from src.live_link import live_link, KEY_OPEN_MIC_JOIN, KEY_OPEN_MIC_JOINS
            from src.incoming_calls import papyrus_form_id
            said = (text or "").strip()
            rest = getattr(self, "_open_mic_rest", None)
            joins = list(rest[2]) if rest and rest[0] is talk and rest[1] == said else []
            self._open_mic_rest = None
            while True:
                join = live_link.take_join(text)
                if not join:
                    break
                if all(str(j["ref"]).upper() != str(join["ref"]).upper() for j in joins):
                    joins.append(join)
            if not joins:
                return
            refs = [int(papyrus_form_id(str(j["ref"]))) for j in joins]
            reply[KEY_OPEN_MIC_JOIN] = refs[0]
            reply[KEY_OPEN_MIC_JOINS] = refs
            self._open_mic_join = (talk, [(str(j["ref"]).upper(), bool(j.get("also"))) for j in joins], said)
            logger.info(f"Open mic: '{said}' calls in {len(joins)} who are not in the conversation "
                        f"({', '.join(str(j['ref']) for j in joins)}): the game is asked to bring them in before "
                        f"anyone answers")
        except Exception as e:
            logger.warning(f"Open mic: the one called could not be handed to the game: {e}")

    def _called_one_answers(self, talk, text: str, joined_all: bool = False) -> None:
        """(open mic) The words that called someone in are back from the game. Those the game brought in join;
        the first of them the words were said to answers, the others join without being told the line is theirs.
        One the game did not bring in (too far, not someone who can talk): those in the conversation are told
        who the line was for. joined_all: the game (scripts v196) tried everyone the reply named - before it,
        the game took only the first, and the rest are asked for on the next round trip (_next_one_called_in)."""
        pending, self._open_mic_join = getattr(self, "_open_mic_join", None), None
        if not pending or pending[0] is not talk or not (text or "").strip() or pending[2] != text.strip():
            if pending and not (text or "").strip():
                self._open_mic_join = pending           # the mic loop re-arming ahead of the words: still owed
            return
        try:
            from src.open_mic_rules import _alias_key
            from src.live_link import live_link as _link
            npcs = talk.context.npcs_in_conversation
            player = npcs.get_player_name() or "the player"
            answered = getattr(self, "_open_mic_answers", None)
            line_answered = answered is not None and answered[0] is talk and answered[1] == pending[2]
            not_tried = []
            for i, (ref, along) in enumerate(pending[1]):
                want = _alias_key(ref).lstrip("0")
                who = next((c for c in npcs.get_all_characters() if not c.is_player_character
                            and str(c.ref_id or "").upper().lstrip("0") == want), None)
                if who is None:
                    if i > 0 and not joined_all:
                        not_tried.append({"ref": ref, "said": pending[2], "also": True})
                        continue
                    logger.info(f"Open mic: the game did not bring {ref} into the conversation")
                    # Those in it are told who the line was for: left to guess, they answered it themselves and
                    # then denied anyone stood there.
                    name = _link.name_of(ref)
                    if not along and isinstance(name, str) and name.strip():
                        talk.context.add_ingame_event(
                            f"{player} said this to {name}, who stands near and is not part of this conversation. "
                            f"Nobody here answers for {name}, and nobody doubts that {name} is there.")
                    continue
                if along or line_answered:
                    talk.context.add_ingame_event(
                        f"{who.name} was not part of this conversation until now: {player} has just called "
                        f"{who.name} over as well with these words, and {who.name} joins it.")
                    logger.info(f"Open mic: {who.name} was called into the conversation as well")
                    continue
                self._open_mic_answers = (talk, pending[2])
                line_answered = True
                talk.context.add_ingame_event(
                    f"{who.name} was not part of this conversation until now: {player} has just called {who.name} "
                    f"over with these words, and {who.name} joins it. It is {who.name} who answers {player} now.")
                logger.info(f"Open mic: {who.name} was called into the conversation and answers")
            if not_tried:
                self._open_mic_rest = (talk, pending[2], not_tried)
        except Exception as e:
            logger.warning(f"Open mic: the one called in could not be told to answer: {e}")

    def _next_one_called_in(self, talk, text: str) -> dict | None:
        """(open mic) The words are back from the game, and the line called others the game has not been asked
        for yet (scripts before v196 take one a round trip): the words go back once more with them - the reply
        that does that, or None when everyone called is in."""
        said = (text or "").strip()
        rest = getattr(self, "_open_mic_rest", None)
        owed = bool(rest and rest[0] is talk and rest[1] == said)
        if not said or not (owed or self._line_calls_someone_in(said)):
            if said:
                self._open_mic_answers = None       # everyone called is in: the next line is a new one
            return None
        reply: dict[str, Any] = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REQUESTTYPE_TTS,
                                 comm_consts.KEY_TRANSCRIBE: said}
        self._open_mic_join_onto(reply, talk, said)
        from src.live_link import KEY_OPEN_MIC_JOIN
        if KEY_OPEN_MIC_JOIN not in reply:
            return None
        self.__last_tts_text = said
        self.__last_tts_generation = self.__conversation_generation
        self.__transcript_returned_at = time.time()
        return reply

    def _answer_opening_line(self, talk) -> None:
        """The words that started this conversation (open mic) go to the model as the player's first line, once:
        from the start itself, on a thread of its own, and - should that not have run yet - from the game's first
        request. The reply is then what that request is given."""
        line = getattr(talk, "opening_line", None)
        if talk is None or not isinstance(line, str) or not line.strip():
            return                      # the usual case: nothing was said to start it
        with self._player_input_lock:
            if getattr(talk, "opening_answered", False) or not getattr(talk, "opening_line", None):
                return
            talk.opening_answered = True
            # the words called someone else as well ("Hey Piper and Nick"): the game's first request is given
            # the words and who to bring in, and they are answered when everyone called is in the conversation
            with_another = self._next_one_called_in(talk, line) if self.__talk is talk else None
            if with_another is not None:
                self._opening_reply = (talk, with_another)
                talk.opening_line = None
                return
        if self.__talk is not talk:
            return
        logger.info("Open mic: answering the words that started this conversation with the game's first request")
        try:
            reply = self.player_input({"mantella_context": {}, "mantella_player_input": "",
                                       "mantella_request_type": "mantella_player_input"})
            if (isinstance(reply, dict) and reply.get(comm_consts.KEY_REPLYTYPE) == comm_consts.KEY_REPLYTYPE_NPCTALK
                    and reply.get(comm_consts.KEY_REPLYTYPE_NPCTALK)):
                # the answer came as a line on the reply itself ("What's the plan?", "give me a recap"), not
                # through the queue: thrown away with the rest, nobody answered. It is the first request's.
                self._opening_reply = (talk, reply)
                return
            # that reply is never sent: what it carried is raised again on the reply that goes out
            if isinstance(reply, dict) and reply.get(comm_consts.KEY_VISION_CAPTURE):
                self._vision_capture_requested = False
            from src import outfit_orders as _outfit_orders
            _outfit_orders.detach(reply)
        except Exception as e:
            logger.warning(f"Open mic: the opening line could not be answered ahead of the game ({e}); "
                           f"it is taken at the player's turn instead")

    def _take_opening_reply(self, talk) -> dict | None:
        """The answer to the words that started this conversation, when it came as a line of its own: once."""
        held, self._opening_reply = getattr(self, "_opening_reply", None), None
        if held is None or held[0] is not talk:
            return None
        return held[1]

    PATCHER_WARNING = ("Warning from Mantella: the plugin that gives the game its dialogue lines has failed. Voices "
                       "may repeat, and the game may crash. Save, then restart the game.")
    PATCHER_WARN_AGAIN_SECONDS = 600.0

    @utils.time_it
    def continue_conversation(self, input_json: dict[str, Any]) -> dict[str, Any]:
        if(not self.__talk ):
            return self.error_message("No running conversation.")

        self.__last_activity_time = time.time()
        # (scripts v197) the plugin that puts each line's words on the game's dialogue failed: it keeps failing
        # until the game is restarted, old audio plays in new mouths, and the game crashes in the end
        failures = input_json.get("mantella_patcher_failures")
        if failures and time.time() - getattr(self, "_patcher_warned_at", -1e9) > self.PATCHER_WARN_AGAIN_SECONDS:
            self._patcher_warned_at = time.time()
            logger.error(f"SCRIPTS: the dialogue patcher failed {failures} time(s) in the game")
            from src import script_watch
            script_watch.announce(self.PATCHER_WARNING)

        # comm_consts.KEY_INPUTTYPE is passed when the mic settings have been changed in the MCM since beginning the conversation
        # If this happens, switch the STT settings to match the new input type
        if input_json.__contains__(comm_consts.KEY_INPUTTYPE):
            self.process_stt_setup(input_json)
        
        if self.__should_reload:
            self.__talk.reload_conversation()
            self.__should_reload = False

        self.__update_context(input_json)
        # (scripts v170) the crouch as the NPC's line ends: words the player says over the line are answered
        # inside this request, and the state of the last player turn could be half a minute old by then
        self._apply_player_state_line(self.__talk, input_json, as_event=False)

        # The switchboard answers the moment the channel opens, so the player
        # is asked who they want instead of being met with silence (or, as
        # before, by whoever the channel happened to default to).
        if (getattr(self, '_GameStateManager__radio_call_active', False)
                and getattr(self, '_GameStateManager__radio_operator', None) is not None
                and not getattr(self, '_GameStateManager__radio_greeted', True)):
            self.__radio_greeted = True
            greeting = self._send_switchboard_line(
                input_json, self.__radio_operator.greet(self.__radio_contacts))
            if greeting:
                return greeting
        # A ring out: the game's report on the dialled contact decides
        # whether the call goes through (queued into the conversation, so
        # the normal retrieval below delivers it). After "Connecting." the game hands the turn to the player and
        # asks for nothing more until they speak: the ring ran out unseen and the line was silent until the
        # player's "Hello?" - this request waits for the ring to end, and the person called answers it.
        self._resolve_ring(input_json)
        while (getattr(self, "_GameStateManager__radio_ringing", None) and self.__talk is not None
               and time.time() - self.__radio_ring_started < self.RING_TIMEOUT_SECONDS + 1.0):
            time.sleep(0.25)
            self._resolve_ring(input_json)

        # Persist completed milestone quests reported by Papyrus (world facts)
        self._process_milestone_result(
            input_json.get(comm_consts.KEY_CONTEXT, {}).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES, {}))

        # Check for active quest scan result from Papyrus (GetActiveQuest action) — once per conversation, companions only
        if not self.__active_quest_injected:
            custom_vals = input_json.get(comm_consts.KEY_CONTEXT, {}).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES, {})
            active_quest_context = self._process_active_quest_result(custom_vals)
            if active_quest_context and self.__talk:
                self.__active_quest_injected = True
                if not self._has_companion_in_conversation():
                    logger.info("Skipping quest context injection — no companion in conversation")
                else:
                    logger.info("Injecting active quest context into conversation")
                    from src.llm.messages import UserMessage
                    quest_msg = UserMessage(self.__config, active_quest_context, "", True)
                    quest_msg.is_multi_npc_message = False
                    self.__talk.add_message_and_generate(quest_msg)

        # Everything above can end the conversation on another thread — a request
        # arriving while this one works sets __talk to None, and the check at the
        # top of this function has long since passed. Answer as an ended
        # conversation rather than faulting; the game is waiting on this reply.
        current_talk = self.__talk  # Capture reference to detect if conversation changes
        if not current_talk:
            return self._deduplicated_end_response("Conversation ended during continue_conversation")

        # If we were waiting for game context (two-way communication), start LLM now
        if current_talk.waiting_for_game_context:
            current_talk.start_generation_after_context()

        if current_talk.resume_after_interrupting_action():
            logger.log(23, "Resuming conversation after interrupting action result")

        # (open mic) started by the player's own words: they are answered now, with this request - not after
        # "the player's turn" and the game asking for a line the server already holds
        self._answer_opening_line(current_talk)
        opening_reply = self._take_opening_reply(current_talk)
        if opening_reply is not None:
            return opening_reply
        rounds_with_nothing_taken = 0
        while True:
            if self.__talk is not current_talk:
                # Conversation was replaced/ended by a concurrent request (e.g. end_conversation
                # arrived while we were blocking on the sentence queue).
                return self._stale_reply(current_talk, "Conversation changed during continue_conversation")
            replyType, sentence_to_play = current_talk.continue_conversation()
            if replyType == comm_consts.KEY_REQUESTTYPE_TTS:
                # The game sends one request at a time: this loop going round without end is every later
                # request unanswered. Speech reported that the input step will not take stops the wait.
                rounds_with_nothing_taken += 1
                if rounds_with_nothing_taken > self.MAX_ROUNDS_WITH_NOTHING_TAKEN:
                    logger.error("The player's speech was reported but never taken - the wait for it is given up")
                    return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_PLAYERTALK}
                if rounds_with_nothing_taken > 3:
                    time.sleep(0.05)
                # if player input is detected mid-response, immediately process the player input
                reply = self.player_input({"mantella_context": {}, "mantella_player_input": "", "mantella_request_type": "mantella_player_input"})
                if isinstance(reply, dict) and reply.get(comm_consts.KEY_REPLYTYPE) == comm_consts.KEY_REQUESTTYPE_TTS:
                    # The player's words are to go back to the game before anyone answers (they call someone
                    # into the conversation, or the events are stale): that is this request's answer. Thrown
                    # away like the other replies made here, the game never sent them back - four calls said
                    # over the others' talk went unanswered, the lines lost.
                    self.__first_line = False
                    return reply
                # That reply is never sent - the loop goes round and the real
                # reply is built below. A capture request it carried would be
                # lost with it, and the pending look then counted down to
                # nothing (dropped with no request ever reaching the game). Let the final
                # flagging raise it again on the reply that does go out.
                if isinstance(reply, dict) and reply.get(comm_consts.KEY_VISION_CAPTURE):
                    self._vision_capture_requested = False
                # ... and the outfit orders it took go back in the queue.
                from src import outfit_orders as _outfit_orders
                _outfit_orders.detach(reply)
                self.__first_line = False # since the NPC is already speaking in-game, setting this to True would just cause two voicelines to play at once
                continue # continue conversation with new player input (ie call self.__talk.continue_conversation() again)
            elif replyType == comm_consts.KEY_REPLYTYPE_NPCACTION:
                # Action-only response (no voiceline)
                if sentence_to_play and len(sentence_to_play.actions) > 0:
                    # FO4VR Papyrus doesn't handle mantella_npc_action reply type — skip and get text response
                    if self.__config.game.base_game == GameEnum.FALLOUT4:
                        logger.log(23, f"Skipping action-only response for FO4 (actions: {sentence_to_play.actions})")
                        continue
                    requires_response = FunctionManager.any_action_requires_response(sentence_to_play.actions)

                    logger.log(23, f"Sending action-only response with {len(sentence_to_play.actions)} action(s), requires_response={requires_response}")
                    return {
                        comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCACTION,
                        comm_consts.KEY_REPLYTYPE_NPCACTION: {
                            comm_consts.KEY_ACTOR_ACTIONS: sentence_to_play.actions,
                            comm_consts.KEY_ACTOR_ACTIONS_REQUIRE_RESPONSE: requires_response
                        }
                    }
                else:
                    # If no actions, continue to next iteration
                    continue
            elif replyType == comm_consts.KEY_REPLYTYPE_NPCTALK and not sentence_to_play:
                # NPC generation started but no sentence ready yet (e.g. auto-message in multi-NPC).
                # Loop again to block until a real sentence arrives instead of returning
                # empty NPCTALK to game (which crashes Papyrus's ProcessNpcSpeak).
                continue
            else:
                reply: dict[str, Any] = {comm_consts.KEY_REPLYTYPE: replyType}
                break

        if sentence_to_play:
            if not sentence_to_play.error_message:
                # Use current_talk for context since self.__talk may have changed
                if self.__talk is current_talk:
                    # Assign topicID at moment of use, not at request entry, to prevent
                    # race conditions from concurrent continue_conversation threads
                    topicInfoID = self.__game.get_corrected_topic_id(
                        int(input_json.get(comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE, 1))
                    )
                    self.__game.prepare_sentence_for_game(sentence_to_play, current_talk.context, self.__config, topicInfoID, self.__first_line)
                    reply[comm_consts.KEY_REPLYTYPE_NPCTALK] = self.sentence_to_json(sentence_to_play, topicInfoID)
                    # (scripts v175) more of this reply to come: the game's next request is answered from it, and
                    # nothing it carries is read before the reply is over - its events alone, not a full rebuild
                    reply[comm_consts.KEY_REPLY_MORE_LINES] = bool(current_talk.more_lines_follow())
                    self.__first_line = False
                    self._flight_from_npc_line(current_talk, sentence_to_play)

                    if {'identifier': comm_consts.ACTION_RELOADCONVERSATION} in sentence_to_play.actions:
                        # Reload on next continue, but first inform the player that a reload will happen with the "gather thoughts" voiceline
                        self.__should_reload = True
                else:
                    return self._stale_reply(current_talk, "Conversation changed before sentence could be sent, discarding")
            else:
                current_talk.end(async_save=True)
                return self.error_message(sentence_to_play.error_message)

        # Deduplicate end_conversation: only the first thread gets to send it
        if reply.get(comm_consts.KEY_REPLYTYPE) == comm_consts.KEY_REPLYTYPE_ENDCONVERSATION:
            end_reply = self._deduplicated_end_response("Conversation ended by LLM")
            # Told "ended" in a reply, the game only cleans up its own side and sends no end request (the end
            # action rides on the goodbye line, and a line for someone the game already dropped is never played).
            # Closed here too, or the conversation was held - and the open mic shut - until a stale clean-up.
            if self.__talk is current_talk:
                self.end_conversation({})
            return end_reply
        self._flag_player_joined(reply, current_talk)
        self._flag_vision_capture(reply)
        # Clothing changes addressed to an actor leave with this reply,
        # whatever it is (src/outfit_orders.py; scripts v77).
        from src import outfit_orders as _outfit_orders
        _outfit_orders.attach(reply)
        return reply

    @utils.time_it
    def player_input(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """Wraps the real handler so the reply can carry the capture request
        the moment a look is pending (see _flag_vision_capture)."""
        reply = self._player_input_inner(input_json)
        try:
            if isinstance(reply, dict):
                self._flag_vision_capture(reply)
        except Exception as e:
            logger.debug(f"vision flag on player_input reply skipped: {e}")
        if isinstance(reply, dict) and reply.get(comm_consts.KEY_REPLYTYPE) != comm_consts.KEY_REPLYTYPE_ENDCONVERSATION:
            from src import outfit_orders as _outfit_orders
            _outfit_orders.attach(reply)
        return reply

    def _player_input_inner(self, input_json: dict[str, Any]) -> dict[str, Any]:
        # Capture as local to prevent NoneType crash if end_conversation sets
        # self.__talk = None on another thread mid-execution.
        talk = self.__talk
        if not talk:
            return self.error_message("No running conversation.")
        from src.light_start import unpack as _unpack_light
        _unpack_light(input_json)                       # the words that call someone in come back packed
        self._apply_player_state_line(talk, input_json)

        # An empty request while the game still owes us the transcript we just
        # returned: the mic loop re-arming ahead of the text request. Opening
        # the mic now would hold the guard below and the text would be
        # skipped (see TRANSCRIPT_ECHO_WINDOW_SECONDS).
        incoming = str(input_json.get(comm_consts.KEY_REQUESTTYPE_PLAYERINPUT, '') or '')
        if (not incoming.strip() and self.__last_tts_text
                and time.time() - self.__transcript_returned_at < TRANSCRIPT_ECHO_WINDOW_SECONDS):
            logger.info("Empty player_input while the transcript is still owed back; no-op")
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}

        # Guard: only ONE thread should enter process_player_input at a time.
        # STT blocks for 30-120+s, and both continue_conversation (TTS branch)
        # and direct player_input HTTP requests can trigger this path concurrently.
        # Without this guard, 8+ threads pile up in stt.get_latest_transcription.
        with self._player_input_lock:
            busy = self._player_input_in_progress
            if not busy:
                self._player_input_in_progress = True
        if busy:
            # answered at once, the game asks again at once (~150 a second during a call).
            # A short wait turns the spin into a poll.
            now = time.time()
            try:
                expected = bool(talk.group_beat_held())
            except Exception:
                expected = False
            if expected:
                # after a take-off the mic wait is held open for a minute on purpose (hold_group_beat), and the
                # game's polls meet it every few seconds: nothing is wrong, so nothing is said at INFO
                logger.debug("player_input already in progress (the mic wait held after take-off), skipping")
            elif now - getattr(self, "_busy_logged_at", 0.0) > 5.0:
                self._busy_logged_at = now
                logger.info("player_input already in progress on another thread, skipping (logged once per 5 s)")
            time.sleep(0.25)
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}

        self.__last_activity_time = time.time()
        self.__first_line = True

        try:
            player_text: str = input_json.get(comm_consts.KEY_REQUESTTYPE_PLAYERINPUT, '')

            # Discard stale TTS replay: when mantella_tts returns transcribed text,
            # the game sends it back as player_input. If a new conversation started
            # between the TTS response and the player_input, the text belongs to the
            # old conversation and must not pollute the new one.
            if (self.__last_tts_text
                    and self.__last_tts_generation != self.__conversation_generation
                    and player_text.strip() == self.__last_tts_text):
                logger.warning(f"Discarding stale TTS replay from previous conversation: '{player_text.strip()[:80]}'")
                self.__last_tts_text = None
                return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}
            if player_text.strip() and player_text.strip() == self.__last_tts_text:
                # the transcript is back: nothing is owed any more, and the next empty request is the
                # player speaking again (an interruption), not the mic loop re-arming
                self.__transcript_returned_at = 0.0

            # Intercept internal action keywords (listen, vision) BEFORE they reach
            # process_player_input. These are commands, not dialogue — they should
            # trigger their side effect and return without entering the message thread
            # or starting LLM generation.
            if player_text.strip():
                cleaned_for_action = utils.clean_text(player_text)
                for action in self.__config.actions:
                    if action.keyword.lower() == cleaned_for_action.lower().replace(' ', ''):
                        if action.identifier == 'mantella_npc_listen':
                            pause_seconds = FunctionManager.get_action_pause_seconds('mantella_npc_listen')
                            self.__chat_manager.set_listen_requested(pause_seconds)
                            logger.log(23, f"Listen action triggered via keyword: Pause threshold increased to {pause_seconds} seconds for one turn")
                            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}
                        if action.identifier == 'mantella_npc_vision':
                            self.__client.enable_vision_for_next_call()
                            logger.log(23, "Vision action triggered via keyword: Vision enabled for next LLM call")
                            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}


            self.__update_context(input_json)
            from src.live_link import KEY_OPEN_MIC_JOINED_ALL as _JOINED_ALL
            self._called_one_answers(talk, player_text, joined_all=bool(input_json.get(_JOINED_ALL)))
            one_more = self._next_one_called_in(talk, player_text)
            if one_more is not None:
                return one_more
            # The mission rundown is detected inside the hook below, on the
            # transcribed text. Checked here on the request's own text it only
            # ever saw the phrase when the player had taken longer than
            # events_refresh_time to speak - the one case where the transcript
            # is sent back to the game and returns as typed input. Said within
            # ten seconds of the mic opening, "What's the plan?" went straight
            # to the model.
            quest_rundown = {"hit": False}
            # Everything that turns the player's words into an action or an
            # event for THIS turn runs inside process_player_input, before the
            # turn's events are attached: in VR the text only exists after the
            # transcription in there, and added afterwards the events went out
            # one turn late. Actions are queued rather than
            # returned because FO4 discards action-only replies.
            def on_player_text(text: str) -> bool:
                """Returns True when the turn has been answered here and the
                text must not go to the model."""
                if not text or not text.strip():
                    return False
                # "<name>, get in the power armour": the order goes from the player's words,
                # not from a tag the model may leave out (src/power_armour_command.py)
                try:
                    self.__power_armour_command(talk, text)
                except Exception as e:
                    logger.warning(f"Power armour command check failed: {e}")
                try:
                    self.__who_answers(talk, text)
                except Exception as e:
                    logger.warning(f"Open mic: who answers could not be told: {e}")
                # Mission rundown: companions only, once per conversation.
                # Completely separate from NPC-scoped quest context.
                if (not self.__active_quest_injected
                        and self._has_companion_in_conversation()):
                    from src.quest_trigger import is_quest_trigger
                    if is_quest_trigger(text.strip(), self.__config.quest_trigger_phrase):
                        logger.info(f"Quest trigger phrase detected: '{text.strip()}'")
                        quest_rundown["hit"] = True
                        return True
                # an add-on pack's own phrases start its actions directly
                for action_id in addons.player_text_actions(text, self.__config, self.__conversation_characters()):
                    queue_action(action_id)
                    logger.log(23, f"Add-on action {action_id} queued from the player's words '{text.strip()}'")
                # "read this out" / "go on": the last thing the player read, aloud.
                reading = self.__subtitle_capture.reading if self.__subtitle_capture else None
                if reading is not None:
                    from src.reading import wants_read_aloud, wants_next_page, wants_stop_reading
                    if wants_read_aloud(text):
                        page = reading.start_reading_aloud()
                        if page:
                            talk.context.add_ingame_event(page)
                            logger.log(23, "Read-aloud requested; first page handed over")
                        else:
                            talk.context.add_ingame_event(
                                "The player asks you to read something out, but you have not seen "
                                "them read anything - say so.")
                    elif reading.reading_aloud and wants_next_page(text):
                        talk.context.add_ingame_event(reading.next_page())
                        logger.log(23, "Read-aloud: next page")
                    elif reading.reading_aloud and wants_stop_reading(text):
                        reading.stop_reading_aloud()
                        talk.context.add_ingame_event("The player has heard enough; stop reading.")
                # "take us to <place>": held, read back by the pilot, and flown
                # only on a short "ready" / "go" - STT garbles place names.
                # Settlements and map markers.
                if self.__pending_flight and self.__pending_flight.expired():
                    logger.log(23, f"Flight request for '{self.__pending_flight.destination.name}' expired unanswered")
                    self.__pending_flight = None
                held_before = self.__pending_flight         # still held, untouched, after this line: see the end
                # Only the pilot takes a course: otherwise a misheard place name said to a
                # companion on the ground was held as a request and a stray "yeah" flew it -
                # the bird left without anyone.
                # FPV names every pilot "My Pilot" in game.
                pilot_here = any(getattr(c, "game_name", "") == "My Pilot"
                                 for c in talk.context.npcs_in_conversation.get_all_characters())
                # (scripts v92) a pilot on the radio counts too: the relay wears his persona, so
                # "My Pilot" is not in the conversation - every order over the radio was dropped
                target = self.__radio_dial_target if self.__radio_call_active and not self.__radio_ringing else None
                if not pilot_here and target and target.get("is_pilot"):
                    pilot_here = True
                # on a radio call only "[Radio]" events reach the caller (radio isolation)
                radio_tag = "[Radio] " if self.__radio_call_active else ""
                # (v155) a question about the song on the radio is answered with the track as THIS turn's event:
                # the same fact sat in the system prompt and both companions answered "I'm not sure"
                try:
                    from src.radio_context import asks_whats_playing, whats_playing_event
                    if asks_whats_playing(text):
                        song_event = whats_playing_event(
                            talk.context.get_custom_context_value(comm_consts.KEY_CONTEXT_NEARBY_RADIO))
                        if song_event:
                            talk.context.add_ingame_event(song_event)
                            logger.log(23, f"Asked what is playing: {song_event}")
                except Exception as song_error:
                    logger.debug(f"what's-playing event skipped: {song_error}")
                said_to_pilot = False
                place_with_order = None
                if not pilot_here:
                    if self.__pending_flight:
                        logger.log(23, f"Flight request for '{self.__pending_flight.destination.name}' dropped - "
                                       f"the pilot is not in the conversation")
                        self.__pending_flight = None
                    destination = None
                else:
                    # an order without a destination first ("come pick me up", "fly home", "circle overhead")
                    from src.flight_command import resolve_order
                    order = None
                    # "follow me", "come here", "cover me" are said to companions
                    # all the time: with anyone but the pilot in the conversation, an order has to
                    # name him. And a read-back waiting for "yes"/"go" is answered, not replaced.
                    others = [c for c in talk.context.npcs_in_conversation.get_all_characters()
                              if not c.is_player_character and getattr(c, "game_name", "") != "My Pilot"]
                    if self.__radio_call_active:
                        others = []           # the relay is the pilot himself
                    from src.flight_command import set_pilot_names
                    pilot_names = [c.name for c in talk.context.npcs_in_conversation.get_all_characters()
                                   if getattr(c, "game_name", "") == "My Pilot"]
                    if target and target.get("is_pilot"):
                        pilot_names.append(str(target.get("name", "")))
                    pilot_words = {"pilot"} | set_pilot_names(pilot_names)
                    said = set(regex.findall(r"[a-z']+", text.lower()))
                    named_now = bool(said & pilot_words)
                    # "<pilot>" - "Yeah?" - "circle us": the line after calling the pilot is to the pilot
                    addressed = named_now or (self.__pilot_named_last
                                              and time.time() - self.__pilot_named_at < PILOT_ADDRESSED_SECONDS)
                    self.__pilot_named_last, self.__pilot_named_at = named_now, time.time()
                    said_to_pilot = not others or addressed
                    if not (self.__pending_flight and gives_the_word(text)):
                        # only the companion-type phrases need his name with others about
                        order = resolve_order(text, named=(not others or addressed))
                        if order is None and others and not addressed and resolve_order(text):
                            logger.log(23, f"Pilot order in '{text.strip()}' not taken: with others here it must "
                                           f"name the pilot")
                    place = resolve_destination(
                        text, self.__vb_settlements, memory=self.__place_memory,
                        # in the air the take-off point is somewhere to fly back to, not "here"
                        here="" if self._aircraft_in_flight(talk) else self.__last_ground_location)
                    destination = order or place
                    # "<pilot>, exit combat, take the vertibird back to <place>": the order goes at once, and
                    # the place named with it is held for the read-back as any place is
                    place_with_order = place if order is not None else None
                    flown = self.__flown
                    if (place is not None and flown is not None and place.name == flown[0]
                            and time.time() - flown[1] < FLOWN_FORGOTTEN_SECONDS
                            and (time.time() - flown[1] < FLOWN_SECONDS or self._aircraft_in_flight(talk))):
                        # the place being flown to, named again ("we're already going to <place>"): not read
                        # back a second time for a flight that is under way
                        talk.context.add_ingame_event(radio_tag + already_under_way_event(place.name))
                        logger.log(23, f"'{place.name}' named again: the flight there is under way, nothing held")
                        place_with_order = None
                        if destination is place:
                            destination = None
                if (destination and self.__pending_flight and destination.kind != "order"
                        and destination.name == self.__pending_flight.destination.name and gives_the_word(text)):
                    # "Yes, Sanctuary Hills." - the word, with the place held repeated: confirmed, not
                    # held again for another read-back
                    destination = None
                if not destination and pilot_here and self.__vb_settlements:
                    # (v155) "you pick where we go": the companions choose; their next line naming a chart place
                    # is flown at once (_flight_from_npc_line)
                    from src.flight_command import asks_companion_to_pick
                    others = [c for c in talk.context.npcs_in_conversation.get_all_characters()
                              if not c.is_player_character and getattr(c, "game_name", "") != "My Pilot"]
                    if others and asks_companion_to_pick(text, [c.name for c in others]):
                        self._companions_choose(talk, text, others, radio_tag)
                if not destination and pilot_here:
                    from src.flight_command import asks_for_manual, no_manual_event
                    if asks_for_manual(text):
                        talk.context.add_ingame_event(radio_tag + no_manual_event())
                        logger.log(23, f"'{text.strip()}' asks for manual control - no such order, the pilot is told")
                    named = self.__place_memory.note(text, self.__vb_settlements)
                    from src.flight_command import is_here
                    if named and is_here(named, "" if self._aircraft_in_flight(talk) else self.__last_ground_location):
                        # where the aircraft stands is no answer to "where to?" - the rule resolve_destination keeps
                        named = None
                    if (named and not self.__pending_flight
                            and time.time() - self.__asked_where_at < ASKED_WHERE_SECONDS):
                        # the answer to the pilot's "where to?" ("I said Green Top Nursery") is the
                        # request: before, it was only remembered, and the next "go" read it back again
                        destination = named
                        self.__asked_where_at = 0.0
                    # A correction while a request is pending ("not Goodneighbor,
                    # Sanctuary Hills") is the new request, no trigger needed.
                    if named and self.__pending_flight and is_correction(text):
                        destination = named
                # an order to the pilot goes at once, no read-back (a flight to a place is read back)
                from src.flight_command import goes_without_readback
                player_aboard = talk.context.player_aboard()
                if (not destination and pilot_here and not self.__pending_flight and not player_aboard
                        and not self._aircraft_in_flight(talk) and self.__place_memory.last is None
                        and not self.__fresh_companion_suggestion(talk)):
                    # "Take off", with nowhere set and the player staying on the ground: up, and circling overhead.
                    # It did nothing, three times, and the pilot said he was lifting off. Not past a place named
                    # a moment ago (that is read back), and with others about only by his name or the bare words.
                    from src.flight_command import takeoff_order
                    destination = takeoff_order(text, bare_only=not said_to_pilot)
                    if destination:
                        logger.log(23, f"'{text.strip()}' with nowhere set and the player on the ground: the "
                                       f"aircraft goes up and circles overhead")
                if (not destination and pilot_here and said_to_pilot
                        and not gives_the_word(text) and not is_cancel(text)):
                    # An order that matched nothing was answered as if carried out ("Copy that, circling now!")
                    # while the aircraft did nothing: the pilot is told he did not catch one, and asks again.
                    from src.flight_command import (asks_for_manual, garbled_to_the_pilot, no_order_event,
                                                    sounds_like_an_order)
                    if not asks_for_manual(text) and (sounds_like_an_order(text) or garbled_to_the_pilot(text)):
                        talk.context.add_ingame_event(radio_tag + no_order_event())
                        logger.log(23, f"No order recognised in '{text.strip()}', said to the pilot: he is told "
                                       f"he did not catch it")
                def the_pilot() -> str:
                    """The pilot's name as the conversation knows him ("Pilot Oakes"), on a radio call too."""
                    here = next((c.name for c in talk.context.npcs_in_conversation.get_all_characters()
                                 if getattr(c, "game_name", "") == "My Pilot"), "")
                    if not here and target and target.get("is_pilot"):
                        here = str(target.get("name", ""))
                    return here

                def fly_the_held() -> None:
                    """The flight held for the read-back is flown: the action for the game, and the pilot told."""
                    queue_action(self.__pending_flight.destination.action)
                    # no gun ammunition: FPV stays on the ground, and the pilot says so
                    from src.flight_command import empty_guns_event
                    from src.pilot_chart import parse_chart
                    chart = parse_chart(talk.context.get_custom_context_value(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART) or "")
                    grounded = empty_guns_event(self.__pending_flight.destination,
                                                chart.gun_ammo if chart else None,
                                                self._aircraft_in_flight(talk),
                                                chart.gun_ammo_type if chart else "")
                    if grounded:
                        logger.log(23, f"Flight '{self.__pending_flight.destination.name}' confirmed, but the guns are "
                                       f"empty - the pilot is told it stays down")
                    talk.context.add_ingame_event(radio_tag + (grounded or confirmed_event(
                        self.__pending_flight.destination, airborne=self._aircraft_in_flight(talk),
                        player_aboard=player_aboard)))
                    talk.context.add_ingame_event(radio_tag + pilot_answers_event(the_pilot()))
                    if not grounded:
                        self._word_given(talk, self.__pending_flight.destination, player_aboard)
                    logger.log(23, f"Flight to '{self.__pending_flight.destination.name}' confirmed, action queued")
                    if not grounded:
                        # (v155) no companion carry-on in the minute after take-off: it was always the view
                        from src.flight_command import GROUP_BEAT_HOLD_AFTER_TAKEOFF
                        talk.hold_group_beat(GROUP_BEAT_HOLD_AFTER_TAKEOFF)
                    self.__flown = (self.__pending_flight.destination.name, time.time())
                    self.__pending_flight = None
                    self.__place_memory.forget()

                if destination and goes_without_readback(destination, self._aircraft_in_flight(talk), player_aboard):
                    queue_action(destination.action)
                    # no gun ammunition: FPV stays on the ground, and the pilot says so
                    from src.flight_command import empty_guns_event
                    from src.pilot_chart import parse_chart
                    chart = parse_chart(talk.context.get_custom_context_value(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART) or "")
                    grounded = empty_guns_event(destination, chart.gun_ammo if chart else None,
                                                self._aircraft_in_flight(talk), chart.gun_ammo_type if chart else "")
                    talk.context.add_ingame_event(radio_tag + (grounded or confirmed_event(
                        destination, airborne=self._aircraft_in_flight(talk), player_aboard=player_aboard)))
                    talk.context.add_ingame_event(radio_tag + pilot_answers_event(the_pilot()))
                    if not grounded:
                        self._word_given(talk, destination, player_aboard)
                    logger.log(23, f"Order '{destination.name}' sent at once, from '{text.strip()}'")
                    self.__pending_flight = None
                    destination = None
                    if place_with_order is not None:
                        self.__pending_flight = PendingFlight(place_with_order, time.time())
                        # the order takes off: the place waits for the word through it
                        self.__held_with_order = self.__pending_flight
                        talk.context.add_ingame_event(radio_tag + request_event(
                            place_with_order, pilot_present=True, player_aboard=player_aboard,
                            airborne=self._aircraft_in_flight(talk)))
                        logger.log(23, f"Flight request '{place_with_order.name}' ({place_with_order.kind}), named "
                                       f"with that order, held for read-back")
                elif destination and destination.kind != "order" and said_with_the_word(text, destination.name):
                    # the place and the word in one breath ("Fly to <place>, go"): no read-back to answer
                    self.__pending_flight = PendingFlight(destination, time.time())
                    logger.log(23, f"Flight request '{destination.name}' said with the word, from '{text.strip()}'")
                    fly_the_held()
                elif destination:
                    self.__pending_flight = PendingFlight(destination, time.time())
                    talk.context.add_ingame_event(radio_tag + request_event(destination, pilot_present=True,
                                                                                 player_aboard=player_aboard,
                                                                                 airborne=self._aircraft_in_flight(talk)))
                    logger.log(23, f"Flight request '{destination.name}' ({destination.kind}) held for "
                                   f"read-back, from '{text.strip()}'")
                elif self.__pending_flight and gives_the_word(text):
                    fly_the_held()
                elif self.__pending_flight and (is_cancel(text) or rules_out(text, self.__pending_flight.destination)):
                    talk.context.add_ingame_event(radio_tag + cancelled_event(self.__pending_flight.destination,
                                                                              airborne=self._aircraft_in_flight(talk)))
                    logger.log(23, f"Flight to '{self.__pending_flight.destination.name}' cancelled")
                    self.__pending_flight = None
                    self.__place_memory.forget()
                elif (pilot_here and is_ready(text) and self.__flown is not None
                        and time.time() - self.__flown[1] < FLOWN_SECONDS):
                    # the word a second time, a moment after it was given: the flight is under way - before, it
                    # found nothing held and the pilot asked where to
                    talk.context.add_ingame_event(radio_tag + already_under_way_event(self.__flown[0]))
                    logger.log(23, f"The word again, just after the flight to '{self.__flown[0]}' was flown: "
                                   f"nothing asked")
                elif pilot_here and self.__vb_settlements and is_ready(text):
                    # "ready" with nothing held, and a pilot about (the
                    # settlement list only arrives with one): he must ask
                    # where to, not lift off in words.
                    from src.flight_command import is_here
                    remembered = self.__place_memory.last
                    if is_here(remembered, "" if self._aircraft_in_flight(talk) else self.__last_ground_location):
                        remembered = None           # the place the aircraft stands in is no request either
                    suggested = None if remembered else self.__fresh_companion_suggestion(talk)
                    if suggested and not self._aircraft_in_flight(talk):
                        # a companion: "Let's head to <place>!" - the player: "Let's go". That place is the request:
                        # read back, flown on the next word
                        found, who = suggested
                        self.__companion_suggested = None
                        self.__pending_flight = PendingFlight(found, time.time())
                        talk.context.add_ingame_event(radio_tag + request_event(found, pilot_present=True,
                                                                                     player_aboard=player_aboard))
                        logger.log(23, f"Ready with nothing held: '{found.name}', named by {who} a moment ago, is "
                                       f"taken as the request and read back")
                    elif remembered and not self._aircraft_in_flight(talk):
                        # A place named a moment ago without a trigger phrase is
                        # the request; read back, flown on the next "ready".
                        self.__pending_flight = PendingFlight(remembered, time.time())
                        talk.context.add_ingame_event(radio_tag + request_event(remembered, pilot_present=True,
                                                                                     player_aboard=player_aboard))
                        logger.log(23, f"Ready with nothing held: '{remembered.name}', named a moment ago, "
                                       f"is taken as the request and read back")
                    elif not self._aircraft_in_flight(talk):  # not mid-flight
                        talk.context.add_ingame_event(radio_tag + no_course_event())
                        self.__asked_where_at = time.time()
                        logger.log(23, "Ready said with no flight request pending; pilot told to ask where to")
                    else:
                        # "Yeah." while airborne told the pilot no course was set, and he guessed.
                        logger.log(23, "Ready said mid-flight with nothing pending; no 'ask where to' nudge")
                if (pilot_here and held_before is not None and self.__pending_flight is held_before
                        and not self._aircraft_in_flight(talk)):
                    # A request still waits for the word after a line that was about something else: the pilot
                    # answered it "Copy that, lifting off!" and the request then ran out. He is told where it stands.
                    # On the ground only: "it has not taken off" said in the air is the pilot told she is not flying.
                    talk.context.add_ingame_event(radio_tag + still_waiting_event(held_before.destination))

            updated_player_text, update_events, player_spoken_sentence = talk.process_player_input(
                player_text, before_events=on_player_text)

            # If the conversation was ended while we were blocking on STT, discard this
            # stale response so it doesn't pollute the F4SE_HTTP queue and confuse the
            # next conversation.
            if self.__talk is not talk:
                if self.__talk is not None:
                    return self._stale_reply(talk, "Conversation changed while waiting for player input")
                logger.info("Conversation changed while waiting for player input, discarding stale response (returning no-op npc_talk)")
                return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}

            if quest_rundown["hit"]:
                return self._send_quest_stall_line(input_json)

            if update_events:
                self.__last_tts_text = updated_player_text.strip()
                self.__last_tts_generation = self.__conversation_generation
                self.__transcript_returned_at = time.time()
                reply_tts: dict[str, Any] = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REQUESTTYPE_TTS, comm_consts.KEY_TRANSCRIBE: updated_player_text}
                # The game captures vision only on request: the player asked to
                # look (or the model asked to see - see _flag_vision_capture).
                # This reply reaches the game before it sends the input back,
                # so the capture is on disk by the time the model is called.
                from src.conversation.conversation import is_vision_request
                if self.__config.vision_enabled and is_vision_request(updated_player_text):
                    reply_tts[comm_consts.KEY_VISION_CAPTURE] = True
                    self._vision_capture_requested = True
                self._open_mic_join_onto(reply_tts, talk, updated_player_text)
                return reply_tts

            cleaned_player_text = utils.clean_text(updated_player_text)
            npcs_in_conversation = talk.context.npcs_in_conversation
            if not npcs_in_conversation.contains_multiple_npcs(): # actions are only enabled in 1-1 conversations
                # Summary recall: player asks NPC to recap past conversations
                if any(kw in cleaned_player_text for kw in ('summary', 'recap')):
                    recall_sentence = talk.handle_summary_recall()
                    if recall_sentence:
                        topicInfoID = int(input_json.get(comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE, 1))
                        topicInfoID = self.__game.get_corrected_topic_id(topicInfoID)
                        self.__game.prepare_sentence_for_game(recall_sentence, talk.context, self.__config, topicInfoID, self.__first_line)
                        self.__first_line = False
                        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK, comm_consts.KEY_REPLYTYPE_NPCTALK: self.sentence_to_json(recall_sentence, topicInfoID)}

                # Not for Fallout 4: its scripts have no handler for an action-only reply, so the game sent
                # nothing more and the conversation sat silent until its timeout. The line goes to the NPC.
                action_only_replies = self.__config.game.base_game != GameEnum.FALLOUT4
                for action in (self.__config.actions if action_only_replies else []):
                    # if the player response is just the name of an action, force the action to trigger
                    if action.keyword.lower() == cleaned_player_text.lower().replace(' ','') and npcs_in_conversation.last_added_character:
                        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCACTION,
                                comm_consts.KEY_REPLYTYPE_NPCACTION: {
                                    'mantella_actor_speaker': npcs_in_conversation.last_added_character.game_name,
                                    'mantella_actor_actions': [{'identifier': action.identifier}],
                                    }
                                }

            # if the player response is not an action command, return a regular player reply type
            if player_spoken_sentence:
                topicInfoID: int = int(input_json.get(comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE,1))
                topicInfoID = self.__game.get_corrected_topic_id(topicInfoID)
                self.__game.prepare_sentence_for_game(player_spoken_sentence, talk.context, self.__config, topicInfoID, self.__first_line)
                self.__first_line = False
                return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK, comm_consts.KEY_REPLYTYPE_NPCTALK: self.sentence_to_json(player_spoken_sentence, topicInfoID)}
            else:
                return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}
        finally:
            with self._player_input_lock:
                self._player_input_in_progress = False

    @utils.time_it
    def _gossip_line(self, talk, game_days, location) -> str:
        """The player's deeds by word of mouth (src/remember/gossip.py): settlers and named NPCs
        the player talks to, or settlers chatting among themselves. Companions and pilots have
        their own memories (contact book) and are left out; nothing on a radio call; only with
        memory_graph = Write and use."""
        try:
            if self.__radio_call_active or not game_days:
                return ""
            from src.remember.graph_writer import graph_mode
            if graph_mode(self.__config) != "use":
                return ""
            db = getattr(self.__game, 'conversation_db', None) if self.__game else None
            if db is None:
                return ""
            from src.remember.graph import open_graph
            graph = open_graph(db.db_path)
            if graph is None or not graph.seeded():
                return ""
            if getattr(self, "_GameStateManager__gossip", None) is None:
                from src.remember.gossip import Gossip
                import os as _os
                self.__gossip = Gossip(_os.path.dirname(str(db.db_path)))
            npcs = talk.context.npcs_in_conversation
            player_present = npcs.contains_player_character()
            player = npcs.get_player_character() if player_present else self.__last_player_character
            listeners = [(str(c.ref_id or c.name), c.name) for c in npcs.get_all_characters()
                         if not c.is_player_character and getattr(c, "game_name", "") != "Mantella Radio"
                         and self.__radio_contacts.get(c.name) is None]
            return self.__gossip.observe(talk, graph, talk.context.world_id, getattr(player, "name", "") or "",
                                         game_days, listeners, player_present, place=location or "")
        except Exception as e:
            logger.debug(f"Gossip skipped: {e}")
            return ""

    def _start_radio_news(self) -> None:
        """When the WRVR mod is installed: its news slots get the latest (delayed) news in Rex's voice, once per
        server process. Nothing happens without the station; nothing it does is in the way of the server."""
        try:
            if self.__config.game.base_game != GameEnum.FALLOUT4:
                return
            # a singer's pack is not built while a conversation runs: both want the graphics card
            from src import singer_builds
            singer_builds.set_busy(lambda: self.__talk is not None)
            from src.radio_news import broadcast
            # settings changes rebuild this manager: the run asks the newest one whether a conversation is running
            # and which playthrough the game has said is loaded
            broadcast.set_busy(lambda: self.__talk is not None)
            broadcast.set_world_source(self.loaded_world)
            stations = broadcast.find_stations(self.__config.mod_path_base)
            if stations:
                broadcast.start_once(lambda: self._radio_news_run(stations))
        except Exception as e:
            logger.warning(f"Radio news: not started: {e}")

    def _radio_news_run(self, stations) -> None:
        try:
            from pathlib import Path as _Path
            from src.radio_news import broadcast
            from src.radio_news.facts import singer_adverts
            from src.radio_news.store import DB_FILE
            from src.singer_packs import default_root
            tts = self.__chat_manager.tts if self.__chat_manager is not None else None
            if not (tts and self.__client and self.__game):
                logger.info("Radio news: off this session (no voice engine or language model yet)")
                return
            # the voice tools (xWMAEncode, fuz_extractor, FaceFXWrapper): the configured FaceFX folder, else the
            # Mantella mod's own, as every install has it
            tools = next((t for t in (_Path(getattr(self.__config, "facefx_path", "") or ""),
                                      _Path(self.__config.mod_path_base) / "Sound" / "Voice" / "Processing")
                          if str(t) not in ("", ".") and (t / "xWMAEncode.exe").is_file()), None)
            save = _Path(self.__config.save_folder)
            # one run per playthrough the game says is loaded (a save of another one loaded mid-session gets
            # its own): the news never airs one playthrough in another
            broadcast.keep_up(lambda world_of: broadcast.run(
                stations, _Path(self.__game.conversation_folder_path), save / DB_FILE,
                broadcast.mantella_complete(self.__client), broadcast.mantella_voice(tts, tools),
                busy=broadcast.busy_now, world_of=world_of,
                adverts=lambda rotation: singer_adverts(save / "singers_state.json",
                                                        save / "generic_npc_registry.json", default_root(),
                                                        rotation=rotation, world=world_of() or "")),
                broadcast.world_now, stations)
        except Exception as e:
            logger.warning(f"Radio news: stopped: {e}")

    def _note_attack(self, raw, game_day) -> None:
        """Feed SKK's attack state to the radio news' attack log; never in the way of the request."""
        attack_log = getattr(self, "_GameStateManager__attack_log", None)
        if attack_log is None:
            return
        try:
            # until a request has carried the save's world id, the log holds the attack
            attack_log.observe(raw, game_day, self.loaded_world() or "")
        except Exception as e:
            logger.debug(f"Radio news: attack not recorded: {e}")

    def _call_hooks(self, world_id: str, day: float, followers, caller: str, caller_seen_at: str = "") -> list[str]:
        """What a check-in caller can ring about: the save's recent attacks, deeds, rumours, company, hour."""
        from pathlib import Path as _Path
        from src import call_hooks
        from src.radio_news.store import DB_FILE
        return call_hooks.hooks(self.__game.conversation_folder_path, _Path(self.__config.save_folder) / DB_FILE,
                                world_id, day, followers, caller, caller_seen_at)

    def _memory_paths(self):
        """(conversations folder, radio news database) - where this world's memories live."""
        from pathlib import Path as _Path
        from src.radio_news.store import DB_FILE
        return self.__game.conversation_folder_path, _Path(self.__config.save_folder) / DB_FILE

    def _loaded_world_and_day(self, input_json: dict[str, Any], what: str):
        from src import worlds
        world = worlds.clean(str(input_json.get(comm_consts.KEY_STARTCONVERSATION_WORLDID) or ""))
        day = input_json.get("mantella_game_days")
        if not world:
            logger.log(23, f"{what}: no world id in the request - nothing done")
            return "", None
        self._follow_playthrough(input_json)
        if not isinstance(day, (int, float)) or isinstance(day, bool) or day <= 1:
            logger.log(23, f"{what}: no usable game day in the request ({day!r}) - nothing done")
            return "", None
        self.__last_world_id = world
        self.__world_known = True
        self._tell_game_world(world, load_check=what == "Load check")
        return world, float(day)

    def _observe_overflight(self, talk, location, airborne: bool, destination: str, worldspace: str) -> None:
        """Once per flight, someone aboard who remembers a place below says a line about it (src/overflight.py)."""
        try:
            if self.__overflight.line:
                self.__overflight.settle(talk.npc_turn_outcome(self.__overflight.line))
            place = self.__overflight.observe(airborne, location or "", destination, worldspace)
            if not place:
                return
            characters = [c for c in talk.context.npcs_in_conversation.get_all_characters()
                          if not c.is_player_character]
            # the pilot first: it is their view, and they fly over these places every day
            characters.sort(key=lambda c: getattr(c, "game_name", "") != "My Pilot")
            db = getattr(self.__game, 'conversation_db', None) if self.__game else None
            line = self.__overflight.remembered_line(
                db, talk.context.world_id, [utils.remove_trailing_number(c.name) for c in characters], place,
                exclude_conversation=talk.conversation_id)
            if line:
                talk.npc_turn_now(line)
        except Exception as e:
            logger.warning(f"Overflight check failed: {e}")

    def arrival(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """(scripts v156) A companion summoned over the radio walked up while a conversation was running. The game
        added them and queued their greeting event, but sends nothing while the microphone waits, so the server
        heard of them only with the player's next line and they stood there silent until then. This request
        carries the actors and the context (with the greeting event): the newcomer is added and speaks at once.
        A conversation that was not running is opened by the game with the greeting as its first line."""
        reply = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_ARRIVAL}
        talk = self.__talk
        name = str(input_json.get(comm_consts.KEY_ARRIVAL_NAME, "") or "").strip()
        if not talk or not name:
            logger.log(23, f"Arrival of '{name}' with no conversation running - nothing to do")
            return reply
        self.__update_context(input_json)
        try:
            player = talk.context.npcs_in_conversation.get_player_name() or "the player"
        except Exception:
            player = "the player"
        logger.log(23, f"{name} arrived mid-conversation: they speak now")
        talk.npc_turn_now(f"[{name} has just walked up and joined you. {name} speaks now: announce yourself and "
                          f"greet {player} in your own words, briefly. Speak, do not narrate.]")
        return reply

    @staticmethod
    def _note_prologue(input_json: dict[str, Any]) -> None:
        """(scripts v204) Whether the player is out of the vault: the open mic starts nothing before that."""
        if comm_consts.KEY_PROLOGUE_OVER in input_json:
            from src import live_link as _live
            _live.live_link.set_prologue_over(bool(input_json[comm_consts.KEY_PROLOGUE_OVER]))

    def load_check(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """(scripts v154) A save was loaded: are there memories of this world dated after it? The game shows the
        count and asks the player; see rollback() for the answer. src/remember/rollback.py. The day is echoed
        so the game can tell this answer from an earlier load's."""
        from src.remember import rollback as rb
        self._note_prologue(input_json)
        if self.__talk is not None:
            # A load (or a game restart) leaves no conversation in the game, and it sends no end. Kept here, what was
            # said went to a conversation nobody read and the open mic never listened again: the stale clean-up only
            # comes with a start, and with the open mic no start comes while one is held here.
            logger.log(23, "Load check: a conversation was still open here - the loaded game has none; closed")
            self.end_conversation({})
        reply = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_LOADCHECK,
                 comm_consts.KEY_ROLLBACK_COUNT: 0, comm_consts.KEY_ROLLBACK_HOURS: 0.0,
                 "mantella_game_days": input_json.get("mantella_game_days")}
        world, day = self._loaded_world_and_day(input_json, "Load check")
        if not world:
            return reply
        try:
            conv_dir, radio = self._memory_paths()
            latest = rb.latest_day(conv_dir, radio, world)
            if not rb.behind(latest, day):
                logger.log(23, f"Load check: save at day {day:.3f}, nothing dated after it")
                return reply
            counts = rb.count_after(conv_dir, radio, world, day)
            total = sum(counts.values())
            hours = (latest - day) * 24.0
            logger.log(23, f"Load check: save at day {day:.3f} is {hours:.1f} game hours behind the latest memory "
                           f"({latest:.3f}); {total} record(s) dated after it: {counts}. Asking the player.")
            reply[comm_consts.KEY_ROLLBACK_COUNT] = total
            reply[comm_consts.KEY_ROLLBACK_HOURS] = round(hours, 1)
        except Exception as e:
            logger.warning(f"Load check failed ({e}); memories kept")
        return reply

    def rollback(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """(scripts v154) The player's answer: "delete" removes every memory dated after the loaded save, after a
        backup of each database; anything else keeps them."""
        from src.remember import rollback as rb
        reply = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_ROLLBACKDONE, comm_consts.KEY_ROLLBACK_COUNT: 0,
                 "mantella_game_days": input_json.get("mantella_game_days")}
        choice = str(input_json.get(comm_consts.KEY_ROLLBACK_CHOICE) or "").strip().lower()
        world, day = self._loaded_world_and_day(input_json, "Rollback")
        if not world:
            return reply
        if choice != "delete":
            logger.log(23, f"Rollback: the player keeps the memories dated after the save ({choice or 'no answer'})")
            return reply
        try:
            conv_dir, radio = self._memory_paths()
            removed = rb.delete_after(conv_dir, radio, world, day)
            total = rb.removed_total(removed)
            errors = removed.get("errors") or []
            if errors:
                logger.warning(f"Rollback to day {day:.3f}: PARTIAL - removed {removed}; not cleared: {errors} "
                               f"(backups beside the databases)")
            else:
                logger.log(23, f"Rollback to day {day:.3f}: removed {removed} (backups beside the databases)")
            attack_log = getattr(self, "_GameStateManager__attack_log", None)
            if attack_log is not None:
                attack_log.forget_after(world, rb.cut_day(day))
            # a summary or graph batch still being written for a dead conversation lands after this: noted, so
            # the next load check's count has an explanation
            self._last_rollback = (world, day, time.time())
            logger.log(23, "Rollback: writes still in flight for a removed conversation (a summary, a memory batch) "
                           "would land after it and show in the next load check")
            reply[comm_consts.KEY_ROLLBACK_COUNT] = total
        except Exception as e:
            logger.warning(f"Rollback failed before anything was removed ({e}); memories kept")
        return reply

    def incoming_check(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """The idle game asks whether anyone is calling the player (scripts v86,
        src/incoming_calls.py). The answer is a caller - the game then rings and waits for
        the handset - or none. Never while a conversation runs."""
        none = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_INCOMINGNONE}
        self._follow_playthrough(input_json)
        self._note_prologue(input_json)
        # the game dropped a call because the caller is dead (a pilot with FPV's mortality on):
        # not offered again - and not rung again, the ring is played here. A face-to-face sighting clears it.
        dead = str(input_json.get("mantella_dead_caller") or "").strip()
        if dead:
            self.__radio_contacts.mark_unreachable(dead, "dead")
            # the ring still waiting for an answer is theirs: withdrawn, or it blocked every other caller and
            # then counted as a missed call with an urgent retry
            self.__incoming_calls.withdraw(dead, "the caller is dead")
            logger.log(23, f"Incoming calls: {dead} is dead - not offered again")
        # the save says which playthrough this is, so calls and attacks are filed under it before any conversation
        from src import worlds
        sent = worlds.clean(str(input_json.get(comm_consts.KEY_STARTCONVERSATION_WORLDID) or ""))
        if sent and not self.__talk:
            self.__last_world_id = sent
            self.__world_known = True
            self._tell_game_world(sent)
        # (scripts v145) a registry settler the game found no actor for: the ring was played here to
        # nobody; not offered again in this world - read after the check's world id, which a save
        # loaded since the last check has just changed
        # a contact the game found under another load index than the book's: the book takes the id as it is now
        fix_name, _, fix_id = str(input_json.get("mantella_ref_fix") or "").rpartition("|")
        if fix_name.strip() and fix_id.strip().lstrip("-").isdigit():
            if self.__radio_contacts.set_dial_ref(fix_name.strip(), int(fix_id)):
                logger.log(23, f"Radio contacts: {fix_name.strip()} is at another place in the load order - id updated")
        unresolved = str(input_json.get("mantella_unresolved_caller") or "").strip()
        if unresolved:
            self.__incoming_calls.mark_unresolved(unresolved, self.__last_world_id)
        # an attack with nobody talking is kept for the news too
        self._note_attack(input_json.get("mantella_skk_attack"), input_json.get("mantella_game_days"))
        if self.__talk:
            return none
        registry = getattr(self.__game, '_generic_npc_registry', None) if self.__game else None
        entries = registry.all_entries() if registry else []
        offer = self.__incoming_calls.decide(input_json, self.__radio_contacts.snapshot(), entries,
                                             time.time(), self.__last_world_id,
                                             player_at=getattr(self, "_GameStateManager__last_ground_location", "") or "")
        if offer is None:
            return none
        # The ring is heard once the game has found the caller (incoming_ringing): played here, it rang
        # for a call the game then dropped, and the handset opened the switchboard instead. Scripts from
        # before that request never send it, so for them it still plays now.
        if not input_json.get("mantella_ring_on_confirm"):
            self._play_incoming_ring()
        # the caller's voice loads while it rings: their first line is not a cold start
        self._warm_voice(offer.persona)
        from src.incoming_calls import papyrus_form_id
        settler = offer.persona.get("settler_ref", "") if not offer.dial_ref_id else ""
        settler_full = offer.persona.get("settler_full", "") if not offer.dial_ref_id else ""
        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_INCOMINGCALL,
                comm_consts.KEY_INCOMING_CALLER_NAME: offer.name,
                comm_consts.KEY_INCOMING_CALLER_REF: papyrus_form_id(offer.dial_ref_id) if offer.dial_ref_id else "",
                # a registry settler: its six digits under both load indexes the game may have
                comm_consts.KEY_INCOMING_SETTLER_REF: (papyrus_form_id(settler_full) if settler_full else
                                                       f"{papyrus_form_id('FF' + settler)}|{papyrus_form_id('00' + settler)}"
                                                       if settler else "")}

    def _play_incoming_ring(self) -> None:
        try:
            from src.dial_tone import ensure_incoming_ring, INCOMING_RING_FILE
            import os as _os
            ring = ensure_incoming_ring(_os.path.join(self.__config.save_folder, INCOMING_RING_FILE))
            if ring:
                # stoppable: cut the moment the call is answered (played
                # to its end it held the in-ear line ~8 s and the caller's lines queued behind)
                self._ring_cut = threading.Event()
                until = getattr(self.__game, "play_audio_until", None)
                if callable(until):
                    threading.Thread(target=until, args=(str(ring), 0.6, self._ring_cut), daemon=True).start()
                else:
                    self.__game.play_audio_async(str(ring), volume=0.6)
        except Exception as e:
            logger.warning(f"Could not play the incoming-call ring: {e}")

    def incoming_ringing(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """The game found the caller it was offered and is showing the call: now it rings. An offer withdrawn
        or expired meanwhile, or another caller's, does not."""
        none = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_INCOMINGNONE}
        name = str(input_json.get(comm_consts.KEY_INCOMING_CALLER_NAME) or "").strip()
        if self.__talk:
            return none          # a conversation's own poll read the offer: no ring over its lines
        pending = self.__incoming_calls.pending
        if pending is None or pending.name != name:
            logger.log(23, f"Incoming call: the game shows a call from '{name}' that is no longer offered - no ring")
            return none
        self._play_incoming_ring()
        return none

    MAX_ROUNDS_WITH_NOTHING_TAKEN = 200      # about ten seconds of the same report

    def release_conversation(self, received: dict[str, Any]) -> bool:
        """The game closed the conversation with this number while a request of it was open. Any other
        number is a conversation that is already gone, or the next one."""
        serial = received.get(comm_consts.KEY_CONV_SERIAL)
        if self.__talk is None or serial is None or serial != getattr(self, "_conv_serial", None):
            return False
        logger.log(23, "The game ended the conversation while a request was open - closed now")
        self.end_conversation(received)
        return True

    def end_conversation(self, input_json: dict[str, Any]) -> dict[str, Any]:
        self.__events_logged = []          # the game clears its event array with the conversation
        self.__last_start_time = 0
        self.__last_start_actors = set()
        # an add-on activity cannot outlive its conversation: what the pack tracks of it is forgotten here
        addons.conversation_ended()
        from src import outfit_orders as _outfit_orders
        _outfit_orders.drop_pending("conversation ended")
        # Stop STT immediately so any player_input thread blocking on mic exits promptly
        # instead of waiting for the full 120s silence timeout (which would produce a stale
        # HTTP response that pollutes the F4SE_HTTP queue and breaks the next conversation).
        # Null self.__talk BEFORE stop_listening so player_input's stale guard fires.
        if(self.__talk):
            old_talk = self.__talk
            self.__talk = None
            self._conv_serial = None
            # ended before the mic is stopped: the reader the stop wakes looks at this, and took the stop
            # for the player's silence when it was still unset
            old_talk.closing()
            if self.__stt:
                self.__stt.stop_listening()
            # Extract end timestamp from game client
            end_timestamp = input_json.get(comm_consts.KEY_ENDCONVERSATION_TIMESTAMP, None)
            # async_save: summarization can take 15-30s (LLM call) — don't block the
            # game's end_conversation reply on it. Crash recovery picks up orphans.
            old_talk.end(end_timestamp, async_save=True)
        elif self.__stt:
            self.__stt.stop_listening()

        logger.log(24, '\nConversations not starting when you select an NPC? See here:')
        logger.log(25, 'https://art-from-the-machine.github.io/Mantella/pages/issues_qna')
        logger.log(24, '\nWaiting for player to select an NPC...')
        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_ENDCONVERSATION}
    
    def _deduplicated_end_response(self, reason: str) -> dict[str, Any]:
        """Return end_conversation only if this is the first thread to do so.

        When a conversation ends, multiple concurrent continue_conversation threads
        all try to return end_conversation. Each response piles up in the F4SE_HTTP
        queue as stale data. Only the first is legitimate; suppress the rest with a
        harmless npctalk response that Papyrus will ignore (no speaker → no action).
        """
        if self.__end_conversation_sent.is_set():
            logger.info(f"Suppressing duplicate end_conversation ({reason})")
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}
        self.__end_conversation_sent.set()
        logger.warning(reason)
        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_ENDCONVERSATION}

    def _stale_reply(self, old_talk, reason: str) -> dict[str, Any]:
        """The reply to a request made for a conversation that is no longer the running one.

        Ended: the end, once. Replaced by a newer start: the game reads its replies off one queue
        and takes the first after its start as the start's own, so an end sent here ended the NEW
        conversation - a call answered while a settlers' chat was being set up was hung up on the
        game side as it began, and the caller's greeting played to a call that no longer existed.
        The no-call reply is one the game drops and goes on waiting."""
        if self.__talk is not None and self.__talk is not old_talk:
            logger.info(f"{reason} - a newer conversation is running; the game is told to keep waiting")
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_INCOMINGNONE}
        return self._deduplicated_end_response(reason)

    def _reset_radio_call_state(self):
        """Forget everything about a call in progress.

        Call state used to be cleared only by a context update that reported
        no radio call. Hanging up ends the conversation, so between two
        consecutive calls no such update arrives and the second call inherited
        a switchboard that already believed itself connected - no dial tone,
        no greeting, and the LLM free to answer as the operator.
        """
        self.__radio_call_active = False
        self.__radio_operator = None
        self.__radio_greeted = False
        self.__radio_dial_target = None
        self.__radio_ringing = None
        self.__radio_ring_started = 0.0
        self.__incoming_offer = None

    ANSWERED_AGAIN_SECONDS = 30.0

    def _answered_again(self, incoming_raw):
        """The offer answered a moment ago, when the game reports the same caller once more."""
        last = getattr(self, "_last_answered", None)
        if not last or time.time() - last[1] > self.ANSWERED_AGAIN_SECONDS:
            return None
        offer = last[0]
        # the same match the first answer used (a light-plugin settler by their full id)
        if not offer.answered_by(incoming_raw):
            return None
        logger.info(f"Radio: the answer to {offer.name}'s call came again - still that call")
        return offer

    def _begin_radio_call(self, incoming_raw=None):
        """Open the switchboard and start the ring.

        Ring the moment the handset is used: the wait before the switchboard
        answers is unavoidable (the request has to arrive and the line has to
        be synthesized) and silence there reads as the item having done
        nothing. Reached from two places - the context flag and the actor
        batch - whichever arrives first.
        """
        from src.radio_operator import RadioOperator
        with _RADIO_BEGIN_LOCK:
            # Both callers check for no operator first, from different requests: two batches
            # of one answer arriving together both got past that check. The second found the
            # offer already taken, opened the switchboard and played the dial tone over the
            # caller who had just been put through.
            if self.__radio_operator is not None:
                return
            self.__radio_operator = RadioOperator()
        # An incoming call answered (scripts v86): the game has already told the repository
        # who is calling (SetRadioCallee), so the switchboard stays out of it and the call
        # is treated as a ring already out - _resolve_ring connects on the game's report and
        # the caller speaks first, with their reason.
        offer = self.__incoming_calls.answer(incoming_raw, time.time()) if incoming_raw else None
        if offer is None and incoming_raw:
            # the same answer again moments later (the call state was reset in between): still
            # the call that was answered, not a stale one for the switchboard
            offer = self._answered_again(incoming_raw)
        if offer is not None:
            self._last_answered = (offer, time.time())
            self.__radio_operator.mark_connected()
            self.__radio_greeted = True
            persona = self._locate(offer.persona)
            self.__radio_dial_target = persona
            self.__radio_ringing = persona
            self.__radio_ring_started = time.time()
            self.__incoming_offer = offer
            logger.info(f"Radio: incoming call from '{offer.name}' answered ({offer.reason})")
            cut = getattr(self, "_ring_cut", None)
            if cut is not None:
                cut.set()
            self._radio_channel_opens()
            return
        if incoming_raw:
            logger.info(f"Radio: the game reported an incoming call ({incoming_raw}) the server no longer holds - "
                        f"opening the switchboard instead")
        try:
            from src.dial_tone import ensure_dial_tone
            import os as _os
            tone = ensure_dial_tone(
                _os.path.join(self.__config.save_folder, "dial_tone.wav"))
            self.__game.play_audio_async(str(tone), volume=0.5)
        except Exception as e:
            logger.warning(f"Could not play the dialling tone: {e}")

    @staticmethod
    def _switchboard_speaker(npcs):
        """The actor a switchboard line must come out of - the relay.

        Not last_added_character: a radiant conversation starting as the
        handset opens makes that somebody else, and the operator's line is
        then synthesised in their voice.
        The relay keeps game_name "Mantella Radio" even after a contact is
        dialled, which is what makes it findable.

        Mirrors Conversation.__switchboard_speaker - both paths speak
        switchboard lines and both must pick the same actor.
        """
        for character in npcs.get_all_characters():
            if getattr(character, "game_name", None) == "Mantella Radio":
                return character
        return npcs.last_added_character

    def _radio_awaiting_name(self) -> bool:
        """Whether the switchboard is still asking who the player wants.

        The beep plays only then - "say the name after the tone". After the
        connection it is the contact's voice that yields the turn.
        """
        operator = self.__radio_operator
        return bool(self.__radio_call_active
                    and operator is not None
                    and not operator.is_connected
                    and not getattr(self, "_GameStateManager__radio_ringing", None))

    def _radio_hang_up(self) -> None:
        """The player put the handset down during the operator phase: the
        switchboard must not connect anybody on the way out."""
        operator = self.__radio_operator
        if operator is not None:
            operator.hang_up()

    def _radio_dial(self, spoken_text: str):
        """One utterance on an open handset channel, handed to the operator.

        Returns a directive for the conversation: what the switchboard says,
        whether the prompt must be rebuilt (the callee's identity changed),
        and whether the line drops. None means "not a switchboard turn" -
        the player is already connected and talking to a person.
        """
        if not self.__radio_call_active:
            return None
        # Created here as well as on the context flag: if the operator were
        # ever missing while a call is open, generation would run and the
        # LLM would speak AS the switchboard - inventing a relay and
        # roleplaying someone in the robot voice. While the line is unconnected the machine answers
        # every turn, so the LLM never gets the chance.
        if self.__radio_operator is None:
            from src.radio_operator import RadioOperator
            self.__radio_operator = RadioOperator()
        operator = self.__radio_operator
        if operator.is_connected:
            if getattr(self, "_GameStateManager__radio_ringing", None):
                # Still ringing: the game has not yet said whether the
                # contact can answer, and the relay still wears the
                # operator. Nothing said now reaches anyone.
                return {"silent": True}
            return None
        if operator.is_hung_up:
            # The channel has been cleared and the end sequence has not
            # caught up yet. Returning None here would mean "not a
            # switchboard turn" and hand the turn to the LLM - which would
            # then answer AS the operator, on a line already dropped.
            logger.info("Radio dial: channel already cleared, staying silent")
            return {"silent": True}
        if not (spoken_text or "").strip():
            # Nothing heard yet: ask again rather than let the LLM fill it.
            return {"line": operator.greet(self.__radio_contacts)}

        result = operator.hail(spoken_text, self.__radio_contacts)
        if result is None:
            return None
        if not result.persona:
            # Misheard or unknown: the operator says so itself, and the LLM
            # must not answer over the top of it.
            return {"line": result.line, "hang_up": result.hang_up}

        persona = self._locate(result.persona)
        self.__radio_dial_target = persona
        # ORDER MATTERS, and getting it wrong is audible: the connecting
        # line must be SYNTHESISED while the relay still wears the
        # operator's voice, so the ring is handed back to be started after
        # the line, not done here. Doing the swap here made the contact say
        # "Connecting". The swap itself waits for the game's word on the
        # contact - see _resolve_ring: otherwise a dead contact still answers.
        return {"line": operator.CONNECTING,
                "then": lambda: self._ring(persona)}

    # How long the switchboard waits for the game to report on the dialled
    # contact before putting the call through regardless. The report rides
    # on the next poll after "Connecting." is spoken, normally 1-3 s; a
    # contact captured before dial_ref_id existed never resolves.
    RING_TIMEOUT_SECONDS = 8.0

    def _ring(self, persona: dict) -> None:
        """Tell the game who was dialled and wait for its word on them."""
        self.__radio_ringing = persona
        self.__radio_ring_started = time.time()
        self._queue_callee(persona)
        logger.info(f"Radio dial: ringing '{persona['name']}'")
        # the contact's voice loads on the server while the ring is out
        self._warm_voice(persona)

    def _warm_voice(self, persona: dict) -> None:
        """Load a voice on the TTS server before its first line (OmniVoice only; others: no-op).
        The voice the line will really use (warming the CSV name while the lines speak as the
        in-game voice type left the cold start in place)."""
        voice = ""
        try:
            tts = self.__chat_manager.tts if self.__chat_manager is not None else None
            warm = getattr(tts, "warm_voice", None)
            pick = getattr(tts, "_resolve_reference", None)
            voice = persona.get("voice_model", "") or ""
            if callable(pick):
                voice = pick(voice, persona.get("in_game_voice") or None, persona.get("csv_voice") or None,
                             persona.get("advanced_voice") or None, persona.get("gender")) or voice
            if voice and callable(warm):
                warm(voice)
        except Exception as e:
            logger.debug(f"Could not warm voice '{voice}': {e}")

    def _radio_channel_opens(self) -> None:
        """A squelch and a moment of static as a call connects: the first line is still being
        written and voiced, and silence there sounds like a hang. Short - in-ear
        playback is one sound at a time and the first line waits for it."""
        try:
            from src.dial_tone import ensure_radio_static, RADIO_STATIC_FILE
            import os as _os
            # a radio_connect.wav in the save folder (e.g. cut from the game's own static) is
            # preferred; the generated squelch only when that file is not there
            fx = _os.path.join(self.__config.save_folder, "radio_connect.wav")
            if not _os.path.isfile(fx):
                fx = ensure_radio_static(_os.path.join(self.__config.save_folder, RADIO_STATIC_FILE))
            if fx:
                self.__game.play_audio_async(str(fx), volume=0.5)
        except Exception as e:
            logger.debug(f"Could not play the radio static: {e}")

    def _resolve_ring(self, input_json: dict[str, Any]) -> None:
        """One poll while a ring is out. The game reports the callee's state
        (MantellaRepository.BuildCalleeState) once it has resolved the
        reference: dead or hostile gets the operator's fixed no-answer line
        and the book marks the contact; anyone else is put through and
        speaks first. No report within RING_TIMEOUT_SECONDS connects anyway,
        which is what every call did before."""
        persona = getattr(self, "_GameStateManager__radio_ringing", None)
        talk = self.__talk
        if not persona or not talk:
            return
        raw = ((input_json.get(comm_consts.KEY_CONTEXT, {}) or {})
               .get(comm_consts.KEY_CONTEXT_CUSTOMVALUES, {}) or {}
               ).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE)
        from src.callee_context import parse_callee_state, callee_unreachable
        state = parse_callee_state(raw)
        if not state.get("name"):
            waited = time.time() - self.__radio_ring_started
            if waited < self.RING_TIMEOUT_SECONDS:
                return
            logger.warning(f"Radio dial: no word from the game on '{persona['name']}' "
                           f"after {waited:.0f}s - connecting anyway")
        self.__radio_ringing = None
        why = callee_unreachable(raw)
        if why:
            logger.info(f"Radio dial: '{persona['name']}' is {why} - no answer")
            if self.__radio_contacts is not None:
                self.__radio_contacts.mark_unreachable(persona["name"], why)
            if self.__radio_operator is not None:
                self.__radio_operator.hang_up()
            from src.radio_operator import RadioOperator
            talk.speak_switchboard_line(RadioOperator.NO_ANSWER_ON_CHANNEL, hang_up=True)
            return
        # the game knows where they are: that, not where they were last seen (a pilot sent
        # elsewhere was otherwise told he was still at his last sighting).
        persona = self._relocate(persona, state)
        offer = getattr(self, "_GameStateManager__incoming_offer", None)
        if offer is not None:
            # Why they called, in their own description: the opener is generated from the prompt
            # alone - queued events only go out with the player's next line. As an event the reason
            # arrived a turn late: callers opened an attack call with small talk, or opened twice.
            persona = dict(persona)
            persona["bio"] = persona.get("bio", "").rstrip() + " " + offer.reason_text
        self._apply_dial(persona, queue_callee=False)
        if offer is None:
            self._radio_channel_opens()      # an outgoing call put through (incoming: at the answer)
        if persona.get("is_pilot"):
            self._tell_the_pilot_her_aircraft(talk)
        talk.connect_dialled_contact()

    def _tell_the_pilot_her_aircraft(self, talk) -> None:
        """The pilot on the radio, told her aircraft's state as the call connects: it came with the first request after
        the connection, and her first answer said she was on the ground while she patrolled."""
        try:
            from src.incoming_calls import aircraft_on_call
            values = self.__last_aircraft[0] if self.__last_aircraft is not None else {}
            talk.context.set_call_aircraft((aircraft_on_call(self.__incoming_calls.last_pilot_status, time.time())
                                            + " " + self._pilot_call_aircraft(values)).strip())
        except Exception as e:
            logger.warning(f"The pilot's aircraft was not told on the call: {e}")

    def _refresh_callee_place(self, talk, custom_context_values) -> None:
        """During a connected call: the game's report names where the callee is - the relay's
        "You are currently at X." follows it. An incoming call connects on the first request,
        before the report has a place, and would otherwise keep the last-seen place."""
        if not self.__radio_call_active or self.__radio_ringing or not self.__radio_dial_target:
            return
        from src.callee_context import parse_callee_state
        raw = (custom_context_values or {}).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE)
        if raw != getattr(self, "_last_callee_raw", None):
            self._last_callee_raw = raw
            logger.info(f"Radio: the game's report on the callee: {raw!r}")
        state = parse_callee_state(raw)
        # together now (in the pilot's cabin, or walked up): not "not physically present"
        try:
            close = float(state.get("km", "")) < TOGETHER_KM
        except (TypeError, ValueError):
            close = False
        from src.radio_contacts import _RADIO_FRAMING
        for npc in talk.context.npcs_in_conversation.get_all_characters():
            if getattr(npc, "game_name", "") != "Mantella Radio":
                continue
            bio = npc.bio or ""
            if close and _RADIO_FRAMING in bio:
                npc.bio = bio.replace(_RADIO_FRAMING, _TOGETHER_FRAMING)
                logger.info(f"Radio: {npc.name} is with the player now - framed as present")
            elif not close and _TOGETHER_FRAMING in bio:
                npc.bio = bio.replace(_TOGETHER_FRAMING, _RADIO_FRAMING)
                logger.info(f"Radio: {npc.name} is apart from the player again - framed as on the radio")
        place = state.get("at") or state.get("near") or ""
        if not place or state.get("travel") == "1":
            return
        sentence = f" You are currently at {place}."
        for npc in talk.context.npcs_in_conversation.get_all_characters():
            if getattr(npc, "game_name", "") == "Mantella Radio" and sentence not in (npc.bio or ""):
                import re as _re
                npc.bio = _re.sub(r" You are currently at [^.]*\.", "", npc.bio or "") + sentence
                logger.info(f"Radio: {npc.name} is at {place} (game report, mid-call)")
                try:
                    if npc.ref_id:
                        # with the playthrough: a place without it left last_seen_world on another save, and
                        # incoming calls in this one kept leaving the contact out
                        self.__radio_contacts.record_location(npc.ref_id, place, world_id=talk.context.world_id)
                except Exception:
                    pass

    def _relocate(self, persona: dict, state: dict) -> dict:
        """Replace the last-sighting "You are currently at X." with the place the game reports
        (at: the location, else near: the nearest map marker), and note it in the contact book."""
        place = (state or {}).get("at") or (state or {}).get("near") or ""
        if not place or state.get("travel") == "1":
            return persona
        import re as _re
        persona = dict(persona)
        persona["bio"] = _re.sub(r" You are currently at [^.]*\.", "", persona.get("bio", "")) + \
            f" You are currently at {place}."
        try:
            if self.__radio_contacts is not None and persona.get("ref_id"):
                world = self.__talk.context.world_id if self.__talk else self.__last_world_id
                self.__radio_contacts.record_location(persona["ref_id"], place, world_id=world)
        except Exception as e:
            logger.debug(f"Radio: could not note {persona.get('name')}'s place: {e}")
        logger.info(f"Radio: {persona.get('name')} is at {place} (game report)")
        return persona

    def _queue_callee(self, persona: dict) -> None:
        """Tell the game who was dialled. Papyrus resolves the reference and
        from then on reports where that person actually is, whether they
        can answer at all, and walks them over if they agree to come. Rides
        on the next spoken line - "Connecting." - which is already queued;
        actions only reach FO4 attached to speech. The full reference, load
        index and all - Game.GetForm cannot find an add-on character
        without it."""
        ref_id = str(persona.get("dial_ref_id") or persona.get("ref_id") or "").strip()
        if not ref_id:
            return
        try:
            # signed: an FF... id (a pilot) is above 2**31 and did not survive Papyrus "as int"
            from src.incoming_calls import papyrus_form_id
            # their name first: the game looks for an id whose plugin has moved only as an actor of this name
            callee_name = str(persona.get("name") or "").strip()
            if callee_name:
                queue_action(f"mantella_radio_calleename_{callee_name}")
            queue_action(f"{comm_consts.ACTION_RADIO_CALLEE_PREFIX}{papyrus_form_id(ref_id)}")
        except ValueError:
            logger.warning(f"Radio dial: contact ref_id '{ref_id}' is not hex; "
                           f"the game will not know who was dialled")

    def _apply_dial(self, persona: dict, queue_callee: bool = True) -> None:
        """Make the relay actor BE the dialled contact."""
        talk = self.__talk
        if not talk:
            return
        from src.radio_contacts import apply_dial_to_character
        for npc in talk.context.npcs_in_conversation.get_all_characters():
            if npc.game_name == "Mantella Radio":
                apply_dial_to_character(
                    npc, persona,
                    characters=talk.context.npcs_in_conversation)
                logger.info(f"Radio dial: connected '{persona['name']}' "
                            f"(voice {persona['voice_model']})")
                if queue_callee:
                    self._queue_callee(persona)
                break

    def _locate(self, persona: dict) -> dict:
        """Give a call persona its whereabouts: the settler registry's
        last-seen settlement when the contact is registry-known (pilot,
        named settlers), else the contact book's own sighting (companions)."""
        from src.radio_contacts import locate_persona
        if persona.get("is_pilot"):
            # where a pilot was last SEEN is no guide - he flies off wherever he is sent and
            # would insist on his last sighting. His place comes from the game's report on his
            # aircraft only.
            return persona
        settlement = ""
        registry = getattr(self.__game, '_generic_npc_registry', None)
        if registry and persona.get("ref_id"):
            entry = registry.lookup(persona["ref_id"])
            if entry:
                settlement = entry.last_seen_settlement
        return locate_persona(persona, settlement or persona.get("last_seen", ""))

    def _idle_mic_prompt(self) -> str:
        """The recogniser's hint between conversations: the names of those in earshot, nearest first, then the
        game's words, as a conversation gives it (see mic_prompt). Nobody in earshot, no hint."""
        from src import live_link as _live
        from src.conversation.conversation import mic_prompt
        from src.stt import Transcriber as _Transcriber
        names = _live.live_link.names_in_earshot()[:_Transcriber.PEOPLE_NEAR]
        if not names:
            return ""
        fallout = "FALLOUT4" in str(getattr(getattr(self.__config, "game", None), "base_game", ""))
        return mic_prompt(names, "", self.__config.stt_prompt, fallout, Conversation.WHISPER_PROMPT_MAX_CHARS)

    def _open_mic_stt(self):
        """The microphone for listening between conversations.

        The game names its input type with a conversation's first request, so after a fresh start nothing said
        was heard until a conversation had been started with the controller. Until the game has said otherwise,
        a picture arriving from the VR plugin is taken for what it is - a headset, with a microphone - and the
        microphone is made here. Typed input named later closes it as before."""
        if self.__stt is None and not self.__input_type_told:
            from src import live_link as _live
            if _live.live_link.fresh():
                with self.__stt_lock:
                    if self.__stt is None and not self.__input_type_told:
                        try:
                            self.__stt = Transcriber(self.__config, self.__stt_api_file, self.__api_file)
                        except Exception as e:
                            # not tried again every round: the first conversation sets it up as it always did
                            self.__input_type_told = True
                            logger.warning(f"IDLE mic: the microphone could not be set up before a conversation ({e})")
        return self.__stt

    def process_stt_setup(self, input_json: dict[str, Any]):
        '''Process the STT setup (mic / text / push-to-talk) based on the settings passed in the input JSON'''
        self.__input_type_told = True
        if input_json[comm_consts.KEY_INPUTTYPE] in (comm_consts.KEY_INPUTTYPE_MIC, comm_consts.KEY_INPUTTYPE_PTT):
            self.__mic_input = True
            # only init Transcriber if mic input is enabled
            with self.__stt_lock:
                if not self.__stt:
                    self.__stt = Transcriber(self.__config, self.__stt_api_file, self.__api_file)
            if input_json[comm_consts.KEY_INPUTTYPE] == comm_consts.KEY_INPUTTYPE_PTT:
                self.__mic_ptt = True
        else:
            self.__mic_input = False
            # under the lock: the listener between conversations may be making the microphone at this moment
            # (the recogniser takes seconds to load) - seen as none here, it was kept and listened
            with self.__stt_lock:
                if self.__stt:
                    self.__stt.stop_listening()
                    self.__stt = None

    ####### JSON constructions #########

    @utils.time_it
    def character_to_json(self, character_to_jsonfy: Character) -> dict[str, Any]:
        return {
            comm_consts.KEY_ACTOR_BASEID: character_to_jsonfy.base_id,
            comm_consts.KEY_ACTOR_NAME: character_to_jsonfy.name,
        }
    
    @staticmethod
    def _registry_ref_id(raw) -> str:
        """A reference id as the generic NPC registry keys it (load-order byte dropped),
        the same as load_character does."""
        ref_id = utils.convert_to_skyrim_hex_format(str(raw))
        return ref_id[-3:].rjust(6, "0") if ref_id.startswith('FE') else ref_id[-6:]

    def singer_event(self, request: dict) -> dict:
        """A bar singer plugin message (src/bar_singers.py, POST /singer).
        "assigned" / "unassigned": a settler took or left a singer's microphone;
        "live": a singer is loaded near the player - the voice folder gets their songs;
        "song_started" / "song_ended": a song of theirs began or stopped.
        What a save load reports waits until the playthrough is known (src/singer_inbox.py)."""
        if not hasattr(self.__game, "bar_singers"):
            return {"ok": False}
        return self._singer_inbox().take(request)

    def _singer_ref(self, request: dict) -> str:
        return self._registry_ref_id(next((v for k, v in request.items() if str(k).lower() == "ref_id"), 0))

    def _singer_has_act(self, request: dict) -> bool:
        return bool(self.__game.bar_singers().pack_of(self._singer_ref(request)))

    def _singer_gives_act_back(self, request: dict) -> None:
        self.__game.bar_singers().unassigned(self._singer_ref(request))

    def _take_singer_event(self, request: dict) -> dict:
        """One bar singer message, carried out in the playthrough now served."""
        game = self.__game
        singers = game.bar_singers()
        request = {str(k).lower(): v for k, v in request.items()}      # Papyrus may change a string's case
        event = str(request.get("event", "")).lower()
        ref_id = self._registry_ref_id(request.get("ref_id", 0))
        if event == "assigned":
            name, race = str(request.get("name", "")), str(request.get("race", ""))
            gender = int(request.get("gender", 0))
            game.register_generic_for_singer(ref_id, name, race, gender)
            take = request.get("take_stage", True)
            take_stage = take if isinstance(take, bool) else str(take).strip().lower() not in ("false", "0", "")
            pack = singers.assigned(ref_id, gender, race, name, take_stage=take_stage)
            return {"ok": True, "singer": bool(pack), "stage_name": (pack or {}).get("stage_name", "")}
        if "set" in request and hasattr(singers, "use_set"):
            singers.use_set(request.get("set"))          # (v12) the set of line files the next song uses
        if event == "live":
            return {"ok": True, "files": singers.live(ref_id)}
        if event == "unassigned":
            return {"ok": True, "restored": singers.unassigned(ref_id)}
        if event == "song_started":
            singers.song_started(ref_id)
            return {"ok": True}
        if event == "song_ended":
            singers.song_ended(ref_id)
            return {"ok": True}
        if event == "song_away":
            singers.song_away(ref_id)
            return {"ok": True}
        if event == "roster":
            ids = request.get("ref_ids") or []
            if not isinstance(ids, list):
                return {"ok": False, "error": "ref_ids is not a list"}
            return {"ok": True, "released": singers.roster([self._registry_ref_id(r) for r in ids])}
        return {"ok": False, "error": f"unknown event '{event}'"}

    def singing_ref_ids(self) -> set[str]:
        game = self.__game
        if not hasattr(game, "bar_singers") or getattr(game, "_bar_singers", None) is None:
            return set()
        return game.bar_singers().singing_ids()

    def __conversation_characters(self) -> list[Character]:
        talk = self.__talk
        if talk is None or talk.context is None:
            return []
        return list(talk.context.npcs_in_conversation.get_all_characters())

    @utils.time_it
    def sentence_to_json(self, sentence_to_prepare: Sentence, topicID: int) -> dict[str, Any]:
        actions = (([a.get('identifier', '') for a in sentence_to_prepare.actions if isinstance(a, dict)] if sentence_to_prepare.actions else [])
                   + [a['identifier'] for a in take_pending_actions()])
        kept = addons.filter_actions(actions, sentence_to_prepare.speaker, self.__conversation_characters())
        if len(kept) != len(actions):
            logger.log(23, f"Add-on actions refused: {[a for a in actions if a not in kept]}")
        # the caller of a call for help never sets off towards the player: the summon
        # is not offered on such a call, and dropped here if the model writes it anyway
        offer = getattr(self, "_GameStateManager__incoming_offer", None)
        if offer is not None and getattr(offer, "reason", "") == "attack" and comm_consts.ACTION_NPC_SUMMON in kept:
            kept = [a for a in kept if a != comm_consts.ACTION_NPC_SUMMON]
            logger.log(23, f"OnMyWay dropped: {offer.name} rang for help and stays to hold the place")
        try:
            # (open mic) the one being spoken with stays so from the end of their own line (src/live_link.py)
            if not sentence_to_prepare.speaker.is_player_character:
                from src.live_link import live_link
                live_link.replied(sentence_to_prepare.speaker.ref_id, sentence_to_prepare.voice_line_duration or 0.0)
        except Exception as e:
            logger.debug(f"LIVE: a line handed to the game could not be passed on: {e}")
        line = sentence_to_prepare.text.strip()
        if not line and not kept:
            # Blank, and nothing to do: whatever made it is at fault. Said to the game as speech it broke the plugin
            # that puts each line's words on the game's dialogue - old audio in new mouths, then a crash. The game's
            # script (v197) says nothing for blank text.
            logger.error(f"A blank line for {getattr(sentence_to_prepare.speaker, 'name', '?')} reached the game's "
                         f"hand-over: nothing is said ({sentence_to_prepare.text!r})")
        json_dict = {
            comm_consts.KEY_ACTOR_SPEAKER: sentence_to_prepare.speaker.game_name,
            comm_consts.KEY_ACTOR_LINETOSPEAK: self.__abbreviate_text(line) if line else "",
            comm_consts.KEY_ACTOR_ISNARRATION: deliver_in_head(
                sentence_to_prepare.is_narration, self.__radio_call_active,
                sentence_to_prepare.speaker.is_player_character),
            comm_consts.KEY_ACTOR_VOICEFILE: sentence_to_prepare.voice_file,
            comm_consts.KEY_ACTOR_DURATION: sentence_to_prepare.voice_line_duration,
            # Anything queued while there was no line to carry it goes out now - FO4
            # drops action-only replies, so this is the only route to Papyrus.
            comm_consts.KEY_ACTOR_ACTIONS: kept,
            comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE: topicID
        }

        return json_dict
    
    def __abbreviate_text(self, text_to_abbreviate: str) -> str:
        return self.__game.modify_sentence_text_for_game(text_to_abbreviate)

    @staticmethod
    def _disambiguate_game_names(actors: list[Character]):
        """Add Papyrus-style numeric suffixes to duplicate game_names.

        Papyrus GetActorName() appends " N" (where N = occurrence count) to the
        second+ actor sharing the same GetDisplayName(). The first actor keeps
        the bare name. Player characters are excluded from counting (matching
        the Papyrus `if actorsToAdd[i] != playerRef` guard).

        Must be idempotent: strips any existing suffix before re-assigning.
        """
        import re
        # Strip any existing disambiguation suffix so re-runs are idempotent
        for actor in actors:
            if isinstance(actor.game_name, str):
                actor.game_name = re.sub(r' \d+$', '', actor.game_name)

        # Count occurrences among non-player actors
        seen: dict[str, int] = {}
        for actor in actors:
            if actor.is_player_character:
                continue
            name = actor.game_name
            if not isinstance(name, str):
                continue
            seen[name] = seen.get(name, 0) + 1
            if seen[name] > 1:
                actor.game_name = f"{name} {seen[name]}"

    ##### utils #######

    @utils.time_it
    def __setup_subtitle_capture(self, world_id: str, conversation_db):
        """Prepares capture of dialogue spoken through the game's own menus.

        Created on the first conversation because that is when the world is
        known, then kept for the rest of the session. Dialogue said while it is
        polling but outside a Mantella conversation is still picked up: the read
        position persists, so it is stored at the next opportunity.
        """
        if self.__subtitle_capture or not conversation_db:
            return
        if not getattr(self.__config, 'capture_vanilla_dialogue', False):
            return

        try:
            dry_run = getattr(self.__config, 'capture_vanilla_dialogue_dry_run', True)
            # No path: the game posts captured lines to /subtitle as they are
            # spoken. It used to write a file we tailed, but it held that file open
            # for the whole session, so nothing could be read until it exited.
            self.__subtitle_capture = SubtitleCapture(None, conversation_db, world_id,
                                                      dry_run=dry_run,
                                                      resolve_name=self.__name_for_ref_id)
            self.__chat_manager.subtitle_capture = self.__subtitle_capture
            # Lines arrive by HTTP as they are spoken. The idle tick is all this
            # thread is still for: a conversation is otherwise only closed when
            # the next line turns up, so the last one of a session would never be.
            self.__subtitle_capture.start(interval_seconds=5.0)
            # Nothing else shuts this down, and an unclosed conversation looks
            # abandoned to the recovery that hunts for interrupted ones.
            atexit.register(self.__subtitle_capture.stop)
            logger.info("Capturing vanilla dialogue pushed to /subtitle"
                        f"{' (dry run, nothing will be stored)' if dry_run else ''}")
        except Exception as e:
            # Never let this stop a conversation from starting.
            logger.warning(f"Could not start vanilla dialogue capture: {e}")
            self.__subtitle_capture = None

    def _recover_orphans_in_background(self, npcs_in_conversation, world_id: str, live_conversation_id=None):
        """Summarises conversations left unfinished, off the request thread.

        A character who has never been summarised pulls their whole history —
        measured at 5,478 messages and 40 seconds of LLM time. Run inline this
        left the game frozen at the start of every first conversation with
        someone. The summary it produces is not needed for the prompt about to
        be built; like the consolidation pass alongside it, whatever reaches the
        database in time gets used and the rest lands before the next
        conversation.
        """
        def recover():
            try:
                self.__rememberer.recover_orphaned_conversations(npcs_in_conversation, world_id,
                                                                 live_conversation_id=live_conversation_id)
            except Exception as e:
                # Never allowed to be the reason a conversation fails to start.
                logger.warning(f"Could not recover orphaned conversations: {e}")

        threading.Thread(target=recover, name="orphan-recovery", daemon=True).start()

    def __name_for_ref_id(self, ref_id: str) -> str | None:
        """Names an NPC from the game's own character list.

        Captured dialogue arrives as a ref id and nothing else. The runtime
        characters table only knows NPCs who have already had a Mantella
        conversation, so without this, capture works for whoever you have talked
        to and silently drops everyone else.

        Matched on the low six hex digits, because the captured id carries the
        load order's plugin index in its top byte and the list does not.
        """
        try:
            df = self.__game.character_df
            wanted = ref_id.upper().rjust(6, '0')[-6:]

            for column in ('ref_id', 'base_id'):
                if column not in df.columns:
                    continue
                ids = (df[column].fillna('').astype(str).str.strip()
                       .str.upper().str.replace('^0X', '', regex=True)
                       .str.rjust(6, '0').str[-6:])
                matches = df.loc[ids == wanted, 'name']
                if not matches.empty:
                    name = str(matches.values[0]).strip()
                    if name:
                        return name
        except Exception as e:
            logger.debug(f"Could not name ref id {ref_id}: {e}")
        return None

    def ingest_subtitles(self, records: list[dict]) -> int:
        """Takes captured dialogue pushed by the game as it is spoken."""
        # a line spoken in the game, heard back by the open mic, is an echo and not the player (src/live_link.py)
        try:
            from src.live_link import live_link
            for rec in records:
                if isinstance(rec, dict) and rec.get("text"):
                    live_link.heard_in_game(str(rec["text"]))
        except Exception:
            pass
        if not self.__subtitle_capture:
            return 0
        return self.__subtitle_capture.ingest(records)

    # Nothing here reads or stores captured dialogue. That happens on the capture's
    # own thread, because a backlog can mean a great many writes, and the game was
    # left waiting behind one — the server stopped responding mid-session.

    def __update_context(self,  json: dict[str, Any]):
        # a light start (a conversation opened by voice) is completed from what the game last sent in full, and
        # every full request is remembered for the next one (src/light_start.py)
        try:
            if getattr(self, "_light_start", None) is None:
                from src.light_start import LightStart
                self._light_start = LightStart()
            if self._light_start.apply(json):
                logger.info("Light start: who is in it came alone; the rest is what the game last sent in full")
        except Exception as e:
            logger.warning(f"Light start: the request could not be completed from memory: {e}")
        talk = self.__talk
        if talk:
            # An empty context is a probe, not an observation. While an NPC
            # line plays, continue_conversation checks for player input via
            # player_input({"mantella_context": {}}); everything that request
            # did not carry read as "changed to None/False" - the stored
            # custom values were wiped, power armour and airborne were pushed
            # False, the aboard debounce counted a landing, and the next real
            # poll re-announced the settlement and "the radio has been
            # switched on". A poll always carries a populated context or
            # actors; a bare probe carries neither.
            if not json.get(comm_consts.KEY_CONTEXT) and not json.get(comm_consts.KEY_ACTORS):
                return
            # The player's words sent back after a long pause carry only the events of the pause:
            # the game no longer rebuilds every actor and the whole context for them (four to five
            # seconds before the model was asked). What it last sent in full stands in for the rest,
            # so everything below reads this request as "nothing else changed".
            sent = json.get(comm_consts.KEY_CONTEXT) or {}
            if sent.get(comm_consts.KEY_CONTEXT_EVENTS_ONLY):
                kept_for, kept_context, kept_actors = getattr(self, "_last_full_request", (None, None, None))
                if kept_for is talk and kept_context:
                    # (scripts v198) the aircraft as it is now, sent with the events, over the one remembered
                    from src.light_start import lay_over
                    merged = lay_over(kept_context, sent)
                    merged[comm_consts.KEY_CONTEXT_INGAMEEVENTS] = list(
                        sent.get(comm_consts.KEY_CONTEXT_INGAMEEVENTS) or [])
                    json[comm_consts.KEY_CONTEXT] = merged
                    if kept_actors and not json.get(comm_consts.KEY_ACTORS):
                        json[comm_consts.KEY_ACTORS] = kept_actors
                else:
                    # nothing sent in full in this conversation yet: the events alone (the aircraft values with them
                    # have no picture to lay them over, and alone would read as everything else gone)
                    if sent.get(comm_consts.KEY_CONTEXT_CUSTOMVALUES):
                        logger.log(23, "Events alone, with no full picture in this conversation yet: the aircraft "
                                       "values with them are not used")
                    json[comm_consts.KEY_CONTEXT] = {
                        k: v for k, v in sent.items()
                        if k not in (comm_consts.KEY_CONTEXT_EVENTS_ONLY, comm_consts.KEY_CONTEXT_CUSTOMVALUES)}
            elif sent.get(comm_consts.KEY_CONTEXT_LOCATION) is not None:
                self._last_full_request = (talk, dict(sent), json.get(comm_consts.KEY_ACTORS)
                                           or getattr(self, "_last_full_request", (None, None, None))[2]
                                           if getattr(self, "_last_full_request", (None,))[0] is talk
                                           else json.get(comm_consts.KEY_ACTORS))
            # (ref_id, job) per actor - matched with the settlement name
            # further down (the context arrives after the actors) to record
            # roster sightings.
            sighting_candidates: list[tuple[str, str]] = []
            affinity_moments: list[str] = []
            # Before the actors are loaded: the relay reads the operator to
            # decide whose persona it wears, so creating it later meant the
            # first batch of a call came through as the PILOT and the ring
            # tone did not start until the batch after that.
            if json.__contains__(comm_consts.KEY_CONTEXT):
                _ctx = json[comm_consts.KEY_CONTEXT].get(comm_consts.KEY_CONTEXT_CUSTOMVALUES) or {}
                if _ctx.get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL) and self.__radio_operator is None:
                    self.__radio_call_active = True
                    self._begin_radio_call(_ctx.get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_INCOMING))

            if json.__contains__(comm_consts.KEY_ACTORS):
                actors_in_json: list[Character] = []
                for actorJson in json[comm_consts.KEY_ACTORS]:
                    if actorJson is None:
                        continue
                    if comm_consts.KEY_ACTOR_BASEID in actorJson:
                        actor: Character | None = self.load_character(actorJson)
                        if actor:
                            actors_in_json.append(actor)
                            if actor.is_player_character:
                                # Remembered past the end of this conversation so a
                                # later radiant one has someone to add when spoken to.
                                self.__last_player_character = actor
                                self._note_player_name(actor)
                            # Upsert character record with faction for rumor system
                            faction = actorJson.get(comm_consts.KEY_ACTOR_FACTION, "") or None
                            from src.radio_contacts import observe_character
                            observe_character(self.__radio_contacts, actor, faction)
                            # The relay now carries the DIALLED contact's real
                            # ref_id - a sighting would pin them to wherever
                            # the player is standing during the call.
                            if not actor.is_player_character and actor.game_name != "Mantella Radio":
                                job = str((actorJson.get(comm_consts.KEY_ACTOR_CUSTOMVALUES)
                                           or {}).get("mantella_actor_job", "") or "")
                                sighting_candidates.append((actor.ref_id, job))
                                # The "liked that" moment: affinity arrives
                                # every poll, and a CHANGE in it is the game
                                # firing an approval beat right now. The
                                # tracker cools down and stays silent on
                                # first sight - see src/affinity_events.py.
                                affinity_value = (actorJson.get(comm_consts.KEY_ACTOR_CUSTOMVALUES)
                                                  or {}).get("mantella_actor_affinity")
                                if affinity_value is not None:
                                    import time as _aff_t
                                    moment = self.__affinity_tracker.observe(
                                        actor.name, actor.ref_id,
                                        affinity_value, now=_aff_t.time())
                                    if moment:
                                        affinity_moments.append(moment)
                            # The call relay wears the dialled pilot's NAME but a
                            # fresh PlaceAtMe ref_id per call - upserting it would
                            # accumulate one ghost pilot row per call
                            # (same guard observe_character applies).
                            if not actor.is_player_character and actor.game_name != "Mantella Radio":
                                conversation_db = getattr(self.__game, 'conversation_db', None)
                                if conversation_db:
                                    conversation_db.upsert_character(
                                        talk.context.world_id, actor.name, actor.ref_id, faction=faction,
                                    )
                self._disambiguate_game_names(actors_in_json)
                talk.add_or_update_character(actors_in_json)

            location = None
            time = None
            game_days = None
            ingame_events = None
            weather = None
            npcs_nearby = None
            config_settings: dict[str, Any] | None = None
            custom_context_values: dict[str, Any] | None = None
            if json.__contains__(comm_consts.KEY_CONTEXT):
                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_LOCATION):
                    location: str = json[comm_consts.KEY_CONTEXT].get(comm_consts.KEY_CONTEXT_LOCATION, None)

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_TIME):
                    time: int = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_TIME]

                # Captured dialogue carries no in-game date of its own, so pass on
                # the one the game reports here.
                if self.__subtitle_capture and json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_GAMEDAYS):
                    self.__subtitle_capture.set_game_days(
                        json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_GAMEDAYS])

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_GAMEDAYS):
                    game_days: float = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_GAMEDAYS]

                # Extracted BEFORE the events block: collapse_combat below must
                # know whether the player is flying, because collapsing stamps
                # the 90s attacker cooldown even when the flight branch then
                # discards the line - raiders shooting at the bird on approach
                # silenced the same fight for 90s after landing.
                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_CUSTOMVALUES):
                    custom_context_values = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_CUSTOMVALUES]
                    logger.debug(f"Custom context values received: {list(custom_context_values.keys()) if custom_context_values else []}")
                    custom_context_values = self._aircraft_as_known(custom_context_values)
                    json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_CUSTOMVALUES] = custom_context_values
                    # "|"-joined settlement names, present only while seated aboard.
                    self.__vb_settlements = parse_settlements(str((custom_context_values or {}).get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS, "") or ""))
                    if not self.__vb_settlements:
                        # On the ground with the pilot about, the chart carries them.
                        from src.pilot_chart import parse_chart
                        chart = parse_chart(str((custom_context_values or {}).get(
                            comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART, "") or ""))
                        if chart:
                            self.__vb_settlements = [d.name for d in chart.destinations]

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_INGAMEEVENTS):
                    ingame_events: list[str] = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_INGAMEEVENTS]
                    # the player's state comes as one prose event with each player line
                    # ("The player is sneaking & wounded", MantellaRepository.constructPlayerState),
                    # never as the "level:..|sneaking" value the whisper used to read: it never fired.
                    # Read here from the raw list, before repeats are dropped as already seen below.
                    if json.get(comm_consts.KEY_REQUESTTYPE) == comm_consts.KEY_REQUESTTYPE_PLAYERINPUT:
                        try:
                            from src.hush import sneaking_in_events
                            sneaking = sneaking_in_events(ingame_events)
                            self.__chat_manager.set_player_sneaking(sneaking)
                            if self.__talk is not None and self.__talk.context is not None:
                                self.__talk.context.set_player_sneaking(sneaking)
                        except Exception as e:
                            logger.debug(f"Sneak state not read: {e}")
                    # The game re-sends its whole accumulated array on every
                    # poll and clears it only when the player speaks, so it can
                    # reach dozens of lines per poll.
                    # Only what it has grown by since the last poll is logged.
                    seen = getattr(self, "_GameStateManager__events_logged", None) or []
                    fresh = ingame_events[len(seen):] if ingame_events[:len(seen)] == seen else ingame_events
                    # the game clears its array right after building a player-input
                    # request (MantellaConversation.psc, ClearIngameEvent), so the next poll starts a new
                    # array: remembered past that, a new event worded like the old first one was dropped.
                    is_player_line = json.get(comm_consts.KEY_REQUESTTYPE) == comm_consts.KEY_REQUESTTYPE_PLAYERINPUT
                    self.__events_logged = [] if is_player_line else list(ingame_events)
                    # what the game is only re-sending is old news. With the 120 s cooldown as the
                    # only guard, a combat event dropped in the air came round again on the ground
                    # once it ran out, and companions fought an enemy that was not there. Only an add-on's
                    # markers are meant to repeat (its pipeline reads every poll's).
                    if len(fresh) < len(ingame_events):
                        old = ingame_events[:len(ingame_events) - len(fresh)]
                        ingame_events = [e for e in old
                                         if isinstance(e, str) and addons.event_repeatable(e.strip())] + list(fresh)
                    if fresh:
                        logger.log(23, f'Received in-game events: {fresh}'
                                       + (f' (+{len(ingame_events) - len(fresh)} already seen)' if len(fresh) < len(ingame_events) else ''))
                    # collapse_combat first: the game reports one event per HIT,
                    # and the weapon is part of the text, so "with Pipe" and
                    # "with Laser" defeat the generic cooldown. It also drops the
                    # weapon name, which the LLM was reading as a plain noun -
                    # "hit X with Pipe" had followers discussing plumbing.
                    # NOT collapsed while flying: the flight branch discards
                    # combat anyway, and collapsing would burn the cooldown.
                    from src.flight_events import (drop_malformed_events, once_per_gift,
                                                     soften_own_vehicle_damage)
                    ingame_events = drop_malformed_events(ingame_events)
                    # one hand-over can arrive as 3-4 identical notices (several copies of
                    # the effect script on the actor, each reporting it) and the NPC thanked
                    # the player twice. A gift is told once.
                    ingame_events = once_per_gift(ingame_events)
                    # "The player handed Settler: ..." next to the game's stock trade-menu
                    # lines read as a trade; it is the player going through a pack (src/handover_events.py)
                    from src.handover_events import plain_words
                    ingame_events = plain_words(ingame_events)
                    # FPV names every pilot "My Pilot" in game; the conversation knows the pilot
                    # by their own name, so the events are reworded to it.
                    pilot_name = ""
                    if self.__talk is not None:
                        for c in self.__talk.context.npcs_in_conversation.get_all_characters():
                            if getattr(c, "game_name", "") == "My Pilot":
                                pilot_name = c.name
                                break
                    if not pilot_name and self.__radio_call_active and self.__radio_dial_target \
                            and self.__radio_dial_target.get("is_pilot"):
                        pilot_name = self.__radio_dial_target.get("name", "")
                    if pilot_name:
                        ingame_events = [e.replace("My Pilot", pilot_name) if isinstance(e, str) else e
                                         for e in ingame_events]
                    # Before anything else reads them as combat: the player's
                    # own vertibird clipping a companion is an accident, and
                    # was being taken as an assault by its owner.
                    ingame_events = soften_own_vehicle_damage(ingame_events)
                    if not ((custom_context_values or {}).get(comm_consts.KEY_CONTEXT_IS_FLYING, False)):
                        # The cast of the conversation are companions at the
                        # player's side: one of them hitting the player is
                        # splash, not an attack.
                        allies = []
                        if talk and talk.context and talk.context.npcs_in_conversation:
                            allies = [c.name for c in talk.context.npcs_in_conversation.get_all_characters()
                                      if not c.is_player_character]
                        ingame_events = collapse_combat(ingame_events, allies=allies)
                    # Filter FIRST, then an add-on pack turns its own markers into words. The filter exempts
                    # the raw markers from the event cooldown, but described first they arrived as prose and
                    # the cooldown swallowed every repeat.
                    ingame_events = addons.describe_events(filter_ingame_events(ingame_events))

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_WEATHER):
                    weather = self.__game.get_weather_description(json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_WEATHER])

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_NPCS_NEARBY):
                    npcs_nearby = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_NPCS_NEARBY]

                if json[comm_consts.KEY_CONTEXT].__contains__(comm_consts.KEY_CONTEXT_CONFIG_SETTINGS):
                    config_settings = json[comm_consts.KEY_CONTEXT][comm_consts.KEY_CONTEXT_CONFIG_SETTINGS]

                # Vertibird flight. This used to REPLACE every event with one fixed
                # sentence, which killed the location churn but also silenced a
                # genuine firefight and gave the characters nothing new to react to
                # for the whole trip. Now it keeps what matters and drops the rest.
                player_in_pa = custom_context_values.get(
                    comm_consts.KEY_CONTEXT_CUSTOMVALUES_PLAYER_IN_PA, False) if custom_context_values else False
                # The player's own flag flickers the same way an NPC's does
                # (FRIK power-armour state), so prefer their worn gear when
                # it is known - see Character.is_in_power_armor.
                try:
                    player_character = talk.context.npcs_in_conversation.get_player_character()
                    if player_character is not None:
                        worn_pa = player_character.is_in_power_armor
                        if worn_pa is not None:
                            player_in_pa = worn_pa
                except Exception:
                    pass
                self.__chat_manager.set_player_in_power_armor(bool(player_in_pa))
                # whispered lines while sneaking (src/hush.py), only when the
                # value is sent at all: this game sends the state as an event instead (read above),
                # and a missing value was resetting what the event had just set.
                try:
                    if custom_context_values and comm_consts.KEY_CONTEXT_PLAYER_STATE in custom_context_values:
                        from src.hush import is_sneaking
                        self.__chat_manager.set_player_sneaking(is_sneaking(
                            custom_context_values.get(comm_consts.KEY_CONTEXT_PLAYER_STATE)))
                except Exception:
                    pass
                aircraft_known = bool(custom_context_values) and (
                    comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE in custom_context_values)
                if aircraft_known:
                    self.__chat_manager.set_vertibird_airborne(bool(custom_context_values.get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, False)))
                # The handset call flag. A batch without context values keeps
                # the previous state rather than hanging up the call.
                if custom_context_values is not None:
                    self.__radio_call_active = bool(custom_context_values.get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL, False))
                self.__chat_manager.set_radio_call(self.__radio_call_active)
                if not self.__radio_call_active:
                    self._reset_radio_call_state()
                elif self.__radio_operator is None:
                    self._begin_radio_call((custom_context_values or {}).get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_RADIO_INCOMING))

                # Workshop mode, an open menu and a running add-on activity all mean the frame
                # would not show the world - see src/vision_suppression.py.
                # A radio call also suppresses vision: the counterpart is not
                # present, so what the player sees is meaningless to them.
                # Uses the PERSISTED call state (set just above), not the raw
                # batch flag - a batch without custom values must not re-open
                # the eyes of a caller who cannot see the player.
                self.__client._suppress_vision = should_suppress_vision(
                    custom_context_values, activity_running=addons.activity_running()) or self.__radio_call_active

                # Name the enemy: companions were told THAT the player was
                # fighting but never what, so they guessed from the player's
                # speech ("trappers" became a trap).
                combat_target = (custom_context_values or {}).get(
                    comm_consts.KEY_CONTEXT_CUSTOMVALUES_COMBAT_TARGET)
                if combat_target:
                    from src.combat_context import combat_event
                    import time as _t
                    # Everyone in the conversation, so the player is never
                    # reported as fighting one of their own.
                    friends = []
                    if talk:
                        for c in talk.context.npcs_in_conversation.get_all_characters():
                            for n in (getattr(c, "name", None),
                                      getattr(c, "prompt_name", None)):
                                if n:
                                    friends.append(n)
                    line = combat_event(str(combat_target), now=_t.time(),
                                        friends=friends)
                    if line:
                        ingame_events = (ingame_events or []) + [line]

                # Roster sightings: a conversation at a settlement pins every
                # registered settler in it to that settlement, with their job.
                settlement_raw = str((custom_context_values or {}).get(
                    comm_consts.KEY_CONTEXT_SETTLEMENT, "") or "")
                # game_days can be absent from a batch; recording day 0 then
                # would blank the roster's last-seen and drag the settlement
                # to the bottom of the recency sort - skip, next batch has it.
                if sighting_candidates and settlement_raw.startswith("name:") and game_days:
                    settlement_name = settlement_raw.split("|")[0][len("name:"):].strip()
                    registry = getattr(self.__game, '_generic_npc_registry', None)
                    if registry and settlement_name:
                        for sighted_ref, sighted_job in sighting_candidates:
                            sighting_world = self.__talk.context.world_id if self.__talk else self.__last_world_id
                            registry.record_sighting(
                                sighted_ref, settlement_name, sighted_job,
                                float(game_days), world_id=sighting_world)
                            # Companions are not in the registry; the contact
                            # book carries their whereabouts for radio calls.
                            self.__radio_contacts.record_location(
                                sighted_ref, settlement_name, world_id=sighting_world)
                is_flying = custom_context_values.get(comm_consts.KEY_CONTEXT_IS_FLYING, False) if custom_context_values else False
                # Observed on EVERY batch: landing is only visible from the
                # grounded side, so this cannot live inside the branch below.
                # A batch WITHOUT context values says nothing about flight -
                # passing None keeps the previous state instead of minting a
                # phantom landing.
                # The manned tracker's PREVIOUS state, taken before observe():
                # on a manual landing both flags drop in the same batch (they
                # derive from the same FPV global), so gating the unmanned line
                # on the CURRENT is_flying stopped suppressing exactly then and
                # two contradictory landing lines went out together.
                was_manned_flying = self.__flight_transition.was_flying
                # a request that does not carry the aircraft says nothing of it: not "landed" (a start by voice said
                # "has landed" and "has set down" in the middle of a flight)
                flight_change = self.__flight_transition.observe(is_flying if aircraft_known else None)
                vb_airborne = custom_context_values.get(
                    comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE) if aircraft_known else None
                # Aboard the aircraft, whoever is flying it. is_flying alone
                # is FPVFlyingStatus - MANUAL flight only - so on a passenger
                # flight it is false and none of this ran: companions
                # commented on enemies a kilometre below (with
                # vertibird_airborne false too).
                raw_aboard = bool(custom_context_values.get(
                    comm_consts.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB, False)
                    ) if custom_context_values else False
                aboard = (self.__aboard_while_up.update(raw_aboard, bool(vb_airborne)) if aircraft_known
                          else self.__aboard_while_up.aboard)
                if aircraft_known:
                    up_now = bool(vb_airborne)
                    if (up_now and not self.__aircraft_was_up and self.__pending_flight is not None
                            and self.__pending_flight is not self.__held_with_order):
                        # flown off another way (the aircraft's own menu, an order): what waited for the word on
                        # the ground is no request any more - held, every turn of the flight said "it has not
                        # taken off"
                        logger.log(23, f"Flight request for '{self.__pending_flight.destination.name}' dropped - "
                                       f"the aircraft has taken off")
                        self.__pending_flight = None
                    self.__aircraft_was_up = up_now
                # No outfit changes while anyone is seated in the aircraft:
                # an EquipItem pops a seated actor out of the furniture.
                self.__chat_manager.set_player_aboard(bool(aboard))
                # ALWAYS observed, so the tracker's internal state follows the
                # bird even while the player is aboard - only the line itself
                # is suppressed then (the manned tracker owns that report).
                # Skipping observe() while flying froze the state: boarding
                # mid-flight and landing produced a second, contradictory
                # "landed at its destination" once is_flying dropped.
                unmanned_line = self.__unmanned_flight_transition.observe(vb_airborne)
                unmanned_change = "" if (is_flying or was_manned_flying) else unmanned_line
                # Observed every poll: the pickup is learned mid-flight and
                # has to be known on the landing poll, when FPV has already
                # cleared the destination.
                from src import pending_actions as _pending
                pickup = self.__pickup_watch.observe(
                    vb_airborne,
                    (custom_context_values or {}).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION),
                    location, aboard=bool(aboard), order=_pending.last_flight_order()) if custom_context_values else False
                if unmanned_line == self.__unmanned_flight_transition.LANDED:
                    _pending.clear_flight_order()
                if custom_context_values is not None and talk is not None:
                    self._observe_overflight(
                        talk, location, bool(aboard) and bool(vb_airborne or is_flying),
                        str(custom_context_values.get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION) or ""),
                        str(custom_context_values.get(comm_consts.KEY_CONTEXT_WORLDSPACE) or ""))
                if unmanned_change:
                    from src.flight_events import summons_wording, aboard_wording
                    if aboard:
                        # The player is IN it: not "on its mission", not
                        # "the vertibird you called".
                        unmanned_change = aboard_wording(
                            unmanned_change, self.__unmanned_flight_transition)
                    else:
                        unmanned_change = summons_wording(
                            unmanned_change, self.__unmanned_flight_transition, pickup)
                # A radio contact is somewhere else by definition, so the
                # player's flight never frames THEIR scene: a contact on the
                # ground was otherwise summarised as "aboard the vertibird"
                # because the player was airborne when the call opened.
                gate_airborne = bool((is_flying or aboard) and not self.__radio_call_active)
                landing_said = False
                if gate_airborne:
                    # Flying from A to B, all anyone aboard needs to know is A
                    # and B. The worldspaces crossed on the way are noise, and
                    # combat on the ground is stale before a reply finishes.
                    location_now = location or ""
                    # FPV's real destination when it reports one; the ground
                    # underneath only as a fallback - it changed with every
                    # place crossed and the passengers commented on each.
                    flight_destination = str((custom_context_values or {}).get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION, "") or "").strip()
                    # The engine's flying state for the aircraft, when the
                    # script sends it: seated on the pad is not "in the air".
                    # -1 / absent = unknown, old wording.
                    raw_state = (custom_context_values or {}).get(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE)
                    try:
                        flying_state = int(raw_state) if raw_state is not None else None
                    except (TypeError, ValueError):
                        flying_state = None
                    if flying_state is not None and flying_state < 0:
                        flying_state = None
                    up_here = bool(vb_airborne) or (flying_state is not None and flying_state > 0)
                    if not self.__flight_origin:
                        # On the ground, where the player sits now. Up already (a conversation started in flight),
                        # the last place they stood - if that was a moment ago: the place of a conversation long before,
                        # elsewhere, was the "departure" of a flight boarded with nobody talking.
                        if not up_here:
                            self.__flight_origin = location_now
                        elif time_module.time() - self.__last_ground_at < LAST_GROUND_FRESH_SECONDS:
                            self.__flight_origin = self.__last_ground_location
                    if up_here and self.__flight_seen_airborne and self.__flight_down_at:
                        # landed, still seated, and up again: a new leg, from where the last one set down
                        self.__flight_origin = self.__flight_down_at
                        self._flight_total_m = 0
                        self.__flight_down_at = ""
                    # Once the aircraft has been seen in the air this framing,
                    # "grounded" means landed at the far end - not still on
                    # the pad at the origin.
                    if up_here:
                        self.__flight_seen_airborne = True
                    elif flying_state == 0 and self.__flight_seen_airborne:
                        self.__flight_down_at = location_now
                    # in the air, the place below is not where the flight is going (taken as the
                    # destination, the pilot promised to make for whatever was overflown). Landed,
                    # it is where they are.
                    in_air = bool(vb_airborne) or (flying_state is not None and flying_state > 0)
                    journey, *aboard_events = events_while_airborne(
                        rewrite_seat_events(ingame_events or [], is_flying=True),
                        self.__flight_origin, flight_destination or (None if in_air else location_now),
                        flying_state=flying_state, landed=self.__flight_seen_airborne)
                    # The journey is a standing fact for every prompt while
                    # aboard, so it rides as a context section (Context reads
                    # KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE). As an EVENT it
                    # was identical on every poll and the game-array
                    # deduplication delivered it once per flight at most.
                    custom_context_values = dict(custom_context_values or {})
                    # How far is left (scripts v77): without it the pilot
                    # announced the descent and touchdown a third of the way
                    # there, with nothing in the prompt to say otherwise.
                    from src.flight_events import remaining_line
                    try:
                        remaining_m = int(custom_context_values.get("mantella_vertibird_remaining"))
                    except (TypeError, ValueError):
                        remaining_m = -1
                    if remaining_m >= 0:
                        self._flight_total_m = max(getattr(self, "_flight_total_m", 0), remaining_m)
                    journey += remaining_line(remaining_m, getattr(self, "_flight_total_m", 0), flying_state)
                    if not in_air:
                        # still on the pad: what course there really is (none, or one waiting for the word)
                        from src.flight_command import course_line
                        held = self.__pending_flight.destination if self.__pending_flight else None
                        journey += course_line(held)
                    custom_context_values[comm_consts.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE] = journey
                    ingame_events = aboard_events
                else:
                    # not for a request that did not carry the aircraft, nor for a call made from inside it (the call
                    # closes the flight framing, not the flight)
                    framing_ends = aircraft_known and not (self.__radio_call_active and aboard)
                    if framing_ends and self.__flight_origin and self.__flight_seen_airborne:
                        # The flight framing just ended: say where we set
                        # down, once. Location notices were held in the air
                        # and the place does not change after touchdown. Only after a flight: sitting in the
                        # aircraft and getting up again told everyone it "has set down".
                        from src.flight_events import landing_line
                        ingame_events = (ingame_events or []) + [landing_line(location)]
                        landing_said = True
                        self.__landed = (str(location or ""), time_module.time())
                    if framing_ends and (self.__flight_origin or self.__flight_seen_airborne):
                        # one line per flight framing that ends: whether the place was said, and if not why
                        logger.log(23, f"Flight framing ends at '{location or ''}': landing line "
                                       f"{'said' if landing_said else 'not said'} (left from "
                                       f"'{self.__flight_origin}', seen in the air {self.__flight_seen_airborne})")
                    elif self.__flight_origin and not framing_ends:
                        logger.log(23, f"Flight framing closed for this request, not ended (aircraft known "
                                       f"{aircraft_known}, call {self.__radio_call_active}, aboard {bool(aboard)})")
                    if framing_ends:
                        self.__flight_origin = ""
                        self._flight_total_m = 0
                        self.__flight_seen_airborne = False
                        self.__flight_down_at = ""
                    if location and framing_ends:
                        self.__last_ground_location = location
                        self.__last_ground_at = time_module.time()
                    # on the ground nothing said where the aircraft was: a "take off" with no order
                    # behind it had the pilot and companions talk as if flying while all stood in the
                    # settlement. With the pilot in the conversation, the bird's real state is a
                    # standing fact.
                    try:
                        pilot_in_talk = bool(talk) and any(
                            getattr(c, "game_name", "") == "My Pilot"
                            for c in talk.context.npcs_in_conversation.get_all_characters())
                        raw_state = (custom_context_values or {}).get(
                            comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE)
                        state = int(raw_state) if raw_state is not None else -1
                    except Exception as state_error:
                        logger.warning(f"The aircraft's state was not read for the ground line: {state_error}")
                        pilot_in_talk, state = False, -1
                    # not while it rings: the operator answered with the gauges
                    on_pilot_call = bool(self.__radio_call_active and self.__radio_dial_target
                                         and not self.__radio_ringing
                                         and self.__radio_dial_target.get("is_pilot"))
                    if on_pilot_call:
                        from src.incoming_calls import aircraft_on_call
                        custom_context_values = dict(custom_context_values or {})
                        custom_context_values["mantella_call_aircraft"] = (aircraft_on_call(
                            self.__incoming_calls.last_pilot_status, time_module.time())   # `time` here is the game clock, not the module
                            + " " + self._pilot_call_aircraft(custom_context_values)).strip()
                    if pilot_in_talk and state >= 0:
                        from src.flight_events import ground_line
                        custom_context_values = dict(custom_context_values or {})
                        from src.flight_command import course_line
                        held = self.__pending_flight.destination if self.__pending_flight else None
                        from src.flight_events import riders
                        carried = riders(custom_context_values) or set()
                        pilot_aboard = any(str(getattr(c, "game_name", "") or "").lower() in carried
                                           for c in talk.context.npcs_in_conversation.get_all_characters()
                                           if getattr(c, "game_name", "") == "My Pilot")
                        landed = getattr(self, "_GameStateManager__landed", None)
                        just_landed = (landed[0] or "here") if landed and time_module.time() - landed[1] < \
                            LANDED_RECENT_SECONDS else ""
                        custom_context_values[comm_consts.KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE] = \
                            ground_line(state, location, pilot_aboard=pilot_aboard) + (
                                course_line(held, just_landed=just_landed) if state == 0 else "")
                    # an answered call for help: the caller holds the place, the player comes to
                    # them - an "OnMyWay" would walk the caller away from the place under attack
                    offer = getattr(self, "_GameStateManager__incoming_offer", None)
                    if (self.__radio_call_active and not self.__radio_ringing
                            and offer is not None and getattr(offer, "reason", "") == "attack"):
                        from src.incoming_calls import help_call_line, KEY_CALL_FOR_HELP
                        custom_context_values = dict(custom_context_values or {})
                        custom_context_values[KEY_CALL_FOR_HELP] = help_call_line(offer)

                # A companion's approval just moved - deliver it as an
                # event even mid-flight: it is about the PLAYER, not the
                # ground going past underneath.
                if affinity_moments:
                    ingame_events = affinity_moments + list(ingame_events or [])
                if flight_change and not (landing_said and "landed" in flight_change.lower()):
                    # the place-named landing line says it already: one landing, said once
                    ingame_events = [flight_change] + list(ingame_events or [])
                if unmanned_change:
                    ingame_events = [unmanned_change] + list(ingame_events or [])
                # A settlement under attack (SKK Settlement Attack System, scripts v84): one
                # line per step - warning, attack, all-clear - for whoever is in this conversation.
                from src.distress_beacon import KEY as _DISTRESS_KEY
                distress = self.__distress_beacon.observe(
                    (custom_context_values or {}).get(_DISTRESS_KEY), talk)
                self._note_attack((custom_context_values or {}).get(_DISTRESS_KEY),
                                  game_days or getattr(talk.context, "game_days", 0))
                if distress:
                    logger.log(23, f"Distress beacon: {distress}")
                    ingame_events = [distress] + list(ingame_events or [])
                # The player hurt (src/hurt_notice.py): once per real drop. Not on a radio call -
                # the person on the other end cannot see them.
                from src.hurt_notice import KEY as _HEALTH_KEY
                # Nor in a radiant conversation: the player is not in it.
                hurt = "" if (self.__radio_call_active
                              or not talk.context.npcs_in_conversation.contains_player_character()) \
                    else self.__hurt_notice.observe((custom_context_values or {}).get(_HEALTH_KEY), talk)
                if hurt:
                    logger.log(23, f"Hurt notice: {hurt[:60]}...")
                    ingame_events = list(ingame_events or []) + [hurt]
                # the callee's real place, once the game reports it mid-call
                try:
                    self._refresh_callee_place(talk, custom_context_values)
                except Exception as e:
                    logger.debug(f"Radio: could not refresh the callee's place: {e}")
                # (scripts v89) the caller's radio playing in their room, on ~1 call in 10: told once
                song = str((custom_context_values or {}).get("mantella_call_radio", "") or "").strip()
                if song and self.__radio_call_active and getattr(self, "_call_radio_told", None) is not talk:
                    self._call_radio_told = talk
                    ingame_events = list(ingame_events or []) + [
                        f"[Radio] Your own radio is playing softly in the room behind you - \"{song}\" on "
                        f"Diamond City Radio - and the player can probably hear it over the line. Mention it, "
                        f"or turn it down, only if it fits."]
                # Gossip from the memory graph (src/remember/gossip.py): once per conversation, a
                # stranger may have heard of a recent deed, or settlers chatting talk about one.
                gossip = self._gossip_line(talk, game_days, location)
                if gossip:
                    ingame_events = list(ingame_events or []) + [gossip]
                # Incoming calls (scripts v86): talking resets a companion's "check in" clock,
                # and someone whose call went unanswered remembers trying.
                present = [c.name for c in talk.context.npcs_in_conversation.get_all_characters()
                           if not c.is_player_character and getattr(c, "game_name", "") != "Mantella Radio"]
                if self.__radio_call_active and self.__radio_dial_target and not self.__radio_ringing:
                    present.append(self.__radio_dial_target.get("name", ""))
                present = [p for p in present if p]
                # companions chatting among themselves have not talked to the
                # player: no clock reset, and a missed-call notice is kept for the player's turn
                if not talk.context.npcs_in_conversation.contains_player_character():
                    present = []
                if game_days:
                    try:
                        self.__incoming_calls.note_talked(present, float(game_days), self.__last_world_id)
                    except (TypeError, ValueError):
                        pass
                for who_here in present:
                    missed = self.__incoming_calls.take_missed(who_here, self.__last_world_id) if who_here else ""
                    if missed:
                        prefix = "[Radio] " if self.__radio_call_active else ""
                        ingame_events = list(ingame_events or []) + [f"{prefix}{missed}"]

                # Dialogue spoken through the game's menus, so characters present can
                # react to what was just said rather than only recalling it later.
                # Taken here, at the point of delivery — taking it anywhere earlier
                # loses it on every path that does not reach this line.
                # Only collects what the capture thread has already prepared — a
                # brief list swap, never a read or a write.
                overheard = self.__subtitle_capture.take_events() if self.__subtitle_capture else []
                # What the player just read (note, book, terminal): an event
                # in its own right, framed as looked at, not as chatter.
                read_events = self.__subtitle_capture.take_read_events() if self.__subtitle_capture else []
                if read_events:
                    logger.log(23, f"Player read since last exchange: {len(read_events)} item(s)")
                    ingame_events = (ingame_events or []) + read_events
                if overheard:
                    logger.log(23, f"Overheard since last exchange: {overheard}")
                    # Aboard, the same gate as the events: the pilot's combat
                    # barks while the door gun works are not news to the
                    # passengers.
                    from src.flight_events import overheard_while_airborne
                    if gate_airborne:
                        logger.log(23, "Overheard dropped - aboard the vertibird")
                    overheard = overheard_while_airborne(overheard, airborne=gate_airborne)
                if overheard:
                    # A radio callee is not in the room: local chatter must
                    # never reach them (they would answer voices they cannot
                    # possibly hear).
                    if self.__radio_call_active:
                        logger.log(23, "Overheard dropped - radio call in progress")
                    else:
                        # Handed over as ONE event, not one per line. Only the last
                        # max_count_events events reach the prompt (5 by default), and a
                        # single overheard conversation easily runs to a dozen lines —
                        # as separate events it would both truncate itself and crowd out
                        # everything else the game reported. And one event per TURN,
                        # not per poll: the Context merges each poll's batch into the
                        # notice already pending (else several notices in one prompt).
                        talk.add_overheard(overheard)

                # Radio isolation (what a caller is allowed to know) is
                # applied by Context on the way into the prompt. Filtering
                # here as well meant the summary line the filter produces
                # was deleted by the second pass.
                talk.update_context(location, time, ingame_events, weather, npcs_nearby, custom_context_values, config_settings, game_days,
                                    airborne=gate_airborne)
    
    @utils.time_it
    def load_character(self, json: dict[str, Any]) -> Character | None:
        # Capture as local to prevent NoneType crash if end_conversation
        # sets self.__talk = None on another thread mid-execution.
        talk = self.__talk
        try:
            base_id: str = utils.convert_to_skyrim_hex_format(str(json[comm_consts.KEY_ACTOR_BASEID]))
            ref_id: str = utils.convert_to_skyrim_hex_format(str(json[comm_consts.KEY_ACTOR_REFID]))
            # The reference as the GAME knows it, load index and all. ref_id
            # below drops that index on purpose (it moves with load order and
            # everything keyed on it - memories, the registry - must survive a
            # reshuffle), but Game.GetForm needs the whole thing: a DLC actor
            # dialled as 00A5B1 when it is really 0600A5B1 is not found, and
            # calls and summonses to it are ignored.
            full_ref_id: str = ref_id
            if ref_id.startswith('FE'):             #Item from lite mod, statically placed in CK, has 'FEXXX' prefix. 
                ref_id = ref_id[-3:].rjust(6,"0")   #Mask off prefix, pad w/'0'
            else:
                ref_id = ref_id[-6:]
            if base_id.startswith('FE'):
                base_id = base_id[-3:].rjust(6,"0")
            else:
                base_id = base_id[-6:]

            character_name: str = str(json[comm_consts.KEY_ACTOR_NAME])
            # Defensive relay recognition: the relay actor is disabled and its
            # live name can decay to None/'' on later batches (fixed game-side
            # too, but an old pex must not collapse the whole call). During a
            # radio call the only non-player IS the relay.
            if (getattr(self, '_GameStateManager__radio_call_active', False)
                    and character_name in ("", "None")
                    and not bool(json.get(comm_consts.KEY_ACTOR_ISPLAYER))):
                character_name = "Mantella Radio"
            # A character with no name and no form id is not a character. Flying
            # fast, the game can send one (name '', base 000000, race None, voice
            # None) as the conversation's real members unload; loaded as a generic
            # settler it got a default voice and spoke. The radio relay (named
            # above) is not affected.
            if (character_name.strip() in ("", "None")
                    and (base_id.strip("0") == "" or ref_id.strip("0") == "")
                    and not bool(json.get(comm_consts.KEY_ACTOR_ISPLAYER))):
                logger.warning(f"Dropped a character the game sent with no name and no form id "
                               f"(base {base_id}, ref {ref_id}, race {json.get(comm_consts.KEY_ACTOR_RACE)!r})")
                return None
            game_name: str = character_name  # preserve original game name for Papyrus
            gender: int = int(json[comm_consts.KEY_ACTOR_GENDER])
            race: str = str(json[comm_consts.KEY_ACTOR_RACE])

            # Only those who talk are speakers (speakers.py): the grip opened conversations with a vertibird,
            # cats and dogs. The player always is.
            from src.speakers import can_speak
            fallout = getattr(getattr(self.__config, "game", None), "base_game", None) == GameEnum.FALLOUT4
            if not bool(json.get(comm_consts.KEY_ACTOR_ISPLAYER)) and not can_speak(
                    character_name, race, json.get(comm_consts.KEY_ACTOR_CANSPEAK), fallout=fallout):
                logger.info(f"Skipping '{character_name}': not a speaker (race: {race}, "
                            f"the game says {json.get(comm_consts.KEY_ACTOR_CANSPEAK)!r})")
                return None

            actor_voice_model: str = str(json[comm_consts.KEY_ACTOR_VOICETYPE])
            # Papyrus normally sends "[VoiceType <NPCFCait (0007924A)>]", but not always -
            # an unguarded split('<')[1] raised "list index out of range" and lost the whole
            # character. The race field above has always been guarded the same way.
            if '<' in actor_voice_model:
                ingame_voice_model: str = actor_voice_model.split('<')[1].split('>')[0]
            else:
                ingame_voice_model: str = actor_voice_model.strip('[]').strip()
                logger.warning(f"Voice type without the expected form, using it as-is: '{actor_voice_model}'")
            is_in_combat: bool = bool(json[comm_consts.KEY_ACTOR_ISINCOMBAT])
            is_enemy: bool = bool(json[comm_consts.KEY_ACTOR_ISENEMY])
            relationship_rank: int = int(json[comm_consts.KEY_ACTOR_RELATIONSHIPRANK])
            custom_values: dict[str, Any] = {}
            if json.__contains__(comm_consts.KEY_ACTOR_CUSTOMVALUES):
                custom_values = json[comm_consts.KEY_ACTOR_CUSTOMVALUES]
                if not custom_values:
                    custom_values: dict[str, Any] = {}
            # Worn apparel arrives as a TOP-LEVEL actor key, not inside
            # mantella_actor_custom_values, but the context reads it through
            # get_custom_character_value. Fold it in, or the data arrives on every
            # request and is silently discarded - and the NPC, told nothing about
            # its own clothes, invents an outfit.
            # Carried so the radio contact book can store a reference the game
            # can actually resolve; see full_ref_id above.
            custom_values = dict(custom_values)
            custom_values[FULL_REF_ID_KEY] = full_ref_id
            if json.__contains__(comm_consts.KEY_ACTOR_WORN):
                custom_values = dict(custom_values)
                custom_values[comm_consts.KEY_ACTOR_WORN] = json[comm_consts.KEY_ACTOR_WORN]
            if json.__contains__(comm_consts.KEY_ACTOR_INPOWERARMOR):
                custom_values = dict(custom_values)
                custom_values[comm_consts.KEY_ACTOR_INPOWERARMOR] = json[comm_consts.KEY_ACTOR_INPOWERARMOR]
            if json.__contains__(comm_consts.KEY_ACTOR_DISTANCE):
                custom_values = dict(custom_values)
                custom_values[comm_consts.KEY_ACTOR_DISTANCE] = json[comm_consts.KEY_ACTOR_DISTANCE]
            if json.__contains__(comm_consts.KEY_ACTOR_ISTEAMMATE):
                custom_values = dict(custom_values)
                custom_values[comm_consts.KEY_ACTOR_ISTEAMMATE] = json[comm_consts.KEY_ACTOR_ISTEAMMATE]
            if json.__contains__(comm_consts.KEY_ACTOR_POST):
                custom_values = dict(custom_values)
                custom_values[comm_consts.KEY_ACTOR_POST] = json[comm_consts.KEY_ACTOR_POST]

            equipment = Equipment({})
            if json.__contains__(comm_consts.KEY_ACTOR_EQUIPMENT):
                equipment = Equipment(self.__convert_to_equipment_item_dictionary(json[comm_consts.KEY_ACTOR_EQUIPMENT]))
            is_generic_npc: bool = False
            bio: str = ""
            wiki: str = ""
            tts_voice_model: str = ""
            csv_in_game_voice_model: str = ""
            advanced_voice_model: str = ""
            voice_accent: str = ""
            voice_language: str = ""
            prompt_name: str = None
            is_player_character: bool = bool(json[comm_consts.KEY_ACTOR_ISPLAYER])
            if talk and talk.contains_character(ref_id):
                already_loaded_character: Character | None = talk.get_character(ref_id)
                if already_loaded_character:
                    character_name = already_loaded_character.name
                    game_name = already_loaded_character.game_name
                    bio = already_loaded_character.bio
                    wiki = already_loaded_character.wiki
                    tts_voice_model = already_loaded_character.tts_voice_model
                    csv_in_game_voice_model = already_loaded_character.csv_in_game_voice_model
                    advanced_voice_model = already_loaded_character.advanced_voice_model
                    voice_accent = already_loaded_character.voice_accent
                    voice_language = already_loaded_character.voice_language
                    is_generic_npc = already_loaded_character.is_generic_npc
                    prompt_name = already_loaded_character.prompt_name
            elif talk and not is_player_character and character_name == "Mantella Radio":
                # The handset call's relay actor. It exists only to satisfy the
                # game's two-participant minimum - the party actually on the
                # line is whoever the handset dialled, rebuilt from the contact
                # book because they are unloaded. game_name stays "Mantella
                # Radio" for Papyrus; every LLM- and TTS-facing field is the
                # dialled contact's. Deliberately not sent through
                # load_external_character_info: the registry would name the
                # relay like a settler.
                # The switchboard answers first; only once it connects the
                # caller does the relay become an actual person.
                if self.__radio_dial_target:
                    persona = self.__radio_dial_target
                elif self.__radio_operator is not None:
                    persona = self.__radio_operator.persona(self.__radio_contacts)
                else:
                    from src.radio_contacts import pilot_persona
                    persona = self._locate(pilot_persona(self.__radio_contacts))
                character_name = persona["name"]
                prompt_name = persona["name"]
                gender = int(persona.get("gender", 0))
                tts_voice_model = persona["voice_model"]
                # The TTS resolves its reference wav from the VOICE TYPE, so
                # the whole voice identity has to come across - carrying only
                # tts_voice_model gave a vanilla companion a default voice,
                # since the library is keyed by voice type (e.g. npcfcait).
                if persona.get("in_game_voice"):
                    ingame_voice_model = persona["in_game_voice"]
                if persona.get("csv_voice"):
                    csv_in_game_voice_model = persona["csv_voice"]
                if persona.get("advanced_voice"):
                    advanced_voice_model = persona["advanced_voice"]
                bio = persona["bio"]
                # The REAL contact's ref_id, so call memories join the same
                # stream as face-to-face conversations.
                if persona.get("ref_id"):
                    ref_id = persona["ref_id"]
                # Once per callee, not per context poll - this branch re-runs
                # every batch (the relay's payload ref never matches the
                # persona's) and logged every ~3 seconds.
                if getattr(self, '_radio_connect_logged', None) != character_name:
                    self._radio_connect_logged = character_name
                    logger.info(f"Radio call connected to '{character_name}' (voice {tts_voice_model})")
            elif talk and not is_player_character :#If this is not the player and the character has not already been loaded
                external_info: external_character_info = self.__game.load_external_character_info(base_id, character_name, race, gender, actor_voice_model, ref_id=ref_id)
                note_console_ref = getattr(self.__game, "record_console_ref", None)
                if note_console_ref:
                    try:
                        note_console_ref(ref_id, full_ref_id)
                    except Exception as e:
                        logger.debug(f"console ref not recorded: {e}")

                bio = external_info.bio
                wiki = external_info.wiki
                tts_voice_model = external_info.tts_voice_model
                csv_in_game_voice_model = external_info.csv_in_game_voice_model
                advanced_voice_model = external_info.advanced_voice_model
                voice_accent = external_info.voice_accent
                voice_language = external_info.voice_language
                is_generic_npc = external_info.is_generic_npc
                # Always use the name from external_info (CSV/override), not the game name
                character_name = external_info.name
                prompt_name = external_info.prompt_name
                if is_generic_npc:
                    ingame_voice_model = external_info.ingame_voice_model
            elif talk and is_player_character and self.__config.voice_player_input:
                if custom_values.__contains__(comm_consts.KEY_ACTOR_PC_VOICEMODEL):
                    tts_voice_model = self.__get_player_voice_model(str(custom_values[comm_consts.KEY_ACTOR_PC_VOICEMODEL]))
                else:
                    tts_voice_model = self.__get_player_voice_model(None)

            return Character(base_id,
                            ref_id,
                            character_name,
                            gender,
                            race,
                            is_player_character,
                            bio,
                            is_in_combat,
                            is_enemy,
                            relationship_rank,
                            is_generic_npc,
                            ingame_voice_model,
                            tts_voice_model,
                            csv_in_game_voice_model,
                            advanced_voice_model,
                            voice_accent,
                            voice_language,
                            equipment,
                            custom_values,
                            prompt_name,
                            wiki=wiki,
                            game_name=game_name)
        except CharacterDoesNotExist:                 
            logger.error('Character not loaded. Restarting...')
            return None 
        except Exception as e:
            logger.error(f'Error loading character: {e}')
            return None
    
    def _get_quest_ids_for_conversation(self, input_json: dict[str, Any]) -> tuple[list[int], list[str]]:
        """Look up quest FormIDs for the NPCs in conversation.

        Returns two parallel lists Papyrus can check for quest status: the
        decimal ids (int array) and the plugin each belongs to. An add-on id
        is only usable together with its plugin (Game.GetFormFromFile).
        """
        try:
            from src.wiki.quest_lookup import get_quest_lookup
            from src.wiki.addon_plugins import BASE_PLUGIN, split_id_field

            actors = input_json.get(comm_consts.KEY_ACTORS, [])
            if not actors:
                return [], []

            # Get quest lookup (uses singleton)
            quest_lookup = get_quest_lookup()
            if not quest_lookup.is_available:
                return [], []

            ids: list[int] = []
            plugins: list[str] = []
            seen: set[tuple[int, str]] = set()
            for actor_json in actors:
                # Skip player character
                if actor_json.get(comm_consts.KEY_ACTOR_ISPLAYER, False):
                    continue

                npc_name = actor_json.get(comm_consts.KEY_ACTOR_NAME, "")
                if npc_name:
                    # decimal strings, "decimal@plugin" for an add-on quest
                    for fid in quest_lookup.get_quest_formids_for_npc(npc_name):
                        dec, plugin = split_id_field(fid)
                        try:
                            value = int(dec)
                        except ValueError:
                            continue
                        key = (value, plugin or BASE_PLUGIN)
                        if key in seen:
                            continue
                        seen.add(key)
                        ids.append(value)
                        plugins.append(plugin or BASE_PLUGIN)

            ids, plugins = ids[:30], plugins[:30]  # Max 30 quests
            logger.info(f"Quest FormIDs for conversation: {ids}")
            return ids, plugins

        except Exception as e:
            logger.error(f"Error looking up quest IDs: {e}")
            return [], []
        
    # One list, shared with the radio contact book. A separate copy here
    # misspelt a companion's name, so the check below never matched them.
    _COMPANIONS = _RADIO_COMPANIONS

    _QUEST_STALL_LINES = [
        "Let me think about what we've got going...",
        "Good question, give me a second...",
        "Hmm, where to start...",
        "Let me run through our jobs...",
        "Right, let me think on that...",
    ]

    def _send_quest_stall_line(self, input_json: dict[str, Any]) -> dict[str, Any]:
        """Send a stall voiceline with the GetActiveQuest action attached.
        Papyrus processes the action, scans quests, sends data back next tick.
        """
        import random
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum

        stall_text = random.choice(self._QUEST_STALL_LINES)
        npc = self.__talk.context.npcs_in_conversation.last_added_character
        if not npc:
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}

        sentence = self.__chat_manager.generate_sentence(
            SentenceContent(npc, stall_text, SentenceTypeEnum.SPEECH, True)
        )
        if not sentence:
            return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}

        sentence.actions.append({'identifier': comm_consts.ACTION_GET_ACTIVE_QUEST})

        topicID = self.__game.get_corrected_topic_id(
            int(input_json.get(comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE, 1))
        )
        self.__game.prepare_sentence_for_game(sentence, self.__talk.context, self.__config, topicID, self.__first_line)
        self.__first_line = False

        reply = {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK}
        reply[comm_consts.KEY_REPLYTYPE_NPCTALK] = self.sentence_to_json(sentence, topicID)
        logger.info(f"Quest stall line sent: '{stall_text}'")
        return reply

    def _send_switchboard_line(self, input_json: dict[str, Any], text: str) -> dict[str, Any] | None:
        """Speak one fixed operator line straight back to the game.

        No LLM: the switchboard reads from a script, so it answers with no
        generation latency at all.
        """
        from src.llm.sentence_content import SentenceContent, SentenceTypeEnum
        talk = self.__talk
        if not talk:
            return None
        npc = self._switchboard_speaker(talk.context.npcs_in_conversation)
        if not npc:
            return None
        sentence = self.__chat_manager.generate_sentence(
            SentenceContent(npc, text, SentenceTypeEnum.SPEECH, True))
        if sentence and not sentence.voice_file:
            # TTS occasionally returns nothing ("Voice file generation
            # failed ... out.wav"). The operator going silent
            # reads as the handset being broken, so try once more.
            logger.warning("Switchboard line had no audio - retrying synthesis")
            sentence = self.__chat_manager.generate_sentence(
                SentenceContent(npc, text, SentenceTypeEnum.SPEECH, True))
        if not sentence:
            return None
        if not sentence.voice_file:
            logger.error("Switchboard line still has no audio after a retry")
        topicID = self.__game.get_corrected_topic_id(
            int(input_json.get(comm_consts.KEY_CONTINUECONVERSATION_TOPICINFOFILE, 1)))
        self.__game.prepare_sentence_for_game(sentence, talk.context, self.__config,
                                              topicID, self.__first_line)
        self.__first_line = False
        logger.info(f"Switchboard: '{text}'")
        return {comm_consts.KEY_REPLYTYPE: comm_consts.KEY_REPLYTYPE_NPCTALK,
                comm_consts.KEY_REPLYTYPE_NPCTALK: self.sentence_to_json(sentence, topicID)}

    def _has_companion_in_conversation(self) -> bool:
        """Check if any companion is in the current conversation."""
        if not self.__talk:
            return False
        for char in self.__talk.context.npcs_in_conversation.get_all_characters():
            if char.name.lower() in self._COMPANIONS:
                return True
        return False

    def _process_active_quest_result(self, custom_context_values: dict[str, Any] | None) -> str | None:
        """Process running quest list from Papyrus and return enriched quest context for LLM.

        Returns None if no data, or a context string with all running quests + metadata.
        Uses quest_trigger module for parsing, enrichment, and context building.
        """
        if not custom_context_values:
            return None

        quest_data = custom_context_values.get(comm_consts.KEY_CONTEXT_ACTIVE_QUEST)
        if not quest_data:
            return None

        logger.info(f"Running quest data received: {quest_data}")

        if quest_data == "NONE":
            return "The player has no active missions running. Tell them you're not aware of any jobs they're working on."

        from src.quest_trigger import parse_running_quests, enrich_quests_with_metadata, build_quest_context_for_llm
        from src.wiki.wiki_db import WikiDB

        quests = parse_running_quests(quest_data)
        if not quests:
            return "The player has no active missions running."

        try:
            db = WikiDB()
            enrich_quests_with_metadata(quests, db)
        except Exception as e:
            logger.error(f"Error enriching quests: {e}")

        # A quest the game has started in the background but nobody has
        # given the player yet is not a job they are working on.
        from src.quest_trigger import offered_quests
        unoffered = [q['name'] for q in quests if not q.get('offered', True)]
        if unoffered:
            logger.info(f"Running quests not yet offered to the player, left out: {unoffered}")
        quests = offered_quests(quests)
        if not quests:
            return "The player has no active missions running."

        from src.quest_snapshot import get_quest_snapshot
        snapshot = get_quest_snapshot()
        if snapshot:
            snapshot.update_running_quests(quests)

        context = build_quest_context_for_llm(quests)
        logger.info(f"Built running quest list with {len(quests)} quests")
        return context

    _vision_capture_requested: bool = False

    def _flag_player_joined(self, reply: dict[str, Any], talk) -> None:
        """Once, after the player spoke into a radiant: tell the game to add
        them, so both sides agree who is in the conversation."""
        try:
            if talk is not None and talk.consume_player_joined():
                reply[comm_consts.KEY_PLAYER_JOINED] = True
                logger.info("Telling the game the player joined the radiant conversation")
        except Exception as e:
            logger.debug(f"player-joined flag skipped: {e}")

    def _flag_vision_capture(self, reply: dict[str, Any]) -> None:
        """One capture request per pending look, on whatever reply goes next.
        Covers the model asking to see mid-turn ('Vision:' / the vision
        tool): the game captures, and the look attaches on the next call."""
        try:
            wanted = bool(self.__config.vision_enabled and self.__client is not None
                          and getattr(self.__client, "vision_wanted", False))
        except Exception:
            wanted = False
        if wanted and not self._vision_capture_requested:
            reply[comm_consts.KEY_VISION_CAPTURE] = True
            self._vision_capture_requested = True
        elif not wanted:
            self._vision_capture_requested = False

    # what the open mic knows of whom a line was for, not a guess of its rules (the last one spoken to, the nearest)
    ANSWERS_FIRST_REASONS = ("named", "hailed", "looked at")

    def __who_answers(self, talk, text: str) -> None:
        """(open mic) In a group, a line said to one of them - named, hailed, or looked at - is answered by them first:
        the model, told nothing, let whoever it liked answer a question put to someone else."""
        npcs = [c for c in talk.context.npcs_in_conversation.get_all_characters() if not c.is_player_character]
        if len(npcs) < 2 or self.__radio_call_active:
            return
        from src.live_link import live_link
        from src.open_mic_rules import _alias_key
        found = live_link.addressed(text)
        if not found or not found[0] or found[1] not in self.ANSWERS_FIRST_REASONS:
            return
        to = _alias_key(str(found[0])).lstrip("0")
        for c in npcs:
            refs = {str(c.ref_id or "").upper().lstrip("0"),
                    _alias_key(str(c.get_custom_character_value(FULL_REF_ID_KEY) or "")).lstrip("0")}
            if to in refs:
                player = talk.context.npcs_in_conversation.get_player_name() or "the player"
                how = {"looked at": f", looking at {c.name}", "hailed": f", turning to {c.name}"}.get(found[1], "")
                talk.context.add_ingame_event(f"{player} says this to {c.name}{how}. It is {c.name} who answers "
                                              f"{player} first; the others may add to it after.")
                logger.info(f"Open mic: the line was for {c.name} ({found[1]}) - {c.name} answers first")
                return

    def __power_armour_command(self, talk, text: str) -> None:
        """The player told a companion to get into or out of power armour: the order goes to
        the game from the player's words, and the conversation is told it has gone."""
        from src import outfit_orders
        from src.inventory_context import in_power_armour_frame, KEY_ACTOR_FRAME_NEAR, MOVES
        from src.power_armour_command import Companion, spoken_move, spoken_stay_follow, order_event
        if not outfit_orders.supported() or not outfit_orders.items_supported():
            return
        if self.__radio_call_active:
            return          # the only NPC on a call is the relay: nobody here to move
        from src.power_armour_command import FOLLOW, STAY
        from src.work_context import job_that_keeps, stays_at_work_event
        from src.inventory_context import is_companion, keeps_following_note
        people = []
        kept_by = {}
        companion_ids = set()
        by_ref = {}
        for c in talk.context.npcs_in_conversation.get_all_characters():
            if c.is_player_character:
                continue
            try:
                near = int(c.get_custom_character_value(KEY_ACTOR_FRAME_NEAR) or 0) == 1
            except (TypeError, ValueError):
                near = False
            ref = c.get_custom_character_value(FULL_REF_ID_KEY)
            people.append(Companion(c.prompt_name, ref if isinstance(ref, str) else None,
                                    in_power_armour_frame(c.get_custom_character_value(comm_consts.KEY_ACTOR_WORN)),
                                    near, is_pilot=getattr(c, "game_name", "") == "My Pilot"))
            kept_by[id(people[-1])] = job_that_keeps(c)
            if is_companion(c):
                companion_ids.add(id(people[-1]))
            by_ref[str(c.ref_id or "").upper().lstrip("0")] = people[-1]
        # with several here and no name said, the order is for the one the line was said to (the open mic's
        # word on it: the one looked at, or being spoken with)
        said_to = None
        try:
            from src.live_link import live_link
            from src.open_mic_rules import _alias_key
            to = live_link.addressee_of(text)
            if to:
                said_to = by_ref.get(_alias_key(str(to)).lstrip("0"))
        except Exception as e:
            logger.debug(f"Spoken order: who the line was said to could not be asked: {e}")
        # and "wait here" / "follow me", which the models answered without ever writing [stay]
        for who, kind in spoken_move(text, people) + spoken_stay_follow(text, people, said_to=said_to):
            if kind == STAY and id(who) in companion_ids:
                # (decided with the player) a companion follows until dismissed from the companion menu
                talk.context.add_ingame_event(keeps_following_note(who.name))
                logger.log(23, f"Spoken order: '{text.strip()}' -> {who.name} is a companion and keeps following: "
                               f"nothing sent")
                continue
            job = kept_by.get(id(who), "")
            if kind == FOLLOW and job:
                # someone with a job is not pulled off it: they stay, and say why
                talk.context.add_ingame_event(stays_at_work_event(who.name, job))
                logger.log(23, f"Spoken order: '{text.strip()}' -> {who.name} stays, has work as a {job}: "
                               f"nothing sent")
                continue
            ident = f"{comm_consts.ACTION_NPC_MOVE_PREFIX}{MOVES[kind]}"
            if outfit_orders.file_orders(who.full_ref_id, [ident], who.name, spoken=True):
                talk.context.add_ingame_event(order_event(who.name, kind))
                logger.log(23, f"Spoken order: '{text.strip()}' -> {who.name} {kind}, sent from the player's words")

    def _apply_player_state_line(self, talk, input_json: dict[str, Any], as_event: bool = True) -> None:
        """(scripts v155) The bare player-input request - sent when the player's turn follows an NPC line within
        six seconds, 47 of 65 lines in one session - carries no events, only the player's state line. The crouch is
        read from it, and the line shown to the NPCs, exactly as from the events of a full request.
        (scripts v170) The request for the next NPC line carries it too, for the crouch alone: as_event=False, or
        every line of a reply would add the same state to what the NPCs are told."""
        if comm_consts.KEY_PLAYER_STATE_LINE not in input_json:
            return
        line = str(input_json.get(comm_consts.KEY_PLAYER_STATE_LINE) or "").strip()
        try:
            from src.hush import sneaking_in_events
            sneaking = sneaking_in_events([line]) if line else False
            self.__chat_manager.set_player_sneaking(sneaking)
            context = getattr(talk, "context", None)
            if context is not None:
                context.set_player_sneaking(sneaking)
                if line and as_event:
                    context.add_ingame_event(line)
        except Exception as e:
            logger.debug(f"Player state line not read: {e}")

    def __fresh_companion_suggestion(self, talk, picker: str = ""):
        """(found, who) for a chart place a companion named in the last two minutes - by picker, when one was
        named - that is not where the aircraft stands; None otherwise."""
        from src.flight_command import is_here
        if self.__companion_suggested is None:
            return None
        found, who, at = self.__companion_suggested
        here = "" if self._aircraft_in_flight(talk) else self.__last_ground_location
        if (time.time() - at < COMPANION_SUGGESTION_SECONDS
                and (not picker or picker.strip().lower() == who.strip().lower())
                and not is_here(found, here)):
            return found, who
        return None

    def _companions_choose(self, talk, text: str, others: list, radio_tag: str = "") -> None:
        """The player handed the choice of destination to the companions ("you pick", "it's up to <companion>").
        A companion who named a chart place in the last two minutes has already chosen: that place is flown at
        once. Otherwise their next line naming one is the request (_flight_from_npc_line)."""
        from src.flight_command import (GROUP_BEAT_HOLD_AFTER_TAKEOFF, addressed_companion, companion_pick_event,
                                        confirmed_event)
        # "<companion>, pick a place": that companion's line counts, not the first companion to speak
        picker = addressed_companion(text, [c.name for c in others])
        self.__pending_flight = None
        suggested = self.__fresh_companion_suggestion(talk, picker)
        if suggested is not None:
            found, who = suggested
            airborne = self._aircraft_in_flight(talk)
            self.__companion_suggested = None
            self.__companion_picks_until = 0.0
            queue_action(found.action)
            talk.context.add_ingame_event(radio_tag + confirmed_event(found, airborne=airborne))
            talk.hold_group_beat(GROUP_BEAT_HOLD_AFTER_TAKEOFF)
            logger.log(23, f"Companion's pick: '{found.name}', named by {who} before the player left it to "
                           f"them - flown at once")
            return
        self.__companion_picks_until = time.time() + 180.0
        self.__companion_picker = picker
        talk.context.add_ingame_event(radio_tag + companion_pick_event(self.__vb_settlements, picker))
        # what they remember of the chart's places: the choice comes from somewhere they know
        talk.recall_also(self.__vb_settlements[:6])
        logger.log(23, f"The player left the destination to {picker or ', '.join(c.name for c in others)}: "
                       f"their next line naming a chart place flies at once")

    def _flight_from_npc_line(self, talk, sentence) -> None:
        """(v155) Two things an NPC's own line can decide. The companions' pick, after "you choose where we go":
        the first line by someone other than the pilot that names a chart place is the request, flown at once.
        The pilot's own word: "Boston Airport it is, then" holds that place for the player's go - he accepted a
        companion's suggestion while the server held nothing, then told the player no destination was set."""
        try:
            speaker = getattr(sentence, "speaker", None)
            text = (getattr(sentence, "text", "") or "").strip()
            if speaker is None or getattr(speaker, "is_player_character", False) or not text or not self.__vb_settlements:
                return
            from src.flight_command import (GROUP_BEAT_HOLD_AFTER_TAKEOFF, PendingFlight, confirmed_event, is_here,
                                            pilot_acknowledges, place_in)
            is_pilot = getattr(speaker, "game_name", "") == "My Pilot"
            airborne = self._aircraft_in_flight(talk)
            here = "" if airborne else self.__last_ground_location
            now = time.time()
            who = getattr(speaker, "name", "?")
            if not is_pilot and now >= self.__companion_picks_until:
                found = place_in(text, self.__vb_settlements)
                if found is not None and not is_here(found, here):
                    self.__companion_suggested = (found, str(who), now)   # held only for a "you pick"
            if not is_pilot and now < self.__companion_picks_until:
                picker = getattr(self, "_GameStateManager__companion_picker", "")
                if picker and str(who).strip().lower() != picker.strip().lower():
                    return                                   # the player asked someone else to choose
                found = place_in(text, self.__vb_settlements)
                if found is not None and not is_here(found, here):
                    self.__companion_picks_until = 0.0
                    self.__pending_flight = None
                    queue_action(found.action)
                    radio_tag = "[Radio] " if self.__radio_call_active else ""
                    talk.context.add_ingame_event(radio_tag + confirmed_event(found, airborne=airborne))
                    talk.hold_group_beat(GROUP_BEAT_HOLD_AFTER_TAKEOFF)
                    logger.log(23, f"Companion's pick: '{found.name}' from {who}'s line - flown at once")
            elif is_pilot and self.__pending_flight is None:
                found = pilot_acknowledges(text, self.__vb_settlements)
                just_flown = self.__flown is not None and now - self.__flown[1] < FLOWN_SECONDS
                going_there = found is not None and (
                    (self.__flown is not None and is_here(found, self.__flown[0])
                     and now - self.__flown[1] < FLOWN_FORGOTTEN_SECONDS)
                    or is_here(found, str(talk.context.get_custom_context_value(
                        comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION) or "")))
                if found is not None and ((airborne and going_there) or (not airborne and just_flown)):
                    # "Copy that. Heading to Finch Farm." - her answer to the word just given, or where she is going:
                    # held as a new request, every turn of that flight told her it had not taken off. In the air her
                    # read-back of somewhere else is held as on the ground.
                    logger.log(23, f"Pilot's own word: '{found.name}' not held - "
                                   f"{'where she is going' if airborne else 'the flight was just set'}, from '{text}'")
                elif found is not None and not is_here(found, here):
                    self.__pending_flight = PendingFlight(found, now)
                    logger.log(23, f"Pilot's own word: '{found.name}' held for the player's go, from '{text}'")
        except Exception as e:
            logger.warning(f"NPC line not read for a flight: {e}")

    def _aircraft_as_known(self, values):
        """The aircraft's values kept from each request that carries them, and laid into one that carries none while
        they are fresh: a start by voice from older scripts carries none, and read as "not aboard, landed"."""
        from src.flight_events import AIRCRAFT_KEYS
        if not isinstance(values, dict):
            return values
        if comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE in values:
            self.__last_aircraft = ({k: values[k] for k in AIRCRAFT_KEYS if k in values}, time_module.time())
            return values
        if self.__last_aircraft is not None and time_module.time() - self.__last_aircraft[1] < AIRCRAFT_FRESH_SECONDS:
            return {**self.__last_aircraft[0], **values}
        return values

    def _word_given(self, talk, destination, player_aboard: bool) -> None:
        """The word or an order given with the aircraft on the ground: the standing line said, in the same prompt as
        "it takes off now", that it waits for the word and is not taking off."""
        if self._aircraft_in_flight(talk):
            return
        try:
            from src.flight_events import just_ordered_line
            what = f"fly to {destination.name}" if destination.kind != "order" else destination.name
            talk.context.set_flight_line(just_ordered_line(bool(player_aboard), talk.context.location, what))
        except Exception as e:
            logger.warning(f"The flight line was not brought up to the word: {e}")

    def _pilot_call_aircraft(self, values) -> str:
        """What the pilot on the radio is told of her aircraft now: on a call the chart and the flight line are not
        given, and she never knew whether she was in the air."""
        from src.flight_events import call_aircraft_state
        try:
            raw = (values or {}).get(comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE)
            state = int(raw) if raw is not None else None
        except (TypeError, ValueError):
            state = None
        return call_aircraft_state(state, str((values or {}).get(
            comm_consts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION) or "").strip())

    def _aircraft_in_flight(self, talk) -> bool:
        """The game's own word: the bird is airborne. Seated in it on the pad is
        not flying - counting it as such let "ready" with nothing held pass
        without the "ask where to" nudge, and the pilot announced a take-off
        with no course. Since scripts v47 the airborne
        flag is the engine's own flying state, so it can be trusted alone."""
        try:
            ctx = talk.context
            airborne = ctx.get_custom_context_value(comm_consts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE)
            return bool(airborne)
        except Exception:
            return False

    def _fallout4_quest_payload(self) -> dict[str, Any]:
        """All-quest FormIDs (on-demand quest scan) and milestone FormIDs
        (world facts) for a start_conversation_completed response. Must be
        sent on every such response — including debounced ones — because
        Papyrus resets its arrays each time it handles one."""
        payload: dict[str, Any] = {}
        try:
            from src.wiki.wiki_db import WikiDB
            db = WikiDB()
            if db.is_available:
                all_quest_ids, all_quest_plugins = db.get_all_quest_ids_with_plugins()
                if all_quest_ids:
                    payload[comm_consts.KEY_ALL_QUEST_IDS] = all_quest_ids
                    payload[comm_consts.KEY_ALL_QUEST_PLUGINS] = all_quest_plugins
                    addons = sum(1 for p in all_quest_plugins if p != "Fallout4.esm")
                    logger.info(f"Sent {len(all_quest_ids)} quest FormIDs for active quest lookup ({addons} add-on)")
        except Exception as e:
            logger.error(f"Error loading all quest FormIDs: {e}")
        from src.world_facts import get_milestone_formids_decimal, get_milestone_finish_stages
        payload[comm_consts.KEY_MILESTONE_IDS] = get_milestone_formids_decimal()
        # (scripts v83) the stage that means it SUCCEEDED: a failed quest is "completed" too
        payload["mantella_milestone_stages"] = get_milestone_finish_stages()
        return payload

    def _process_milestone_result(self, custom_context_values: dict[str, Any] | None):
        """Persist completed milestone FormIDs reported by Papyrus.

        Wire format: pipe-separated decimal FormIDs, or "NONE".
        """
        if not custom_context_values:
            return
        raw = custom_context_values.get(comm_consts.KEY_CONTEXT_MILESTONES)
        if not raw:
            return

        from src.quest_snapshot import get_quest_snapshot
        snapshot = get_quest_snapshot()
        if not snapshot:
            return
        # Papyrus sends its own None as the text "None" on a save with no
        # milestone done yet, which is not the "NONE" the contract names.
        from src.world_facts import _is_formid
        formids = [f.strip() for f in raw.split("|") if _is_formid(f)]
        if not formids and raw.strip().lower() != "none":
            return
        logger.info(f"Completed milestones reported: {formids}")
        if snapshot.report_completed_milestones(formids) and self.__talk:
            # Facts changed — regenerate the prompt on the next exchange
            self.__talk.context.game_context_changed = True

    def error_message(self, message: str) -> dict[str, Any]:
        return {
                comm_consts.KEY_REPLYTYPE: "error",
                "mantella_message": message
            }
    
    @utils.time_it
    def __get_player_voice_model(self, game_value: str | None) -> str:
        if game_value == None:
            return self.__config.player_voice_model
        return game_value
    
    @utils.time_it
    def __convert_to_equipment_item_dictionary(self, input_dict: dict[str, Any]) -> dict[str, EquipmentItem]:
        result: dict[str, EquipmentItem] = {}
        if input_dict:
            for slot, itemname in input_dict.items():
                result[slot] = EquipmentItem(itemname)
        return result

    @utils.time_it
    def __try_preload_voice_model(self):
        '''
        If the conversation has the following conditions:

        1. Single NPC (ie only one possible voice model to load)
        2. The player is not the first to speak (ie there is no player voice model)
        3. The conversation does not have a narrator (ie their is no narrator voice model)

        Then pre-load the NPC's voice model
        '''
        if not self.__talk.context.npcs_in_conversation.contains_multiple_npcs() and not self.__conv_has_narrator:
            character_to_talk = self.__talk.context.npcs_in_conversation.last_added_character
            if character_to_talk:
                # the engine's voice is shared state: never switched in the middle of another line
                from src.tts.ttsable import SYNTHESIZE_LOCK
                with SYNTHESIZE_LOCK:
                    self.__talk.output_manager.tts.change_voice(
                        character_to_talk.tts_voice_model,
                        character_to_talk.in_game_voice_model,
                        character_to_talk.csv_in_game_voice_model,
                        character_to_talk.advanced_voice_model,
                        character_to_talk.voice_accent,
                        voice_gender=character_to_talk.gender,
                        voice_race=character_to_talk.race,
                        voice_language=character_to_talk.voice_language
                    )
            else:
                return self.error_message("Could not load initial character to talk to. Please try again.")
