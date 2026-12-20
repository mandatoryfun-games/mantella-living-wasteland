"""Open mic, phase 2: the microphone stays open while no conversation runs, and what it hears is only logged.

Mantella's microphone listened only inside a conversation, so an always-open mic could be judged only on what was
said there. Between conversations this keeps the same microphone open - while the game's picture arrives over the
live link, so not at the menu, paused, or with the headset off - and logs each thing heard. The speech-to-text hands
every transcription to the live link itself (src/live_link.py), which logs who an open mic would send it to; nothing
acts on it. A conversation takes the microphone back at once: asked to yield, the wait in progress is woken and the
microphone closed, and it is not reopened here until the conversation is over or its start has had its time.
"""
from __future__ import annotations

import threading
import time
import weakref
from typing import Callable

from src import utils

logger = utils.get_logger()


class IdleMic:
    WAIT_SECONDS = 2.0          # one wait for speech; the checks above it run between waits
    YIELD_SECONDS = 20.0        # after yielding: not reopened this long (a conversation start is being built)
    REST_SECONDS = 0.25         # between steps with nothing to do
    NO_MIC_SECONDS = 30.0       # no input device: not tried again this long (each try restarts the sound system)
    _all_started: "weakref.WeakSet[IdleMic]" = weakref.WeakSet()     # every listener going round (see stop)

    def __init__(self, get_stt: Callable[[], object | None], in_conversation: Callable[[], bool],
                 link_fresh: Callable[[], bool], now: Callable[[], float] = time.time,
                 on_holding: Callable[[bool], None] | None = None, prompt: Callable[[], str] | None = None):
        self._on_holding = on_holding   # told when the microphone becomes, or stops being, this one's
        self._prompt = prompt           # the recogniser's hint: the names of those in earshot, asked each round
        self._get_stt = get_stt
        self._in_conversation = in_conversation
        self._link_fresh = link_fresh
        self._now = now
        self._holding = False           # this opened the microphone (never closes one a conversation opened)
        self._yield_until = 0.0
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._waiting_on = None         # the speech-to-text whose wait is in progress here
        self._stopped = False
        self._no_mic_until = 0.0

    def step(self) -> str | None:
        """One round: what was heard, or None. Lets go of the microphone when it is not this one's to hold."""
        if self._in_conversation() or not self._link_fresh() or self._now() < self._yield_until:
            self._let_go()
            return None
        stt = self._get_stt()
        if stt is None:
            return None                 # the game has not set the microphone up yet (the first conversation does)
        with self._lock:
            if self._now() < self._yield_until:
                return None
            if not stt.is_listening:
                if self._now() < self._no_mic_until:
                    return None
                stt.start_listening("")
                if not stt.is_listening:
                    # no microphone found: tried three times a second, each try restarted the sound system
                    self._no_mic_until = self._now() + self.NO_MIC_SECONDS
                    logger.info(f"IDLE mic: no microphone to open - tried again in {self.NO_MIC_SECONDS:.0f} s")
                    return None
                self._holding = True
                self._tell_holding(True)
                logger.info("IDLE mic: listening between conversations")
            if self._prompt is not None:
                # a conversation is begun by calling someone over: without their names "Hey Codsworth" came
                # back "Hey Cotterworth". Asked each round, as people come and go.
                stt.set_prompt(self._prompt(), in_conversation=False)
            self._waiting_on = stt
        try:
            text = stt.get_latest_transcription(silence_timeout=self.WAIT_SECONDS, quiet=True)
        finally:
            self._waiting_on = None
        if self._in_conversation() or self._now() < self._yield_until:
            return None                 # a conversation began meanwhile: what arrived is its own
        if text and text.strip():
            logger.info(f'IDLE mic: heard "{text.strip()}"')
            return text
        return None

    def yield_for_conversation(self) -> None:
        """A conversation is starting: the microphone is its own from now."""
        with self._lock:
            self._yield_until = self._now() + self.YIELD_SECONDS
            stt = self._waiting_on or (self._get_stt() if self._holding else None)
            if stt is not None:
                try:
                    stt.wake()              # ends a wait in progress; nothing when none is
                except Exception:
                    pass
            self._let_go_locked()

    def _let_go(self) -> None:
        with self._lock:
            self._let_go_locked()

    def _let_go_locked(self) -> None:
        if not self._holding:
            return
        self._holding = False
        self._tell_holding(False)
        stt = self._get_stt()
        if stt is not None and not self._in_conversation():
            try:
                stt.stop_listening()
            except Exception as e:
                logger.debug(f"IDLE mic: the microphone could not be closed: {e}")
        logger.info("IDLE mic: microphone handed back")

    def _tell_holding(self, holding: bool) -> None:
        if self._on_holding is not None:
            try:
                self._on_holding(holding)
            except Exception:
                pass

    def start(self) -> None:
        if self._thread is not None:
            return

        def loop():
            while not self._stopped:
                try:
                    heard = self.step()
                except Exception as e:
                    logger.warning(f"IDLE mic: a round failed ({e}); trying again")
                    heard = None
                    time.sleep(2.0)
                if heard is None:
                    time.sleep(self.REST_SECONDS)

        self._thread = threading.Thread(target=loop, daemon=True, name="idle-mic")
        IdleMic._all_started.add(self)
        self._thread.start()

    def stop(self) -> None:
        """Ends the listener after its current round and lets go of the microphone. A server keeps its one
        listener for as long as it runs; the test suite builds hundreds of servers, and every listener once
        started went round for the rest of the run."""
        self._stopped = True
        self._let_go()

    @classmethod
    def started(cls) -> list["IdleMic"]:
        return list(cls._all_started)
