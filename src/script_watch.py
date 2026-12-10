"""Whether the game's scripts still run - said to the player when they seem to have stopped.

Scripts that lock each other never run again, and the lock is stored in every save made afterwards: no later
build frees such a save. The game itself says nothing, and neither did the server, which waits to be asked.

The server can tell. The VR plugin's picture of the game keeps arriving while the game runs, and the scripts are
heard from regularly: every request of a conversation, and a check for calls every few minutes when nothing runs.
A picture that keeps coming with no word from the scripts means they may have stopped. Three signs, the first of
them sure, the others not:

  - a follower was spoken to more than once, the orders to start a conversation were handed to the game, and
    nothing came of them. The game turns nobody of the player's own party down in silence. (Others it does - a
    child, a singer on stage - so orders for them are no sign.)
  - a conversation the game is in goes CONVERSATION_SECONDS without a request;
  - nothing at all for QUIET_SECONDS of time in the world. The check for calls is skipped in a fight, a scene, a
    menu and asleep, and not every menu is told by the plugin, so this can be wrong: the player is asked to try
    someone, not told to quit.

A paused game sends no picture and counts for nothing; time in a menu the plugin names is left out. The warning is
given once, with the time the scripts were last heard; when they answer again that is said too. One watch serves
the whole server from its start: a save loaded with its scripts already stopped never asks for anything, so
nothing that waits for a request may hold it.
"""
from __future__ import annotations

import datetime
import threading
import time
from typing import Callable

import src.utils as utils

logger = utils.get_logger()


def _clock(at: float) -> str:
    when = datetime.datetime.fromtimestamp(at)
    return f"{when.hour % 12 or 12}:{when.minute:02d}"


def warning_words(why: str, last_heard: float | None, sure: bool) -> str:
    """What the player is told: what was noticed, and what to do about it."""
    which = "an earlier save" if last_heard is None else f"a save from before {_clock(last_heard)}"
    if sure:
        return (f"Warning from Mantella: {why}. The game's scripts seem to have stopped. Do not save. "
                f"Quit the game and load {which}.")
    return (f"Mantella here: {why}. Speak to someone who always answers you. If they do not answer, the game's "
            f"scripts have stopped: do not save, quit the game and load {which}.")


def recovery_words() -> str:
    return "Mantella's scripts are answering again."


class ScriptWatch:
    FRESH_SECONDS = 2.0                 # pictures further apart than this: the game was paused in between
    QUIET_SECONDS = 1200.0              # time in the world with no word at all (the call check comes every 180 s)
    CONVERSATION_SECONDS = 300.0        # ... while the game is in a conversation (a request is open up to two minutes)
    ORDER_SECONDS = 20.0                # an order to start a conversation not acted on this long came to nothing
    FOLLOWER_ORDERS = 2                 # this many for followers came to nothing in a row

    def __init__(self, on_warn: Callable[[str, float | None, bool], None] | None = None,
                 on_recover: Callable[[], None] | None = None, now: Callable[[], float] = time.time):
        self.on_warn = on_warn              # (what was noticed, when the scripts were last heard, whether it is sure)
        self.on_recover = on_recover
        self._now = now
        self._lock = threading.Lock()
        self._last_picture: float | None = None
        self._quiet = 0.0                               # seconds in the world since the scripts were heard
        self._convo_quiet = 0.0                         # ... of them in the conversation running now
        self._heard_at: float | None = None             # when they were last heard (None: never)
        self._orders: list[tuple[str, float]] = []      # for a follower: (who, the quiet time it was given at)
        self._warned = False

    @property
    def warned(self) -> bool:
        """The warning has been given and the scripts have not been heard since."""
        with self._lock:
            return self._warned

    def heard(self) -> None:
        """A request from the game's scripts has arrived: they run."""
        with self._lock:
            warned, self._warned = self._warned, False
            self._quiet, self._convo_quiet, self._orders, self._heard_at = 0.0, 0.0, [], self._now()
        if warned and self.on_recover is not None:
            self.on_recover()

    def order(self, ref: str, follower: bool = False) -> None:
        """An order to start a conversation with this one was handed to the game."""
        if not follower:
            return                          # the game may turn them down in silence: no sign either way
        with self._lock:
            self._orders = (self._orders + [(str(ref), self._quiet)])[-8:]

    def picture(self, in_menu: bool = False, in_conversation: bool = False) -> None:
        """A picture of the running game has arrived from the plugin."""
        found = None
        with self._lock:
            now = self._now()
            gap = now - self._last_picture if self._last_picture is not None else 0.0
            self._last_picture = now
            counts = 0.0 < gap <= self.FRESH_SECONDS and not in_menu
            if counts:
                self._quiet += gap
            # a conversation is judged by its own time: one that starts after a fight (which skips the call
            # checks) has not yet had a chance to ask anything
            self._convo_quiet = (self._convo_quiet + (gap if counts else 0.0)) if in_conversation else 0.0
            if not self._warned:
                found = self._stopped(in_conversation)
                if found:
                    self._warned = True
            since = self._heard_at
        if found and self.on_warn is not None:
            self.on_warn(found[0], since, found[1])

    def _stopped(self, in_conversation: bool) -> tuple[str, bool] | None:
        nothing = [who for who, at in self._orders if self._quiet - at >= self.ORDER_SECONDS]
        if len(nothing) >= self.FOLLOWER_ORDERS:
            return (f"a follower was spoken to {len(nothing)} times and the game started no conversation, with no "
                    f"word from its scripts meanwhile"), True
        if in_conversation and self._convo_quiet >= self.CONVERSATION_SECONDS:
            return (f"no word from the game's scripts for {int(self._convo_quiet // 60)} minutes of a conversation",
                    False)
        if self._quiet >= self.QUIET_SECONDS:
            return f"no word from the game's scripts for {int(self._quiet // 60)} minutes", False
        return None


class Announcer:
    """Says the watch's findings to the player: in the log, and in their ear on this PC in the switchboard's voice
    - or, when no voice can be made, with beeps (three for the warning, one for the all-clear). One at a time, and
    nothing that is no longer true by the time it could be said: a voice takes seconds to make."""
    VOLUME = 0.6
    WAIT_ALLOWANCE = 10.0       # another sound may be playing in the ear first: the microphone is told for longer

    def __init__(self, config, watch: Callable[[], ScriptWatch], synth: Callable[[str], bytes] | None = None,
                 play: Callable[[str, float], None] | None = None,
                 told: Callable[[str, float], None] | None = None):
        self._config = config
        self._watch = watch                         # the watch in use now (tests give each test its own)
        self._synth = synth or self._voice
        self._play = play or self._play_file
        self._told = told or self._tell_the_microphone
        self._one_at_a_time = threading.Lock()

    def warn(self, why: str, last_heard: float | None, sure: bool) -> threading.Thread:
        words = warning_words(why, last_heard, sure)
        logger.warning(f"SCRIPTS: {words}")
        return self._say(words, "mantella_warning.wav", still=lambda: self._watch().warned, beeps=3)

    def say(self, words: str) -> threading.Thread:
        """Anything else the player must hear now (a fault in the running game)."""
        logger.warning(f"SCRIPTS: {words}")
        return self._say(words, "mantella_notice.wav", still=lambda: True, beeps=3)

    def recovered(self) -> threading.Thread:
        logger.warning(f"SCRIPTS: {recovery_words()}")
        return self._say(recovery_words(), "mantella_all_clear.wav", still=lambda: not self._watch().warned, beeps=1)

    def _say(self, words: str, file_name: str, still: Callable[[], bool], beeps: int) -> threading.Thread:
        def run():
            import os
            with self._one_at_a_time:
                path = os.path.join(str(getattr(self._config, "save_folder", "") or "."), file_name)
                try:
                    clip = self._synth(words)
                    if not still():
                        return              # overtaken while the voice was being made
                    with open(path, "wb") as f:
                        f.write(clip)
                    self._told(words, self._seconds(path, words) + self.WAIT_ALLOWANCE)
                    self._play(path, self.VOLUME)
                except Exception as e:
                    logger.warning(f"SCRIPTS: that could not be spoken ({e}); {beeps} beep(s) instead")
                    if still():
                        self._beep(beeps)
        thread = threading.Thread(target=run, daemon=True, name="script-warning")
        thread.start()
        return thread

    @staticmethod
    def _seconds(path: str, words: str) -> float:
        try:
            import wave
            with wave.open(path, "rb") as w:
                return w.getnframes() / float(w.getframerate() or 1)
        except Exception:
            return 0.45 * len(words.split())        # a format the reader does not know: spoken at an easy pace

    def _voice(self, words: str) -> bytes:
        import requests
        from src.radio_operator import OPERATOR_VOICE
        url = str(getattr(self._config, "omnivoice_url", "") or "").rstrip("/")
        made = requests.post(f"{url}/tts_to_audio", timeout=30,
                             json={"text": words, "speaker_wav": OPERATOR_VOICE, "language": "en"})
        made.raise_for_status()
        return made.content

    @staticmethod
    def _play_file(path: str, volume: float) -> None:
        from src.games.gameable import Gameable
        Gameable.play_audio_blocking(path, volume)

    @staticmethod
    def _tell_the_microphone(words: str, seconds: float) -> None:
        from src.live_link import live_link
        live_link.spoken_aloud(words, seconds)

    def _beep(self, times: int) -> None:
        try:
            import os
            from src import dial_tone
            beep = dial_tone.ensure_beep(os.path.join(str(getattr(self._config, "save_folder", "") or "."),
                                                      dial_tone.BEEP_FILE))
            for _ in range(times if beep else 0):
                self._play(str(beep), self.VOLUME)
                time.sleep(0.25)
        except Exception as e:
            logger.warning(f"SCRIPTS: nor could the beeps be played: {e}")


# the one watch of this server, from its start (see the note at the top)
watch = ScriptWatch()
_announcer: Announcer | None = None


def announce_with(config) -> Announcer:
    """What the watch finds is said to the player with this server's settings."""
    global _announcer
    announcer = Announcer(config, watch=lambda: watch)
    watch.on_warn, watch.on_recover = announcer.warn, announcer.recovered
    _announcer = announcer
    return announcer


def real_announce(words: str) -> None:
    """Says it to the player with the server's announcer; only logged when there is none."""
    if _announcer is not None:
        _announcer.say(words)
    else:
        logger.warning(f"SCRIPTS: {words}")


announce = real_announce
