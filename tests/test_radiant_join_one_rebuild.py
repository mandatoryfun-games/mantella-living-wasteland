"""Joining a chat between two NPCs rebuilds the prompt once."""
import logging

from src.conversation.context import Context
from src.conversation.conversation import Conversation


def test_one_rebuild(default_config, llm_client, default_rememberer, english_language_info, default_chat_manager,
                     example_skyrim_npc_character, another_example_skyrim_npc_character,
                     example_skyrim_player_character, monkeypatch, caplog):
    ctx = Context('w1', default_config, llm_client, default_rememberer, english_language_info)
    ctx.seed_cached_player_character(example_skyrim_player_character)
    ctx.add_or_update_characters([example_skyrim_npc_character, another_example_skyrim_npc_character])
    conv = Conversation(ctx, default_chat_manager, default_rememberer, llm_client, None, False, False)
    monkeypatch.setattr(default_chat_manager, "generate_response",
                        lambda messages, characters, queue, *a, **k: setattr(queue, "is_more_to_come", False))
    conv._Conversation__update_conversation_type()
    caplog.clear()
    with caplog.at_level(logging.INFO):
        conv.handle_radiant_player_speech("What are you two talking about?")
        t = conv._Conversation__generation_thread
        if t is not None:
            t.join(5)
    rebuilds = [r for r in caplog.records if "Generating new prompt" in r.getMessage()]
    assert len(rebuilds) == 1, [r.getMessage() for r in rebuilds]
