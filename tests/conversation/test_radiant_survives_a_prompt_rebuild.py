"""A background chat between two NPCs keeps its shape through prompt rebuilds.

A rebuild (a context change, an NPC joining) used to make a new radiant object - the passing-remark
roll was made again - and stripped the start and continue prompts the turn count was read from, so the
chat ran on past its turn cap. Driven through Conversation's own rebuild with a stub reply per turn.
"""
import random

from src.characters_manager import Characters
from src.conversation.context import Context
from src.conversation.conversation import Conversation
from src.conversation.conversation_type import radiant
from src.llm.messages import AssistantMessage, UserMessage
from src.llm.sentence import Sentence
from src.llm.sentence_content import SentenceContent, SentenceTypeEnum


def _chat(default_config, llm_client, default_rememberer, english_language_info, default_chat_manager,
          example_skyrim_npc_character, another_example_skyrim_npc_character, monkeypatch):
    ctx = Context('w1', default_config, llm_client, default_rememberer, english_language_info)
    ctx.add_or_update_characters([example_skyrim_npc_character, another_example_skyrim_npc_character])
    conv = Conversation(ctx, default_chat_manager, default_rememberer, llm_client, None, False, False)
    speakers = [example_skyrim_npc_character, another_example_skyrim_npc_character]

    def one_line(messages, characters, queue, *a, **k):
        n = sum(1 for m in messages.get_talk_only(True) if isinstance(m, AssistantMessage))
        m = AssistantMessage(default_config)
        m.add_sentence(Sentence(SentenceContent(speakers[n % 2], f"line {n + 1}.", SentenceTypeEnum.SPEECH, False), "", 0))
        messages.add_message(m)
        queue.is_more_to_come = False

    monkeypatch.setattr(default_chat_manager, "generate_response", one_line)
    return conv, ctx

def _rebuild(conv):
    conv._Conversation__update_conversation_type()
    t = conv._Conversation__generation_thread
    if t is not None:
        t.join(5)


class TestARebuildMidChat:

    def test_one_roll_and_the_turn_cap_holds(self, default_config, llm_client, default_rememberer,
                                             english_language_info, default_chat_manager,
                                             example_skyrim_npc_character, another_example_skyrim_npc_character,
                                             monkeypatch):
        default_config.radiant_max_turns = 2
        rolls = []
        monkeypatch.setattr(random, "random", lambda: rolls.append(1) or 0.99)   # never a passing remark
        conv, ctx = _chat(default_config, llm_client, default_rememberer, english_language_info, default_chat_manager,
                          example_skyrim_npc_character, another_example_skyrim_npc_character, monkeypatch)
        first = None
        for _ in range(3):                       # three rebuilds, a line after each
            _rebuild(conv)
            first = first or conv._Conversation__conversation_type
            assert conv._Conversation__conversation_type is first
        messages = conv._Conversation__messages
        prompts = [m.text for m in messages.get_talk_only(True) if isinstance(m, UserMessage)]
        assert len(rolls) == 1, rolls
        # line 1 after the start, line 2 after "continue", and the third prompt is the end prompt
        assert prompts[-1] == default_config.radiant_end_prompt, prompts
        assert first.should_end(ctx, messages)

    def test_a_passing_remark_stays_one(self, default_config, llm_client, default_rememberer,
                                        english_language_info, default_chat_manager,
                                        example_skyrim_npc_character, another_example_skyrim_npc_character,
                                        monkeypatch):
        default_config.radiant_max_turns = 3
        monkeypatch.setattr(random, "random", lambda: 0.0)                    # always the passing remark
        conv, ctx = _chat(default_config, llm_client, default_rememberer, english_language_info, default_chat_manager,
                          example_skyrim_npc_character, another_example_skyrim_npc_character, monkeypatch)
        _rebuild(conv)
        ctype = conv._Conversation__conversation_type
        assert isinstance(ctype, radiant) and ctype.should_end(ctx, conv._Conversation__messages)
        # a context change after the remark: the chat is still the one remark, and over
        monkeypatch.setattr(random, "random", lambda: 0.99)
        conv._Conversation__messages.modify_messages("rebuilt", True, True)
        assert conv._Conversation__conversation_type.should_end(ctx, conv._Conversation__messages)
