"""Talking over an NPC delivers the line, not a stage direction.

With long NPC replies, an always-on mic and a short pause that splits the
player's own sentence in two, exchange after exchange carried the in-game
event "Interrupting...". The model did what it was told and the NPC kept
complaining that they could not finish a sentence.

Rule: an interruption stops the NPC's remaining lines (that part stays);
it adds NO event to the prompt. The player's words are the whole message.
"""
from types import SimpleNamespace

from src.conversation.conversation import Conversation
from src.llm.messages import UserMessage


def _conversation(interrupting: bool):
    conv = Conversation.__new__(Conversation)
    ctx = SimpleNamespace(
        get_context_ingame_events=lambda: [],
        clear_context_ingame_events=lambda: None,
        config=SimpleNamespace(max_count_events=5),
    )
    conv._Conversation__context = ctx
    conv._Conversation__is_player_interrupting = interrupting
    return conv


def _message():
    return UserMessage(None, "when there's no power there.")


class TestAnInterruptionIsNotAnEvent:

    def test_no_interrupting_event_reaches_the_prompt(self):
        conv = _conversation(interrupting=True)
        msg = conv.update_game_events(_message())
        assert msg.count_ingame_events() == 0
        assert "Interrupting" not in msg.get_ingame_events_text()

    def test_the_flag_is_still_consumed(self):
        conv = _conversation(interrupting=True)
        conv.update_game_events(_message())
        assert conv._Conversation__is_player_interrupting is False

    def test_the_word_is_gone_from_the_source(self):
        import inspect
        assert "Interrupting..." not in inspect.getsource(Conversation.update_game_events)
