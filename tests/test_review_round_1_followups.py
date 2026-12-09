"""Follow-ups from the review of the end-sequence and audio fixes.

Each of these is a hole left by a fix earlier the same day - the kind that
only shows up when you ask what happens if two threads arrive at once.
"""
import threading
import types

import pytest

import src.audio_backend as audio_backend


class TestTheEndSequenceGuardComesFirst:
    """The flag was moved earlier, but not early enough: `__stop_generation()`
    still ran ahead of it and blocks for up to twenty seconds waiting for a
    generation thread. Two threads entering together both got past the guard,
    both blocked there, and both produced a goodbye - the original bug, just
    narrower."""

    def _talk(self, stop_blocks_on):
        from src.conversation.conversation import Conversation
        talk = Conversation.__new__(Conversation)
        npc = types.SimpleNamespace(name="Piper", is_player_character=False,
                                    bio="", game_name="Piper")
        talk._Conversation__context = types.SimpleNamespace(
            config=types.SimpleNamespace(goodbye_npc_response="Goodbye."),
            npcs_in_conversation=types.SimpleNamespace(
                last_added_character=npc,
                get_all_characters=lambda: [npc]),
        )
        talk._Conversation__has_already_ended = False
        talk._Conversation__stt = None
        talk._Conversation__allow_mic_input = True

        class Queue:
            def __init__(self):
                self.items = []

            def clear(self):
                pass

            def put(self, item):
                self.items.append(item)

        talk._Conversation__sentences = Queue()
        talk._Conversation__output_manager = types.SimpleNamespace(
            generate_sentence=lambda content: types.SimpleNamespace(actions=[]))

        calls = []
        talk._Conversation__generate_goodbye = lambda npc, config: (
            calls.append(npc) or "Bye.")
        talk._Conversation__stop_generation = lambda: stop_blocks_on.wait(2.0)
        return talk, calls

    def test_two_threads_arriving_together_produce_one_goodbye(self):
        gate = threading.Event()
        talk, calls = self._talk(gate)

        threads = [threading.Thread(target=talk.initiate_end_sequence)
                   for _ in range(2)]
        for t in threads:
            t.start()
        # Both are now inside; release them together.
        gate.set()
        for t in threads:
            t.join(5.0)

        assert len(calls) == 1, f"goodbye generated {len(calls)} times"
        assert len(talk._Conversation__sentences.items) == 1

    def test_the_flag_is_claimed_before_anything_slow(self):
        import inspect
        from src.conversation.conversation import Conversation
        body = inspect.getsource(Conversation.initiate_end_sequence)
        flag = body.index("__has_already_ended = True")
        stop = body.index("__stop_generation()")
        assert flag < stop, "the guard is claimed after a call that can block"


class TestLastAddedCharacterAfterRemoval:
    """Removing the only NPC left `__last_added_character` pointing at the
    character that had just been removed - so the goodbye guard, which only
    checks "is this the player", waved it straight through."""

    def _character(self, name, is_player=False):
        return types.SimpleNamespace(name=name, is_player_character=is_player)

    def test_removing_the_only_npc_clears_it(self):
        from src.characters_manager import Characters
        npcs = Characters()
        piper = self._character("Piper")
        npcs.add_or_update_character(piper)
        npcs.remove_character(piper)
        assert npcs.last_added_character is None

    def test_removing_one_of_two_leaves_the_other(self):
        from src.characters_manager import Characters
        npcs = Characters()
        piper = self._character("Piper")
        cait = self._character("Cait")
        npcs.add_or_update_character(piper)
        npcs.add_or_update_character(cait)
        npcs.remove_character(cait)
        assert npcs.last_added_character is piper

    def test_the_player_alone_leaves_nobody(self):
        from src.characters_manager import Characters
        npcs = Characters()
        player = self._character("Nate", is_player=True)
        piper = self._character("Piper")
        npcs.add_or_update_character(player)
        npcs.add_or_update_character(piper)
        npcs.remove_character(piper)
        assert npcs.last_added_character is None

    def test_removing_somebody_absent_changes_nothing(self):
        from src.characters_manager import Characters
        npcs = Characters()
        piper = self._character("Piper")
        npcs.add_or_update_character(piper)
        npcs.remove_character(self._character("Nobody"))
        assert npcs.last_added_character is piper


class TestPlaybackIsProtectedToo:
    """Coordination only went one way. A mic rescan - the documented headset
    drop case - restarts PortAudio from speech recognition, and in-ear
    playback held an unregistered stream through it."""

    def test_playback_registers_while_it_plays(self, monkeypatch, tmp_path):
        import numpy as np
        import soundfile as sf
        from src.games.gameable import Gameable

        wav = tmp_path / "line.wav"
        sf.write(str(wav), np.zeros(2205, dtype=np.float32), 22050)

        seen = []

        def fake_play(data, samplerate):
            seen.append(audio_backend.has_registered_owners())

        monkeypatch.setattr("src.games.gameable.sd.play", fake_play)
        monkeypatch.setattr("src.games.gameable.sd.wait", lambda: None)
        audio_backend._owners.clear()

        Gameable.play_audio_blocking(str(wav), volume=0.5)

        assert seen == [True], "playback ran with nothing registered"
        assert not audio_backend.has_registered_owners(), "left registered"

    def test_it_unregisters_even_when_playback_fails(self, monkeypatch, tmp_path):
        import numpy as np
        import soundfile as sf
        from src.games.gameable import Gameable

        wav = tmp_path / "line.wav"
        sf.write(str(wav), np.zeros(2205, dtype=np.float32), 22050)

        monkeypatch.setattr("src.games.gameable.sd.play",
                            lambda d, s: (_ for _ in ()).throw(RuntimeError("x")))
        monkeypatch.setattr("src.games.gameable.sd.wait", lambda: None)
        monkeypatch.setattr(audio_backend, "restart", lambda: False)
        audio_backend._owners.clear()

        Gameable.play_audio_blocking(str(wav), volume=0.5)
        assert not audio_backend.has_registered_owners()


class TestStreamWorkHappensUnderTheLock:
    """Opening and closing a PortAudio stream outside the coordinator's lock
    leaves a window in which a concurrent restart tears down the backend
    around a stream that is mid-open or mid-close."""

    def test_the_lock_is_available_to_callers(self):
        assert hasattr(audio_backend, "stream_lock")
        with audio_backend.stream_lock():
            pass

    def test_start_and_stop_take_it(self):
        import inspect
        from src.stt import Transcriber
        for method in (Transcriber.start_listening, Transcriber.stop_listening):
            assert "stream_lock" in inspect.getsource(method), \
                f"{method.__name__} touches its stream unlocked"
