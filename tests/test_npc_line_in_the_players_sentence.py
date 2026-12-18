"""A line that plays while the player is mid-sentence is not part of what the player said.

In game, on a radio call, the player was still talking when the answer to their sentence before began to play in
their ear: "and repelled 40 synths, roughly.  Oh no, I'm so sorry." went to the model as the player's words - the
last sentence was the NPC's own line. Sound during a line is held back only when it would START a sentence; one
already being spoken takes the line in with it. The words of a line that played while the sentence was being
spoken are taken out again, in front of it or behind it. A line that had ended before the player spoke is not:
repeating someone's words back to them is the player's own.
"""
import time

import pytest

import src.stt as stt_mod
from tests.test_open_mic_join import called  # noqa: F401  (a conversation by microphone)
from tests.test_stt_capture import INTERRUPTION, go_quiet, mic, speak  # noqa: F401  (the capture harness)


@pytest.fixture(autouse=True)
def _no_tool_speech(monkeypatch):
    import src.live_link as live_module
    monkeypatch.setattr(live_module, "live_link", live_module.LiveLink())


class TestALineThatPlaysWhileThePlayerIsMidSentence:

    def test_its_words_behind_the_players_are_taken_out(self, mic):
        mic.heard = ["and repelled 40 synths, roughly.  Oh no, I'm so sorry."]
        speak(mic)                                                      # the player is already talking
        mic.npc_line_playing_until(time.time() + 1.0, "Oh no... I'm so sorry.")
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "and repelled 40 synths, roughly."

    def test_its_words_in_front_of_the_players_are_taken_out(self, mic):
        mic.heard = ["I can't even imagine the mess. Yeah, it took us all night"]
        mic.npc_line_playing_until(time.time() + 2.0, "I can't even imagine the mess.")
        speak(mic, 6, probability=0.97)                                 # the player cuts in on the line
        time.sleep(INTERRUPTION * 1.5)
        speak(mic, 6, probability=0.97)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Yeah, it took us all night"

    def test_as_speech_to_text_made_of_them(self, mic):
        mic.heard = ["We lost one guard Just try to take it easy for a bit all right"]
        speak(mic)
        mic.npc_line_playing_until(time.time() + 1.0, "Just... try to take it easy for a bit, alright?")
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "We lost one guard"

    def test_nothing_but_the_line_is_nobody_speaking(self, mic):
        mic.heard = ["Oh no, I'm so sorry."]
        speak(mic)
        mic.npc_line_playing_until(time.time() + 1.0, "Oh no... I'm so sorry.")
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) is None


class TestThePlayersOwnWordsStay:

    def test_a_line_that_had_ended_before_they_spoke_is_theirs_to_repeat(self, mic):
        mic.heard = ["Yeah, that's completely insane"]
        mic.npc_line_playing_until(time.time() + 0.1, "That's completely insane.")
        time.sleep(0.1 + stt_mod.Transcriber.NPC_AUDIO_MARGIN + 1.0)
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Yeah, that's completely insane"

    def test_a_word_or_two_of_a_line_is_never_judged(self, mic):
        mic.heard = ["Right. I'll go and look"]
        speak(mic)
        mic.npc_line_playing_until(time.time() + 1.0, "Right.")
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Right. I'll go and look"

    def test_a_line_told_without_its_words_changes_nothing(self, mic):
        mic.heard = ["and repelled 40 synths, roughly.  Oh no, I'm so sorry."]
        speak(mic)
        mic.npc_line_playing_until(time.time() + 1.0)
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "and repelled 40 synths, roughly.  Oh no, I'm so sorry."

    def test_the_next_sentence_is_not_judged_by_an_old_line(self, mic):
        mic.heard = ["first thing", "Oh no, I'm so sorry about that"]
        speak(mic)
        mic.npc_line_playing_until(time.time() + 0.3, "Oh no... I'm so sorry.")
        speak(mic, 10)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "first thing"
        time.sleep(0.3 + stt_mod.Transcriber.NPC_AUDIO_MARGIN + 1.0)
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Oh no, I'm so sorry about that"


class TestTheConversationTellsTheMicrophoneTheWords:

    def test_a_line_handed_to_the_game_is_told_with_its_words(self, called):
        gm, stt, link, asked, start, lydia = called            # the guard's greeting has been handed over
        assert stt.line_words.strip() == "Right."
        assert stt.line_playing_until > 0


class TestASentenceNobodyRead:

    def test_closing_the_microphone_forgets_where_it_began(self, mic, monkeypatch):
        """Left behind, it made everything played since part of the next sentence's time."""
        import src.audio_backend as audio_backend
        monkeypatch.setattr(audio_backend, "unregister_stream_owner", lambda owner: None)
        speak(mic)
        assert mic._sentence_from > 0
        mic._stream = None
        try:
            mic.stop_listening()
        except Exception:
            pass                        # the harness has no audio stream to close
        assert mic._sentence_from == 0.0


class TestOnlyALineThatPlayedWhileTheySpoke:
    """Found by a review of the change: the time the sentence was spoken in was open at both ends. A noise that
    came to nothing was kept as where the next sentence began, and a reply that started after the player had
    finished - the sentence still unread - was taken out of it."""

    def test_a_noise_that_came_to_nothing_is_not_where_the_next_sentence_began(self, mic):
        mic.heard = ["", "Yes, I want to come with you."]
        speak(mic)                                                      # a cough: nothing is made of it
        go_quiet(mic)
        mic.npc_line_playing_until(time.time() + 0.2, "Do you want to come with me?")
        time.sleep(0.2 + stt_mod.Transcriber.NPC_AUDIO_MARGIN + 1.0)   # the line has ended
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "Yes, I want to come with you."

    def test_a_line_that_began_after_they_had_finished_is_not_taken_out(self, mic):
        mic.heard = ["I mean the Third Rail"]
        speak(mic)
        go_quiet(mic)                                                   # said, and not read yet
        time.sleep(0.2)
        mic.npc_line_playing_until(time.time() + 2.0, "The Third Rail is down the stairs.")
        assert mic.get_latest_transcription(silence_timeout=1) == "I mean the Third Rail"

    def test_a_cough_after_the_sentence_does_not_move_its_end(self, mic):
        """Found by a second review: a noise that came to nothing, heard after the sentence and before it was
        read, was taken for more of the sentence - and the reply that had begun meanwhile was cut out of it."""
        mic.heard = ["I mean the Third Rail", ""]
        speak(mic)
        go_quiet(mic)                                                   # said, and not read yet
        time.sleep(0.2)
        mic.npc_line_playing_until(time.time() + 2.0, "The Third Rail is down the stairs.")
        time.sleep(0.3)
        speak(mic, 6, probability=0.97)                                 # a cough over the line, loud enough to be heard
        time.sleep(INTERRUPTION * 1.5)
        speak(mic, 6, probability=0.97)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "I mean the Third Rail"

    def test_the_sentence_ended_when_the_speech_did_not_when_it_was_written_down(self, mic):
        """A recogniser that takes its time: the line that began while the words were being written down did not
        play while they were spoken."""
        def slow(audio):
            time.sleep(0.8)
            return "I mean the Third Rail"
        mic._transcribe = slow
        speak(mic)
        go_quiet(mic)                                                   # the speech is over; it is being written down
        mic.npc_line_playing_until(time.time() + 2.0, "The Third Rail is down the stairs.")
        assert mic.get_latest_transcription(silence_timeout=3) == "I mean the Third Rail"

    def test_a_sentence_cut_by_the_listen_timeout_has_its_own_end(self, mic):
        """Found by a third review: cut off for running too long, a sentence was given the end of the sentence
        before it, and a line that played during it was no longer taken out."""
        mic.heard = ["first thing", "and repelled 40 synths, roughly.  Oh no, I'm so sorry."]
        speak(mic)
        go_quiet(mic)
        assert mic.get_latest_transcription(silence_timeout=1) == "first thing"
        time.sleep(0.5)
        mic.listen_timeout = 0.6                                        # seconds of sound before a sentence is cut
        speak(mic, 5)
        mic.npc_line_playing_until(time.time() + 1.0, "Oh no... I'm so sorry.")
        speak(mic, 40)
        assert mic.get_latest_transcription(silence_timeout=1) == "and repelled 40 synths, roughly."
