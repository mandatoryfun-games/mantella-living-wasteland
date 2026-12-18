"""A newcomer mid-reply must not inherit the old prompt's voice.

A second NPC joins a one-NPC conversation while the first NPC's reply is
still playing, so the prompt rebuild is deferred. The player then speaks -
by MIC. The typed-input path applies the deferred rebuild before answering;
the mic path checked before transcription, when the text was still empty,
and never again. So the answer was generated on the first NPC's single-NPC
prompt (no speaker prefixes) with the newcomer as the default speaker: the
first NPC's lines came out in the newcomer's voice.

Rule: once the mic has produced the player's words, a pending prompt
rebuild is applied before the reply is generated, exactly as for typed
input.
"""
import inspect

from src.conversation.conversation import Conversation


def test_the_mic_branch_applies_the_deferred_rebuild_after_transcription():
    src = inspect.getsource(Conversation.process_player_input)
    typed = src.index("Applying deferred prompt regeneration on player input")
    stt_done = src.index("Player STT complete")
    tail = src[stt_done:]
    assert "__pending_prompt_regen" in tail, "no deferred-rebuild check after transcription"
    assert "__update_conversation_type()" in tail
    assert typed < stt_done, "the typed-input check must stay where it is"
