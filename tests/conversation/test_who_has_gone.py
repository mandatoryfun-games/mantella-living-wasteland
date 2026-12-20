"""Someone who has left the conversation stays gone in what the characters are told.

"X has left the conversation" went out once, with the next line. The lines they had said were still in the
conversation, and a minute later the others asked them questions again ("Della, how are you finding the
accommodations?") - twice in one evening, with two different people.
"""
from src.character_manager import Character
from src.conversation.context import Context


def _gone_section(context: Context) -> str:
    text = context.get_game_context()
    start = text.find("=== WHO HAS GONE ===")
    return text[start:].split("\n===")[0] if start >= 0 else ""


def test_who_left_is_named_in_every_prompt_after(default_context: Context, example_skyrim_player_character: Character,
                                                 example_skyrim_npc_character: Character,
                                                 another_example_skyrim_npc_character: Character):
    default_context.add_or_update_characters([example_skyrim_player_character, example_skyrim_npc_character,
                                              another_example_skyrim_npc_character])
    default_context.add_or_update_characters([example_skyrim_player_character, example_skyrim_npc_character])
    default_context.clear_context_ingame_events()           # the one-off note has gone out
    gone = _gone_section(default_context)
    assert "Lydia" in gone and "Guard" not in gone
    assert _gone_section(default_context) == gone           # and is there the next time too


def test_who_comes_back_is_not_gone(default_context: Context, example_skyrim_player_character: Character,
                                    example_skyrim_npc_character: Character,
                                    another_example_skyrim_npc_character: Character):
    everyone = [example_skyrim_player_character, example_skyrim_npc_character, another_example_skyrim_npc_character]
    default_context.add_or_update_characters(everyone)
    default_context.add_or_update_characters(everyone[:2])
    default_context.add_or_update_characters(everyone)
    assert _gone_section(default_context) == ""


def test_nobody_gone_no_section(default_context: Context):
    assert _gone_section(default_context) == ""
