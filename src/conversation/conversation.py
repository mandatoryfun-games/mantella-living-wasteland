from enum import Enum
from threading import Thread, Lock
import random
import re
import time
from typing import Any
from src.llm.ai_client import AIClient
from src.llm.sentence_content import SentenceTypeEnum, SentenceContent
from opentelemetry import context as OpenTelemetryContext
from src.telemetry.telemetry import set_parent_context
from src.characters_manager import Characters
from src.conversation.action import Action
from src.llm.sentence_queue import SentenceQueue
from src.llm.sentence import Sentence
from src.remember.remembering import Remembering
from src.output_manager import ChatManager
from src.llm.messages import AssistantMessage, SystemMessage, UserMessage
from src.conversation.context import Context
from src.llm.message_thread import message_thread
from src.conversation.conversation_type import conversation_type, multi_npc, pc_to_npc, radiant
from src.conversation.npc_address import (addressed_npc, follow_up_prompt,
                                          MAX_CONSECUTIVE_NPC_TURNS)
from src.character_manager import Character
from src.http.communication_constants import communication_constants as comm_consts
from src.stt import Transcriber
import src.utils as utils
from src.actions.function_manager import FunctionManager
from src.llm import llm_debug
from src import addons

logger = utils.get_logger()

# Group carry-on: seconds of player silence after a line that did not ask the
# player anything, and how many such turns in a row before the room waits for
# the player again. Half a second, not jittered: 6 s jittered to 5-9 s was
# dead air after every line. The mic listens through the NPC's line, and once speech is
# detected the wait never times out, so the player still cuts in; what they
# said is taken at the end of the line being spoken.
GROUP_BEAT_SECONDS = 0.5
GROUP_CHAIN_MAX = 3

# A just-connected caller's opening lines are heard out, at most this long.
OPENER_PROTECT_SECONDS = 10.0


def group_carry_on_message(npc_names: list[str], player_name: str, last_speaker: str = "") -> str:
    """The turn that lets the room carry on without the player. Stated as a
    situation, not a script: who is here, that the player is listening, and
    that someone other than the last speaker takes it on. The last speaker is
    named and left out of the list: otherwise the same NPC could be picked
    again and say their own line a second time."""
    others = [n for n in npc_names if n != last_speaker] or npc_names
    names = ", ".join(others)
    if last_speaker and len(others) < len(npc_names):
        who = f"Not {last_speaker} - they just spoke. One of {names}"
    else:
        who = f"Someone other than whoever spoke last - {names} -"
    # "is listening and says nothing for now" went into the history over and over, and the NPCs made
    # the player's silence their topic. The turn says who carries on and names no silence at all -
    # not even to forbid it: a "never remark on anyone being quiet" line drew exactly that remark.
    return (f"(The talk carries on. {who} "
            f"picks up the thread: answers what was said, asks one of the others "
            f"something, or reacts, in their own voice. One or two lines. Do not ask {player_name} "
            f"anything unless it truly needs them.)")


class conversation_continue_type(Enum):
    NPC_TALK = 1
    PLAYER_TALK = 2
    END_CONVERSATION = 3


# Shortest wait worth calling a silence. Below this an NPC would be speaking into
# a pause the player has not finished taking.
MIN_SILENCE_TIMEOUT_SECONDS = 5.0


# Longest text handed to the voice in one request. A generated reply arrives as
# a stream and is cut into sentences before it ever reaches synthesis, so lines
# are short; text assembled in one go has no such protection and a 681 character
# request timed out every time.
MAX_SPEECH_CHARS = 200

_SENTENCE_END = re.compile(r'(?<=[.!?])(?=\s)')


def split_for_speech(text: str, max_chars: int = MAX_SPEECH_CHARS) -> list[str]:
    """Breaks text into pieces small enough to synthesise one at a time.

    Anything assembled whole rather than streamed — a recap of past
    conversations, for one — reaches the voice as a single request. Long enough
    and it exceeds the read timeout, so it is generated and then never spoken.
    """
    pieces: list[str] = []
    for part in _SENTENCE_END.split(text.strip()):
        part = part.strip()
        if not part:
            continue
        # A single sentence can still be too long on its own.
        while len(part) > max_chars:
            cut = part.rfind(' ', 0, max_chars)
            if cut <= 0:
                cut = max_chars
            pieces.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            pieces.append(part)
    return pieces


# Papyrus polls for a reply with its own deadline: HTTPTimeOutHolotapeValue * 1.6
# polls at HttpPeriod 0.3s, which is about 115 seconds at the default 240. Waiting
# longer than that means replying to a game that has stopped listening - the line is
# generated and voiced into nothing, which is indistinguishable from TTS failing.
# Kept comfortably under, since the game also spends time on the LLM call itself.
GAME_REPLY_DEADLINE = 90.0


def jittered_silence_timeout(timeout: float, jitter: float) -> float:
    """Varies the wait before a character speaks unprompted.


    The same pause every time made the NPCs feel clockwork — a fixed two
    minutes, then another unprompted line, over and over. Re-rolled on each
    wait so consecutive prompts do not settle into a rhythm.

    `jitter` is a fraction of the timeout: 0.5 spreads 120s over 60-180s. 0
    keeps the fixed behaviour. A timeout of 0 means no silence timeout at all
    and is passed straight through. Anything else is capped at
    GAME_REPLY_DEADLINE, because the game stops waiting before that.
    """
    if timeout <= 0:
        return timeout
    if jitter <= 0:
        return min(timeout, GAME_REPLY_DEADLINE)
    spread = timeout * jitter
    rolled = max(MIN_SILENCE_TIMEOUT_SECONDS,
                 random.uniform(timeout - spread, timeout + spread))
    # A high roll must not outlast the game's own wait for a reply.
    return min(rolled, GAME_REPLY_DEADLINE)


# Words of the game's world Whisper has no other way to know: with the names and brands alone in its prompt,
# "I've been eating mirelurk" was heard as "Myelux", then "Dialux". The commonest first: the prompt is cut
# from the end when it is too long (Transcriber._fit_prompt).
FALLOUT4_STT_WORDS = (
    "mirelurk", "deathclaw", "raider", "ghoul", "feral ghoul", "super mutant", "synth", "Gunner", "radroach",
    "bloatfly", "radscorpion", "yao guai", "radstag", "mole rat", "brahmin", "mirelurk queen", "behemoth",
    "glowing one", "courser", "assaultron", "sentry bot", "Protectron", "Mister Handy", "eyebot",
    "power armor", "fusion core", "vertibird", "stimpak", "RadAway", "Rad-X", "Nuka-Cola", "Pip-Boy", "holotape",
    "settlement", "settler", "workshop", "workbench", "provisioner", "turret", "caps", "Jet", "Psycho", "Buffout",
    "Brotherhood of Steel", "Institute", "Railroad", "Minutemen", "Children of Atom", "Commonwealth",
    "Glowing Sea", "Vault", "laser rifle", "plasma", "minigun", "Fat Man", "mini nuke",
)


def mic_prompt(names: list[str], location: str, vocab: str, fallout4: bool, max_chars: int,
               orders: tuple[str, ...] = ()) -> str:
    """Whisper's prompt: the names in the conversation and the place first (they matter most and the prompt
    is cut from the end), then the orders to a pilot who is in the conversation (said in two short words,
    "circle us" came back as "Circolas"), then the game's words, then the vocabulary from config.ini or the
    model; each term once. Comma-separated terms only: no labels, no quotes, no history."""
    terms: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        term = (term or "").strip().rstrip(".")
        if term and term.lower() not in seen:
            seen.add(term.lower())
            terms.append(term)

    for name in names or ["NPC"]:
        add(name)
    add(location)
    for words in orders or ():
        add(words)
    head = ", ".join(terms) + "."
    terms.clear()
    if fallout4:
        for word in FALLOUT4_STT_WORDS:
            add(word)
    for word in (vocab or "").replace("\n", ",").split(","):
        add(word)
    prompt = f"{head} {', '.join(terms)}" if terms else head
    if len(prompt) > max_chars:
        prompt = prompt[:max_chars].rsplit(",", 1)[0]
    return prompt


class Conversation:
    TOKEN_LIMIT_PERCENT: float = 0.9
    TOKEN_LIMIT_RELOAD_MESSAGES: float = 0.1
    # Whisper prompt limits (total ~224 tokens max)
    WHISPER_PROMPT_MAX_CHARS: int = 850
    DYNAMIC_VOCAB_MAX_TERMS: int = 40
    # Special marker for "still listening" status
    STILL_LISTENING_MARKER: str = "__STILL_LISTENING__"
    """Controls the flow of a conversation."""
    def __init__(self, context_for_conversation: Context, output_manager: ChatManager, rememberer: Remembering, llm_client: AIClient, stt: Transcriber | None, mic_input: bool, mic_ptt: bool, game = None) -> None:
        
        self.__context: Context = context_for_conversation
        self.__game = game
        # name -> how many spoken messages the conversation had when they joined.
        # Without it, someone called in by radio hours into a long conversation got a diary
        # of the whole of it, including events they never saw.
        self.__joined_at: dict[str, int] = {}
        self.__end_lock = Lock()
        self.__end_done = False
        # (speaker name, text) of the last NPC line spoken, and how many
        # turns the NPCs have taken without the player - see
        # src/conversation/npc_address.py.
        self.__last_npc_line: tuple[str, str] | None = None
        self.__npc_turns_taken: int = 0
        self.__npc_addressed: str | None = None
        # Set by the game manager: called with the player's raw spoken text
        # so a radio call can dial its callee before the first response.
        self.radio_dial_hook = None
        # True only while the switchboard is still asking for a name. The
        # beep is the operator's "speak now" tone and nothing else: it used
        # to fire on EVERY microphone open for the whole call, which was
        # inaudible at the old volume and, once the cue was made properly
        # loud, blared after every line of the conversation.
        self.radio_cue_wanted = None
        # (open mic) asked with what the player just said: True when the game must hear of it before anyone
        # answers - the line calls in someone who is not in the conversation. The words go back to the game, as
        # they do after a long pause, and return with everyone in it.
        self.round_trip_wanted = None
        # Marks the switchboard hung up when the player says the end phrase
        # before anyone has answered.
        self.radio_hang_up_hook = None
        # Contact-book names, for whisper's vocabulary during radio calls -
        # a hail can only match if the name transcribes correctly (a misheard
        # unusual name could never connect).
        self.radio_contact_names: list[str] = []
        self.__mic_input: bool = mic_input
        self.__mic_ptt: bool = mic_ptt
        self.__allow_interruption: bool = context_for_conversation.config.allow_interruption # allow mic interruption
        logger.debug(f'Conversation initialized with allow_interruption={self.__allow_interruption}')
        self.__is_player_interrupting = False
        self.__stt: Transcriber | None = stt
        self.__events_refresh_time: float = context_for_conversation.config.events_refresh_time  # Time in seconds before events are considered stale
        self.__transcribed_text: str | None = None
        
        # Silence auto-response settings
        self.__silence_auto_response_enabled: bool = context_for_conversation.config.silence_auto_response_enabled
        self.__silence_auto_response_timeout: float = context_for_conversation.config.silence_auto_response_timeout
        # The wait after an NPC line that was NOT a direct question to the
        # player. The full timeout is only for a question put to the player.
        # Group carry-on: with two or more characters, a short
        # pause after a line that did not ask the player lets another of them
        # pick up the thread. Capped per player turn, so it can never chain
        # on unattended the way an earlier uncapped beat did (fourteen lines in
        # six minutes); the player speaking resets it.
        self.__group_chain: int = 0
        self.__group_beat_now: bool = False
        # (v155) no carry-on beat until this time: after a take-off the beat fired half a second after the
        # pilot's line and the companion filled it with the same remark about the view every flight
        self.__no_group_beat_until: float = 0.0
        # (message, when asked): an NPC turn wanted now, not after the player's next line (an arrival greeting)
        self.__npc_turn_now: tuple[str, float] | None = None
        # the NPC turn whose reply is being generated or played, and what became of past ones: "heard" once a
        # line of the reply went to the game, "lost" when the player spoke first or it went stale
        self.__turn_now_reply: str | None = None
        self.__turn_now_outcome: dict[str, str] = {}
        # (v155) names to recollect on the next player turn besides the line's own: the chart's places when the
        # companions are asked to pick where to fly, so the choice can come from somewhere they know
        self.__recall_extra_terms: list[str] = []
        self.__silence_beat_timeout: float = getattr(
            context_for_conversation.config, 'silence_beat_timeout', 3.0)
        # True while the turn being built is the idle nudge, not the player.
        self.__unprompted_turn: bool = False
        self.__silence_auto_response_jitter: float = getattr(
            context_for_conversation.config, 'silence_auto_response_jitter', 0.0)
        self.__silence_auto_response_message: str = context_for_conversation.config.silence_auto_response_message
        self.__silence_auto_response_max_count: int = context_for_conversation.config.silence_auto_response_max_count
        self.__silence_auto_response_count: int = 0  # Track consecutive silent responses
        
        # Listening poll settings - for notifying game that we're still waiting for input
        self.__listening_poll_interval: float = 5.0  # Seconds between "still listening" notifications
        self.__listening_attempt: int = 0  # Track how many times we've polled
        
        if not self.__context.npcs_in_conversation.contains_player_character(): # TODO: fix this being set to a radiant conversation because of NPCs in conversation not yet being added
            self.__conversation_type: conversation_type = radiant(context_for_conversation.config)
        else:
            self.__conversation_type: conversation_type = pc_to_npc(context_for_conversation.config)        
        self.__messages: message_thread = message_thread(self.__context.config, None)
        self.__output_manager: ChatManager = output_manager
        self.__rememberer: Remembering = rememberer
        self.__llm_client: AIClient = llm_client
        self.__has_already_ended: bool = False
        self.__allow_mic_input: bool = True # this flag ensures mic input is disabled on conversation end
        self.__sentences: SentenceQueue = SentenceQueue()
        self.__generation_thread: Thread | None = None
        self.__generation_start_lock: Lock = Lock()
        
        # Set up Listen action callback to apply extended pause to STT
        if stt:
            self.__output_manager.set_on_listen_requested(lambda pause_secs: stt.set_temporary_pause(pause_secs))
        
        # self.__actions: list[Action] = actions
        self.last_sentence_audio_length = 0
        self.last_sentence_start_time = time.time()
        self.__end_conversation_keywords = utils.parse_keywords(context_for_conversation.config.end_conversation_keyword)
        self.__awaiting_action_result: bool = False
        self.__awaiting_action_since: float = 0
        self.__dynamic_vocab: str = ""  # LLM-generated vocabulary for Whisper
        self.__waiting_for_game_context: bool = False  # Delay LLM until game context arrives (for two-way communication)


        # Crash-safe conversation DB persistence
        self.__conversation_db = getattr(game, 'conversation_db', None) if game else None
        self.__conversation_id: str | None = None
        self.__recalled: set = set()            # (npc, term) already looked up this conversation
        self.__graph_noted: set = set()         # (npc entity, fact id) the memory graph gave this conversation
        # Notes for the player's current turn (clothes, name lookup). They go into the message
        # after the event filter and the event budget: as plain in-game events a note quoting
        # "picked up" or "dropped" was discarded, and a busy turn ranked it out.
        self.__turn_notes: list[str] = []
        self.__known_names: set[str] | None = None
        self.__db_saved_msg_count: int = 0
        # (talk index, DB row id, saved content) of the newest persisted assistant
        # reply — updated in place as streamed sentences keep arriving
        self.__db_last_assistant: tuple[int, int, str] | None = None
        # Actor/context changes that arrive while a reply is being generated or
        # spoken are deferred to the next turn boundary instead of killing the reply
        self.__pending_prompt_regen: bool = False
        if self.__conversation_db:
            self.__conversation_id = self.__conversation_db.start_conversation(
                context_for_conversation.world_id
            )

    def __recollection(self, player_text: str, player_name: str) -> str:
        if not self.__conversation_db:
            return ""
        from src.remember.recollect import recollection_note
        if self.__known_names is None:
            try:
                rows = self.__conversation_db.conn.execute(
                    "SELECT DISTINCT npc_name FROM characters WHERE world_id = ?", (self.__context.world_id,)).fetchall()
                # generic names ("Settler", "Raider") are not anyone to look up
                from src.generic_npc_registry import is_generic_name
                self.__known_names = {r[0] for r in rows if r[0] and len(r[0]) >= 3 and not is_generic_name(r[0])}
            except Exception:
                self.__known_names = set()
        names = [utils.remove_trailing_number(npc.name)
                 for npc in self.__context.npcs_in_conversation.get_all_characters()
                 if not npc.is_player_character]
        # the memory graph (src/remember/graph.py) links a name to one person, place or job;
        # made and seeded from game data on first use, the plain lookup meanwhile
        graph = None
        try:
            from src.remember.graph import open_graph
            g = open_graph(self.__conversation_db.db_path)
            graph = g if g is not None and g.seeded() else None
        except Exception as graph_error:
            logger.debug(f"memory graph not used: {graph_error}")
        return recollection_note(self.__conversation_db, self.__context.world_id, names, player_name,
                                 player_text, exclude_conversation=self.__conversation_id,
                                 already=self.__recalled, known_names=self.__known_names, graph=graph)

    def __graph_memories(self, player_text: str, player_name: str) -> str:
        from src.remember.graph_writer import graph_mode
        if graph_mode(self.__context.config) != "use" or not self.__conversation_db:
            return ""
        from src.remember.graph import open_graph
        from src.remember.graph_reader import memory_note
        g = open_graph(self.__conversation_db.db_path)
        if g is None or not g.seeded():
            return ""
        names = [utils.remove_trailing_number(npc.name)
                 for npc in self.__context.npcs_in_conversation.get_all_characters()
                 if not npc.is_player_character]
        return memory_note(g, self.__context.world_id, names, player_name, player_text,
                           self.__context.location, self.__context.game_days, already=self.__graph_noted)

    @property
    def has_already_ended(self) -> bool:
        return self.__has_already_ended
    
    @property
    def context(self) -> Context:
        return self.__context
    
    @property
    def output_manager(self) -> ChatManager:
        return self.__output_manager
    
    @property
    def transcribed_text(self) -> str | None:
        return self.__transcribed_text
    
    @property
    def stt(self) -> Transcriber | None:
        return self.__stt
    
    @property
    def waiting_for_game_context(self) -> bool:
        return self.__waiting_for_game_context

    @property
    def listening_attempt(self) -> int:
        return self.__listening_attempt

    @waiting_for_game_context.setter
    def waiting_for_game_context(self, value: bool):
        self.__waiting_for_game_context = value
    
    def __persist_new_messages(self):
        """Persist any new talk messages to the conversation DB for crash recovery.

        Assistant replies are streamed: sentences are appended to the last
        AssistantMessage as the game retrieves them, so a reply may be empty or
        partial when a persist runs mid-generation. To avoid losing spoken lines
        (game quit mid-sentence, radiant timer firing during generation):
        - a trailing empty assistant message is left unsaved for the next persist
        - the most recently saved assistant row is updated if its content grew
        """
        if not self.__conversation_db or not self.__conversation_id:
            return
        try:
            talk_messages = self.__messages.get_talk_only(include_system_generated_messages=True)
            if self.__db_saved_msg_count > len(talk_messages):
                # Thread was reloaded/shrunk; realign to avoid skipping future messages
                logger.warning(f"Persisted message count ({self.__db_saved_msg_count}) exceeds thread size ({len(talk_messages)}), realigning")
                self.__db_saved_msg_count = len(talk_messages)
                self.__db_last_assistant = None

            world_id = self.__context.world_id
            npcs = [c for c in self.__context.npcs_in_conversation.get_all_characters() if not c.is_player_character]
            if not npcs:
                return
            is_multi_npc = len(npcs) > 1

            # Refresh the last saved assistant reply if more sentences arrived since
            if self.__db_last_assistant:
                idx, row_id, saved_content = self.__db_last_assistant
                if idx < len(talk_messages) and isinstance(talk_messages[idx], AssistantMessage):
                    content = talk_messages[idx].get_formatted_content()
                    if content and content != saved_content:
                        self.__conversation_db.update_message_content(row_id, content)
                        self.__db_last_assistant = (idx, row_id, content)
                else:
                    self.__db_last_assistant = None

            for idx in range(self.__db_saved_msg_count, len(talk_messages)):
                msg = talk_messages[idx]
                if isinstance(msg, UserMessage):
                    role = "user"
                    content = msg.text
                elif isinstance(msg, AssistantMessage):
                    role = "assistant"
                    content = msg.get_formatted_content()
                else:
                    self.__db_saved_msg_count = idx + 1
                    continue
                is_sys = msg.is_system_generated_message

                if not content or not content.strip():
                    if role == "assistant" and idx == len(talk_messages) - 1:
                        # Reply still being generated — retry on the next persist
                        break
                    self.__db_saved_msg_count = idx + 1
                    continue

                if role == "assistant" and is_multi_npc:
                    # Multi-NPC assistant messages contain all speakers' lines with
                    # "Name:" prefixes. Save once under the first NPC to avoid duplication.
                    npc = npcs[0]
                    base_name = utils.remove_trailing_number(npc.name)
                    row_id = self.__conversation_db.save_message(
                        self.__conversation_id, world_id, base_name, npc.ref_id,
                        role, content, is_system_generated=is_sys
                    )
                    self.__db_last_assistant = (idx, row_id, content)
                else:
                    for npc in npcs:
                        base_name = utils.remove_trailing_number(npc.name)
                        row_id = self.__conversation_db.save_message(
                            self.__conversation_id, world_id, base_name, npc.ref_id,
                            role, content, is_system_generated=is_sys
                        )
                        if role == "assistant":
                            self.__db_last_assistant = (idx, row_id, content)
                self.__db_saved_msg_count = idx + 1
        except Exception as e:
            logger.warning(f"Failed to persist messages to DB: {e}")

    def __shift_join_points(self, dropped: int) -> None:
        if dropped <= 0 or not self.__joined_at:
            return
        for name, at in list(self.__joined_at.items()):
            self.__joined_at[name] = max(0, at - dropped)
        logger.log(23, f"Thread trimmed by {dropped} message(s): late joiners' memory points moved back with it")

    @property
    def conversation_id(self) -> str | None:
        """This conversation's row in the conversation DB (None without a DB)."""
        return self.__conversation_id

    def joined_at(self) -> dict[str, int]:
        """Name -> the count of spoken messages when they joined (absent = there from the start)."""
        return dict(self.__joined_at)

    @utils.time_it
    def add_or_update_character(self, new_character: list[Character]):
        """Adds or updates a character in the conversation.

        Args:
            new_character (Character): the character to add or update
        """
        before = {c.name for c in self.__context.npcs_in_conversation.get_all_characters()}
        characters_removed_by_update = self.__context.add_or_update_characters(new_character)
        if before:
            spoken_so_far = len(self.__messages.get_talk_only()) if self.__messages else 0
            for c in new_character:
                if c.name not in before and not c.is_player_character and c.name not in self.__joined_at:
                    self.__joined_at[c.name] = spoken_so_far
                    if spoken_so_far:
                        logger.log(23, f"{c.name} joined the conversation at message {spoken_so_far}: their memory starts there")
        if len(characters_removed_by_update) > 0:
            all_characters = self.__context.npcs_in_conversation.get_all_characters()
            all_characters.extend(characters_removed_by_update)
            # Run save in background to avoid blocking the game with LLM summary calls
            import threading
            from copy import deepcopy
            # only those LEAVING: the ones staying get theirs when the conversation ends,
            # over the whole of it. Summarising everyone here gave the stayers the same events twice
            # or three times (once for every departure).
            save_chars = list(characters_removed_by_update)
            save_messages = deepcopy(self.__messages)  # deep copy to avoid race with main thread
            save_world_id = self.__context.world_id
            save_rememberer = self.__rememberer
            save_joined = dict(self.__joined_at)
            # the day they left: without it a summary is kept whatever save is loaded later
            save_day = self.__context.game_days if self.__context.game_days > 1 else None
            def _bg_save():
                try:
                    characters_object = Characters()
                    for npc in save_chars:
                        characters_object.add_or_update_character(npc)
                    save_rememberer.save_conversation_state(save_messages, characters_object, save_world_id, True, None,
                                                            save_day, joined_at=save_joined)
                except Exception as e:
                    logger.error(f"Background conversation save failed: {e}")
            threading.Thread(target=_bg_save, daemon=True, name="conv_save_bg").start()
        
        # Set LLM debug log path to the character's conversation folder
        self.__update_llm_debug_path()
    
    _player_joined_pending: bool = False

    def consume_player_joined(self) -> bool:
        """True once, after the player spoke into a radiant and was admitted."""
        if self._player_joined_pending:
            self._player_joined_pending = False
            return True
        return False

    def handle_radiant_player_speech(self, transcription: str):
        """Called when the player speaks during a radiant conversation.

        Adds the cached player Character to the conversation, regenerates the
        system prompt with full player context (trust, equipment, description),
        injects the player's text into the message thread, and restarts NPC
        generation so the NPCs can respond properly.

        No-op if there is no cached player character.
        """
        # a goodbye to people chatting is not joining them: "See you later!" to two NPCs put the
        # player INTO their conversation, they answered "Take care!", then carried on at the
        # player until a second "Bye".
        if self.__has_conversation_ended(transcription):
            logger.info(f"Player said goodbye to a radiant conversation ('{transcription.strip()}') - not joining it")
            return
        player = self.__context.cached_player_character
        if not player:
            # Said out loud because a silent return here discarded the player's
            # speech with no trace, and made joining a radiant conversation look
            # like the microphone had simply not heard anything.
            logger.warning(
                "Heard the player during a radiant conversation but no player "
                "character is known yet, so it cannot be joined. Have one normal "
                "conversation first.")
            return

        # The WHOLE roster, not just the player: add_or_update_characters treats
        # its list as everyone present and removes the rest. Handing it the
        # player alone dropped both NPCs, rebuilt the prompt for a nameless
        # single NPC, produced no reply, and cost a 30 s sentence timeout
        # before the next poll put them back.
        roster = list(self.__context.npcs_in_conversation.get_all_characters())
        if player not in roster:
            roster.append(player)
        self.add_or_update_character(roster)
        self.__update_conversation_type()
        # Tell the game on the next reply: Papyrus keeps its own participant
        # list, and a radiant it thinks is player-less is ended on the next
        # location change (e.g. a flight).
        self._player_joined_pending = True

        player_msg = UserMessage(self.__context.config, transcription.strip(), player.name, False)
        player_msg.is_multi_npc_message = True
        self.__messages.add_message(player_msg)
        self.__persist_new_messages()

        # Stop whatever is already being generated first. Starting generation is a
        # no-op while a generation thread is alive, so joining part way through an
        # NPC's turn added the player and their line and then produced no reply
        # that had seen either — the in-flight generation finishes against the
        # prompt from before they joined, and the NPCs carry on talking to each
        # other as though nothing was said.
        self.__stop_generation()
        self.__sentences.clear()
        self.__start_generating_npc_sentences()

    def __update_llm_debug_path(self):
        """Update LLM debug log path to current character's conversation folder."""
        npc = self.__context.npcs_in_conversation.last_added_character
        if npc and not npc.is_player_character:
            from src.conversation.conversation_log import conversation_log
            from pathlib import Path
            base_name = utils.remove_trailing_number(npc.name)
            folder_name = f'{base_name} - {npc.ref_id}'
            folder_path = Path(conversation_log.game_path) / self.__context.world_id / folder_name
            llm_debug.set_log_folder(folder_path)

    @utils.time_it
    def start_conversation(self) -> tuple[str, Sentence | None]:
        """Starts a new conversation.

        Returns:
            tuple[str, sentence | None]: Returns a tuple consisting of a reply type and an optional sentence
        """
        greeting: UserMessage | None = self.__conversation_type.get_user_message(self.__context, self.__messages)
        if greeting:
            greeting = self.update_game_events(greeting)
            self.__messages.add_message(greeting)
            self.__persist_new_messages()
            # If waiting for game context (two-way communication), delay LLM call
            if self.__waiting_for_game_context:
                logger.info("Delaying LLM call - waiting for game context from Papyrus/simulator")
                return comm_consts.KEY_REPLYTYPE_NPCTALK, None
            self.__start_generating_npc_sentences()
            return comm_consts.KEY_REPLYTYPE_NPCTALK, None
        else:
            return comm_consts.KEY_REPLYTYPE_PLAYERTALK, None
    
    def start_generation_after_context(self):
        """Start LLM generation after game context has been received.
        
        Called when two-way communication completes and game context is available.
        """
        if self.__waiting_for_game_context:
            logger.info("Game context received - starting LLM generation now")
            self.__waiting_for_game_context = False
            # Update the prompt with new game context
            self.__update_conversation_type()
            self.__start_generating_npc_sentences()
            return True
        return False

    @utils.time_it
    def continue_conversation(self) -> tuple[str, Sentence | None]:
        """Main workhorse of the conversation. Decides what happens next based on the state of the conversation

        Returns:
            tuple[str, sentence | None]: Returns a tuple consisting of a reply type and an optional sentence
        """
        if self.__llm_client.is_too_long(self.__messages, self.TOKEN_LIMIT_PERCENT):
            # Check if conversation too long and if yes initiate intermittent reload
            self.__initiate_reload_conversation()

        # interrupt response if player has spoken
        # Also acts on a sentence that has already finished. has_player_spoken
        # only reports speech in progress, so a sentence spoken while a reply was
        # being generated — with no voiceline playing, and so nothing watching —
        # was transcribed and then left unread.
        # Not once the conversation has ended: its farewell is still to be delivered, and nothing said
        # after the goodbye is read any more - acted on, it dropped the farewell and its end action, and
        # the request went round for ever with a sentence nobody would take.
        if self.__stt and not self.__has_already_ended and (self.__stt.has_player_spoken or self.__stt.has_pending_transcription) and not self._hearing_out_opener():
            if isinstance(self.__conversation_type, radiant):
                # Joining, not interrupting: a radiant conversation has no turn to
                # hand back to the player, so stopping generation would just leave
                # two NPCs waiting for someone who is not in the conversation.
                # Checked here as well as during playback because the loop that
                # watches for the player only runs while a voiceline is playing —
                # speak while the reply is still being generated, or in the gap
                # between lines, and nothing was looking.
                transcription = self.__stt.get_latest_transcription(silence_timeout=3)
                self.__stt.stop_listening()
                if transcription and transcription.strip():
                    self.handle_radiant_player_speech(transcription)
            else:
                self.__stop_generation()
                self.__sentences.clear()
                self.__is_player_interrupting = True
                return comm_consts.KEY_REQUESTTYPE_TTS, None
        
        # restart mic listening as soon as NPC's first sentence is processed
        if self.__mic_input and self.__allow_interruption and not self.__mic_ptt and self.__allow_mic_input:
            if self.__stt.is_listening:
                # the mic was kept open through the player's turn: only the names may have changed
                self.__stt.set_prompt(self.__get_mic_prompt())
            else:
                # Wait for current NPC audio to finish playing to avoid mic picking up speaker audio
                time_elapsed = time.time() - self.last_sentence_start_time
                remaining_audio_time = self.last_sentence_audio_length - time_elapsed
                if remaining_audio_time > 0:
                    logger.debug(f'[Interruption Mode] Waiting {round(remaining_audio_time, 1)} seconds for NPC audio to finish before starting interruption listening')
                    time.sleep(remaining_audio_time)

                mic_prompt = self.__get_mic_prompt()
                self.__cue_microphone()
                self.__stt.start_listening(mic_prompt)
        
        #Grab the next sentence from the queue
        next_sentence: Sentence | None = self.retrieve_sentence_from_queue()
        
        # If conversation has ended and no more sentences, return end conversation
        if self.has_already_ended and not next_sentence:
            return comm_consts.KEY_REPLYTYPE_ENDCONVERSATION, None
        
        # Check if this is an action-only sentence (no text, but has actions)
        if next_sentence and len(next_sentence.text.strip()) == 0 and len(next_sentence.actions) > 0:
            if FunctionManager.any_action_requires_response(next_sentence.actions):
                self.__awaiting_action_result = True
                self.__awaiting_action_since = time.time()
            return comm_consts.KEY_REPLYTYPE_NPCACTION, next_sentence
        elif next_sentence and len(next_sentence.text) > 0:
            # Stop mic if it's listening (player's turn ended, NPC is talking now)
            if self.__stt and self.__stt.is_listening and not self.__allow_interruption:
                self.__stt.stop_listening()
            if {'identifier': comm_consts.ACTION_REMOVECHARACTER} in next_sentence.actions:
                self.__context.remove_character(next_sentence.speaker)
            # Remembered so the turn hand-back can ask whether this line was
            # spoken TO another NPC.
            speaker = (getattr(next_sentence.speaker, "prompt_name", None)
                       or getattr(next_sentence.speaker, "name", None))
            if speaker and not getattr(next_sentence.speaker, "is_player_character", False):
                self.__last_npc_line = (speaker, next_sentence.text)
            # Before sending next voiceline, give the player the chance to interrupt
            while time.time() - self.last_sentence_start_time < self.last_sentence_audio_length:
                if self.__stt and not self.__has_already_ended and (self.__stt.has_player_spoken or self.__stt.has_pending_transcription) and not self._hearing_out_opener():
                    if isinstance(self.__conversation_type, radiant):
                        transcription = self.__stt.get_latest_transcription(silence_timeout=3)
                        self.__stt.stop_listening()
                        if transcription and transcription.strip():
                            self.handle_radiant_player_speech(transcription)
                        break
                    else:
                        self.__stop_generation()
                        self.__sentences.clear()
                        self.__is_player_interrupting = True
                        # The player took the floor - the NPC-to-NPC run is
                        # over, or a later legitimate address is refused.
                        self.__npc_turns_taken = 0
                        return comm_consts.KEY_REQUESTTYPE_TTS, None
                time.sleep(0.01)
            self.last_sentence_audio_length = next_sentence.voice_line_duration + self.__context.config.wait_time_buffer
            self.last_sentence_start_time = time.time()
            if self.__stt:
                # the mic stays open for interruptions while this line plays: tell it the line's sound is coming
                self.__stt.npc_line_playing_until(self.last_sentence_start_time + self.last_sentence_audio_length,
                                                  next_sentence.text)
            return comm_consts.KEY_REPLYTYPE_NPCTALK, next_sentence
        else:
            self.__persist_new_messages()  # NPC response complete — persist to DB
            if self.__pending_prompt_regen:
                # Apply the actor/context change that arrived mid-reply, now that the
                # reply has fully played out. Radiant regen auto-starts the next turn,
                # so hand control back to the game and let the next poll proceed.
                self.__pending_prompt_regen = False
                logger.info("Applying deferred prompt regeneration")
                self.__update_conversation_type()
                return comm_consts.KEY_REPLYTYPE_NPCTALK, None
            # Check if end conversation was requested via tool call
            if self.__output_manager.end_conversation_requested:
                self.__output_manager.clear_end_conversation_requested()
                self.initiate_end_sequence()
                return comm_consts.KEY_REPLYTYPE_NPCTALK, None
            #Ask the conversation type here, if we should end the conversation
            if self.__conversation_type.should_end(self.__context, self.__messages):
                self.initiate_end_sequence()
                return comm_consts.KEY_REPLYTYPE_NPCTALK, None
            else:
                #If not ended, ask the conversation type for an automatic user message. If there is None, signal the game that the player must provide it 
                new_user_message = self.__conversation_type.get_user_message(self.__context, self.__messages)
                if new_user_message:
                    self.__messages.add_message(new_user_message)
                    self.__persist_new_messages()  # Radiant auto-message — persist to DB
                    self.__start_generating_npc_sentences()
                    return comm_consts.KEY_REPLYTYPE_NPCTALK, None
                elif self.__npc_should_answer_npc():
                    # The last line was spoken TO another NPC, so let them
                    # answer instead of stalling until the player prompts it.
                    # Capped, and only for a direct address - see
                    # src/conversation/npc_address.py.
                    self.__npc_turns_taken += 1
                    follow_up = UserMessage(
                        self.__context.config,
                        follow_up_prompt(self.__npc_addressed), "", True)
                    follow_up.is_multi_npc_message = False
                    self.__messages.add_message(follow_up)
                    self.__persist_new_messages()
                    self.__start_generating_npc_sentences()
                    return comm_consts.KEY_REPLYTYPE_NPCTALK, None
                else:
                    # A "look at this" whose first reply went out blind: in the
                    # voice flow the game's input request is answered with the
                    # first NPC line, so the capture request can only ride on
                    # the NEXT reply and the file lands seconds after the model
                    # has already spoken.
                    # The capture is here now and nobody is talking: take the
                    # look before handing the floor back.
                    if self.__vision_followup_due() or self.__wait_for_pending_capture():
                        self.__start_vision_followup()
                        return comm_consts.KEY_REPLYTYPE_NPCTALK, None
                    # Back to the player: reset the run of NPC-to-NPC turns.
                    self.__npc_turns_taken = 0
                    self.__npc_addressed = None
                    # Wait for the last NPC sentence to finish playing before allowing player input
                    if not self.__allow_interruption:
                        remaining = self.last_sentence_audio_length - (time.time() - self.last_sentence_start_time)
                        if remaining > 0:
                            logger.debug(f'Waiting {round(remaining, 1)}s for NPC audio before mic')
                            time.sleep(remaining)
                    return comm_consts.KEY_REPLYTYPE_PLAYERTALK, None

    VISION_FOLLOWUP_TEXT = ("[The image the player asked you to look at is attached now. Say what you"
                            " actually see, in character, as a natural continuation of what you"
                            " just said. Do not narrate.]")

    def __vision_followup_due(self) -> bool:
        client = self.__llm_client
        try:
            return bool(client and self.__context.config.vision_enabled
                        and client.vision_wanted and client.vision_capture_ready())
        except AttributeError:
            return False

    # The game writes its capture a few seconds after the look is asked for; short replies can
    # finish before it lands, and the floor then went back to the player with the look unanswered.
    VISION_CAPTURE_WAIT_SECONDS = 8.0

    def __wait_for_pending_capture(self) -> bool:
        """A look is still pending and its capture is not on disk yet: wait for it, briefly."""
        client = self.__llm_client
        try:
            if not (client and self.__context.config.vision_enabled and client.vision_wanted):
                return False
        except AttributeError:
            return False
        deadline = time.monotonic() + self.VISION_CAPTURE_WAIT_SECONDS
        while time.monotonic() < deadline:
            if self.__vision_followup_due():
                return True
            time.sleep(0.25)
        return False

    def __start_vision_followup(self) -> None:
        """The image attaches to the last user message, so the nudge is a
        user turn (as the silence nudge is); the follow-up note on the system
        message tells the model the look has happened."""
        player = self.__context.npcs_in_conversation.get_player_character()
        logger.log(23, "Vision follow-up: the capture has landed, taking the look now")
        nudge = UserMessage(self.__context.config, self.VISION_FOLLOWUP_TEXT,
                            player.name if player else "", True)
        nudge.is_multi_npc_message = self.__context.npcs_in_conversation.contains_multiple_npcs()
        self.__messages.add_message(nudge)
        self.__persist_new_messages()
        self.__start_generating_npc_sentences()

    @utils.time_it
    def process_player_input(self, player_text: str, before_events=None) -> tuple[str, bool, Sentence|None]:
        """Submit the input of the player to the conversation

        Args:
            player_text (str): The input text / voice transcribe of what the player character is supposed to say. Can be empty if mic input has not yet been parsed

        Returns:
            tuple[str, bool]: Returns a tuple consisting of updated player text (if using mic input) and whether or not in-game events need to be refreshed (depending on how much time has passed)
        """
        player_character = self.__context.npcs_in_conversation.get_player_character()
        if not player_character:
            return '', False, None # If there is no player in the conversation, exit here
        if not any(not c.is_player_character for c in self.__context.npcs_in_conversation.get_all_characters()):
            # nobody left to answer: no generation thread to wait on, the conversation ends
            logger.info("Player input with no NPC left in the conversation - ending it")
            self.initiate_end_sequence()
            return '', False, None

        events_need_updating: bool = False
        is_silence_timeout: bool = False
        player_voiceline = None
        if getattr(self, "opening_line", None) and not player_text:
            # (open mic) the player spoke to them with no conversation running, and that started this one: what
            # they said is their first line, not asked for again
            player_text, self.opening_line = self.opening_line, None
            logger.info(f"Open mic: the words that started this conversation are the player's first line: '{player_text}'")
        if self.__turn_now_reply is not None:
            # the floor is back with the player and no line of that turn's reply reached the game: they spoke
            # over it while it was being written
            self.__turn_now_outcome[self.__turn_now_reply] = "lost"
            self.__turn_now_reply = None

        with self.__generation_start_lock: #This lock makes sure no new generation by the LLM is started while we clear this
            # For mic input with empty text (entering STT mode), don't kill NPC generation yet.
            # The player hasn't spoken — wait for actual speech before interrupting the NPC.
            is_entering_stt = self.__mic_input and len(player_text) == 0

            if not is_entering_stt:
                self.__stop_generation() # Stop generation of additional sentences right now
                self.__sentences.clear() # Clear any remaining sentences from the list
                if self.__pending_prompt_regen:
                    # Player interrupted; the in-flight reply is dead anyway, so apply
                    # the actor/context change before generating the answer
                    self.__pending_prompt_regen = False
                    logger.info("Applying deferred prompt regeneration on player input")
                    self.__update_conversation_type()

            # If the player's input does not already exist, parse mic input if mic is enabled
            if is_entering_stt:
                player_text = None
                
                if not self.__allow_mic_input:
                    return '', False, None
                
                listen_mode_active = self.__output_manager.listen_requested
                if listen_mode_active:
                    self.__output_manager.clear_listen_requested()
                
                if not self.__stt.is_listening:
                    # Wait for NPC's audio to finish to avoid mic picking up speaker
                    remaining = self.last_sentence_audio_length - (time.time() - self.last_sentence_start_time)
                    if remaining > 0:
                        logger.debug(f'Waiting {round(remaining, 1)}s for NPC audio before mic')
                        time.sleep(remaining)
                    self.__cue_microphone()
                    self.__stt.start_listening(self.__get_mic_prompt())
                else:
                    self.__stt.set_prompt(self.__get_mic_prompt())
                
                # Use timeout if enabled, max count not reached, and Listen mode not active
                # A reaction to an add-on activity is a response to something that happened in the
                # world, not the player idling, so it must not be gated by the
                # consecutive-silence cap - during one the player says nothing for
                # minutes and the cap would silence the NPC after five lines.
                use_silence_timeout = (self.__silence_auto_response_enabled and
                                       (self.__silence_auto_response_count < self.__silence_auto_response_max_count
                                        or addons.activity_running()) and
                                       not listen_mode_active)
                # Re-rolled every cycle: a constant wait made the unprompted lines
                # arrive like clockwork.
                # A group does not fall silent and stare at the player after
                # every line (four characters waited the full timeout after
                # each fragment of one NPC's story). The full
                # wait is for a question put to the PLAYER; anything else gets
                # a short beat and the characters carry on among themselves.
                # The player can still cut in: the STT wait never times out
                # once speech has been detected.
                # The beat is for a running add-on activity only. Used after
                # every statement it chained fourteen unprompted lines in six
                # minutes and made the silence setting meaningless.
                base_timeout = self.__silence_auto_response_timeout
                self.__group_beat_now = False
                if (use_silence_timeout and not addons.activity_running()
                        and self.__group_chain < GROUP_CHAIN_MAX
                        and time.time() >= self.__no_group_beat_until
                        and not self.__last_line_asked_the_player()
                        and not self._reply_in_flight()):
                    base_timeout = GROUP_BEAT_SECONDS
                    self.__group_beat_now = True
                if use_silence_timeout and addons.activity_running() and addons.pending_reaction():
                    # The beat only carries a reaction that is already waiting
                    # (the activity moved on, or went on long enough).
                    # As the timeout for the whole activity it was a line every
                    # few seconds of silence, far too much; with nothing pending the ordinary silence
                    # timeout applies, and the NPC answers when spoken to.
                    base_timeout = self.__silence_beat_timeout
                silence_timeout = jittered_silence_timeout(
                    base_timeout,
                    self.__silence_auto_response_jitter) if use_silence_timeout else 0
                if self.__group_beat_now:
                    # the jitter's 5 s floor would undo the short beat
                    silence_timeout = GROUP_BEAT_SECONDS
                
                input_wait_start_time = time.time()
                while not player_text:
                    if self.__npc_turn_now is not None and not (self.__stt.has_player_spoken
                                                                or self.__stt.has_pending_transcription):
                        player_text = None          # asked for before the wait began: no wait at all
                    else:
                        player_text = self.__stt.get_latest_transcription(silence_timeout=silence_timeout)
                    if player_text is None and self.__npc_turn_now is not None:
                        # not a silence: an NPC speaks first (npc_turn_now), and the player's silence count
                        # is not touched
                        is_silence_timeout = True
                        player_text = ""
                        break

                    # Handle silence timeout (None returned)
                    if player_text is None:
                        if not self.__group_beat_now:
                            self.__silence_auto_response_count += 1
                        # Report what was actually waited, not what was asked for.
                        # None also comes back when listening is stopped from
                        # elsewhere, and printing the configured timeout then
                        # claims a silence that never happened — twice it sent an
                        # investigation looking for a player who had said nothing
                        # when the wait had in fact been cut short.
                        waited = time.time() - input_wait_start_time
                        how = "silent" if waited >= silence_timeout - 1 else "not heard from"
                        logger.log(23, f"Player {how} for {waited:.0f} seconds. Auto-response count: {self.__silence_auto_response_count}/{self.__silence_auto_response_max_count}")
                        is_silence_timeout = True
                        player_text = ""  # No actual player input

                        # If max count reached, log that auto-response is now disabled
                        if self.__silence_auto_response_count >= self.__silence_auto_response_max_count:
                            logger.log(23, f"Max consecutive silence count ({self.__silence_auto_response_max_count}) reached. Auto-response disabled until player speaks")
                        break
                    elif player_text:
                        # Player spoke -> reset the silence counter. A pending NPC turn is answered with the
                        # player's line instead: the arrival event goes with it.
                        self.__npc_turn_now = None
                        self.__silence_auto_response_count = 0
                        self.__group_chain = 0

                # The player's turn is over. In interruption mode the mic stays open through the reply: closed
                # and reopened here every turn, it lost the first word of anything said across the seam and
                # heard nothing while the model thought. Push-to-talk and non-interruption mode still close it.
                self.__stt.stop_listening(between_turns=self.__allow_interruption and not self.__mic_ptt)
                if self.__has_already_ended:
                    # ended while the mic was open (the game's end stops the mic, which reads as a
                    # silence): nothing is generated, voiced or written for a conversation that is over
                    logger.info("Conversation ended while waiting on the microphone - the input is dropped")
                    return '', False, None

                # NOW stop NPC generation — player has actually spoken (or silence timed out)
                logger.debug('Player STT complete, stopping NPC generation')
                self.__stop_generation()
                self.__sentences.clear()
                if self.__pending_prompt_regen:
                    # Same as the typed path above, which ran before transcription
                    # with empty text and so never fired for mic input: an NPC
                    # joined mid-reply, the rebuild was deferred, the player
                    # spoke, and the answer was generated on the first NPC's
                    # single-NPC prompt with the newcomer as the default
                    # speaker - the first NPC's lines in the newcomer's voice.
                    self.__pending_prompt_regen = False
                    logger.info("Applying deferred prompt regeneration on mic input")
                    self.__update_conversation_type()

                calls_someone_in = False
                if not is_silence_timeout and self.round_trip_wanted is not None:
                    try:
                        calls_someone_in = bool(self.round_trip_wanted(player_text))
                    except Exception as e:
                        logger.debug(f"Open mic: whether the line calls someone in could not be asked: {e}")
                if not is_silence_timeout and (calls_someone_in
                                               or time.time() - input_wait_start_time >= self.__events_refresh_time):
                    # If too much time has passed, in-game events need to be updated
                    events_need_updating = True
                    logger.debug('Updating game events...')
                    return player_text, events_need_updating, None

            if is_silence_timeout and self.radio_cue_wanted and self.radio_cue_wanted():
                # The switchboard is waiting for a name and heard nothing.
                # No nudge message: it is a user turn the model would answer
                # AS the operator, and each one was persisted to the thread
                # with no reply. The operator simply asks again, and clears
                # the line itself after a few quiet moments - so the
                # conversation's own silence cap must not trip first and
                # leave the microphone open on a dead channel.
                self.__silence_auto_response_count = 0
                if self.radio_dial_hook:
                    try:
                        directive = self.radio_dial_hook("")
                        if directive and directive.get("line"):
                            self.speak_switchboard_line(directive["line"],
                                                        hang_up=directive.get("hang_up", False))
                    except Exception as hook_error:
                        logger.warning(f"radio dial hook failed on silence: {hook_error}")
                return player_text, events_need_updating, player_voiceline
            self.__unprompted_turn = bool(is_silence_timeout)
            if is_silence_timeout:
                # Player was silent — add a subtle nudge so the NPC continues naturally.
                # Without a user message the LLM returns empty (nothing new to respond to).
                # If an add-on activity moved on, react to that instead of the generic nudge.
                turn_now_msg = self.__take_npc_turn_now()
                reaction_msg = "" if turn_now_msg else addons.take_reaction()
                if turn_now_msg:
                    silence_msg = turn_now_msg
                    self.__turn_now_reply = turn_now_msg
                    logger.log(23, f"NPC turn without waiting for the player: '{turn_now_msg}'")
                elif reaction_msg:
                    silence_msg = (f"[{reaction_msg} Say something brief, in character, about what is "
                                   f"happening right now. Do not narrate, just speak.]")
                    self.__silence_auto_response_count = 0   # reacting, not idling
                    logger.log(23, f"Add-on reaction: '{reaction_msg}'")
                elif self.__group_beat_now:
                    self.__group_chain += 1
                    # Not the singer on the microphone: their line would be
                    # refused by the game.
                    singing = self.__context.singing_names()
                    silence_msg = group_carry_on_message(
                        [c.name for c in self.__context.npcs_in_conversation.get_all_characters()
                         if not c.is_player_character and c.name not in singing],
                        self.__context.npcs_in_conversation.get_player_name(),
                        getattr(self, "_last_npc_speaker", ""))
                    logger.log(23, f"Group carry-on {self.__group_chain}/{GROUP_CHAIN_MAX}: another character picks up the thread")
                else:
                    silence_msg = name_the_player(
                        self.__silence_auto_response_message,
                        self.__context.npcs_in_conversation.get_player_name())
                    logger.log(23, f"Silence timeout: sending '{silence_msg}' to prompt NPC continuation")
                # Neither branch above is a real player turn, so a pending
                # "look at this" must not be spent on it - the idle prompt tells
                # the NPC not to describe what it sees, so the image would arrive
                # with an instruction to ignore it.
                self.__llm_client.skip_vision_for_next_call()
                new_message = UserMessage(self.__context.config, silence_msg, player_character.name, True)
                new_message.is_multi_npc_message = self.__context.npcs_in_conversation.contains_multiple_npcs()
                new_message = self.update_game_events(new_message)
                self.__messages.add_message(new_message)
                text = silence_msg
            else:
                # Anything that turns the player's words into an event for THIS
                # turn (a flight read-back, a page to read aloud) must run before
                # the events are attached below - added after, it went out one
                # turn late and "let's go" confirmed a place never read back.
                if before_events is not None:
                    try:
                        consumed = before_events(player_text)
                    except Exception as hook_error:
                        consumed = False
                        logger.error(f"before_events hook failed: {hook_error}")
                    if consumed:
                        # The hook answered this turn itself (the mission
                        # rundown's stall line): the words are not a message
                        # for the model and nothing is generated.
                        return player_text, False, None
                # The player talking about clothes gets what the game shows
                # each NPC wearing, beside their words (src/worn_context.clothes_note).
                try:
                    from src.worn_context import clothes_note
                    note = clothes_note(player_text, [
                        (npc.prompt_name, npc.get_custom_character_value(comm_consts.KEY_ACTOR_WORN))
                        for npc in self.__context.npcs_in_conversation.get_all_characters()
                        if not npc.is_player_character])
                    if note:
                        self.__turn_notes.append(note)
                except Exception as note_error:
                    logger.debug(f"clothes note skipped: {note_error}")
                # The player naming someone or something: each NPC here gets back
                # what THEY said and heard about it before (src/remember/recollect.py).
                # Without it, a companion given a name could guess wrongly about who
                # that was although they had done a whole mission with them -
                # memory consolidation had dropped the name.
                try:
                    note = self.__recollection(player_text, player_character.name)
                    if note:
                        self.__turn_notes.append(note)
                except Exception as recall_error:
                    logger.debug(f"recollection skipped: {recall_error}")
                # (v155) the chart's places, two at a time (the lookup takes two names per line), when the
                # companions have been asked to pick the destination
                extra, self.__recall_extra_terms = self.__recall_extra_terms, []
                for i in range(0, len(extra), 2):
                    try:
                        note = self.__recollection(" and ".join(extra[i:i + 2]), player_character.name)
                        if note:
                            self.__turn_notes.append(note)
                    except Exception as recall_error:
                        logger.debug(f"recollection on the chart skipped: {recall_error}")
                # What each NPC here remembers from the memory graph (src/remember/graph_reader.py),
                # with config.ini memory_graph = Write and use only.
                try:
                    note = self.__graph_memories(player_text, player_character.name)
                    if note:
                        self.__turn_notes.append(note)
                except Exception as graph_error:
                    logger.debug(f"memory graph note skipped: {graph_error}")
                # The farter easter egg (src/farter.py): now and then a fart, and a line about it.
                try:
                    from src.farter import roll
                    note = roll(self.__context.npcs_in_conversation.get_all_characters())
                    if note:
                        self.__turn_notes.append(note)
                except Exception as fart_error:
                    logger.debug(f"farter skipped: {fart_error}")
                # notes an add-on pack adds to this turn
                self.__turn_notes.extend(addons.turn_notes(
                    addons.plain_npcs(self.__context.npcs_in_conversation.get_all_characters())))
                new_message: UserMessage = UserMessage(self.__context.config, player_text, player_character.name, False)
                new_message.is_multi_npc_message = self.__context.npcs_in_conversation.contains_multiple_npcs()
                new_message = self.update_game_events(new_message)
                self.__messages.add_message(new_message)
                player_voiceline = self.__get_player_voiceline(player_character, player_text)
                text = new_message.text
                logger.log(23, f"Text passed to NPC: {text}")

                llm_debug.log_player_transcript(player_text, self.__stt.prompt if self.__stt else None)

        ejected_npc = self.__does_dismiss_npc_from_conversation(text) if not is_silence_timeout else None
        if ejected_npc:
            self.__prepare_eject_npc_from_conversation(ejected_npc)
        elif not is_silence_timeout and self.__has_conversation_ended(text):
            new_message.is_system_generated_message = True # Flag message containing goodbye as a system message to exclude from summary
            if self.radio_cue_wanted and self.radio_cue_wanted():
                # Hanging up while the switchboard is still asking for a
                # name: the machine clears the line in its own words. The
                # LLM goodbye ran with the relay wearing the operator
                # persona and improvised a farewell as the switchboard.
                from src.radio_operator import RadioOperator
                logger.info("Radio: hung up during the operator phase")
                if self.radio_hang_up_hook:
                    try:
                        self.radio_hang_up_hook()
                    except Exception as hook_error:
                        logger.warning(f"radio hang-up hook failed: {hook_error}")
                self.speak_switchboard_line(RadioOperator.CLEARING, hang_up=True)
            else:
                self.initiate_end_sequence()
        else:
            # Handset dialing: the first spoken line of a radio call names the
            # callee, and the persona must be swapped BEFORE generation starts.
            # The hook no-ops outside radio calls. Raw player_text, not the
            # message text - the latter can carry in-game event lines whose
            # words would false-match contact names.
            # Not gated on the silence timeout: skipping the hook left the
            # operator persona live and handed the turn to the LLM, which
            # then improvises AS the switchboard - the one thing it must
            # never do. Blank input makes the operator re-greet instead.
            if self.radio_dial_hook:
                try:
                    directive = self.radio_dial_hook(player_text)
                    if directive:
                        # The callee's identity changed AFTER update_context
                        # already regenerated the prompt this turn, so the
                        # system message still described whoever the channel
                        # defaulted to, and the callee denied being who they
                        # were ("you've got the wrong frequency"). Rebuild it
                        # now, before generation.
                        if directive.get("rebuild_prompt"):
                            logger.info("Radio dial: rebuilding prompt for the dialled contact")
                            self.__update_conversation_type()
                        if directive.get("line"):
                            self.speak_switchboard_line(directive["line"],
                                                        hang_up=directive.get("hang_up", False))
                            # The line is already synthesized by now, in the
                            # operator's voice, so the persona may safely
                            # change underneath it.
                            if directive.get("then"):
                                directive["then"]()
                            if directive.get("rebuild_after"):
                                logger.info("Radio dial: rebuilding prompt for the dialled contact")
                                self.__update_conversation_type()
                            if directive.get("generate_after"):
                                # "Connecting." then the contact answers, in
                                # that order, without the player having to
                                # prompt them. The queue keeps the order.
                                self.__start_generating_npc_sentences()
                                self.__persist_new_messages()
                                return player_text, events_need_updating, player_voiceline
                            # The operator answers INSTEAD of the LLM: it is
                            # a machine reading from a script, and letting a
                            # generation run alongside would have two voices
                            # replying to one hail.
                            self.__persist_new_messages()
                            return player_text, events_need_updating, player_voiceline
                        if directive.get("silent"):
                            # Nothing to say and nothing to generate: the
                            # channel is cleared. Without this the turn fell
                            # through and the model answered as the operator.
                            self.__persist_new_messages()
                            return player_text, events_need_updating, player_voiceline
                except Exception as e:
                    logger.warning(f"radio dial hook failed: {e}")
            # Vision only when asked for, in the player's own words. A silence
            # turn never triggers a look (it used to fire on every
            # quiet spell and cost a capture for nothing).
            if self.__llm_client and self.__context.config.vision_enabled:
                self.__pass_vision_resize()
                if self.__is_vision_request(text):
                    self.__llm_client.enable_vision_for_next_call()
            self.__start_generating_npc_sentences()
        self.__persist_new_messages()  # Persist after flags are set (goodbye, summary recall, etc.)

        return player_text, events_need_updating, player_voiceline

    def __get_mic_prompt(self) -> str:
        """The Whisper prompt: the names in the conversation, the place, and the vocabulary (see mic_prompt)."""
        config = self.__context.config
        prompt_names = self.__context.npcs_in_conversation.get_all_prompt_names(include_player=False)
        from src.http.communication_constants import communication_constants as _cc
        if self.radio_contact_names and self.__context.get_custom_context_value(
                _cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL):
            prompt_names = list(dict.fromkeys(self.radio_contact_names + prompt_names))
        vocab = self.__dynamic_vocab or config.stt_prompt
        fallout = "FALLOUT4" in str(getattr(getattr(config, "game", None), "base_game", ""))
        orders: tuple[str, ...] = ()
        if any(getattr(c, "game_name", "") == "My Pilot"
               for c in self.__context.npcs_in_conversation.get_all_characters()):
            from src.flight_command import STT_ORDER_WORDS
            orders = STT_ORDER_WORDS
        return mic_prompt(prompt_names, self.__context.location, vocab, fallout, self.WHISPER_PROMPT_MAX_CHARS,
                          orders=orders)

    def update_dynamic_vocab(self):
        """Update dynamic vocabulary in background thread.
        
        Extracts key terms from conversation context to improve Whisper recognition.
        Called after full LLM response is complete.
        """
        Thread(target=self.__extract_dynamic_vocab, daemon=True).start()
    
    def __extract_dynamic_vocab(self):
        """Use LLM to combine static vocab with conversation-specific terms."""
        try:
            # Get recent conversation for context
            recent_messages = self.__messages.get_last_n_messages(6)
            conversation_text = ""
            for msg in recent_messages:
                if isinstance(msg, SystemMessage):
                    continue
                content = msg.get_formatted_content() if isinstance(msg, AssistantMessage) else msg.text
                if content:
                    conversation_text += f"{content}\n"
            
            if not conversation_text.strip():
                return
            
            # Get static vocab from config
            static_vocab = self.__context.config.stt_prompt
            
            # Add NPC names and location
            npc_names = self.__context.npcs_in_conversation.get_all_prompt_names(include_player=False)
            context_terms = ", ".join(npc_names) + ", " + self.__context.location
            
            # Build prompt: combine existing vocab with conversation
            prompt = f"""
            Combine this vocabulary with terms from the conversation.
            Keep important existing terms, add new names/locations/items from conversation.
            Return ONLY comma-separated terms. Max 40 total.

            Current vocab: {context_terms}, {static_vocab}

            Conversation:
            {conversation_text}

            Combined vocab:"""
                                    
            # Use function_client (smaller/faster model) if available
            client = self.__llm_client.function_client or self.__llm_client
            vocab_message = UserMessage(self.__context.config, prompt, "system", True)
            response = client.request_call(vocab_message)
            
            if response:
                self.__dynamic_vocab = response.strip().replace("\n", ", ")
                logger.debug(f"LLM vocab: {self.__dynamic_vocab[:100]}...")
            
            llm_debug.log_dynamic_vocab(prompt, self.__dynamic_vocab if response else None)
            
        except Exception as e:
            logger.warning(f"Failed to generate dynamic vocab: {e}")
    
    @utils.time_it
    def __get_player_voiceline(self, player_character: Character | None, player_text: str) -> Sentence | None:
        """Synthesizes the player's input if player voice input is enabled, or else returns None
        """
        player_character_voiced_sentence: Sentence | None = None
        if self.__should_voice_player_input(player_character):
            player_character_voiced_sentence = self.__output_manager.generate_sentence(SentenceContent(player_character, player_text, SentenceTypeEnum.SPEECH, False))
            if player_character_voiced_sentence.error_message:
                player_message_content: SentenceContent = SentenceContent(player_character, player_text, SentenceTypeEnum.SPEECH, False)
                player_character_voiced_sentence = Sentence(player_message_content, "" , 2.0)

        return player_character_voiced_sentence

    @utils.time_it
    def update_context(self, location: str | None, time: int, custom_ingame_events: list[str] | None, weather: str | None, npcs_nearby: list[dict[str, Any]] | None, custom_context_values: dict[str, Any] | None, config_settings: dict[str, Any] | None, game_days: float | None = None, airborne: bool = False):
        """Updates the context with a new set of values

        Args:
            location (str): the location the characters are currently in
            time (int): the current ingame time
            custom_ingame_events (list[str]): a list of events that happend since the last update
            custom_context_values (dict[str, Any]): the current set of context values
            game_days (float): the full game timestamp (days.fraction)
        """
        logger.debug(f"conversation.update_context called, custom_context_values keys: {list(custom_context_values.keys()) if custom_context_values else []}")
        self.__context.update_context(location, time, custom_ingame_events, weather, npcs_nearby, custom_context_values, config_settings, game_days, airborne=airborne)
        logger.debug(f"After context.update_context: actors_changed={self.__context.have_actors_changed}, game_context_changed={self.__context.game_context_changed}")
        if self.__context.have_actors_changed or self.__context.game_context_changed:
            npc_count = sum(1 for c in self.__context.npcs_in_conversation.get_all_characters() if not c.is_player_character)
            if npc_count > 0:
                if self.__is_reply_in_flight():
                    # A bystander wandering into range must not abort the reply the
                    # NPC is mid-way through speaking — regenerate at the next turn
                    # boundary instead (continue_conversation drain / player input).
                    logger.info(f"Deferring prompt regeneration until current reply finishes (actors_changed={self.__context.have_actors_changed}, game_context_changed={self.__context.game_context_changed})")
                    self.__pending_prompt_regen = True
                else:
                    logger.info(f"Regenerating prompt (actors_changed={self.__context.have_actors_changed}, game_context_changed={self.__context.game_context_changed})")
                    self.__update_conversation_type()
            else:
                # The roster is filled before this runs, so no NPC here means everyone has
                # left (a companion sent on an errand drops out of the actor list). Without
                # an end, each player line and silence nudge sat the whole sentence-queue
                # deadline with nobody to answer it.
                logger.info("Every NPC has left the conversation - ending it")
                self.initiate_end_sequence()
            self.__context.have_actors_changed = False
            self.__context.game_context_changed = False

    def add_overheard(self, lines) -> None:
        """Overheard vanilla dialogue for this turn, folded into one event
        by the context (see Context.add_overheard). The game manager holds
        the Conversation, not the Context - calling this on the wrong one
        ended a conversation with an AttributeError."""
        self.__context.add_overheard(lines)

    def __last_line_asked_the_player(self) -> bool:
        """Whether the floor is the player's: the last NPC line put a question
        to them, or there is nobody else for the NPC to talk to.

        One-to-one, a pause after a statement is the player's to fill; a
        single character carrying on after a short beat is a monologue, not
        a conversation. The beat is for a GROUP.
        """
        try:
            from src.conversation.floor import is_direct_question_to_player
            npcs = self.__context.npcs_in_conversation
            others = [c.name for c in npcs.get_all_characters() if not c.is_player_character]
            if len(others) < 2:
                return True
            last = self.__messages.get_last_assistant_message()
            if last is None:
                return False
            return is_direct_question_to_player(last.text, others, npcs.get_player_name())
        except Exception as e:
            logger.debug(f"floor check failed, waiting the full timeout: {e}")
            return True

    def more_lines_follow(self) -> bool:
        """More lines of the reply now being spoken are still to come: still being made, or made and waiting."""
        return self.__sentences.is_more_to_come or self.__sentences.has_spoken_line_queued()

    def __is_reply_in_flight(self) -> bool:
        """True while an NPC reply is being generated or has unspoken sentences queued."""
        if self.__generation_thread and self.__generation_thread.is_alive():
            return True
        return self.__sentences.qsize() > 0 or self.__sentences.is_more_to_come

    @utils.time_it
    def __update_conversation_type(self):
        """This changes between pc_to_npc, multi_npc and radiant conversation_types based on the current state of the context
        """
        # If the conversation can proceed for the first time, it starts and we add the system_message with the prompt
        if not self.__has_already_ended:
            self.__stop_generation()
            self.__sentences.clear()
            
            if not self.__context.npcs_in_conversation.contains_player_character():
                # the same radiant chat carries on through a prompt rebuild: a new one rolled the passing
                # remark again and lost the turn count
                if not isinstance(self.__conversation_type, radiant):
                    self.__conversation_type = radiant(self.__context.config)
            elif self.__context.npcs_in_conversation.active_character_count() >= 3:
                self.__conversation_type = multi_npc(self.__context.config)
            else:
                self.__conversation_type = pc_to_npc(self.__context.config)

            logger.info(f"Generating new prompt with conversation_type={type(self.__conversation_type).__name__}")
            new_prompt = self.__conversation_type.generate_prompt(self.__context)
            # Game context sections are titled "=== SECTION ===" (see Context.get_game_context)
            has_game_context = "=== " in new_prompt
            logger.info(f"Generated prompt has game_context: {has_game_context}, prompt length: {len(new_prompt)}")
            
            if len(self.__messages) == 0:
                self.__messages: message_thread = message_thread(self.__context.config, new_prompt)
            else:
                self.__conversation_type.adjust_existing_message_thread(new_prompt, self.__messages)
                self.__reload_thread(new_prompt)

            # For radiant conversations, auto-inject a continue message and start generation
            # so the conversation doesn't stall waiting for player input that will never come
            if isinstance(self.__conversation_type, radiant):
                new_user_message = self.__conversation_type.get_user_message(self.__context, self.__messages)
                if not new_user_message:
                    # Force a continue prompt if get_user_message returns None due to even message count
                    new_user_message = UserMessage(self.__context.config, self.__context.config.radiant_continue_prompt, "", True)
                    new_user_message.is_multi_npc_message = False
                self.__messages.add_message(new_user_message)
                self.__persist_new_messages()
                self.__start_generating_npc_sentences()
                logger.info("Radiant: auto-started generation after prompt regeneration")
        else:
            logger.warning("__update_conversation_type skipped: conversation has already ended")

    @utils.time_it
    def update_game_events(self, message: UserMessage) -> UserMessage:
        """Add in-game events to player's response"""

        all_ingame_events = self.__context.get_context_ingame_events()
        # An interruption already did its job: the NPC's remaining lines were
        # dropped. Telling the model about it too made every talkative
        # companion complain about being cut off - the player's words are
        # the whole message.
        self.__is_player_interrupting = False
        
        # Filter and merge events before sending to LLM
        filtered_events = self.__filter_and_merge_events(all_ingame_events)
        
        # Not simply the newest N: a kill is worth mentioning minutes later
        # and was being pushed out by routine notices, so nobody ever
        # remarked on one. Notable events claim the budget first.
        from src.event_priority import select_events, worth_an_unprompted_line
        held_back: list[str] = []
        if getattr(self, "_Conversation__unprompted_turn", False):
            # Unasked, an NPC speaks for a reason or not at all. For that turn only: left set, it
            # filtered the results of the next action (a look, an item handed over) out of the reply
            self.__unprompted_turn = False
            held_back = [e for e in filtered_events if not worth_an_unprompted_line(e)]
            filtered_events = [e for e in filtered_events if worth_an_unprompted_line(e)]
        # By name. Every event line said "the player" and the model took it
        # for their name: "Nice shot, player".
        npcs = getattr(self.__context, "npcs_in_conversation", None)
        player_name = npcs.get_player_name() if npcs else None
        message.add_event([name_the_player(e, player_name)
                           for e in select_events(filtered_events,
                                                  self.__context.config.max_count_events)])
        turn_notes = getattr(self, "_Conversation__turn_notes", None)
        if turn_notes:
            message.add_event(list(turn_notes))
            turn_notes.clear()
        self.__context.clear_context_ingame_events()
        # what an unasked turn left out is the next turn's: thrown away, a landing made just before a companion
        # carried the talk on never reached anyone
        for event in held_back:
            self.__context.add_ingame_event(event)

        if message.count_ingame_events() > 0:            
            logger.log(28, f'In-game events since previous exchange:\n{message.get_ingame_events_text()}')

        return message
    
    def __filter_and_merge_events(self, events: list[str]) -> list[str]:
        """Filter out minor events and merge repeated events within time window
        
        Args:
            events: Raw list of in-game events (ordered chronologically)
            
        Returns:
            Filtered and merged list of events
        """
        if not events:
            return []

        # Events to always discard (substring match, case-insensitive)
        always_discard = [
            'picked up', 'dropped', 'equipped', 'unequipped',
            'overencumbered', 'irradiated', 'radiation exposure',
            'sneaking', 'interacting with',
            # sitting and standing are furniture churn: Bar Night seats a
            # whole audience and the sandbox re-rolls chairs; none of it is
            # worth telling the NPCs
            'stood up from', 'rested on', 'sat down on',
            'in power armor', 'searching for',
            'is crippled',
        ]

        # Events to always keep (substring match) — overrides always_discard
        always_keep = [
            'entered combat', 'has entered combat',
            'no longer in combat',
            'hit the player',
            'attacking', 'attacked',
            'died', 'killed',
            'quest',
        ]
        # someone in this conversation being hit
        context = getattr(self, "_Conversation__context", None)
        here = context.npcs_in_conversation.get_all_characters() if context is not None else []
        always_keep += [f'hit {c.name.lower()}' for c in here if not c.is_player_character and c.name]

        now = time.time()

        # Filter events
        filtered_events = []
        for event in events:
            if not event or not event.strip():
                continue
            event_lower = event.lower()

            # the game's own location events are not told: the context's settled place is
            # (src/location_settle.py). Both at once had NPCs think they were "teleporting".
            if event_lower.startswith('current location is now'):
                continue

            should_keep = any(kw in event_lower for kw in always_keep)
            should_discard = any(kw in event_lower for kw in always_discard)

            if should_keep or not should_discard:
                filtered_events.append(event)
        
        # Smart merging: merge consecutive identical events, keep separated ones
        # Events are chronological, so we process them in order
        merged_events = []
        i = 0
        while i < len(filtered_events):
            current_event = filtered_events[i]
            count = 1
            
            # Count consecutive identical events (within the time window)
            j = i + 1
            while j < len(filtered_events) and filtered_events[j] == current_event:
                count += 1
                j += 1
            
            # Add event (with count if repeated consecutively)
            if count > 1:
                merged_events.append(f"{current_event} (x{count})")
            else:
                merged_events.append(current_event)
            
            i = j  # Skip to next different event
        
        return merged_events

    @utils.time_it
    def resume_after_interrupting_action(self) -> bool:
        """Inject a synthetic user message once action results arrive so the LLM can continue
        
        Returns:
            bool: True if conversation was resumed, False if no action was awaiting or no events available
        """
        if not self.__awaiting_action_result:
            return False

        pending_events = self.__context.get_context_ingame_events()
        if not pending_events:
            if time.time() - self.__awaiting_action_since > 30:
                logger.warning("Awaiting action result timed out after 30s, resuming conversation")
                self.__awaiting_action_result = False
            return False

        # Add synthetic user message containing just the new in-game events
        player_character = self.__context.npcs_in_conversation.get_player_character()
        player_name = player_character.name if player_character else ""
        synthetic_message = UserMessage(self.__context.config, "", player_name, True)
        synthetic_message.is_multi_npc_message = self.__context.npcs_in_conversation.contains_multiple_npcs()
        synthetic_message = self.update_game_events(synthetic_message)
        self.__messages.add_message(synthetic_message)

        self.__sentences.clear()
        self.__awaiting_action_result = False
        # Do not allow the LLM to use tools a second time in a row (can cause an endless loop)
        self.__start_generating_npc_sentences(allow_tool_use=False)
        
        return True

    @utils.time_it
    def retrieve_sentence_from_queue(self) -> Sentence | None:
        """Retrieves the next sentence from the queue.
        If there is a sentence, adds the sentence to the last assistant_message of the message_thread.
        If the last message is not an assistant_message, a new one will be added.

        Returns:
            sentence | None: The next sentence from the queue or None if the queue is empty
        """
        next_sentence: Sentence | None = self.__sentences.get_next_sentence() #This is a blocking call. Execution will wait here until queue is filled again
        if not next_sentence:
            return None
        
        if not next_sentence.is_system_generated_sentence and not next_sentence.speaker.is_player_character:
            self._last_npc_speaker = next_sentence.speaker.name      # the group carry-on leaves them out
            if self.__turn_now_reply is not None:
                self.__turn_now_outcome[self.__turn_now_reply] = "heard"
                self.__turn_now_reply = None
            last_message = self.__messages.get_last_message()
            if not isinstance(last_message, AssistantMessage):
                last_message = AssistantMessage(self.__context.config)
                last_message.is_multi_npc_message = self.__context.npcs_in_conversation.contains_multiple_npcs()
                self.__messages.add_message(last_message)
            last_message.add_sentence(next_sentence)
        return next_sentence
   
    @utils.time_it
    def __generate_goodbye(self, npc, config) -> str:
        """Ask the model for a parting line that fits the conversation.

        The configured comma-list remains the fallback - a conversation must
        always be able to end, even with the model unreachable.
        """
        from src.goodbye import choose_goodbye, instruction_for, GOODBYE_TIMEOUT

        def generate() -> str:
            # The conversation's own system message, so the parting line is
            # in character; the last few turns, so it fits what was actually
            # being discussed.
            thread = message_thread(config, self.__messages.get_system_message())
            thread.add_non_system_messages(self.__messages.get_talk_only()[-6:])
            thread.add_message(UserMessage(config, instruction_for(npc.name), "", True))
            return self.__llm_client.request_call(thread, timeout=GOODBYE_TIMEOUT)

        goodbye = choose_goodbye(generate, config.goodbye_npc_response)
        logger.log(23, f"Goodbye for {npc.name}: {goodbye}")
        return goodbye

    def __npc_should_answer_npc(self) -> bool:
        """Whether the last NPC line was addressed to another NPC.

        Only in multi-NPC conversations: radiant already self-drives, and a
        one-NPC conversation has nobody to address. Capped so the pair
        cannot lock the player out of their own conversation.
        """
        try:
            if isinstance(self.__conversation_type, radiant):
                return False
            if self.__npc_turns_taken >= MAX_CONSECUTIVE_NPC_TURNS:
                return False
            npcs = self.__context.npcs_in_conversation
            if not npcs.contains_multiple_npcs():
                return False
            last = self.__last_npc_line
            if not last:
                return False
            # prompt_name, not name: the spoken text uses the name the model
            # was given, and for a generic NPC those differ.
            names = [getattr(c, "prompt_name", None) or c.name
                     for c in npcs.get_all_characters()
                     if not c.is_player_character]
            target = addressed_npc(last[1], last[0], names)
            self.__npc_addressed = target
            if target:
                logger.info(f"{last[0]} addressed {target} - letting them answer "
                            f"(turn {self.__npc_turns_taken + 1} of "
                            f"{MAX_CONSECUTIVE_NPC_TURNS})")
            return target is not None
        except Exception as e:
            logger.debug(f"NPC-to-NPC check failed, waiting for the player: {e}")
            return False

    def __cue_microphone(self) -> None:
        """Tell the player the microphone is open.

        Only on a radio call. Ordinary conversations already get the game's
        own cue; radio calls suppress it, on the reasoning that the
        switchboard's question said the same thing - which stops being true
        the moment a contact is connected, leaving the player in silence.
        A beep is that cue in the channel's own
        language.

        Never raises: a missing cue is a worse call, not a broken one.
        """
        try:
            if not self.__context.is_radio_call():
                return
            # Operator phase only. Once a contact has answered, the turn
            # cue is their voice; a tone after every line reads as a
            # malfunction, not a courtesy.
            if not (self.radio_cue_wanted and self.radio_cue_wanted()):
                return
            import os
            from src.dial_tone import ensure_beep
            cue = ensure_beep(os.path.join(
                self.__context.config.save_folder, "radio_beep.wav"))
            if cue:
                # Logged: without it there is no way to tell from a session
                # log whether the cue fired, only that the player did not
                # hear one.
                logger.info("Radio cue: beep (microphone open)")
                self.__game.play_audio_async(str(cue), volume=0.5)
            else:
                logger.warning("Radio cue: no beep file available")
        except Exception as e:
            logger.warning(f"Could not play the radio microphone cue: {e}")

    def __switchboard_speaker(self):
        """The actor a switchboard line must come out of - the relay.

        Not last_added_character: a radiant conversation starting as the
        handset opened made that a nearby companion, and the operator's line
        was synthesised in their voice. The relay keeps
        game_name "Mantella Radio" even after a contact is dialled, which is
        what makes it findable at all.
        """
        npcs = self.__context.npcs_in_conversation
        for character in npcs.get_all_characters():
            if getattr(character, "game_name", None) == "Mantella Radio":
                return character
        return npcs.last_added_character

    NPC_TURN_NOW_FRESH_SECONDS = 120.0

    def npc_turn_now(self, message: str) -> None:
        """An NPC speaks next without waiting for the player: a companion summoned over the radio walked up
        mid-conversation, and the greeting the game sent with them waited for the player's next line - a
        minute of standing there in silence. The mic wait in progress ends at once (a line the player is
        already saying still comes first); with an NPC reply under way, the turn follows it."""
        self.__npc_turn_now = (message, time.time())
        if self.__stt is not None:
            try:
                self.__stt.wake()
            except Exception as e:
                logger.warning(f"Mic wait not ended for an NPC turn: {e}")

    def __take_npc_turn_now(self) -> str:
        wanted, self.__npc_turn_now = self.__npc_turn_now, None
        if wanted is None:
            return ""
        if time.time() - wanted[1] > self.NPC_TURN_NOW_FRESH_SECONDS:
            self.__turn_now_outcome[wanted[0]] = "lost"
            return ""
        return wanted[0]

    def npc_turn_outcome(self, message: str) -> str:
        """What became of an npc_turn_now message: "heard" (a line of its reply went to the game), "lost" (the
        player spoke over it before any did, or it went stale), "" (still to come)."""
        return self.__turn_now_outcome.get(message, "")

    def group_beat_held(self) -> bool:
        """True while the carry-on is held after a take-off: the mic wait stays open, by design."""
        return time.time() < self.__no_group_beat_until

    def hold_group_beat(self, seconds: float) -> None:
        """(v155) No companion carry-on line for this long: the player speaks next, or nobody does."""
        self.__no_group_beat_until = max(self.__no_group_beat_until, time.time() + seconds)

    def recall_also(self, terms: list[str]) -> None:
        """(v155) Names each NPC here recollects on this player turn besides the line's own."""
        self.__recall_extra_terms = [str(t) for t in terms if t][:6]

    def _reply_in_flight(self) -> bool:
        """The game can ask for the player's turn while an NPC's line is still being voiced; the
        0.5 s beat ran out over it, the carry-on stopped the reply and the line was dropped - the
        NPC answered themselves instead. No beat while a reply is still coming."""
        try:
            if self.__output_manager.is_generating:
                return True
            return self.__is_reply_in_flight()       # one answer for both callers
        except Exception:
            return False

    _opener_until: float = 0.0

    def _hearing_out_opener(self) -> bool:
        """True while a just-connected caller's opening lines are still to be played."""
        if time.time() >= self._opener_until:
            return False
        if not self.__sentences.is_more_to_come and self.__sentences.qsize() == 0:
            self._opener_until = 0.0          # the opening is over: the player's turn
            return False
        return True

    def connect_dialled_contact(self) -> None:
        """The ring was answered: the relay now wears the contact's persona
        (applied by the game manager), so the prompt is rebuilt for them and
        they speak first, the way picking up a handset works."""
        logger.info("Radio dial: contact answered - rebuilding prompt and generating")
        # the caller's opening is heard out: a "Hello?" over it cut the rest away every
        # time, while the model believed it had all been heard. What the player says
        # meanwhile is kept and answered after it.
        self._opener_until = time.time() + OPENER_PROTECT_SECONDS
        self.__update_conversation_type()
        self.__start_generating_npc_sentences()
        self.__persist_new_messages()

    def speak_switchboard_line(self, text: str, hang_up: bool = False):
        """Say one of the operator's fixed lines, optionally dropping the
        line afterwards. No LLM: the switchboard reads from a script, so it
        answers instantly and can never improvise."""
        npc = self.__switchboard_speaker()
        if not npc:
            return
        self.__stop_generation()
        self.__sentences.clear()
        sentence = self.__output_manager.generate_sentence(
            SentenceContent(npc, text, SentenceTypeEnum.SPEECH, True))
        if not sentence:
            return
        if hang_up:
            sentence.actions.append({'identifier': comm_consts.ACTION_ENDCONVERSATION})
            self.__has_already_ended = True
            if self.__stt:
                self.__stt.stop_listening()
                self.__allow_mic_input = False
        self.__sentences.put(sentence)

    @utils.time_it
    def initiate_end_sequence(self):
        """Replaces all remaining sentences with a "goodbye" sentence that also prompts the game to request a stop to the conversation using an action
        """
        if not self.__has_already_ended:
            # Claimed FIRST, before anything that can block. Generating the
            # goodbye is an LLM round trip followed by TTS, and stopping
            # generation waits up to twenty seconds on its own - with the
            # flag set after any of that, two threads arriving together both
            # got past the guard and both produced a goodbye and an
            # end-conversation action.
            self.__has_already_ended = True
            config = self.__context.config            
            self.__stop_generation()
            self.__sentences.clear()
            if self.__stt:
                self.__stt.stop_listening()
                self.__allow_mic_input = False
            # say goodbyes (pick random from comma-separated list)
            npc = self.__last_speaking_npc()
            if npc:
                goodbye_text = self.__generate_goodbye(npc, config)
                goodbye_sentence = self.__output_manager.generate_sentence(SentenceContent(npc, goodbye_text, SentenceTypeEnum.SPEECH, True))
                if goodbye_sentence:
                    goodbye_sentence.actions.append({'identifier': comm_consts.ACTION_ENDCONVERSATION})
                    self.__sentences.put(goodbye_sentence)

    def drop_lines_of(self, form_ids) -> int:
        """The lines not yet played of those with these form ids are dropped: the game took them out of the
        conversation. How many."""
        wanted = {str(r).upper().lstrip("0") for r in form_ids or [] if r}

        def gone(speaker) -> bool:
            return speaker is not None and str(getattr(speaker, "ref_id", "") or "").upper().lstrip("0") in wanted

        return self.__sentences.drop_spoken_by(gone) if wanted else 0

    def end_quietly(self) -> None:
        """Ends the conversation with no parting word: the player has walked off and nobody in it can hear them
        (a goodbye written and voiced then landed in a conversation the game had already closed). The game's
        next request finds it over and ends its side."""
        if self.__has_already_ended:
            return
        self.__has_already_ended = True
        self.__stop_generation()
        self.__sentences.clear()
        if self.__stt:
            self.__stt.stop_listening()
            self.__allow_mic_input = False

    def __last_speaking_npc(self):
        """Whoever should say the parting line.

        Not simply the last added character: after a radiant conversation the
        PLAYER is last added, and the goodbye was then synthesised in the
        player's own voice.
        """
        npcs = self.__context.npcs_in_conversation
        last = npcs.last_added_character
        if last is not None and not last.is_player_character:
            return last
        for character in reversed(list(npcs.get_all_characters())):
            if not character.is_player_character:
                return character
        return None
                    
    @utils.time_it
    def contains_character(self, ref_id: str) -> bool:
        for actor in self.__context.npcs_in_conversation.get_all_characters():
            if actor.ref_id == ref_id:
                return True
        return False
    
    @utils.time_it
    def get_character(self, ref_id: str) -> Character | None:
        for actor in self.__context.npcs_in_conversation.get_all_characters():
            if actor.ref_id == ref_id:
                return actor
        return None

    @utils.time_it
    def handle_summary_recall(self) -> Sentence | None:
        """Generate a first-person summary for the NPC to speak aloud.

        Stops current LLM generation, marks the triggering message as system-generated
        (excluded from summaries), retrieves past summaries from DB, and uses LLM to
        create a short first-person recap. The response IS added to the message thread
        (flagged system-generated so it stays out of future summaries) so the main LLM
        knows what was said and the reply is visible in the conversation DB.
        """
        self.__stop_generation()
        self.__sentences.clear()

        # Mark the triggering "summary"/"recap" message as system-generated
        # so it won't appear in conversation summaries
        last_msg = self.__messages.get_last_user_message()
        if last_msg:
            last_msg.is_system_generated_message = True
        # Also update the already-persisted DB record
        if self.__conversation_db and self.__conversation_id:
            self.__conversation_db.mark_last_user_message_system_generated(self.__conversation_id)

        npc = self.__context.npcs_in_conversation.last_added_character
        if not npc or npc.is_player_character:
            return None

        # Retrieve summaries from DB
        db = getattr(self.__game, 'conversation_db', None) if self.__game else None
        if not db:
            return None

        base_name = utils.remove_trailing_number(npc.name)
        summaries_list = db.get_all_summaries(self.__context.world_id, base_name, npc.ref_id)

        if not summaries_list:
            no_history = "I don't think we've spoken before."
            return self.__make_recall_sentence(npc, no_history)

        # Combine summaries and call LLM for a short first-person recap
        summaries_text = "\n".join(s["content"] for s in summaries_list)
        prompt_name = npc.prompt_name if npc.prompt_name else npc.name
        system_prompt = (
            f"You are {prompt_name} recalling memories from your personal diary. "
            f"Stay fully in character as {prompt_name} — use their voice, personality, and mannerisms. "
            f"Speak strictly in the first person ('I', 'me', 'my'). Never refer to yourself as {prompt_name} or describe yourself in the third person. "
            f"These are PAST memories — do not present them as your current situation or location. "
            f"Reminisce naturally about the key moments below in 2-3 short sentences. "
            f"Speak casually like you're sharing memories with a friend, not reading a report. "
            f"This will be spoken aloud — no lists, no narration, no stage directions."
        )

        recall_thread = message_thread(self.__context.config, system_prompt)
        recall_thread.add_message(UserMessage(self.__context.config, summaries_text))

        # Use configured model for recall, or fall back to main conversation model
        from src import model_table as _model_table
        recall_model, recall_params = _model_table.for_task("recall", self.__context.config.summary_recall_model or None)
        recall_api, recall_key = _model_table.api_for("recall")
        routed = {"api_override": recall_api, "key_file_override": recall_key} if recall_api else {}
        with _model_table.with_params(self.__llm_client, recall_params):
            recall_text = self.__llm_client.request_call(recall_thread, model_override=recall_model, **routed)
        if not recall_text:
            recall_text = "I know we've talked before, but I can't quite remember the details."

        logger.log(23, f"Summary recall for {prompt_name}: {recall_text}")
        return self.__make_recall_sentence(npc, recall_text)

    def __make_recall_sentence(self, npc: Character, text: str) -> Sentence | None:
        """Synthesize a recall reply and record it in the message thread + DB.

        The AssistantMessage is flagged system-generated so it is excluded from
        future memory summaries, but the main LLM still sees it on later turns
        (so follow-up questions about the recap have context)."""
        # Synthesised in pieces. Handed over whole, a recap of several past
        # conversations reached the voice as one request — 681 characters against
        # 30-80 for a normal line — and exceeded the read timeout every time, so
        # it was generated and then never spoken.
        pieces = split_for_speech(text)
        if not pieces:
            return None

        sentences = []
        for piece in pieces:
            spoken = self.__output_manager.generate_sentence(
                SentenceContent(npc, piece, SentenceTypeEnum.SPEECH, True)
            )
            if spoken:
                sentences.append(spoken)

        if not sentences:
            return None

        recall_message = AssistantMessage(self.__context.config, is_system_generated_message=True)
        recall_message.is_multi_npc_message = False
        for spoken in sentences:
            recall_message.add_sentence(spoken)
        self.__messages.add_message(recall_message)
        self.__persist_new_messages()

        # The first is spoken now; the rest follow through the normal queue.
        for spoken in sentences[1:]:
            self.__sentences.put(spoken)
        return sentences[0]

    @utils.time_it
    def end(self, end_timestamp: float | None = None, async_save: bool = False):
        """Ends a conversation

        Args:
            end_timestamp: Optional game timestamp (days passed as float) when conversation ends
            async_save: If True, run conversation save in a background thread (avoids blocking start_conversation)
        """
        with self.__end_lock:
            if self.__end_done:
                # a TTS failure ends the conversation, and the game's own end request follows: a
                # second end wrote a second summary for every NPC
                logger.info("Conversation already ended - this end is ignored")
                return
            self.__end_done = True
        self.__has_already_ended = True
        self.__stop_generation()
        self.__sentences.clear()
        self.__persist_new_messages()  # Final persist before ending
        if self.__conversation_db and self.__conversation_id:
            # Use actual game_days from context; fall back to end_timestamp if provided
            actual_game_days = end_timestamp
            if actual_game_days is None and self.__context.game_days > 1:
                actual_game_days = self.__context.game_days
            self.__conversation_db.end_conversation(self.__conversation_id, game_days=actual_game_days)
        if async_save:
            Thread(target=self.__save_conversation, args=(False, end_timestamp), daemon=True).start()
        else:
            self.__save_conversation(is_reload=False, end_timestamp=end_timestamp)
    
    def closing(self) -> None:
        """The end is under way: nothing more is read from the player or generated for them."""
        self.__has_already_ended = True

    def discard(self) -> None:
        """Closes a conversation that never began (nobody in it can talk): its row in the conversation
        DB is ended so it is not left open, and nothing is summarised."""
        with self.__end_lock:
            if self.__end_done:
                return
            self.__end_done = True
        self.__has_already_ended = True
        if self.__conversation_db and self.__conversation_id:
            try:
                self.__conversation_db.end_conversation(self.__conversation_id)
            except Exception as e:
                logger.warning(f"Could not close the conversation row: {e}")

    @utils.time_it
    def add_message_and_generate(self, message):
        """Add a message to the conversation and start NPC generation.
        Used for injecting context (e.g. active quest data) that triggers a new LLM response.
        """
        self.__stop_generation()
        self.__sentences.clear()
        self.__messages.add_message(message)
        self.__persist_new_messages()
        self.__start_generating_npc_sentences()

    def __start_generating_npc_sentences(self, allow_tool_use: bool = True):
        """Starts a background Thread to generate sentences into the SentenceQueue"""
        with self.__generation_start_lock:
            if not self.__generation_thread or not self.__generation_thread.is_alive():
                self.__sentences.is_more_to_come = True
                # Generate tools if advanced actions are enabled
                tools = None
                if self.context.config.actions_enabled and self.context.config.advanced_actions_enabled and allow_tool_use:
                    tools = FunctionManager.generate_context_aware_tools(self.__context, self.__game)
                # Capture current OpenTelemetry context for the new thread
                opentelemetry_context = OpenTelemetryContext.get_current()
                def thread_target():
                    set_parent_context(opentelemetry_context)
                    self.__output_manager.generate_response(self.__messages, self.__context.npcs_in_conversation, self.__sentences, self.context.config.actions, tools, self.__game)
                self.__generation_thread = Thread(target=thread_target)
                self.__generation_thread.start()

    @utils.time_it
    def __stop_generation(self):
        """Stops the current generation of sentences if there is one
        """
        self.__output_manager.stop_generation()
        deadline = time.time() + 20
        while self.__generation_thread and self.__generation_thread.is_alive():
            if time.time() > deadline:
                logger.warning("__stop_generation: generation thread still alive after 20s, giving up waiting")
                break
            time.sleep(0.1)
        self.__generation_thread = None

    @utils.time_it
    def __prepare_eject_npc_from_conversation(self, npc: Character):
        if not self.__has_already_ended:            
            self.__stop_generation()
            self.__sentences.clear()            
            # say goodbye (pick random from comma-separated list)
            goodbyes = [g.strip() for g in self.__context.config.goodbye_npc_response.split(",") if g.strip()]
            goodbye_text = random.choice(goodbyes) if goodbyes else self.__context.config.goodbye_npc_response
            goodbye_sentence = self.__output_manager.generate_sentence(SentenceContent(npc, goodbye_text, SentenceTypeEnum.SPEECH, False))
            if goodbye_sentence:
                goodbye_sentence.actions.append({'identifier':comm_consts.ACTION_REMOVECHARACTER})
                self.__sentences.put(goodbye_sentence)        

    @utils.time_it
    def __save_conversation(self, is_reload: bool, end_timestamp: float | None = None):
        """Saves conversation log and state for each NPC in the conversation"""
        self.__save_conversations_for_characters(self.__context.npcs_in_conversation.get_all_characters(), is_reload, end_timestamp)

    @utils.time_it
    def __save_conversations_for_characters(self, characters_to_save_for: list[Character], is_reload: bool, end_timestamp: float | None = None):
        characters_object = Characters()
        for npc in characters_to_save_for:
            characters_object.add_or_update_character(npc)
            if not npc.is_player_character:
                pass  # Messages already saved to DB via save_message() during conversation
        
        # Get and clear pending shares (only on final save, not reload)
        pending_shares = None
        if not is_reload:
            pending_shares = self.__context.npcs_in_conversation.get_pending_shares()
            self.__context.npcs_in_conversation.clear_pending_shares()
        
        self.__rememberer.save_conversation_state(self.__messages, characters_object, self.__context.world_id, is_reload, pending_shares, end_timestamp,
                                                  joined_at=dict(self.__joined_at))

    @utils.time_it
    def __initiate_reload_conversation(self):
        """Places a "gather thoughts" sentence add the front of the queue that also prompts the game to request a reload of the conversation using an action"""
        latest_npc = self.__context.npcs_in_conversation.last_added_character
        if not latest_npc: 
            self.initiate_end_sequence()
            return
        
        # Play gather thoughts
        collecting_thoughts_text = self.__context.config.collecting_thoughts_npc_response
        collecting_thoughts_sentence = self.__output_manager.generate_sentence(SentenceContent(latest_npc, collecting_thoughts_text, SentenceTypeEnum.SPEECH, True))
        if collecting_thoughts_sentence:
            collecting_thoughts_sentence.actions.append({'identifier': comm_consts.ACTION_RELOADCONVERSATION})
            self.__sentences.put_at_front(collecting_thoughts_sentence)
    
    @utils.time_it
    def reload_conversation(self):
        """Reloads the conversation
        """
        self.__save_conversation(is_reload=True)
        # Reload
        new_prompt = self.__conversation_type.generate_prompt(self.__context)
        self.__reload_thread(new_prompt)

    def __reload_thread(self, new_prompt: str) -> None:
        """The thread reloaded under a new prompt, keeping the newest messages only - with what counts
        positions in it moved to match. Both reloads go through here: the token-limit one did the reload
        alone, so a late joiner's memory started past lines they were there for, and the persist counter,
        still at the old length, skipped every new line until the thread grew back past it."""
        spoken_before = len(self.__messages.get_talk_only())
        self.__messages.reload_message_thread(new_prompt, self.__llm_client.is_too_long, self.TOKEN_LIMIT_RELOAD_MESSAGES)
        # A late joiner's place is a count of the spoken messages: left as it was, it pointed past the
        # lines they were there for.
        self.__shift_join_points(spoken_before - len(self.__messages.get_talk_only()))
        # The reload can drop/reorder messages, invalidating persist indexes.
        # Everything now in the thread predates the reload and was already
        # persisted, so realign the counter instead of re-saving duplicates.
        self.__db_saved_msg_count = len(self.__messages.get_talk_only(include_system_generated_messages=True))
        self.__db_last_assistant = None

    @utils.time_it
    def __has_conversation_ended(self, last_user_text: str) -> bool:
        """Checks if the last player text has ended the conversation

        Args:
            last_user_text (str): the text to check

        Returns:
            bool: true if the conversation has ended, false otherwise
        """
        # said as a goodbye, not its words inside a longer sentence ("never mind that" ended a conversation)
        from src.goodbye import said_goodbye
        return said_goodbye(last_user_text, self.__end_conversation_keywords,
                            self.__context.npcs_in_conversation.get_all_names())

    _VISION_PHRASES = ["look at this", "look at that", "check this out", "see this", "see that",
                       "what do you see", "what can you see", "take a look", "have a look",
                       # Wordings that failed in game - they fell
                       # through to the bare 'Vision:' reply path and produced
                       # dead air. Kept NARROW: bare "what you see" matched
                       # "do what you see fit", and "look here" matched the
                       # idiom "now look here".
                       "tell me what you see", "tell us what you see",
                       "check it out",
                       # Said in game and missed.
                       "look at these", "look at those", "what are you seeing"]

    def __is_vision_request(self, text: str) -> bool:
        """Check if the player is asking the NPC to look at something."""
        return is_vision_request(text)

    def __pass_vision_resize(self) -> None:
        """The mod's own Vision > Resize figure arrives every poll; honour it.
        Before this nothing read it and the terminal setting was decorative."""
        try:
            raw = self.__context.get_custom_context_value(
                comm_consts.KEY_CONTEXT_CUSTOMVALUES_VISION_RESIZE)
            self.__llm_client.set_vision_resize(int(raw) if raw else None)
        except (TypeError, ValueError, AttributeError):
            pass

    @utils.time_it
    def __does_dismiss_npc_from_conversation(self, last_user_text: str) -> Character | None:
        """Checks if the last player text dismisses an NPC from the conversation

        Args:
            last_user_text (str): the text to check

        Returns:
            bool: true if the conversation has ended, false otherwise
        """
        # one on one, "goodbye Piper" ends the conversation: dismissing the only NPC left a conversation
        # with nobody in it
        others = [c for c in self.__context.npcs_in_conversation.get_all_characters() if not c.is_player_character]
        if len(others) < 2:
            return None
        transcript_cleaned = utils.clean_text(last_user_text)

        words = transcript_cleaned.split()
        for i, word in enumerate(words):
            if word in self.__end_conversation_keywords:
                if i < (len(words) - 1):
                    next_word = words[i + 1]
                    for npc_name in self.__context.npcs_in_conversation.get_all_names():
                        if next_word in npc_name.lower().split():
                            return self.__context.npcs_in_conversation.get_character_by_name(npc_name)
        return None
    
    @utils.time_it
    def __should_voice_player_input(self, player_character: Character) -> bool:
        game_value: Any = player_character.get_custom_character_value(comm_consts.KEY_ACTOR_PC_VOICEPLAYERINPUT)
        if game_value == None:
            return self.__context.config.voice_player_input
        return game_value


def name_the_player(text: str, player_name: str | None) -> str:
    """"The player" -> the player's name, in event lines and the idle nudge.
    Possessives carry over ("the player's request" -> "<Name>'s request").
    Nothing changes when the name is unknown."""
    if not text or not player_name:
        return text
    import re
    return re.sub(r"\b[Tt]he player\b", player_name, text)


def is_vision_request(text: str) -> bool:
    """The player is asking the NPC to look at something. Shared with the
    game manager, which must flag the capture on the transcript reply."""
    text_lower = (text or "").lower()
    for phrase in Conversation._VISION_PHRASES:
        i = text_lower.find(phrase)
        if i < 0:
            continue
        # "Let me have a look" is the player looking, not asking the NPC to
        # (a look once pended for three turns off that line).
        head = text_lower[:i]
        if any(head.rstrip().endswith(fp) or fp in head for fp in _FIRST_PERSON_LOOK):
            continue
        return True
    return False


_FIRST_PERSON_LOOK = ("let me", "lemme", "i'll", "i will", "i'm going to", "im going to",
                      "i'm gonna", "im gonna", "i want to", "i wanna", "i need to", "i'm just going to")
