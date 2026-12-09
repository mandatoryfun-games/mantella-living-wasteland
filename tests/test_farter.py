"""The farter easter egg: one settler in 100, a fart in front of their line."""
import random
from types import SimpleNamespace

import numpy as np
import soundfile as sf

from src import farter
from src.tts import prefix_sound


def _npc(ref_id, name="Edna Blunt", race="HumanRace", generic=True, game_name="Settler"):
    return SimpleNamespace(ref_id=ref_id, name=name, prompt_name=name, race=race, game_name=game_name,
                           is_generic_npc=generic, is_player_character=False)


def _a_farter_id():
    for i in range(100000):
        ref = f"{i:08X}"
        if farter.is_farter(_npc(ref)):
            return ref
    raise AssertionError("no farter in 100000 ids")


def test_about_one_settler_in_a_hundred():
    hits = sum(farter.is_farter(_npc(f"{i:08X}")) for i in range(20000))
    assert 120 < hits < 290


def test_never_a_child_a_named_npc_or_a_raider():
    ref = _a_farter_id()
    assert farter.is_farter(_npc(ref))
    assert not farter.is_farter(_npc(ref, race="HumanChildRace"))
    assert not farter.is_farter(_npc(ref, generic=False, game_name="Piper"))
    assert not farter.is_farter(_npc(ref, game_name="Raider Scum"))


def test_a_settler_named_by_the_registry_still_counts():
    # the registry names a settler and clears is_generic_npc (fallout4.py);
    # only the game's own name "Settler" still marks them
    assert farter.is_farter(_npc(_a_farter_id(), generic=False, game_name="Settler"))


def test_roll_gives_a_note_then_the_sample_once(monkeypatch):
    farter._state.pending.clear()
    farter._state.last.clear()
    npc = _npc(_a_farter_id())
    rng = random.Random(1)
    monkeypatch.setattr(farter, "FART_CHANCE", 1.0)
    note = farter.roll([npc], now=1000.0, rng=rng)
    assert note and "Edna Blunt" in note
    assert farter.take("Edna Blunt", now=1001.0) is not None
    assert farter.take("Edna Blunt", now=1002.0) is None
    # cooldown: not again straight away
    assert farter.roll([npc], now=1010.0, rng=rng) is None


def test_an_unused_fart_expires(monkeypatch):
    farter._state.pending.clear()
    farter._state.last.clear()
    monkeypatch.setattr(farter, "FART_CHANCE", 1.0)
    farter.roll([_npc(_a_farter_id())], now=0.0, rng=random.Random(2))
    assert farter.take("Edna Blunt", now=farter.PENDING_SECONDS + 1) is None


def test_prepend_keeps_the_voice_format(tmp_path):
    voice = tmp_path / "out.wav"
    sf.write(voice, (0.3 * np.sin(np.arange(24000) / 10)).astype("float32"), 24000, subtype="PCM_16")
    fart = farter.samples()[0]
    prefix_sound.prepend(str(voice), fart)
    info = sf.info(str(voice))
    assert info.samplerate == 24000 and info.subtype == "PCM_16" and info.channels == 1
    assert info.duration > 1.0 + prefix_sound.GAP_SECONDS


def test_radiant_small_talk_gets_the_fart_too(monkeypatch, default_context, default_config):
    from src.conversation.conversation_type import radiant
    seen = {}

    def fake_roll(npcs):
        seen["called"] = True
        return "Edna Blunt lets out a loud fart"
    monkeypatch.setattr(farter, "roll", fake_roll)

    from src.llm.message_thread import message_thread
    conv = radiant(default_config)
    message = conv.get_user_message(default_context, message_thread(default_config, "system"))
    assert seen.get("called") and "loud fart" in message.text
