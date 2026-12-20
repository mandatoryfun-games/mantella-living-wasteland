"""A microphone for tests: the player's words are queued by the test, the waits are real.

Stands in for src.stt.Transcriber in the game manager (monkeypatch src.game_manager.Transcriber). Only
what the conversation and the game manager use: start/stop listening, the blocking read with its silence
timeout, and the flags for speech in progress or waiting.
"""
import threading
import time


class ScriptedTranscriber:
    last: "ScriptedTranscriber | None" = None
    LONGEST_WAIT = 10.0          # a read with no silence timeout gives up here rather than hang a test

    def __init__(self, *args, **kwargs):
        self.__lines: list[str] = []
        self.__changed = threading.Condition()
        self.__listening = False
        self.__stopped = False
        self.__woken = False
        self.waiting = threading.Event()        # set while a read is blocked on the mic
        self.speaking = False                   # speech in progress (has_player_spoken)
        self.prompt = ""
        self.line_playing_until = 0.0
        self.reads: list[str | None] = []
        self.kept_open = 0                      # stop_listening(between_turns=True) calls: the mic stayed open
        self.hard_stops = 0
        ScriptedTranscriber.last = self

    # --- the test's side ---------------------------------------------------------
    def say(self, text: str) -> None:
        with self.__changed:
            self.__lines.append(text)
            self.__changed.notify_all()

    # --- the transcriber's side -----------------------------------------------------
    @property
    def is_listening(self) -> bool:
        return self.__listening

    @property
    def has_player_spoken(self) -> bool:
        return self.speaking

    @property
    def has_pending_transcription(self) -> bool:
        return bool(self.__lines)

    def npc_line_playing_until(self, until: float, text: str = "") -> None:
        self.line_playing_until = until
        self.line_words = text

    def start_listening(self, prompt: str = "") -> None:
        with self.__changed:
            self.prompt = prompt or ""
            self.__listening = True
            self.__stopped = False

    def wake(self) -> bool:
        with self.__changed:
            if not self.waiting.is_set():
                return False
            self.__woken = True
            self.__changed.notify_all()
            return True

    def set_prompt(self, prompt: str, force: bool = False, in_conversation: bool = True) -> None:
        self.prompt = prompt or ""

    def stop_listening(self, between_turns: bool = False) -> None:
        with self.__changed:
            if between_turns and self.__listening:
                self.kept_open += 1
                return
            self.hard_stops += 1
            self.__listening = False
            self.__stopped = True
            self.__changed.notify_all()

    def get_latest_transcription(self, silence_timeout: float = 0, quiet: bool = False) -> str | None:
        limit = silence_timeout if silence_timeout and silence_timeout > 0 else self.LONGEST_WAIT
        deadline = time.time() + limit
        with self.__changed:
            self.waiting.set()
            try:
                while not self.__lines and not self.__stopped and not self.__woken:
                    left = deadline - time.time()
                    if left <= 0:
                        break
                    self.__changed.wait(left)
                text = self.__lines.pop(0) if self.__lines else None
            finally:
                self.__woken = False
                self.waiting.clear()
        self.reads.append(text)
        return text
