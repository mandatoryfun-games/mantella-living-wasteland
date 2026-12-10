"""Ending a conversation must happen exactly once, and be said by an NPC.

`initiate_end_sequence` guarded on `__has_already_ended`, but only set that
flag at the very END of the method - after generating the goodbye (an LLM
round trip) and synthesising it (TTS). For those several seconds the guard
was still False, so a second entry generated a second goodbye and queued a
second end-conversation action.

That window is reachable: the game polls while the player is saying
goodbye, and if the reply is slow enough that Papyrus gives up and asks
again, the second ask lands inside it.

Separately, the parting line was taken from `last_added_character` with no
check that it is an NPC. After a radiant conversation the player is the
last added character, so the goodbye was synthesised in the player's own
voice.
"""
import types

import pytest

from src.conversation.conversation import Conversation


class FakeQueue:
    def __init__(self):
        self.items = []
        self.cleared = 0

    def clear(self):
        self.cleared += 1

    def put(self, item):
        self.items.append(item)


class FakeOutput:
    def __init__(self):
        self.generated = []

    def generate_sentence(self, content):
        self.generated.append(content)
        return types.SimpleNamespace(actions=[], content=content)


def character(name, is_player=False):
    return types.SimpleNamespace(name=name, is_player_character=is_player,
                                 bio="", game_name=name)


def build(last_added, npcs=None, on_goodbye=None):
    """A Conversation with only the parts the end sequence touches."""
    talk = Conversation.__new__(Conversation)
    npcs = npcs if npcs is not None else [last_added]
    collection = types.SimpleNamespace(
        last_added_character=last_added,
        get_all_characters=lambda: list(npcs),
    )
    talk._Conversation__context = types.SimpleNamespace(
        config=types.SimpleNamespace(goodbye_npc_response="Goodbye., Farewell."),
        npcs_in_conversation=collection,
    )
    talk._Conversation__has_already_ended = False
    talk._Conversation__sentences = FakeQueue()
    talk._Conversation__output_manager = FakeOutput()
    talk._Conversation__stt = None
    talk._Conversation__allow_mic_input = True
    talk._Conversation__stop_generation = lambda: None

    calls = []

    def goodbye(npc, config):
        calls.append(npc)
        if on_goodbye:
            on_goodbye(talk)
        return "Take care."

    talk._Conversation__generate_goodbye = goodbye
    return talk, calls


class TestItRunsOnce:

    def test_a_second_call_does_nothing(self):
        talk, calls = build(character("Piper"))
        talk.initiate_end_sequence()
        talk.initiate_end_sequence()
        assert len(calls) == 1
        assert len(talk._Conversation__sentences.items) == 1

    def test_a_call_arriving_during_the_slow_part_is_refused(self):
        # The flag must be set BEFORE the LLM round trip, not after it.
        def reenter(talk):
            talk.initiate_end_sequence()

        talk, calls = build(character("Piper"), on_goodbye=reenter)
        talk.initiate_end_sequence()
        assert len(calls) == 1, f"goodbye generated {len(calls)} times"
        assert len(talk._Conversation__sentences.items) == 1

    def test_only_one_end_conversation_action_is_queued(self):
        def reenter(talk):
            talk.initiate_end_sequence()

        talk, _ = build(character("Piper"), on_goodbye=reenter)
        talk.initiate_end_sequence()
        from src.http.communication_constants import communication_constants as cc
        actions = [a for s in talk._Conversation__sentences.items
                   for a in s.actions
                   if a.get("identifier") == cc.ACTION_ENDCONVERSATION]
        assert len(actions) == 1

    def test_the_flag_is_set_even_when_there_is_no_npc(self):
        talk, calls = build(None, npcs=[])
        talk.initiate_end_sequence()
        assert talk._Conversation__has_already_ended
        assert not calls


class TestThePlayerNeverSaysGoodbye:

    def test_the_player_being_last_added_does_not_get_the_line(self):
        player = character("Nate", is_player=True)
        piper = character("Piper")
        talk, calls = build(player, npcs=[piper, player])
        talk.initiate_end_sequence()
        assert calls == [piper], "the goodbye must come from an NPC"

    def test_with_only_the_player_present_nobody_speaks(self):
        player = character("Nate", is_player=True)
        talk, calls = build(player, npcs=[player])
        talk.initiate_end_sequence()
        assert not calls
        assert talk._Conversation__has_already_ended

    def test_an_npc_last_added_is_still_the_one_who_speaks(self):
        piper = character("Piper")
        cait = character("Cait")
        talk, calls = build(cait, npcs=[piper, cait])
        talk.initiate_end_sequence()
        assert calls == [cait]
