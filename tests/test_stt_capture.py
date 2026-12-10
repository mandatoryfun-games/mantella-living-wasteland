"""The mic capture loop, driven without hardware: a voiceline's own sound at the mic is not the player, a pause
mid-sentence does not lose the first half, and "Pilot <misheard>" is the one pilot in the conversation."""
import queue
import threading
import time

import numpy as np
import pytest

from src import stt as stt_mod

PAUSE = 0.05            # the loop's pause threshold in the tests
INTERRUPTION = 0.1      # how long loud speech must last to count as the player talking over a line


class FakeVAD:
    """The chunk's first sample carries the speech probability the test wants the detector to see."""

    def __init__(self, rate):
        pass

    def process(self, chunk):
        return float(chunk[0])


@pytest.fixture
def mic(monkeypatch):
    monkeypatch.setattr(stt_mod, "SileroVAD", FakeVAD)
    t = object.__new__(stt_mod.Transcriber)
    t._lock = threading.Lock()
    t._audio_queue = queue.Queue()
    t._audio_buffer = np.array([], dtype=np.float32)
    t._speech_detected = False
    t._speech_start_time = 0.0
    t._speech_end_time = 0
    t._last_update_time = 0
    t._current_transcription = ""
    t._transcription_ready = threading.Event()
    t._consecutive_empty_count = 0
    t._max_consecutive_empty = 10
    t._npc_audio_until = 0.0
    t._strong_since = None
    t._weak_since = None
    t._held_run_since = None
    t._held_gap_since = None
    t._fitted_prompt = ("", "")
    t._hold_logged = False
    t._pilot_name = ""
    t._prompt_names = set()
    t._name_corrections = {}
    t._usual_level = 0.0
    t._held_level = 0.0
    t.audio_threshold = 0.5
    t.pause_threshold = PAUSE
    t.listen_timeout = 30
    t.proactive_mic_mode = False
    t.loglevel = 23
    t.interruption_delay = INTERRUPTION
    t.refresh_freq = 1000
    t.min_refresh_secs = 1
    t.vad = FakeVAD(16000)
    t._Transcriber__save_mic_input = False
    t._Transcriber__processing_audio_error_count = 0
    t._Transcriber__mic_input_process_error_count = 0
    t._Transcriber__warning_frequency = 100
    t.heard = []
    t._transcribe = lambda audio: t.heard.pop(0) if t.heard else f"{len(audio) // 512} chunks"
    t._running = True
    threading.Thread(target=t._process_audio, daemon=True).start()
    yield t
    t._running = False


def feed(t, probability, chunks, level=0.1):
    for _ in range(chunks):
        chunk = np.full(512, level, dtype=np.float32)
        chunk[0] = probability
        t._audio_queue.put((chunk, None))
    time.sleep(0.05)


def speak(t, chunks=10, probability=0.95, level=0.1):
    feed(t, probability, chunks, level)


def go_quiet(t):
    time.sleep(PAUSE * 3)
    feed(t, 0.0, 12)
    time.sleep(0.1)


class TestAVoicelinePlaying:

    def test_its_sound_at_the_mic_is_not_the_player(self, mic):
        mic.npc_line_playing_until(time.time() + 0.8)
        speak(mic, 20, probability=0.7)         # a line through the headset: clear to the detector, not loud
        go_quiet(mic)
        assert not mic._transcription_ready.is_set()
        assert mic._audio_buffer.size <= mic.HOLD_LOOKBACK_SECONDS * 16000

    def test_after_the_line_the_player_is_heard_again(self, mic):
        mic.npc_line_playing_until(time.time() + 0.3)
        speak(mic, 10, probability=0.7)
        time.sleep(0.9)
        speak(mic, 10)
        go_quiet(mic)
        assert mic._transcription_ready.is_set() and mic._current_transcription

    def test_loud_sustained_speech_over_the_line_is_the_player(self, mic):
        mic.npc_line_playing_until(time.time() + 2.0)
        speak(mic, 6, probability=0.97)
        time.sleep(INTERRUPTION * 1.5)
        speak(mic, 6, probability=0.97)
        assert mic._speech_detected
        go_quiet(mic)
        assert mic._transcription_ready.is_set() and mic._current_transcription

    def test_speech_with_dips_between_words_is_the_player(self, mic):
        """Speech dips below the clear-speech mark between words; each dip started the count again, and
        nearly everything said over a line was held back (a radio line in the ear at Kingsport)."""
        mic.npc_line_playing_until(time.time() + 3.0)
        for _ in range(8):
            feed(mic, 0.97, 2)                  # a word
            feed(mic, 0.6, 1)                   # the dip between words: speech, but not that clear
        assert mic._speech_detected
        go_quiet(mic)
        assert mic._transcription_ready.is_set() and mic._current_transcription

    def test_the_lines_own_voice_is_quieter_than_the_player_and_stays_held(self, mic):
        speak(mic)                                   # the player's own sentence sets their usual level (0.1)
        go_quiet(mic)
        mic.get_latest_transcription(silence_timeout=1)
        assert mic._usual_level > 0
        mic.npc_line_playing_until(time.time() + 2.0)
        speak(mic, 6, probability=0.97, level=0.02)  # clear to the detector, a fifth of the player's loudness
        time.sleep(INTERRUPTION * 1.5)
        speak(mic, 6, probability=0.97, level=0.02)
        assert not mic._speech_detected
        speak(mic, 6, probability=0.97, level=0.1)   # the player, at their usual level
        time.sleep(INTERRUPTION * 1.5)
        speak(mic, 6, probability=0.97, level=0.1)
        assert mic._speech_detected

    def test_a_short_loud_burst_over_the_line_is_not(self, mic):
        mic.npc_line_playing_until(time.time() + 2.0)
        speak(mic, 2, probability=0.97)        # one plosive from the line, not sustained
        time.sleep(INTERRUPTION * 1.5)
        feed(mic, 0.0, 3)
        assert not mic._speech_detected


class TestAPauseMidSentence:

    def test_the_second_half_joins_the_first_while_nobody_has_read_it(self, mic):
        mic.heard = ["Pilot Oakes, I want you", "to land at the helipad."]
        speak(mic)
        go_quiet(mic)
        assert mic._transcription_ready.is_set()
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Pilot Oakes, I want you to land at the helipad."

    def test_a_chunk_that_transcribes_to_nothing_keeps_the_unread_sentence(self, mic):
        mic.heard = ["Where did he go", ""]
        speak(mic)
        go_quiet(mic)
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Where did he go"

    def test_the_same_sentence_said_twice_before_anyone_read_it_is_kept_once(self, mic):
        mic.heard = ["Heather, take a seat", "Heather, take a seat"]
        speak(mic)
        go_quiet(mic)
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Heather, take a seat"

    def test_once_read_the_next_sentence_stands_alone(self, mic):
        mic.heard = ["first", "second"]
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "first"
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "second"


class TestThePilotsName:

    def corrector(self, prompt):
        t = object.__new__(stt_mod.Transcriber)
        t.loglevel = 23
        t._name_corrections = {}
        t._prompt_names, t._pilot_name = stt_mod.Transcriber._people_in_prompt(prompt)
        return t

    def test_a_misheard_pilot_is_the_one_pilot_in_the_conversation(self):
        t = self.corrector("Heather, Pilot Oakes, Covenant. Vault-Tec, Nuka-Cola, Commonwealth.")
        assert t._apply_name_corrections("I'm looking for Pilot irks") == "I'm looking for Pilot Oakes"
        assert t._apply_name_corrections("Pilot Oaks, land here") == "Pilot Oakes, land here"

    def test_the_pilots_own_name_and_other_people_stay(self):
        t = self.corrector("Heather, Pilot Oakes, Covenant.")
        assert t._apply_name_corrections("Pilot Oakes, take us up") == "Pilot Oakes, take us up"
        assert t._apply_name_corrections("Pilot Heather is not a thing") == "Pilot Heather is not a thing"

    def test_pilot_followed_by_an_ordinary_word_is_left_alone(self):
        t = self.corrector("Heather, Pilot Oakes, Covenant.")
        assert t._apply_name_corrections("He's not in his pilot chair") == "He's not in his pilot chair"
        assert t._apply_name_corrections("the pilot is late") == "the pilot is late"

    def test_two_pilots_present_means_no_guessing(self):
        t = self.corrector("Pilot Oakes, Pilot Hayes, Covenant.")
        assert t._apply_name_corrections("I'm looking for Pilot irks") == "I'm looking for Pilot irks"


class TestProactiveMode:
    """Proactive mode re-transcribes while the player talks. The refresh wrote the sentence in progress
    over a finished one nobody had read yet."""

    def test_the_unread_sentence_stays_in_front(self, mic):
        mic.proactive_mic_mode = True
        mic.refresh_freq = 2
        saying = {"now": "Where did he go"}
        mic._transcribe = lambda audio: saying["now"]
        speak(mic)
        go_quiet(mic)
        assert mic._transcription_ready.is_set()
        saying["now"] = "over the bridge"
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Where did he go over the bridge"

    def test_a_sentence_cut_by_the_listen_timeout_is_not_said_twice(self, mic):
        """The timeout stored the whole sentence on top of the refreshed one in progress: "Where did he go
        over the bridge over the bridge"."""
        mic.proactive_mic_mode = True
        mic.refresh_freq = 2
        saying = {"now": "Where did he go"}
        mic._transcribe = lambda audio: saying["now"]
        speak(mic)
        go_quiet(mic)
        # the words are in the audio up to the cut; the few chunks after it hold none
        cut = {"done": False}
        reset = mic._reset_state

        def reset_at_the_cut():
            cut["done"] = True
            reset()
        mic._reset_state = reset_at_the_cut
        mic._transcribe = lambda audio: "" if cut["done"] else "over the bridge"
        mic.listen_timeout = 0.5
        speak(mic, 20)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Where did he go over the bridge"


class TestNoiseAndTheSilenceWait:
    """Noise woke the wait with nothing transcribed; each wake-up started the silence over."""

    def test_the_silence_still_ends(self, mic):
        stop = threading.Event()

        def noise():
            while not stop.is_set():
                time.sleep(0.2)
                mic._transcription_ready.set()          # a burst that transcribed to nothing

        threading.Thread(target=noise, daemon=True).start()
        began = time.time()
        try:
            assert mic.get_latest_transcription(silence_timeout=1.0) is None
        finally:
            stop.set()
        assert time.time() - began < 2.5


class TestSpeechStartedDuringTheWait:
    """The silence wait breaks off when the player starts talking; that is no noise, and the turn must not end
    as a silence while they are still speaking."""

    def test_the_sentence_is_waited_for(self, mic):
        mic.heard = ["I was saying something long"]
        result = {}

        def reader():
            result["text"] = mic.get_latest_transcription(silence_timeout=0.6)

        t = threading.Thread(target=reader)
        t.start()
        time.sleep(0.3)
        speak(mic, chunks=10)                 # speech starts inside the silence window...
        time.sleep(0.6)                       # ...and goes on past it
        speak(mic, chunks=10)
        go_quiet(mic)
        t.join(5)
        assert result.get("text") == "I was saying something long", result


class TestANameHeardWrongWhenAddressed:
    """"Hey Currie," / "All right, Kerry, you can..." to Curie: the sound-alike name of someone in the
    conversation, where the player speaks to someone. Ordinary words stay."""

    def _t(self):
        t = object.__new__(stt_mod.Transcriber)
        prompt = "Curie, Pilot Oakes, Finch Farm. Vault-Tec, Nuka-Cola"
        t.loglevel = 23
        t._name_corrections = t._build_name_corrections(prompt)
        t._prompt_names, t._pilot_name = t._people_in_prompt(prompt)
        t._present_names = t._present_people(prompt)
        return t

    @pytest.mark.parametrize("heard, meant", [
        ("Hey Currie, jump in the Power Armor", "Hey Curie, jump in the Power Armor"),
        ("All right, Kerry, you can jump out of the power armor", "All right, Curie, you can jump out of the power armor"),
        ("Kerry, wait here.", "Curie, wait here."),
        ("Good to see you, Kerry.", "Good to see you, Curie."),
        ("Okay, Oaks, take us up.", "Okay, Oakes, take us up."),
    ])
    def test_corrected(self, heard, meant):
        assert self._t()._apply_name_corrections(heard) == meant

    @pytest.mark.parametrize("heard, meant", [
        ("I'm heading to the bar, Currie. I'll see you later", "I'm heading to the bar, Curie. I'll see you later"),
        ("Save some of that stew for Kerry.", "Save some of that stew for Curie."),
        ("Can you ask his Oakes to land us there?", "Can you ask Pilot Oakes to land us there?"),
        ("Tell Currie we're leaving.", "Tell Curie we're leaving."),
    ])
    def test_corrected_anywhere_in_the_line(self, heard, meant):
        """The fix only looked at a line's edges: "Currie" mid-sentence and "for Kerry" went to the model as
        strangers, and the NPC asked who that was."""
        assert self._t()._apply_name_corrections(heard) == meant

    @pytest.mark.parametrize("line", ["Take this to Concord, then we rest.", "We should talk to Carla about it.",
                                      "This is his Oakley rifle.", "Let's go to Diamond City."])
    def test_mid_line_words_that_are_not_her_stay(self, line):
        assert self._t()._apply_name_corrections(line) == line

    @pytest.mark.parametrize("line", ["Carry the box over there", "Thanks, Cait.", "Thanks, Erics.",
                                      "Hey Curie, coming to meet Sheffield"])
    def test_left_alone(self, line):
        assert self._t()._apply_name_corrections(line) == line

    @pytest.mark.parametrize("line", ["Sure, let's go.", "Sorry, I missed that.", "Fine, we'll walk.",
                                      "Great, thanks.", "Cool, see you there."])
    def test_a_line_opening_on_a_common_word_keeps_it(self, line):
        """Every line opens on a capital: with Sarah, Finn, Garrett and Kyle present those openers became names."""
        t = object.__new__(stt_mod.Transcriber)
        prompt = "Sarah, Finn, Garrett, Kyle, Diamond City. Vault-Tec"
        t.loglevel = 23
        t._name_corrections = t._build_name_corrections(prompt)
        t._prompt_names, t._pilot_name = t._people_in_prompt(prompt)
        t._present_names = t._present_people(prompt)
        assert t._apply_name_corrections(line) == line


class TestASentenceThatTranscribedToNothing:
    """A sentence that transcribed to nothing left the ready event set with nothing behind it. The next
    sentence woke the reader at once; it took the empty result for noise and cleared the speech flag in the
    middle of that sentence, whose first second was dropped ("Speech detected" twice, 16 times in an hour)."""

    def test_the_next_sentence_is_whole(self, mic):
        lengths = []
        heard = iter(["", "Curie, get in the power armor"])
        mic._transcribe = lambda audio: (lengths.append(len(audio)), next(heard, ""))[1]
        speak(mic, 10)                       # a quiet word Whisper made nothing of
        go_quiet(mic)
        speak(mic, 25)                       # the next sentence begins (0.8 s of it)...
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("text", mic.get_latest_transcription(silence_timeout=5)))
        t.start()                            # ...and the reader arrives while it is in progress
        time.sleep(0.3)
        speak(mic, 25)
        go_quiet(mic)
        t.join(5)
        assert result.get("text") == "Curie, get in the power armor"
        assert lengths[-1] >= 50 * 512, lengths     # all of it, not the half second a reset left

    def test_a_reader_who_saw_it_begin_is_not_left_waiting(self, mic):
        """The reader saw speech begin and waits for its end with no timeout. Woken only for text, a cough
        left it waiting forever: no silence reply, and a settler chat stalled on the game thread."""
        mic._transcribe = lambda audio: ""
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("text", mic.get_latest_transcription(silence_timeout=1)),
                             daemon=True)    # a reader left waiting must not hold the test run open
        t.start()
        time.sleep(0.1)
        for _ in range(25):
            speak(mic, 2)                    # a second and a quarter of sound: the reader's wait slice ends
        go_quiet(mic)                        # while it goes on - and then Whisper made nothing of it
        for _ in range(6):
            go_quiet(mic)                    # a second of quiet goes by at the mic
        t.join(4)
        assert not t.is_alive(), "the reader is still waiting after the silence timeout"
        assert result.get("text") is None


class TestAPauseInsideASentence:
    """The first half was returned at the pause and the mic stopped on the second half: "You're", then
    "Art." as a new line."""

    def test_the_reader_waits_for_the_rest(self, mic):
        heard = iter(["You're already", "wearing it"])
        def slow(audio):
            time.sleep(0.3)                  # Whisper on the first half, while the player goes on
            return next(heard, "")
        mic._transcribe = slow
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("text", mic.get_latest_transcription(silence_timeout=5)))
        t.start()
        time.sleep(0.1)
        speak(mic, 15)
        time.sleep(PAUSE * 3)
        feed(mic, 0.0, 8)                    # the pause ends the first half
        speak(mic, 15)                       # the rest of the sentence
        for _ in range(4):
            go_quiet(mic)                    # silence keeps coming, as at a real mic
        t.join(5)
        assert result.get("text") == "You're already wearing it"


class TestSpeechThatBeganDuringTheLine:
    """Held back as the line's own sound until it outlasted the line, then kept from only half a second
    back: "Curie, get in the power armor" came through as "Power Armor."."""

    def test_kept_from_where_it_began(self, mic):
        lengths = []
        mic._transcribe = lambda audio: (lengths.append(len(audio)), "Curie, get in the power armor")[1]
        mic.npc_line_playing_until(time.time() + 1.0)
        speak(mic, 20, probability=0.7)      # the player, clearly speech but not clear enough to barge in
        time.sleep(1.5)                      # the line ends
        speak(mic, 10, probability=0.7)
        go_quiet(mic)
        assert mic._transcription_ready.is_set()
        assert lengths[-1] >= 30 * 512, lengths

    def test_the_lines_own_voice_through_the_headset_is_not_where_it_began(self, mic):
        """The run was anchored on any speech-like sound during the line, the line's own voice through the
        headset included: an answer right after the line was handed to Whisper with the NPC's last words in
        front of it. Only sound as loud as the player starts the run."""
        lengths = []
        mic._transcribe = lambda audio: (lengths.append(len(audio)), "Yes.")[1]
        mic._usual_level = 0.2
        mic.npc_line_playing_until(time.time() + 1.0)
        feed(mic, 0.7, 60, level=0.05)       # two seconds of the line, quiet at the mic
        time.sleep(1.5)                      # the line ends
        speak(mic, 10, probability=0.95, level=0.2)
        go_quiet(mic)
        assert mic._transcription_ready.is_set()
        assert 10 * 512 <= lengths[-1] <= (stt_mod.Transcriber.LOOKBACK_CHUNKS + 24) * 512, lengths     # the lookback, not the line


class TestTheDetectorIsKept:

    def test_a_sentence_end_keeps_the_same_detector(self, mic):
        """A new detector was loaded from disk after every sentence, under the lock: the stream overflowed."""
        vad = mic.vad
        speak(mic)
        go_quiet(mic)
        assert mic.vad is vad


class TestAnOverflowedChunk:

    def test_is_still_heard(self, mic):
        """The overflow flag means frames were lost BEFORE the chunk; the chunk itself was dropped too."""
        for _ in range(10):
            chunk = np.full(512, 0.1, dtype=np.float32)
            chunk[0] = 0.95
            mic._audio_queue.put((chunk, "input overflow"))
        time.sleep(0.1)
        assert mic._speech_detected


class TestTheMicStaysOpenBetweenTurns:
    """The mic was closed when the player's line was taken and opened again when the reply played - every turn.
    It came back with an empty buffer, so a sentence already under way lost its first word ("Take off" -> "Off."),
    and while the model thought nothing was heard at all. Between turns the stream now stays open."""

    @staticmethod
    def _open(mic):
        mic._stream = None
        mic._running = True
        mic._processing_thread = threading.current_thread()   # alive, as the reader thread is in the game

    def test_speech_right_after_the_players_turn_is_heard_whole(self, mic):
        self._open(mic)
        mic.heard = ["Take us to the Castle", "Take off"]
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=2) == "Take us to the Castle"
        mic.stop_listening(between_turns=True)             # the seam: the reply is generated now
        assert mic._running and mic.is_listening
        speak(mic, 10)                                     # the player goes on at once
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=2) == "Take off"

    def test_the_conversations_end_still_closes_it(self, mic):
        self._open(mic)
        mic._processing_thread = None
        mic.stop_listening()
        assert not mic._running

    def test_a_new_name_reaches_whisper_without_a_restart(self, mic):
        mic._stream = None
        mic.prompt = "Curie, Spectacle Island."
        mic.set_prompt("Curie, Piper, Spectacle Island.")
        assert mic.prompt == "Curie, Piper, Spectacle Island." and "Piper" in mic._present_names


class TestAWakeForAnNpcTurn:
    """A companion walked up mid-conversation: the mic wait ends so they greet at once - but never over a line
    the player is saying."""

    def _read_in_background(self, mic, out):
        mic._stream = None
        mic._running = True
        mic._processing_thread = threading.current_thread()
        t = threading.Thread(target=lambda: out.append(mic.get_latest_transcription(silence_timeout=0)), daemon=True)
        t.start()
        for _ in range(100):
            if getattr(mic, "_reading", False):
                break
            time.sleep(0.01)
        return t

    def test_a_quiet_wait_ends_at_once(self, mic):
        out = []
        t = self._read_in_background(mic, out)
        assert mic.wake()
        t.join(2)
        assert not t.is_alive() and out == [None]
        assert mic._running                                  # the mic itself stays open

    def test_a_line_being_said_is_finished_first(self, mic):
        mic.heard = ["Piper, over here"]
        out = []
        t = self._read_in_background(mic, out)
        speak(mic, 10)                                       # the player is talking
        mic.wake()
        go_quiet(mic)
        t.join(3)
        assert out == ["Piper, over here"]

    def test_no_wait_no_wake(self, mic):
        assert mic.wake() is False


class TestALineHeardInAnotherLanguage:
    """With the language pinned to English, Whisper still turned a quiet clip into "und wir hätten ihnen Zeit" and
    the join put it in front of the player's "See you later". Letters outside the English alphabet mark it."""

    def _heard(self, mic, text):
        # the fixture stands in for _transcribe itself; this drives the real one with Whisper's answer faked
        mic.stt_service = "whisper"
        mic.prompt = ""
        mic.whisper_transcribe = lambda audio, prompt: text
        mic.transcription_times = []
        return stt_mod.Transcriber._transcribe(mic, np.zeros(16000, dtype=np.float32))

    def test_is_discarded(self, mic):
        assert self._heard(mic, "und wir hätten ihnen Zeit.") == ""

    def test_english_with_curly_quotes_is_kept(self, mic):
        assert self._heard(mic, "“See you later,” Curie – we’re off.").startswith("“See you later")


class TestThePromptFitsWhatWhisperKeeps:

    def test_a_long_prompt_keeps_its_head(self):
        """faster-whisper keeps the LAST tokens of a long prompt: the names at the start were the ones lost."""
        from types import SimpleNamespace
        t = object.__new__(stt_mod.Transcriber)
        t.loglevel = 23
        t._fitted_prompt = ("", "")

        class Tok:
            def encode(self, text):
                return SimpleNamespace(ids=list(range(len(text.split()))))      # one token per word
        t.transcribe_model = SimpleNamespace(hf_tokenizer=Tok())
        t.WHISPER_PROMPT_TOKENS = 6
        assert t._fit_prompt("Curie, Pilot Oakes, Sanctuary Hills. mirelurk, deathclaw, raider") == \
            "Curie, Pilot Oakes, Sanctuary Hills. mirelurk"
        assert t._fit_prompt("Curie, mirelurk") == "Curie, mirelurk"

    def test_a_first_term_over_the_budget_on_its_own_is_still_sent(self):
        from types import SimpleNamespace
        t = object.__new__(stt_mod.Transcriber)
        t.loglevel = 23
        t._fitted_prompt = ("", "")

        class Tok:
            def encode(self, text):
                return SimpleNamespace(ids=list(range(len(text.split()))))
        t.transcribe_model = SimpleNamespace(hf_tokenizer=Tok())
        t.WHISPER_PROMPT_TOKENS = 3
        assert t._fit_prompt("Pilot Oakes of Sanctuary Hills, Curie") == "Pilot Oakes of Sanctuary Hills"
