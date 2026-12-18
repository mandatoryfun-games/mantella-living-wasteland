import asyncio
import random
import threading
from threading import Lock
import time
import unicodedata
from openai import APIConnectionError
from src.llm import llm_debug
from src.llm.output.sentence_accumulator import sentence_accumulator
from src.config.definitions.llm_definitions import NarrationHandlingEnum
from src.llm.output.max_count_sentences_parser import max_count_sentences_parser
from src.llm.output.sentence_length_parser import sentence_length_parser
from src.llm.output.actions_parser import actions_parser
from src.llm.output.change_character_parser import change_character_parser
from src.llm.output.italics_parser import italics_parser
from src.llm.output.narration_parser import narration_parser
from src.llm.output.output_parser import output_parser, sentence_generation_settings
from src.llm.output.sentence_end_parser import sentence_end_parser
from src.llm.sentence_content import SentenceTypeEnum, SentenceContent
from src.conversation.action import Action
from src.llm.sentence_queue import SentenceQueue
from src.config.config_loader import ConfigLoader
from src.llm.sentence import Sentence
from src import utils
from src.characters_manager import Characters
from src.character_manager import Character
from src.llm.message_thread import message_thread
from src.llm.ai_client import AIClient
from src.actions.function_manager import FunctionManager
from src import addons
from src.pending_actions import queue_action
from src.llm.messages import AssistantMessage, ToolMessage
from src.tts.ttsable import TTSable
from src.tts.synthesization_options import SynthesizationOptions
from src.telemetry.telemetry import create_span_from_thread
from src.games.gameable import Gameable
from typing import Callable

logger = utils.get_logger()

# A sound the voice performs (a laugh, a sigh) at most once in this many of one character's replies: the model wrote
# [chuckle] in 44 of 102 replies of one session, and performed every time it was far too much laughing. The others
# are cut, as every sound was before the voice could perform them.
SOUND_EVERY_REPLIES = 4

# A model table entry's own server that gave nothing is left alone for a while: asked again on every reply,
# a server that was switched off cost each reply its connection wait and a back-off before the main service
# answered (about seven seconds a line).
AWAY_RETRY_SECONDS = 300.0
_AWAY_DOWN_UNTIL: dict[str, float] = {}


def is_no_line(text: str) -> bool:
    """A reply that is only punctuation or an ellipsis has no words to say."""
    return not (text or "").strip(" \t\r\n.\u2026,!?;:-\"'()[]*")


def drop_no_line(sentence, who: str):
    """None when the line has no words to say; the sentence unchanged when it has.
    The voice is speech: a line of dots is never sent to it. Asked to say nothing, the model writes
    [pass] (lifted out of the stream, sentence_accumulator.PASS); stray dots are dropped the same way.
    (A one-in-four "Hmm..." used to stand in for them.)"""
    if sentence is None or not is_no_line(sentence.text):
        return sentence
    if getattr(sentence, "actions", None):
        # Nothing to say but something to do ("... EndConversation:", a bare [mood: x]): the action goes
        # on with no words, so nothing is voiced. With the dots left in, the voice refused them, and
        # the error ended the conversation with the error tone.
        sentence.text = ""
        return sentence
    logger.log(23, f"{who} has nothing to say this turn")
    return None




class _ReplyQueue:
    """The sentence queue as one reply sees it. A reply abandoned by a forced stop (the 15 s reset in
    stop_generation) can still be voicing a line when the next reply starts on the same queue: from
    then on it puts nothing in and never closes the queue under the new reply."""

    def __init__(self, queue: SentenceQueue, current: Callable[[], bool]):
        self.__queue = queue
        self.__current = current

    def put(self, sentence: Sentence) -> None:
        raw = sentence.text or ""
        text = raw.strip()
        if (raw and not text and not sentence.voice_file and not getattr(sentence.content, "actions", None)):
            # nothing but spaces - a laugh lifted out between two speakers left them: not the end of the reply
            # (exactly no text), and said it went to the game as an empty line. The plugin that puts each line's
            # words on the game's dialogue failed on it and on every line after: old audio in new mouths, then a
            # crash.
            logger.log(23, "Line of nothing but spaces dropped")
            return
        if text and is_no_line(text) and not sentence.voice_file and not getattr(sentence.content, "actions", None):
            # only punctuation, nothing to play or to do - a laugh that was not performed left its full stop:
            # the game said it as a silent line and played the character's previous line again, without lips
            logger.log(23, f"Line with no words dropped: '{text}'")
            return
        if self.__current():
            self.__queue.put(sentence)
        else:
            logger.info(f"Line from an abandoned reply dropped: '{(sentence.text or '').strip()[:60]}'")

    @property
    def is_more_to_come(self) -> bool:
        return self.__queue.is_more_to_come

    @is_more_to_come.setter
    def is_more_to_come(self, value: bool) -> None:
        if self.__current():
            self.__queue.is_more_to_come = value

    def __getattr__(self, name):
        return getattr(self.__queue, name)


class ChatManager:
    # how long a stop waits for the reply to wind down before the state is reset anyway
    STOP_DEADLINE_SECONDS = 15.0

    def __init__(self, config: ConfigLoader, tts: TTSable, client: AIClient):
        self.loglevel = 28
        self.__config: ConfigLoader = config
        self.__tts: TTSable = tts
        self.__client: AIClient = client
        self.__is_generating: bool = False
        self.__gen_lock = threading.Lock()
        self.__stop_generation = threading.Event()
        # moved on by every stop: a reply started before it is abandoned, even if it is still running
        self.__reply_epoch: int = 0
        # replies counted for the sound limit (SOUND_EVERY_REPLIES): one per process_response, and per character
        # the reply they last spoke in, how many replies they have spoken in, and the one their last sound was in
        self.__reply_number: int = 0
        self.__sound_turns: dict[str, dict] = {}
        self.__tts_access_lock = Lock()
        self.__is_first_sentence: bool = False
        self.__listen_requested: bool = False
        self.__on_listen_requested: Callable[[float], None] | None = None  # Callback for Listen action
        self.__end_conversation_requested: bool = False
        # Set by GameManager when vanilla dialogue capture is enabled. Every line
        # voiced here is displayed as a subtitle and so returns through the
        # capture; unless it is announced it would be recorded a second time as
        # speech the character produced by itself.
        self.subtitle_capture = None
        self.__end_of_sentence_chars = ['.', '?', '!', ';', '。', '？', '！', '；']
        self.__end_of_sentence_chars = [unicodedata.normalize('NFKC', char) for char in self.__end_of_sentence_chars]
        # Updated by the game state manager each context poll; combined with
        # the speaker's own flag to render lines as helmet radio.
        self.__player_in_power_armor: bool = False
        from src.pa_radio import RadioLatch
        self.__radio_latch = RadioLatch()
        self.__vertibird_airborne: bool = False
        self.__radio_call: bool = False
        # whispered lines while the player sneaks: the flag per request, the decision per reply. The game holds
        # the crouch a while after the player stands (constructPlayerState); a second hold here only lengthened it.
        self.__player_sneaking: bool = False
        self.__hush_this_reply: bool = False


    def set_player_in_power_armor(self, value: bool) -> None:
        self.__player_in_power_armor = value

    def set_player_sneaking(self, value: bool) -> None:
        self.__player_sneaking = bool(value)

    def set_vertibird_airborne(self, value: bool) -> None:
        self.__vertibird_airborne = value

    def set_player_aboard(self, value: bool) -> None:
        # Seated in the aircraft: an EquipItem on a seated actor pops them
        # out of the furniture (a companion out of their seat on landing, the
        # pilot stripped mid-flight), so no outfit changes aboard.
        self.__player_aboard = value

    def outfit_changes_blocked(self, speaker=None) -> str | None:
        """Why an outfit token from this speaker must not be acted on right
        now, or None. Seated actors only: the player aboard means the whole
        party is, and the pilot is seated whenever the aircraft is in the
        air. The bare airborne flag also meant the bird flying to the
        player's smoke grenade - a companion on the ground was refused
        "put your armor back on" for that."""
        if getattr(self, "_ChatManager__player_aboard", False):
            return "aboard the vertibird"
        if self.__vertibird_airborne and speaker is not None:
            from src.generic_npc_registry import PILOT_PREFIX
            name = getattr(speaker, "name", "") or ""
            if isinstance(name, str) and name.startswith(PILOT_PREFIX + " "):
                return "the pilot is flying"
        return None

    def set_radio_call(self, value: bool) -> None:
        # The handset conversation: the counterpart is unloaded and every one
        # of their lines is radio traffic, whatever the distances say.
        if self.__radio_call and not value:
            # Hanging up: whatever the latch was holding for the callee's
            # name must not carry into their next face-to-face line.
            self.__radio_latch.clear()
        self.__radio_call = value

    def __apply_internal_sentence_actions(self, sentence: SentenceContent) -> None:
        """Act on Mantella's own actions when they arrive as a keyword in the text.

        The tool-calling path already does this for the tool form of the same
        actions. The keyword form only ever recorded the identifier on the
        sentence, so 'Vision:' announced a look that never happened and the
        action was then handed to Papyrus, which has no handler for it.
        """
        remaining: list[dict] = []
        for action in sentence.actions:
            identifier = action.get('identifier') if isinstance(action, dict) else None
            if identifier == 'mantella_npc_vision':
                logger.log(23, "Vision requested for next LLM call")
                self.__client.enable_vision_for_next_call()
            elif identifier and addons.veto_action(identifier):
                # an add-on pack refuses its own action now (one already running is not started again)
                logger.log(23, f"{identifier} ignored: refused by an add-on pack for now")
            else:
                remaining.append(action)
        sentence.actions = remaining

    def _bare_action_keyword(self, text: str) -> bool:
        """True for a leftover that is nothing but the vision action's keyword, e.g. 'Vision:'.
        Only vision: "Wait." / "Listen." are spoken replies, and a compound
        keyword such as "EndConversation:" must still reach the parser chain as an action."""
        word = (text or "").strip().rstrip(" :.").strip().lower()
        if not word or " " in word:
            return False
        try:
            keywords = {a.keyword.lower() for a in self.__config.actions
                        if getattr(a, "keyword", "") and getattr(a, "identifier", "") == "mantella_npc_vision"}
        except Exception:
            keywords = set()
        return word in (keywords or {"vision"})

    @property
    def tts(self) -> TTSable:
        return self.__tts
    
    @property
    def is_generating(self) -> bool:
        with self.__gen_lock:
            return self.__is_generating

    @property
    def listen_requested(self) -> bool:
        return self.__listen_requested
    
    def set_on_listen_requested(self, callback: Callable[[float], None]) -> None:
        """Set a callback to be invoked when Listen action is triggered
        
        Args:
            callback: Function that accepts pause_seconds (float) and applies the extended pause
        """
        self.__on_listen_requested = callback
    
    def set_listen_requested(self, pause_seconds: float = 10.0) -> None:
        """Set the listen_requested flag and invoke callback if available
        
        Args:
            pause_seconds: The pause duration to apply
        """
        self.__listen_requested = True
        if self.__on_listen_requested:
            self.__on_listen_requested(pause_seconds)
    
    def face_moods(self):
        """(scripts v88) The last facial mood sent per speaker this conversation (src/face_mood.py)."""
        tracker = getattr(self, "_face_moods", None)
        if tracker is None:
            from src.face_mood import MoodTracker
            tracker = self._face_moods = MoodTracker()
        return tracker

    def reset_face_moods(self) -> None:
        """A new conversation: the game reset everyone's face when the last one ended."""
        self._face_moods = None

    def clear_listen_requested(self) -> None:
        self.__listen_requested = False
    
    @property
    def end_conversation_requested(self) -> bool:
        return self.__end_conversation_requested
    
    def set_end_conversation_requested(self) -> None:
        """Set the end_conversation_requested flag when LLM calls EndConversation tool"""
        self.__end_conversation_requested = True
    
    def clear_end_conversation_requested(self) -> None:
        self.__end_conversation_requested = False
    
    @utils.time_it
    def __count_reply_of(self, character) -> dict:
        """This character's entry for the sound limit, with this reply counted once."""
        who = str(getattr(character, "name", "") or "")
        entry = self.__sound_turns.setdefault(who, {"reply": None, "turns": 0, "last": None})
        if entry["reply"] != self.__reply_number:
            entry["reply"] = self.__reply_number
            entry["turns"] += 1
        return entry

    @staticmethod
    def __sound_allowed(entry: dict) -> bool:
        """One sound in a reply, and only when the last was SOUND_EVERY_REPLIES of this character's replies ago."""
        if entry["last"] is not None and entry["turns"] - entry["last"] < SOUND_EVERY_REPLIES:
            return False
        entry["last"] = entry["turns"]
        return True

    def generate_sentence(self, content: SentenceContent) -> Sentence:
        """Generates the audio for a text and returns the corresponding sentence

        Args:
            text (str): the text to be voices
            character_to_talk (Character): the character to say the sentence
            is_system_generated_sentence (bool, optional): Is this sentence system generated? Defaults to False.

        Returns:
            Sentence | None: _description_
        """

        character_to_talk = content.speaker
        # a sound the voice performs (sound_marks): the voice gets its tag, the subtitle and the record never see it
        from src.llm.output import sound_marks
        voiced = None
        turns = self.__count_reply_of(character_to_talk)
        if sound_marks.has_marks(content.text):
            if self.__sound_allowed(turns):
                voiced = ' ' + sound_marks.to_voice(content.text, first_only=True) + ' '
            content.text = sound_marks.to_shown(content.text)
        shown = ' ' + content.text + ' '
        text = voiced or shown       # what the voice is given

        if self.subtitle_capture:
            self.subtitle_capture.mark_spoken(content.text)
        
        # Check for short voicelines before sending to TTS
        if len(content.text.strip()) < 3:
            logger.warning(f"Skipping TTS for voiceline that is too-short: '{content.text.strip()}'")
            # Return a sentence object without audio - skipping TTS entirely
            # The actions still ride: an outfit token can leave a line that
            # is nothing but its full stop.
            # A word too short to voice ("Hm") was still said: it stays in the thread. Only a line with
            # no words (an action on its own) is the system's.
            said = any(ch.isalnum() for ch in shown)
            return Sentence(SentenceContent(character_to_talk, shown, content.sentence_type,
                                            content.is_system_generated_sentence or not said, content.actions), "", 0)

        with self.__tts_access_lock:
            try:
                if self.__config.narration_handling == NarrationHandlingEnum.USE_NARRATOR and content.sentence_type == SentenceTypeEnum.NARRATION:
                    synth_options = SynthesizationOptions(False, self.__is_first_sentence)
                    audio_file = self.__tts.synthesize(self.__config.narrator_voice, text, self.__config.narrator_voice, self.__config.narrator_voice, "en", synth_options, self.__config.narrator_voice)
                else:
                    from src.pa_radio import is_radio_active, is_sky_radio, is_pilot_radio
                    # The player's OWN voice is never radio-ized - not on a
                    # handset call (they are holding it) and not in power
                    # armor (is_radio_active(player_pa, player_pa) is true for
                    # a suited player, which telephone-banded their cloned
                    # line, muted its fuz and played it back in-ear).
                    radio_now = (not character_to_talk.is_player_character
                                 and (self.__radio_call
                                      or is_radio_active(self.__player_in_power_armor,
                                                         character_to_talk.is_in_power_armor)
                                      or is_sky_radio(self.__vertibird_airborne,
                                                      character_to_talk.distance_to_player,
                                                      bool(getattr(character_to_talk, "is_teammate", False)))
                                      or is_pilot_radio(character_to_talk.name,
                                                        character_to_talk.distance_to_player)))
                    radio = self.__radio_latch.hold(character_to_talk.name, radio_now)
                    if radio:
                        # an NPC standing next to the player can come through the radio, and the
                        # log must say why - name the rule that fired
                        why = []
                        try:
                            if self.__radio_call:
                                why.append("handset call")
                            if is_radio_active(self.__player_in_power_armor, character_to_talk.is_in_power_armor):
                                why.append("both in power armour")
                            if is_sky_radio(self.__vertibird_airborne, character_to_talk.distance_to_player,
                                            bool(getattr(character_to_talk, "is_teammate", False))):
                                why.append(f"aircraft airborne, {character_to_talk.distance_to_player:.0f} units away")
                            if is_pilot_radio(character_to_talk.name, character_to_talk.distance_to_player):
                                why.append("pilot out of earshot")
                            if not radio_now:
                                why.append("held over from the previous line")
                        except Exception:
                            pass
                        logger.log(23, f"PA radio comms active for {character_to_talk.name} ({'; '.join(why) or 'reason unknown'})")
                    fart = None
                    if not radio and not character_to_talk.is_player_character:
                        try:
                            from src.farter import take
                            fart = take(character_to_talk.name)
                        except Exception:
                            fart = None
                        if not fart:
                            # a sound an add-on pack puts in front of this line
                            fart = addons.sound_before_line(character_to_talk.name)
                    # whisper or not is settled on the reply's first line, so it never flips mid-answer
                    if self.__is_first_sentence:
                        self.__hush_this_reply = self.__player_sneaking
                    hush = bool(self.__hush_this_reply and not radio and not character_to_talk.is_player_character)
                    synth_options = SynthesizationOptions(character_to_talk.is_in_combat, self.__is_first_sentence,
                                                          radio_comms=radio,
                                                          prefix_audio=str(fart) if fart else None,
                                                          hush=hush,
                                                          gender=getattr(character_to_talk, "gender", None))
                    audio_file = self.__tts.synthesize(character_to_talk.tts_voice_model, text, character_to_talk.in_game_voice_model, character_to_talk.csv_in_game_voice_model, character_to_talk.voice_accent, synth_options, character_to_talk.advanced_voice_model, character_to_talk.voice_language)
            except Exception as e:
                utils.play_error_sound()
                error_text = f"Text-to-Speech Error: {e}"
                logger.warning(error_text, exc_info=True)
                # the line keeps its words and its actions: an order riding on it still goes
                return Sentence(SentenceContent(character_to_talk, shown, content.sentence_type,
                                                content.is_system_generated_sentence, content.actions), "", 0, error_text)
            self.__is_first_sentence = False
            return Sentence(SentenceContent(character_to_talk, shown, content.sentence_type, content.is_system_generated_sentence, content.actions, radio_comms=getattr(synth_options, 'radio_comms', False)), audio_file, utils.get_audio_duration(audio_file))

    @utils.time_it
    def generate_response(self, messages: message_thread, characters: Characters, blocking_queue: SentenceQueue, actions: list[Action], tools: list[dict] | None, game: Gameable | None = None):
        """Starts generating responses by the LLM for the current state of the input messages

        Args:
            messages (message_thread): _description_
            characters (Characters): _description_
            blocking_queue (SentenceQueue): _description_
            actions (list[Action]): _description_
            game (Gameable | None): The game instance for resolving action parameters (optional)
        """
        if(not characters.last_added_character):
            # nobody to answer: the queue is closed here, or whoever waits on it sits the
            # whole sentence-queue deadline (the finally that normally closes it never runs)
            blocking_queue.is_more_to_come = False
            return
        with self.__gen_lock:
            self.__is_generating = True

        asyncio.run(self.process_response(characters.last_added_character, blocking_queue, messages, characters, actions, tools, game))
    
    @utils.time_it
    def stop_generation(self):
        """Stops the current generation and only returns once this stop has been successful
        """
        self.__stop_generation.set()
        deadline = time.time() + self.STOP_DEADLINE_SECONDS
        while True:
            with self.__gen_lock:
                if not self.__is_generating:
                    break
                if time.time() > deadline:
                    logger.warning("stop_generation timed out after 15s, forcing state reset")
                    self.__is_generating = False
                    break
            time.sleep(0.01)
        # before the flag is cleared: a reply still running past the reset must not take the cleared
        # flag for leave to carry on into the next reply's queue
        with self.__gen_lock:
            self.__reply_epoch += 1
        self.__stop_generation.clear()
        return
    
    @utils.time_it
    def _add_tool_calls_to_history(self, messages: message_thread, tool_calls: list[dict]):
        """Helper method to add tool calls and their results to message history
        
        Args:
            messages: The message thread to add to
            tool_calls: List of tool call dictionaries
        """
        # Create an assistant message with the tool calls
        tool_call_message = AssistantMessage()
        tool_call_message.tool_calls = tool_calls
        messages.add_message(tool_call_message)
        
        # Add fake tool result messages for each tool call (required by Anthropic)
        for tool_call in tool_calls:
            tool_call_id = tool_call.get("id", "unknown")
            tool_result_message = ToolMessage(tool_call_id, "done")
            messages.add_message(tool_result_message)
    
    @utils.time_it
    async def process_response(self, active_character: Character, blocking_queue: SentenceQueue, messages : message_thread, characters: Characters, actions: list[Action], tools: list[dict] | None, game: Gameable | None = None):
        """Stream response from LLM one sentence at a time"""
        my_epoch = self.__reply_epoch
        self.__reply_number += 1

        def current() -> bool:
            return self.__reply_epoch == my_epoch

        def halted() -> bool:
            return self.__stop_generation.is_set() or not current()

        blocking_queue = _ReplyQueue(blocking_queue, current)
        with create_span_from_thread("process_response") as span:
            span.set_attribute("active_character.name", active_character.name)

            raw_response: str = ''  # Track the raw response
            closing_line: str | None = None      # "should I go on?" after a cut-off reply
            first_token = True
            # Timing profile: one [TIMING] llm line per reply
            call_started = time.time()
            ttft: float | None = None
            used_model: str | None = None
            used_task: str = "dialogue"
            parsed_sentence: SentenceContent | None = None
            pending_sentence: SentenceContent | None = None
            self.__is_first_sentence = True
            is_multi_npc = characters.contains_multiple_npcs()
            config_max = self.__config.max_response_sentences_single if not is_multi_npc else self.__config.max_response_sentences_multi
            max_response_sentences = config_max
            max_retries = 5
            retries = 0
            # a model table entry's own server (its "api") gave nothing this reply
            away_failed = False
            attempt_went_away = False
            task_api: str | None = None

            parser_chain: list[output_parser] = [
                change_character_parser(characters, reserved_words=[a.keyword for a in (actions or [])]),
                italics_parser()]
            if self.__config.narration_handling != NarrationHandlingEnum.DEACTIVATE_HANDLING_OF_NARRATIONS:
                parser_chain.append(narration_parser(self.__config.narration_start_indicators, self.__config.narration_end_indicators, 
                                                    self.__config.speech_start_indicators, self.__config.speech_end_indicators))
            from src.llm.output.wear_parser import wear_parser
            parser_chain.extend([
                sentence_end_parser(),
                actions_parser(actions),
                wear_parser(blocked_for=self.outfit_changes_blocked, mood_tracker=self.face_moods()),
                sentence_length_parser(self.__config.number_words_tts),
                max_count_sentences_parser(max_response_sentences, not characters.contains_player_character())
            ])

            cut_indicators: set[str] = set()
            for parser in parser_chain:
                indicators = parser.get_cut_indicators()
                for i in indicators:
                    cut_indicators.add(i)
            # Outfit tokens are lifted out of the stream before sentences are
            # cut (their colon is a cut indicator) and handed to the next
            # sentence through the wear parser; see sentence_accumulator.TOKEN.
            wear_tokens: list[str] = []
            accumulator: sentence_accumulator = sentence_accumulator(
                list(cut_indicators), on_token=wear_tokens.append,
                names=[c.name for c in characters.get_all_characters()],
                # a voice with its own sound tags (OmniVoice) performs a laugh the model writes; any other cuts it
                sound_tag=getattr(self.__tts, "sound_tag", None))

            try:
                current_sentence: str = ''
                settings: sentence_generation_settings = sentence_generation_settings(active_character)
                settings.wear_tokens = wear_tokens
                settings.wear_token_speakers = accumulator.token_speakers

                def _resolve_speaker(label: str):
                    # a "Name:" label to a character in this conversation (items to their writer)
                    want = (label or "").strip().lower()
                    for c in characters.get_all_characters():
                        names = {str(c.name).lower(), str(getattr(c, "prompt_name", "") or "").lower()}
                        if want and (want in names or any(n.split() and n.split()[-1] == want for n in names)):
                            return None if c.is_player_character else c
                    return None
                settings.resolve_speaker = _resolve_speaker

                async def speak_accumulated() -> None:
                    """Every complete sentence in the accumulator, through the parsers and to the
                    queue. Called as chunks arrive and once more when the stream has ended
                    (the last sentence, which the accumulator holds until it knows no
                    more punctuation follows, used to go down a one-cut tail path that lost the
                    remainder of a long sentence the length parser split)."""
                    nonlocal parsed_sentence, pending_sentence
                    while accumulator.has_next_sentence():
                        if halted():
                            return          # stopped: nothing more of this reply is voiced
                        if settings.stop_generation:
                            return          # the sentence cap reached, or the model began the player's line
                        current_sentence = accumulator.get_next_sentence()
                        parsed_sentence = None

                        # Apply parsers
                        for parser in parser_chain:
                            if not parsed_sentence:  # Try to extract a complete sentence
                                parsed_sentence, current_sentence = parser.cut_sentence(current_sentence, settings)
                            if parsed_sentence:  # Apply modifications if we already have a sentence
                                parsed_sentence, pending_sentence = parser.modify_sentence_content(parsed_sentence, pending_sentence, settings)

                        accumulator.refuse(current_sentence)

                        # Process sentences from the parser chain
                        # A line with no words ("...") is never voiced.
                        parsed_sentence = drop_no_line(parsed_sentence, active_character.name)
                        if parsed_sentence:
                            self.__apply_internal_sentence_actions(parsed_sentence)
                            if not self.__config.narration_handling == NarrationHandlingEnum.CUT_NARRATIONS or parsed_sentence.sentence_type != SentenceTypeEnum.NARRATION:
                                # Run TTS in executor so the event loop keeps buffering
                                # incoming LLM tokens during synthesis (~1-3s)
                                loop = asyncio.get_running_loop()
                                new_sentence = await loop.run_in_executor(None, self.generate_sentence, parsed_sentence)
                                blocking_queue.put(new_sentence)
                                parsed_sentence = None
                
                # Loop until we get a text response
                # (LLMs tend to either return text or tool selection(s), but not both at the same time.
                # So if only tools are returned, a second call is needed for a verbal response)
                has_text_response = False
                current_tools = tools  # Start with tools enabled
                collected_tool_calls = []
                tool_calls_added_this_turn = False  # Track if tool calls have been used in this iteration
                
                while not has_text_response and retries < max_retries:
                    try:
                        # data/model_table.json decides (src/model_table.py); a file that
                        # could not be read leaves the client's own model
                        from src import model_table as _model_table
                        task_params: dict = {}
                        task_api, task_key = None, None
                        attempt_went_away = False
                        if _model_table.loaded():
                            used_task, model_override, task_params = _model_table.for_reply(
                                active_character, characters, task_now=addons.model_task_now())
                            task_api, task_key = _model_table.api_for("dialogue" if used_task == "npc" else used_task)
                            main_api, _ = _model_table.api_for("dialogue")
                            if task_api and _model_table._same_server(task_api, main_api):
                                task_api, task_key = None, None
                            if task_api and (away_failed or time.time() < _AWAY_DOWN_UNTIL.get(task_api, 0.0)):
                                # the entry's own server gave nothing: the rest of this reply goes to the main one
                                task_api, task_key = None, None
                                model_override = _model_table.model_for("dialogue")
                                task_params = {k: v for k, v in task_params.items() if k != "max_tokens"}
                        else:
                            used_task, model_override = "dialogue", None
                        used_model = model_override
                        start_time = time.time()
                        # params only when the table sets any: any client keeps working
                        extra_kw = {"params_override": task_params} if task_params else {}
                        if task_api:
                            extra_kw.update(api_override=task_api, key_file_override=task_key)
                        attempt_went_away = bool(task_api)
                        async for item in self.__client.streaming_call(messages=messages, is_multi_npc=is_multi_npc, tools=current_tools,
                                                                       model_override=model_override, **extra_kw):
                            if halted():
                                break
                            if not item:
                                continue

                            if first_token:
                                logger.log(self.loglevel, f"LLM took {round(time.time() - start_time, 5)} seconds to respond")
                                if ttft is None:
                                    ttft = time.time() - call_started
                                first_token = False
                            
                            # Handle different types of streaming data
                            if isinstance(item, tuple) and len(item) == 2:
                                item_type, item_data = item
                                
                                if item_type == "content":
                                    # Handle regular text content
                                    has_text_response = True
                                    content = item_data
                                    raw_response += content
                                    accumulator.accumulate(content)
                                elif item_type == "truncated":
                                    settings.was_truncated = True
                                elif item_type == "tool_calls":
                                    # Collect tool calls
                                    collected_tool_calls = item_data
                                    logger.log(23, f"Received {len(collected_tool_calls)} tool call(s)")
                                    
                                    # Add tool calls to message history
                                    if not tool_calls_added_this_turn:
                                        self._add_tool_calls_to_history(messages, collected_tool_calls)
                                        tool_calls_added_this_turn = True
                                    
                                    # Parse tool calls
                                    parsed_tools = FunctionManager.parse_function_calls(collected_tool_calls, characters, game)
                                    
                                    # Check if vision was requested - filter it out from game actions
                                    vision_requested = any(
                                        tool.get('identifier') == 'mantella_npc_vision' 
                                        for tool in parsed_tools if isinstance(tool, dict)
                                    )
                                    if vision_requested:
                                        logger.log(23, "Vision requested for next LLM call")
                                        settings.vision_requested = True
                                        # Enable vision immediately for the next LLM streaming iteration
                                        self.__client.enable_vision_for_next_call()
                                        # Remove vision from parsed_tools so it doesn't go to the game
                                        parsed_tools = [t for t in parsed_tools if t.get('identifier') != 'mantella_npc_vision']
                                    
                                    # Check if listen was requested - filter it out from game actions
                                    listen_requested = any(
                                        tool.get('identifier') == 'mantella_npc_listen' 
                                        for tool in parsed_tools if isinstance(tool, dict)
                                    )
                                    if listen_requested:
                                        pause_seconds = FunctionManager.get_action_pause_seconds('mantella_npc_listen') or 10.0
                                        logger.log(23, f"Listen action triggered: Pause threshold increased to {pause_seconds} seconds for one turn")
                                        self.set_listen_requested(pause_seconds)
                                        # Remove listen from parsed_tools so it doesn't go to the game
                                        parsed_tools = [t for t in parsed_tools if t.get('identifier') != 'mantella_npc_listen']
                                    
                                    # Check if end conversation was requested - filter it out from game actions
                                    end_conversation_requested = any(
                                        tool.get('identifier') == 'mantella_end_conversation' 
                                        for tool in parsed_tools if isinstance(tool, dict)
                                    )
                                    if end_conversation_requested:
                                        logger.log(23, "End conversation action triggered via tool call")
                                        self.set_end_conversation_requested()
                                        # Remove end_conversation from parsed_tools so it doesn't go to the game directly
                                        parsed_tools = [t for t in parsed_tools if t.get('identifier') != 'mantella_end_conversation']
                                    
                                    # Send actions immediately as an action-only sentence (if any remain after filtering)
                                    if parsed_tools:
                                        # If any of the actions require an in-game response, pause text generation
                                        requires_followup = FunctionManager.any_action_requires_response(parsed_tools)
                                        if requires_followup:
                                            settings.interrupting_action = True
                                            settings.stop_generation = True

                                        logger.log(23, f"Parsed actions: {parsed_tools}")
                                        action_only_sentence = SentenceContent(active_character, "", SentenceTypeEnum.SPEECH, True, parsed_tools)
                                        blocking_queue.put(Sentence(action_only_sentence, "", 0))
                            else:
                                # Fallback for backward compatibility (if item is just a string)
                                has_text_response = True
                                content = item
                                raw_response += content
                                accumulator.accumulate(content)
                            
                            # Only process sentences if we have text content
                            if has_text_response:
                                # Process all accumulated sentences
                                await speak_accumulated()

                                # Stop consuming more tokens from stream if generation should stop
                                if settings.stop_generation:
                                    break
                                if settings.interrupting_action:
                                    # If there is an interrupting action, stop the generation after the next sentence
                                    settings.stop_generation = True
                        
                        # Check if a second call is needed for a text response
                        if collected_tool_calls and not has_text_response:
                            # Skip second call if interrupting action detected - wait for game context instead
                            if settings.interrupting_action:
                                logger.log(23, "Skipping second LLM call - waiting for action response from game")
                                break
                            
                            # LLM chose tools but no text - need to make second call
                            logger.log(23, f"Making second LLM call for text response...")
                            
                            # Make second call without passing tools to ensure LLM generates text
                            current_tools = None
                            collected_tool_calls = []  # Reset for next iteration
                            tool_calls_added_this_turn = False  # Reset for next iteration
                            first_token = True  # Reset for timing the second call
                            continue  # Loop again
                        
                        # Handle empty response
                        if not raw_response.strip():
                            # Don't retry if we've been asked to stop
                            if halted():
                                break
                            problem = getattr(self.__client, "service_problem", "")
                            if isinstance(problem, str) and problem:
                                # a refused key or an empty account: the player sees why, with no retries first
                                self.__client.service_problem = ""
                                blocking_queue.put(Sentence(SentenceContent(active_character, "", SentenceTypeEnum.SPEECH, True),
                                                            "", 0, problem))
                                break
                            retries += 1
                            if attempt_went_away and not away_failed:
                                away_failed = True
                                _AWAY_DOWN_UNTIL[task_api] = time.time() + AWAY_RETRY_SECONDS
                                logger.warning(f"No reply from {task_api} ({used_task}) - trying the main service, "
                                               f"and not asking it again for {AWAY_RETRY_SECONDS / 60:.0f} minutes")
                                # at once: the wait below is for a service that may recover, not for the switch,
                                # and the switch is not one of the main service's tries
                                retries -= 1
                                raw_response = ''
                                has_text_response = False
                                first_token = True
                                collected_tool_calls = []
                                tool_calls_added_this_turn = False
                                continue
                            if retries >= max_retries:
                                logger.warning(f"Empty LLM response for {active_character.name} after {retries} retries - using fallback")
                                loop = asyncio.get_running_loop()
                                fallback = await loop.run_in_executor(None, self.generate_sentence, SentenceContent(active_character, "I can't find the right words at the moment.", SentenceTypeEnum.SPEECH, True))
                                blocking_queue.put(fallback)
                                break
                            wait = min(2 ** retries, 30)
                            logger.warning(f"Empty LLM response, retrying in {wait}s (attempt {retries}/{max_retries})")
                            # Check stop_generation during backoff wait
                            for _ in range(int(wait * 10)):
                                if halted():
                                    break
                                time.sleep(0.1)
                            if halted():
                                break
                            # Reset state for next attempt
                            raw_response = ''
                            has_text_response = False
                            first_token = True
                            collected_tool_calls = []
                            tool_calls_added_this_turn = False
                            logger.log(23, f"Starting retry {retries}/{max_retries} for {active_character.name}...")
                            continue
                        
                        # If response was truncated, smooth over the mid-thought cut.
                        # With the player present the NPC asks whether to continue; in
                        # NPC-NPC radiant chats nobody can answer that (the radiant
                        # continue prompt drives the next turn), so trail off naturally
                        # with a short filler instead.
                        if settings.was_truncated and has_text_response:
                            if characters.contains_player_character():
                                continuation_text = "should I go on?" # spammy with small models - how to fix?
                            else:
                                continuation_text = random.choice(["Hmm.", "Well...", "Anyway.", "Yeah...", "But that's just me talking."])
                            logger.info(f"Response truncated for {active_character.name}, adding continuation: '{continuation_text}'")
                            raw_response += " " + continuation_text
                            # spoken last, after the sentences still held for the end of the stream
                            closing_line = continuation_text

                        break  # Got text response or hit an error, exit loop
                                
                    except Exception as e:
                        retries += 1
                        if attempt_went_away and not away_failed:
                            away_failed = True
                            _AWAY_DOWN_UNTIL[task_api] = time.time() + AWAY_RETRY_SECONDS
                            logger.warning(f"{task_api} ({used_task}) failed - trying the main service")
                        if has_text_response:
                            # cut off part way: the reply ends on what arrived (spoken at the end below).
                            # An apology here landed in the middle of it, the retry gave up after a 5 s
                            # sleep anyway, and the half sentence came out after the apology.
                            logger.warning(f"LLM stream broke off after part of the reply ({e}) - ending it there",
                                           exc_info=True)
                            break
                        utils.play_error_sound()
                        logger.error(f"LLM API Error: {e}", exc_info=True)
                        error_response = "I can't find the right words at the moment."
                        loop = asyncio.get_running_loop()
                        new_sentence = await loop.run_in_executor(None, self.generate_sentence, SentenceContent(active_character, error_response, SentenceTypeEnum.SPEECH, True))
                        blocking_queue.put(new_sentence)
                        if new_sentence.error_message: # If the error message itself has an error, just give up
                            break
                        
                        if retries >= max_retries:
                            logger.log(self.loglevel, f"Max retries reached ({retries}).")
                            break
                        
                        logger.log(self.loglevel, 'Retrying connection to API...')
                        time.sleep(5)

            except Exception as e:
                utils.play_error_sound()
                if isinstance(e, APIConnectionError):
                    if (hasattr(e, 'code')) and (e.code in [401, 'invalid_api_key']): # incorrect API key
                        logger.error(f"Invalid API key. Please ensure you have selected the right model for your service (OpenAI / OpenRouter) on the Models page, and check the key on the Setup page. If you are instead trying to connect to a local model, please ensure the service is running.")
                    elif isinstance(e, UnboundLocalError):
                        logger.error('No voice file generated for voice line. Please check your TTS service for errors. The reason for this error is often because a voice model could not be found.')
                    else:
                        logger.error(f"LLM API Error: {e}")
                else:
                    logger.error(f"LLM API Error: {e}")
            finally:
                try:
                    loop = asyncio.get_running_loop()
                    # The stream has ended: the sentence the accumulator held until it knew no more
                    # punctuation follows goes through the loop FIRST. With it after
                    # the no-line check below, a reply of "..." came out of the loop as a pending
                    # sentence that nobody checked, and OmniVoice was asked to voice "..." (500, 403).
                    if 'settings' in locals() and not settings.stop_generation and not halted():
                        accumulator.end_of_stream()
                        await speak_accumulated()
                    # Handle any remaining content. A "..." is held back by the
                    # length merge as too short, then flushed here: no words, no line,
                    # here as well as in the loop.
                    parsed_sentence = drop_no_line(parsed_sentence, active_character.name)
                    pending_sentence = drop_no_line(pending_sentence, active_character.name)
                    # Text the stream ended on without a sentence end is still
                    # in the accumulator; speak it (not after an interruption).
                    if 'settings' in locals() and not settings.stop_generation and not halted():
                        rest = accumulator.take_rest().strip()
                        # a reply that is only an action keyword ("Vision:") is the action,
                        # never a line: the full stop added below turned it into "Vision." and the NPC said
                        # the word out loud while the trigger was lost
                        if self._bare_action_keyword(rest):
                            logger.log(23, f"Reply was only the action keyword '{rest}' - not spoken")
                            # _bare_action_keyword is true only for the vision keyword, whatever
                            # it was renamed to in data/actions/vision.json - "Look:" was swallowed with no look
                            if not getattr(self.__client, "vision_wanted", False):
                                self.__client.enable_vision_for_next_call()
                            rest = ""
                        # a tail with no letter or digit is punctuation the last sentence left behind (a closing
                        # quote mark after its full stop): not a line
                        if rest and any(ch.isalnum() for ch in rest):
                            # An action keyword the reply closed with ("Right behind you. Follow:") is taken
                            # here, colon and all. The full stop added below replaced the colon first, so
                            # the parser saw "Follow." and the NPC said the word while the order was lost
                            # (a CamelCase keyword such as EndConversation has a bare form and survived).
                            keyword_actions: list = []
                            if ":" in rest:
                                probe = SentenceContent(active_character, rest, SentenceTypeEnum.SPEECH, False)
                                for parser in parser_chain:
                                    if isinstance(parser, actions_parser):
                                        probe, _ = parser.modify_sentence_content(probe, None, settings)
                                if probe.actions:
                                    keyword_actions = list(probe.actions)
                                    rest = probe.text.strip()
                                    logger.log(23, f"Action keyword at the end of the reply taken: "
                                                   f"{[a.get('identifier') for a in keyword_actions if isinstance(a, dict)]}")
                            if rest and rest[-1] not in ".?!;":
                                rest = rest.rstrip(" ,:-") + "."
                                logger.log(23, f"End of reply without a full stop, spoken anyway: {rest}")
                            tail_sentence: SentenceContent | None = None
                            for parser in parser_chain:
                                if not tail_sentence:
                                    tail_sentence, rest = parser.cut_sentence(rest, settings)
                                if tail_sentence:
                                    tail_sentence, pending_sentence = parser.modify_sentence_content(tail_sentence, pending_sentence, settings)
                            if keyword_actions:
                                if tail_sentence is None:
                                    # the keyword stood alone: an action with no words, sent as such
                                    tail_sentence = SentenceContent(active_character, "", SentenceTypeEnum.SPEECH, True)
                                tail_sentence.actions.extend(keyword_actions)
                            tail_sentence = drop_no_line(tail_sentence, active_character.name)
                            if tail_sentence:
                                self.__apply_internal_sentence_actions(tail_sentence)
                                # the held-back sentence can come out here: a sound tag mid-sentence ("for a fee
                                # [chuckle]... you actually pay?") was cut as narration, held to be joined, and
                                # handed out with the reply's last line - and spoken as the word "chuckle"
                                if not (self.__config.narration_handling == NarrationHandlingEnum.CUT_NARRATIONS
                                        and tail_sentence.sentence_type == SentenceTypeEnum.NARRATION):
                                    new_sentence = await loop.run_in_executor(None, self.generate_sentence, tail_sentence)
                                    blocking_queue.put(new_sentence)
                    if wear_tokens:
                        # A token with no sentence after it. It rides on the
                        # speaker's own last line - never "the next spoken
                        # line": that was the pilot's, and the pilot was
                        # stripped of their armour mid-flight.
                        from src.inventory_context import extract_wear_tokens, is_item_action
                        leftover: list[dict] = []
                        carrier = pending_sentence or parsed_sentence
                        # the speaker of the last line, not the character the reply was asked
                        # of: in a group, one NPC's closing "[use: Bourbon]" went out as an order
                        # for another NPC, who had no bourbon
                        speaker = getattr(carrier, "speaker", None) or active_character
                        writers = list(accumulator.token_speakers)
                        accumulator.token_speakers.clear()
                        items = []
                        # clothes too go to the "Name:" they were written under: the carrier was
                        # already spoken and gone, so one NPC's closing [wear: Combat Armor ...] went
                        # to the character the group reply was asked of
                        by_owner: dict[int, tuple] = {}
                        for i, token in enumerate(wear_tokens):
                            label = writers[i] if i < len(writers) else None
                            owner = (_resolve_speaker(label) if label else None) or speaker
                            for a in extract_wear_tokens(token)[1]:
                                if is_item_action(a["identifier"]):
                                    items.append((a, owner))
                                else:
                                    by_owner.setdefault(id(owner), (owner, []))[1].append(a)
                        # [use: ...] / [give: ...] are not clothes: to their writer as an addressed
                        # order (scripts v97), else on the speaker's own last line - never the
                        # outfit planner
                        from src.inventory_context import send_item_action
                        for action, owner in items:
                            from src.inventory_context import needs_their_feet
                            seated = needs_their_feet(action["identifier"]) and self.outfit_changes_blocked(owner)
                            if seated:
                                logger.log(23, f"Item use at end of reply ignored: {seated}")
                                continue
                            how = send_item_action(action, owner, carrier if owner is speaker else None)
                            logger.log(28, f"Item action by {getattr(owner, 'name', '?')} (end of reply): "
                                           f"{action['identifier']} ({how})")
                        from src.llm.output.wear_parser import wear_parser as _wp
                        from src.outfit_orders import plan_and_send
                        for owner, tokens in by_owner.values():
                            who = getattr(owner, "name", "?")
                            blocked = self.outfit_changes_blocked(owner)
                            if _wp._sealed_in(owner):
                                logger.log(23, f"Outfit change at end of reply ignored: {who} in power armour")
                            elif blocked:
                                logger.log(23, f"Outfit change at end of reply ignored: {blocked}")
                            else:
                                logger.log(23, f"Outfit change at end of reply by {who}: "
                                               f"{', '.join(a['identifier'] for a in tokens)}")
                                # planned, and sent as addressed orders when the game takes them (then
                                # nothing is left to carry); another writer's leftovers cannot ride on
                                # the speaker's line
                                rest = plan_and_send(owner, list(tokens))
                                if owner is speaker:
                                    leftover.extend(rest)
                                elif rest:
                                    logger.log(23, f"Outfit change dropped: the game did not take {who}'s order")
                        wear_tokens.clear()
                        if leftover and carrier is not None:
                            for action in leftover:
                                carrier.actions.append(action)
                                logger.log(23, f"Outfit change on the speaker's last line: {action['identifier']}")
                        elif leftover and not is_multi_npc:
                            for action in leftover:
                                queue_action(action["identifier"])
                                logger.log(23, f"Outfit change queued for the next line: {action['identifier']}")
                        elif leftover:
                            logger.log(23, f"Outfit change dropped: no line of {active_character.name}'s to carry it in a group")
                    if halted():
                        # stopped: what the reply was still holding is not voiced after the stop
                        parsed_sentence = pending_sentence = None
                    if parsed_sentence:
                        if not self.__config.narration_handling == NarrationHandlingEnum.CUT_NARRATIONS or parsed_sentence.sentence_type != SentenceTypeEnum.NARRATION:
                            new_sentence = await loop.run_in_executor(None, self.generate_sentence, parsed_sentence)
                            blocking_queue.put(new_sentence)

                    if pending_sentence:
                        if not self.__config.narration_handling == NarrationHandlingEnum.CUT_NARRATIONS or pending_sentence.sentence_type != SentenceTypeEnum.NARRATION:
                            new_sentence = await loop.run_in_executor(None, self.generate_sentence, pending_sentence)
                            blocking_queue.put(new_sentence)

                    if closing_line and not halted():
                        continuation = await loop.run_in_executor(None, self.generate_sentence, SentenceContent(active_character, closing_line, SentenceTypeEnum.SPEECH, True))
                        blocking_queue.put(continuation)
                    token_count = self.__client.get_count_tokens(raw_response)
                    logger.log(23, f"Full raw response ({token_count} tokens): {raw_response.strip()}")
                    logger.info(f"[TIMING] llm: first token {f'{ttft:.2f} s' if ttft is not None else 'none'}, "
                                f"whole reply incl. voicing its sentences {time.time() - call_started:.2f} s, {token_count} tokens, "
                                f"model {used_model or self.__client.model_name}, task {used_task}"
                                + (f", temperature {task_params['temperature']}" if "temperature" in task_params else ""))
                    # an add-on pack reading its own orders out of the reply
                    for action_id in addons.reply_actions(raw_response):
                        queue_action(action_id)
                        logger.log(23, f'Add-on action {action_id} queued from the reply')
                    llm_debug.log_llm_response(raw_response, token_count)
                except Exception as e:
                    logger.error(f"Error in response finalization: {e}")
                finally:
                    # These MUST always execute to avoid permanent queue/state deadlock
                    blocking_queue.is_more_to_come = False
                    # This sentence is required to make sure there is one in case the game is already waiting for it
                    # before the ChatManager realises there is not another message coming from the LLM
                    blocking_queue.put(Sentence(SentenceContent(active_character,"",SentenceTypeEnum.SPEECH, True),"",0))
                    with self.__gen_lock:
                        # a reply abandoned by a forced stop must not mark the NEXT one as finished
                        if self.__reply_epoch == my_epoch:
                            self.__is_generating = False
