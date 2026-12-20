"""Restarting PortAudio must not orphan the microphone.

In-ear playback restarted the audio backend on its error path, from a daemon
thread, while speech recognition held a live InputStream. PortAudio is
process-global, so that tore the mic out from under it - and silently: the
callback stopped firing, the running flag stayed True, and every turn
afterwards reported a silence timeout with nothing logged.
"""
import pathlib

import pytest

import src.audio_backend as audio_backend


class Owner:
    def __init__(self, reopen_raises=None, close_raises=None):
        self.closed = 0
        self.reopened = 0
        self.order = []
        self._reopen_raises = reopen_raises
        self._close_raises = close_raises

    def close_for_restart(self):
        self.closed += 1
        self.order.append("close")
        if self._close_raises:
            raise self._close_raises

    def reopen_after_restart(self):
        self.reopened += 1
        self.order.append("reopen")
        if self._reopen_raises:
            raise self._reopen_raises


@pytest.fixture(autouse=True)
def clean_registry():
    audio_backend._owners.clear()
    yield
    audio_backend._owners.clear()


@pytest.fixture
def fake_sd(monkeypatch):
    calls = []
    monkeypatch.setattr(audio_backend.sd, "_terminate",
                        lambda: calls.append("terminate"))
    monkeypatch.setattr(audio_backend.sd, "_initialize",
                        lambda: calls.append("initialize"))
    return calls


class TestRestart:

    def test_it_cycles_the_backend(self, fake_sd):
        assert audio_backend.restart() is True
        assert fake_sd == ["terminate", "initialize"]

    def test_a_registered_stream_is_closed_first_and_reopened_after(self, fake_sd):
        owner = Owner()
        audio_backend.register_stream_owner(owner)
        audio_backend.restart()
        assert owner.order == ["close", "reopen"]

    def test_every_owner_is_reopened(self, fake_sd):
        owners = [Owner() for _ in range(3)]
        for owner in owners:
            audio_backend.register_stream_owner(owner)
        audio_backend.restart()
        assert all(o.reopened == 1 for o in owners)

    def test_an_unregistered_owner_is_left_alone(self, fake_sd):
        owner = Owner()
        audio_backend.register_stream_owner(owner)
        audio_backend.unregister_stream_owner(owner)
        audio_backend.restart()
        assert owner.closed == 0 and owner.reopened == 0

    def test_registering_twice_only_counts_once(self, fake_sd):
        owner = Owner()
        audio_backend.register_stream_owner(owner)
        audio_backend.register_stream_owner(owner)
        audio_backend.restart()
        assert owner.reopened == 1

    def test_unregistering_something_absent_is_safe(self):
        audio_backend.unregister_stream_owner(Owner())


class TestNothingIsLeftClosed:
    """Leaving the microphone shut is worse than a failed restart."""

    def test_a_failing_reopen_does_not_stop_the_others(self, fake_sd):
        bad = Owner(reopen_raises=RuntimeError("no device"))
        good = Owner()
        audio_backend.register_stream_owner(bad)
        audio_backend.register_stream_owner(good)
        audio_backend.restart()
        assert good.reopened == 1

    def test_a_failing_close_still_lets_the_restart_happen(self, fake_sd):
        owner = Owner(close_raises=RuntimeError("already gone"))
        audio_backend.register_stream_owner(owner)
        assert audio_backend.restart() is True
        assert owner.reopened == 1

    def test_streams_are_reopened_even_when_the_restart_fails(self, monkeypatch):
        monkeypatch.setattr(audio_backend.sd, "_terminate",
                            lambda: (_ for _ in ()).throw(RuntimeError("boom")))
        monkeypatch.setattr(audio_backend.sd, "_initialize", lambda: None)
        owner = Owner()
        audio_backend.register_stream_owner(owner)
        assert audio_backend.restart() is False
        assert owner.reopened == 1, "microphone left closed after a failed restart"

    def test_a_restart_asked_for_during_a_restart_does_not_deadlock(self, fake_sd):
        class Reentrant(Owner):
            def reopen_after_restart(self):
                super().reopen_after_restart()
                if self.reopened == 1:
                    audio_backend.restart()

        owner = Reentrant()
        audio_backend.register_stream_owner(owner)
        audio_backend.restart()
        assert owner.reopened >= 1


class TestNobodyElseTearsDownTheBackend:
    """The whole point is that there is one place this can happen."""

    @pytest.mark.parametrize("module", [
        "src/games/gameable.py",
        "src/stt.py",
    ])
    def test_no_direct_teardown(self, module):
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / module).read_text(encoding="utf-8")
        assert "sd._terminate()" not in source, \
            f"{module} tears down global PortAudio behind everyone's back"


class TestSpeechRecognitionRegistersItsStream:
    """A coordinator protects nothing if the one live stream in the process
    never tells it that it exists."""

    def test_the_stt_offers_the_two_hooks(self):
        from src.stt import Transcriber
        assert callable(getattr(Transcriber, "close_for_restart", None))
        assert callable(getattr(Transcriber, "reopen_after_restart", None))

    def test_it_registers_while_listening_and_not_after(self):
        import inspect
        from src.stt import Transcriber
        start = inspect.getsource(Transcriber.start_listening)
        stop = inspect.getsource(Transcriber.stop_listening)
        assert "register_stream_owner" in start
        assert "unregister_stream_owner" in stop

    def test_closing_for_a_restart_drops_the_stream(self):
        from src.stt import Transcriber
        stt = Transcriber.__new__(Transcriber)

        class Stream:
            def __init__(self):
                self.stopped = self.closed = 0

            def stop(self):
                self.stopped += 1

            def close(self):
                self.closed += 1

        stream = Stream()
        stt._stream = stream
        stt._running = True
        Transcriber.close_for_restart(stt)
        assert stream.stopped == 1 and stream.closed == 1
        assert stt._stream is None

    def test_closing_twice_is_safe(self):
        from src.stt import Transcriber
        stt = Transcriber.__new__(Transcriber)
        stt._stream = None
        stt._running = True
        Transcriber.close_for_restart(stt)
        Transcriber.close_for_restart(stt)

    def test_it_does_not_reopen_if_it_had_stopped_listening(self):
        from src.stt import Transcriber
        stt = Transcriber.__new__(Transcriber)
        stt._stream = None
        stt._running = False
        Transcriber.reopen_after_restart(stt)
        assert stt._stream is None

    def test_it_is_still_registered_after_reopening(self, monkeypatch):
        # _open_input_stream unregisters before asking for a restart, to
        # avoid recursing into itself. It must come back on the register
        # afterwards, or the next restart silently invalidates the mic
        # again - the exact bug this was all built to stop.
        from src.stt import Transcriber
        stt = Transcriber.__new__(Transcriber)
        stt._stream = None
        stt._running = True

        class Stream:
            def start(self):
                pass

        monkeypatch.setattr(Transcriber, "_open_input_stream",
                            lambda self: Stream())
        audio_backend._owners.clear()
        Transcriber.reopen_after_restart(stt)
        assert stt in audio_backend._owners

    def test_a_failed_reopen_leaves_nothing_registered(self, monkeypatch):
        from src.stt import Transcriber
        stt = Transcriber.__new__(Transcriber)
        stt._stream = None
        stt._running = True
        monkeypatch.setattr(Transcriber, "_open_input_stream", lambda self: None)
        audio_backend._owners.clear()
        Transcriber.reopen_after_restart(stt)
        assert stt not in audio_backend._owners
        assert stt._running is False


class TestPlaybackLockIsPrivateAgain:
    """Playback must not share the coordinator's RLock: sd.wait() can wedge
    without returning - a survivable playback-only fault on its own - and
    holding the shared lock through it deadlocks the mic and every turn.
    With a private lock a wedged line silences playback only. The rare
    restart-vs-play native race is accepted."""

    def test_playback_uses_its_own_lock_not_the_coordinators(self):
        import pathlib as _pl
        src = (_pl.Path(__file__).resolve().parent.parent
               / "src/games/gameable.py").read_text(encoding="utf-8")
        assert "_audio_lock = threading.Lock()" in src
        body = src[src.index("def play_audio_blocking"):]
        body = body[:body.index("def play_audio_async")]
        assert "with Gameable._audio_lock:" in body
        assert "audio_backend.stream_lock()" not in body.split("sd.play(data")[0]
