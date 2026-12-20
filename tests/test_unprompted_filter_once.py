"""A silence turn reports only events worth speaking up for. That filter is for that turn: left on, it
dropped the results of the next action from the reply that waited for them."""
from src.llm.messages import UserMessage
from src.event_priority import worth_an_unprompted_line

ROUTINE = "The player gave Guard a Stimpak."
RESULT = "Guard looked at the sunset."


def test_the_turn_after_a_silence_hears_everything(default_conversation, default_config):
    assert not worth_an_unprompted_line(ROUTINE)
    conv = default_conversation
    conv._Conversation__unprompted_turn = True                 # a silence turn
    conv.context.add_ingame_event(ROUTINE)
    first = conv.update_game_events(UserMessage(default_config, "(A minute goes by.)", "Dragonborn", True))
    assert ROUTINE not in first.get_ingame_events_text()
    assert not worth_an_unprompted_line(RESULT)
    conv.context.add_ingame_event(RESULT)                      # the result of an action, next turn
    second = conv.update_game_events(UserMessage(default_config, "", "Dragonborn", True))
    assert RESULT in second.get_ingame_events_text()
