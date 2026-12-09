"""One place that may restart PortAudio, and everyone it affects.

PortAudio is process-global. Tearing it down invalidates EVERY open stream,
not just the one whose owner asked for the restart - and two unrelated
places were calling `sd._terminate()` directly: speech recognition when a
mic changed identity, and in-ear playback when its output stream wedged.

Playback runs on a daemon thread while the microphone stream is live, so a
single faulted radio line could tear the mic out from under speech
recognition. Nothing noticed: the callback simply stopped firing, `_running`
stayed True, and every turn afterwards reported a silence timeout with
nothing logged.

So a restart goes through here. Owners of a live stream register themselves,
are asked to close before the teardown, and to reopen afterwards.
"""
from contextlib import contextmanager
from threading import RLock

import sounddevice as sd

import src.utils as utils

logger = utils.get_logger()

# Reentrant: an owner's close/reopen may itself ask for a restart, and that
# must not deadlock.
_lock = RLock()
_owners: list = []


@contextmanager
def stream_lock():
    """Hold off a backend restart while opening or closing a stream.

    Without it there is a window in which a restart tears PortAudio down
    around a stream that is mid-open or mid-close - a native use-after-free
    rather than a Python error.
    """
    with _lock:
        yield


def register_stream_owner(owner) -> None:
    """Register something holding a live PortAudio stream.

    `owner` needs `close_for_restart()` and `reopen_after_restart()`.
    """
    with _lock:
        if owner not in _owners:
            _owners.append(owner)


def unregister_stream_owner(owner) -> None:
    with _lock:
        if owner in _owners:
            _owners.remove(owner)


def has_registered_owners() -> bool:
    with _lock:
        return bool(_owners)


def restart() -> bool:
    """Tear PortAudio down and bring it back, taking every stream with it.

    Returns whether the backend came back. Never raises: the callers are
    error paths that must carry on either way.
    """
    with _lock:
        owners = list(_owners)
        for owner in owners:
            try:
                owner.close_for_restart()
            except Exception as e:
                logger.warning(f"Audio restart: could not close a stream first: {e}")
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:
            logger.warning(f"Audio restart failed: {e}")
            return False
        finally:
            # Reopened even if the restart itself failed - leaving the
            # microphone closed is the worse outcome of the two.
            for owner in owners:
                try:
                    owner.reopen_after_restart()
                except Exception as e:
                    logger.warning(f"Audio restart: could not reopen a stream: {e}")
        logger.info("Audio backend restarted")
        return True
