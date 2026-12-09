from abc import ABC, abstractmethod
import logging
import time
from src.config.config_loader import ConfigLoader
from src.character_manager import Character
from src.llm.message_thread import message_thread
from src.conversation.context import Context
from src.llm.messages import AssistantMessage, UserMessage
from src import utils

logger = utils.get_logger()
from src import addons

class conversation_type(ABC):
    """Base class for different forms of conversations.
    """
    def __init__(self, config: ConfigLoader) -> None:
        super().__init__()
        self._config = config
    
    @abstractmethod
    def generate_prompt(self, context_for_conversation: Context) -> str:
        """Generates the text for the initial system_message. 

        Args:
            context_for_conversation (context): The context for the conversations. Provides tools to construct the prompt

        Returns:
            str: the prompt as a text
        """
        pass

    @abstractmethod
    def adjust_existing_message_thread(self, prompt: str, message_thread_to_adjust: message_thread):
        """Adjusts a given message_thread to one needed for the conversation type

        Args:
            prompt (str): The new prompt to add
            message_thread_to_adjust (message_thread): The message_thread to adjust
        """
        pass
    
    def get_user_message(self, context_for_conversation: Context, messages: message_thread) -> UserMessage | None:
        """Gets the next user message for the conversation. Default implementation gets the input from the player

        Args:
            settings (context): the current context of the conversation
            stt (Transcriber): the transcriber to get the voice input
            messages (message_thread): the current messages of the conversation

        Returns:
            user_message: the text for the next user message
        """
        # Something an add-on activity did asks the character for a reaction. Same mechanism as the
        # automatic greeting: a system-flagged UserMessage drives NPC generation
        # without the player having said anything.
        description = addons.take_reaction()
        if description:
            player_character = context_for_conversation.npcs_in_conversation.get_player_character()
            if player_character:
                message = UserMessage(
                    context_for_conversation.config,
                    f"[{description} Say something brief, in character, about what is "
                    f"happening right now. Do not narrate, just speak.]",
                    player_character.name, True)
                message.is_multi_npc_message = context_for_conversation.npcs_in_conversation.contains_multiple_npcs()
                return message
        return None
    
    def should_end(self, context_for_conversation: Context, messages: message_thread) -> bool:
        """Called after a message has been generated. Allows the conversation_type to stop the conversation at any point

        Args:
            settings (context): the current context of the conversation
            messages (message_thread): the current messages of the conversation
            game_state (GameStateManager): the GameStateManager to make inquiries or send messages to Skyrim if needed

        Returns:
            bool: True if the conversation should end, False otherwise
        """
        return False

def _offerable(actions: list, context_for_conversation: Context) -> list:
    offered = set(addons.offerable([a.identifier for a in actions],
                                   context_for_conversation.npcs_in_conversation.get_all_characters()))
    return [a for a in actions if a.identifier in offered]


def _someone_speaks_first(context_for_conversation: Context) -> bool:
    """The game asked for an NPC's line first: a companion walking up after a radio summons opens the conversation
    with an event saying so. That is this one conversation's own request, so automatic_greeting off does not stop it."""
    return any("speaks first" in event for event in context_for_conversation.get_context_ingame_events())


class pc_to_npc(conversation_type):
    """PC talks to a single NPC. The classic conversation"""
    def __init__(self, config: ConfigLoader) -> None:
        super().__init__(config)

    @utils.time_it
    def generate_prompt(self, context_for_conversation: Context) -> str:
        actions = _offerable([a for a in self._config.actions if a.use_in_on_on_one], context_for_conversation)
        return context_for_conversation.generate_system_message(self._config.prompt, actions)
    
    @utils.time_it
    def adjust_existing_message_thread(self, prompt: str, message_thread_to_adjust: message_thread):
        message_thread_to_adjust.modify_messages(prompt, multi_npc_conversation=False, remove_system_flagged_messages=True)
    
    @utils.time_it
    def get_user_message(self, context_for_conversation: Context, messages: message_thread) -> UserMessage | None:
        # A handset radio call opens SILENT: the player's first line is the
        # hail that dials the callee ("<Name>, you there?"). An automatic
        # greeting would make the default persona answer before anyone was
        # named, so the greeting is suppressed for radio calls.
        from src.http.communication_constants import communication_constants as _cc
        is_radio_call = bool(context_for_conversation.get_custom_context_value(
            _cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL))
        if len(messages) == 1 and not is_radio_call and (context_for_conversation.config.automatic_greeting
                                                         or _someone_speaks_first(context_for_conversation)):
            player_character: Character | None = context_for_conversation.npcs_in_conversation.get_player_character()
            if player_character:
                for actor in context_for_conversation.npcs_in_conversation.get_all_characters():
                    if not actor.is_player_character:
                        # Use prompt_name (the display name) not the internal name
                        greeting_text = f"{context_for_conversation.language['hello']} {actor.prompt_name}."

                        message = UserMessage(context_for_conversation.config, greeting_text, player_character.name, True)
                        message.is_multi_npc_message = False
                        return message
            return None
        else:
            return super().get_user_message(context_for_conversation, messages)

class multi_npc(conversation_type):
    """Group conversation between the PC and multiple NPCs"""
    def __init__(self, config: ConfigLoader) -> None:
        super().__init__(config)

    @utils.time_it
    def generate_prompt(self, context_for_conversation: Context) -> str:
        actions = _offerable([a for a in self._config.actions if a.use_in_multi_npc], context_for_conversation)
        return context_for_conversation.generate_system_message(self._config.multi_npc_prompt, actions)
    
    @utils.time_it
    def adjust_existing_message_thread(self, prompt: str, message_thread_to_adjust: message_thread):
        message_thread_to_adjust.modify_messages(prompt, True, True)

    @utils.time_it
    def get_user_message(self, context_for_conversation: Context, messages: message_thread) -> UserMessage | None:
        if len(messages) == 1 and (context_for_conversation.config.automatic_greeting
                                   or _someone_speaks_first(context_for_conversation)):
            player_character: Character | None = context_for_conversation.npcs_in_conversation.get_player_character()
            if player_character:
                # Use prompt_names (the display names) not the internal names
                prompt_names = context_for_conversation.npcs_in_conversation.get_all_prompt_names(include_player=False)
                names_text = ", ".join(prompt_names[:-1]) + " and " + prompt_names[-1] if len(prompt_names) > 1 else prompt_names[0] if prompt_names else ""
                message = UserMessage(context_for_conversation.config, f"{context_for_conversation.language['hello']} {names_text}.", player_character.name, True)
                message.is_multi_npc_message = True
                return message
            return None
        else:
            return super().get_user_message(context_for_conversation, messages)

class radiant(conversation_type):
    """ Conversation between two NPCs without the player"""
    def __init__(self, config: ConfigLoader) -> None:
        super().__init__(config)
        self.__user_start_prompt = config.radiant_start_prompt
        self.__user_end_prompt = config.radiant_end_prompt
        self.__user_continue_prompt = config.radiant_continue_prompt
        self._turns: int | None = None

    # The shapes a chat between settlers takes. Most meetings between people who see each other all day are a
    # greeting and a word back, and some are one remark nobody answers; the rest run radiant_max_turns. Every
    # one used to be a discussion, opened with a report of work nobody does.
    GREETING_CHANCE = 0.3
    SOLO_REMARK_CHANCE = 0.15
    GREETING = ("\nThis time it is a greeting in passing and nothing more: one of you says hello - a word or two, the "
                "other's name at most - and the other answers in kind, or with a parting word as they go by. No "
                "topic, no news.")
    SOLO_REMARK = ("\nThis time it is just a passing remark: ONE of you says ONE short thing - a comment, "
                   "a grumble, a joke, a thought out loud - and nobody needs to answer it. One line only.")

    # Two who were talking together not long ago are still in each other's company: no hello between them.
    # Deacon and Curie, on the couch together all afternoon, greeted each other at every chat.
    TOGETHER_GAME_DAYS = 0.25           # six game hours
    TOGETHER_REAL_SECONDS = 2 * 3600.0  # when the game day is not known
    TOGETHER = ("\nYou two have been in each other's company for a while already - you were talking together not "
                "long ago. No hello, no 'morning' or 'afternoon': go on the way people who have been sitting "
                "together do, from wherever you are.")

    def _together_recently(self, context_for_conversation: Context) -> bool:
        db = getattr(context_for_conversation, '_Context__conversation_db', None)
        if not db:
            return False
        try:
            names = [utils.remove_trailing_number(c.name)
                     for c in context_for_conversation.get_characters_excluding_player().get_all_characters()]
            last = db.last_talk_between(context_for_conversation.world_id, names)
        except Exception as why:
            logger.debug(f"last talk between the characters not read: {why}")
            return False
        if last is None:
            return False
        day_then, ended_at = last
        now_day = context_for_conversation.game_days
        if now_day and now_day > 1:
            # a talk closed without a game day (orphan recovery after a crash) is of unknown age: not "a
            # while ago" by the clock, which made every pair "together" for two real hours after a restart
            return bool(day_then) and 0 <= now_day - day_then <= self.TOGETHER_GAME_DAYS
        return 0 <= time.time() - ended_at <= self.TOGETHER_REAL_SECONDS

    def _effective_turns(self) -> int:
        if self._turns is None:
            import random
            roll = random.random()
            together = getattr(self, "_together", False)
            # a pair already together get no greeting - and the greeting's share goes to the chat, not to
            # the remark, which they had half the time
            remark_from = 0.0 if together else self.GREETING_CHANCE
            if roll < self.GREETING_CHANCE and not together:
                self._mode, self._turns = "greeting", 0
                logger.log(23, "Radiant: this one is a greeting in passing")
            elif remark_from <= roll < remark_from + self.SOLO_REMARK_CHANCE:
                self._mode, self._turns = "remark", 0
                logger.log(23, "Radiant: this one is a passing remark")
            else:
                self._mode, self._turns = "chat", int(self._config.radiant_max_turns)
        return self._turns

    @utils.time_it
    def generate_prompt(self, context_for_conversation: Context) -> str:
        actions = _offerable([a for a in self._config.actions if a.use_in_radiant], context_for_conversation)
        return context_for_conversation.generate_system_message(self._config.radiant_prompt, actions,
                                                                 radiant=True)
    
    @utils.time_it
    def adjust_existing_message_thread(self, prompt: str, message_thread_to_adjust: message_thread):
        message_thread_to_adjust.modify_messages(prompt, True, True)
    
    @utils.time_it
    def get_user_message(self, context_for_conversation: Context, messages: message_thread) -> UserMessage | None:
        # Message structure: [system] [start_prompt] [llm_1] [continue] [llm_2] ... [end_prompt] [llm_final].
        # Counted by the NPCs' lines, not the thread's length: a prompt rebuild strips the start and
        # continue prompts, and the length count then restarted the chat from the top.
        if self._turns is None:
            self._together = self._together_recently(context_for_conversation)
        max_turns = self._effective_turns()
        lines = self._lines_spoken(messages)

        text = ""
        if lines == 0:
            # Only system message exists = inject start prompt with topic avoidance
            text = self.__user_start_prompt
            if max_turns == 0:
                text += self.GREETING if getattr(self, "_mode", "") == "greeting" else self.SOLO_REMARK
            if getattr(self, "_together", False):
                text += self.TOGETHER
            # Pull recent topics these NPCs have already discussed - not for a greeting in passing, which has
            # no topic: told to bring up a different one, they did
            db = getattr(context_for_conversation, '_Context__conversation_db', None)
            if db and getattr(self, "_mode", "") != "greeting":
                npc_names = [utils.remove_trailing_number(c.name) for c in context_for_conversation.get_characters_excluding_player().get_all_characters()]
                # Exclude topics recorded later in game time than now (rolled-back save)
                current_game_days = context_for_conversation.game_days if context_for_conversation.game_days > 1 else None
                recent_topics = db.get_recent_radiant_topics(context_for_conversation.world_id, npc_names, limit=3,
                                                             max_game_days=(current_game_days + 0.25) if current_game_days else None)
                if recent_topics:
                    # Summarize to brief hints so we don't bloat the prompt
                    hints = []
                    for topic in recent_topics:
                        # Take first sentence as topic hint
                        first_line = topic.strip().split('.')[0].strip()
                        if first_line and len(first_line) > 10:
                            hints.append(first_line)
                    if hints:
                        avoid_text = "; ".join(hints[:5])
                        text += f"\nYou've recently talked about: {avoid_text}. Bring up a different topic this time — you can reference past events but don't repeat the same conversation."
        elif lines < max_turns:
            # Intermediate turns = prompt to continue conversation
            text = self.__user_continue_prompt
        else:
            # the last turn (or past it): the end prompt
            text = self.__user_end_prompt
        if lines < max_turns or lines == 0:
            # The farter (src/farter.py) in settler small talk too, not only when the player talks
            try:
                from src.farter import roll
                note = roll(context_for_conversation.get_characters_excluding_player().get_all_characters())
                if note:
                    text += "\n" + note
            except Exception as fart_error:
                logger.debug(f"farter skipped: {fart_error}")
            # notes an add-on pack adds to this turn
            for note in addons.turn_notes(addons.plain_npcs(
                    context_for_conversation.get_characters_excluding_player().get_all_characters())):
                text += "\n" + note
        reply = UserMessage(context_for_conversation.config, text, "", True)
        reply.is_multi_npc_message = False # Don't flag these as multi-npc messages. Don't want a 'Player:' in front of the instruction messages
        return reply
    
    @staticmethod
    def _lines_spoken(messages: message_thread) -> int:
        """The NPCs' replies so far (a reply that was only tool calls is no line)."""
        return sum(1 for m in messages.get_talk_only(include_system_generated_messages=True)
                   if isinstance(m, AssistantMessage) and m.get_formatted_content().strip())

    def should_end(self, context_for_conversation: Context, messages: message_thread) -> bool:
        # After max_turns lines and the closing one; a passing remark (0 turns) ends after its one line
        max_turns = self._effective_turns()
        if max_turns == 0:
            return self._lines_spoken(messages) >= 1
        return self._lines_spoken(messages) >= max_turns + 1