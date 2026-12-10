"""Knowing when to speak on a radio call.

In an ordinary conversation the game plays a short cue - the "cough" - when
the microphone opens, because the mic takes between 2 and 8 seconds to
actually start listening and without a signal the player talks into nothing.

Radio calls suppressed that cue on the reasoning that the switchboard's own
question ("who are you calling?") said the same thing. That holds for the
first turn and fails immediately afterwards: once connected there is no
question, no cue and no line, so the player sits in silence wondering
whether the handset worked: the operator asks for a name, then a long
silence until the player says something.

So the radio gets its own cue - a beep, which is the same idea in the
channel's own language - and it fires whenever the mic opens on a call, not
just once.
"""
import pathlib
import wave

import pytest


class TestTheBeep:

    def test_it_is_generated_on_demand(self, tmp_path):
        from src.dial_tone import ensure_beep
        path = ensure_beep(tmp_path / "beep.wav")
        assert path.is_file()

    def test_it_is_short_enough_not_to_be_in_the_way(self, tmp_path):
        from src.dial_tone import ensure_beep
        path = ensure_beep(tmp_path / "beep.wav")
        with wave.open(str(path)) as w:
            seconds = w.getnframes() / w.getframerate()
        # Long enough to register as a deliberate "your turn" tone. 0.14s
        # was too short to mean anything - it read as a blip out of nowhere
        # rather than a cue.
        assert 0.30 <= seconds <= 0.8, seconds

    def test_it_is_not_the_ring_tone(self, tmp_path):
        from src.dial_tone import ensure_beep, ensure_dial_tone
        beep = ensure_beep(tmp_path / "beep.wav").read_bytes()
        ring = ensure_dial_tone(tmp_path / "ring.wav").read_bytes()
        assert beep != ring, "the cue must not sound like the call ringing"

    def test_it_is_only_generated_once(self, tmp_path):
        from src.dial_tone import ensure_beep
        path = ensure_beep(tmp_path / "beep.wav")
        stamp = path.stat().st_mtime_ns
        assert ensure_beep(tmp_path / "beep.wav").stat().st_mtime_ns == stamp

    def test_a_bad_path_does_not_raise(self, tmp_path):
        from src.dial_tone import ensure_beep
        target = tmp_path / "beep.wav"
        target.mkdir()
        assert ensure_beep(target) is None


class TestItFiresWhenTheMicOpens:

    def test_listening_on_a_call_plays_the_cue(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation)
        assert "__cue_microphone" in source, \
            "nothing signals the player to speak on a radio call"

    def test_every_mic_open_goes_through_the_cue(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation)
        direct = source.count("__stt.start_listening(")
        cued = source.count("__cue_microphone(")
        assert cued >= direct, (
            f"{direct} places open the mic but only {cued} cue it")

    def test_the_cue_is_silent_outside_a_radio_call(self):
        from src.conversation.conversation import Conversation
        played = []
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = _context(radio_call=False)
        talk._Conversation__game = _game(played)
        Conversation._Conversation__cue_microphone(talk)
        assert played == [], "the ordinary cough cue already covers this"

    def test_the_cue_sounds_while_the_operator_waits_for_a_name(self):
        # Narrowed: the beep is the operator's tone only, not an
        # every-turn noise - see TestTheBeepBelongsToTheOperatorOnly.
        from src.conversation.conversation import Conversation
        played = []
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = _context(radio_call=True)
        talk._Conversation__game = _game(played)
        talk.radio_cue_wanted = lambda: True
        Conversation._Conversation__cue_microphone(talk)
        assert len(played) == 1

    def test_the_cue_is_silent_once_a_contact_answered(self):
        from src.conversation.conversation import Conversation
        played = []
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = _context(radio_call=True)
        talk._Conversation__game = _game(played)
        talk.radio_cue_wanted = lambda: False
        Conversation._Conversation__cue_microphone(talk)
        assert played == []

    def test_a_failure_to_beep_never_breaks_the_turn(self):
        from src.conversation.conversation import Conversation
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = _context(radio_call=True)
        talk.radio_cue_wanted = lambda: True

        class Broken:
            @staticmethod
            def play_audio_async(path, volume=0.5):
                raise RuntimeError("no audio device")

        talk._Conversation__game = Broken()
        Conversation._Conversation__cue_microphone(talk)      # must not raise


def _context(radio_call: bool):
    import types
    return types.SimpleNamespace(
        is_radio_call=lambda: radio_call,
        config=types.SimpleNamespace(save_folder=str(pathlib.Path.cwd())),
    )


def _game(played: list):
    class Game:
        @staticmethod
        def play_audio_async(path, volume=0.5):
            played.append(path)
    return Game()


class TestTheGreetingIsShortAgain:
    """Reading every contact out on every call gets long as the book grows.
    The operator asks; the list is for when an answer was not understood."""

    def test_the_greeting_does_not_list_everyone(self):
        from src.radio_operator import RadioOperator

        class Book:
            def names(self):
                return [f"Settler {i}" for i in range(20)]

        greeting = RadioOperator().greet(Book())
        assert "Settler 0" not in greeting
        assert len(greeting) < 60, greeting

    def test_the_retry_still_says_who_is_reachable(self):
        from src.radio_operator import RadioOperator

        class Book:
            def names(self):
                return ["Cait", "Piper"]

            def match(self, spoken):
                return None

        result = RadioOperator().hail("qqqq", Book())
        assert "Cait" in result.line

    def test_a_long_book_is_trimmed_in_the_retry_too(self):
        from src.radio_operator import RadioOperator

        class Book:
            def names(self):
                return [f"Settler {i}" for i in range(30)]

            def match(self, spoken):
                return None

        line = RadioOperator().hail("qqqq", Book()).line
        assert len(line) < 200, f"{len(line)} chars is a speech, not a prompt"


class TestConnectingIsAnnounced:
    """Silence after a successful dial reads as a failed one."""

    def test_connecting_says_something(self):
        from src.radio_operator import RadioOperator
        assert RadioOperator.CONNECTING.strip()

    def test_the_contact_still_speaks_first(self):
        # The announcement must not replace the callee answering - that was
        # the original silence, just moved a step later.
        import inspect
        from src.conversation.conversation import Conversation
        from src.game_manager import GameStateManager
        # The dial is a ring: "Connecting." goes out, the
        # game reports on the contact, and _resolve_ring puts the call
        # through - swap, then rebuild, then the contact answers for
        # themselves (see test_radio_dead_contact for the ring itself).
        resolve = inspect.getsource(GameStateManager._resolve_ring)
        assert resolve.index("self._apply_dial(persona") < resolve.index("talk.connect_dialled_contact()")
        connect = inspect.getsource(Conversation.connect_dialled_contact)
        assert connect.index("__update_conversation_type()") < connect.index("__start_generating_npc_sentences()")


class TestTheTonesAreReadyBeforeTheFirstCall:
    """Generating a wav on the request path adds delay to exactly the moment
    the player is already waiting through - the gap between using the
    handset and hearing it ring."""

    def test_startup_prepares_them(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager.__init__)
        assert "prepare_radio_audio" in source

    def test_preparing_makes_both_files(self, tmp_path):
        from src.dial_tone import prepare_radio_audio
        prepare_radio_audio(tmp_path)
        assert (tmp_path / "dial_tone.wav").is_file()
        assert (tmp_path / "radio_beep.wav").is_file()

    def test_preparing_twice_is_harmless(self, tmp_path):
        from src.dial_tone import prepare_radio_audio
        prepare_radio_audio(tmp_path)
        prepare_radio_audio(tmp_path)

    def test_an_unwritable_folder_does_not_stop_startup(self, tmp_path):
        from src.dial_tone import prepare_radio_audio
        blocked = tmp_path / "blocked"
        blocked.write_text("this is a file, not a folder", encoding="utf-8")
        prepare_radio_audio(blocked)      # must not raise


class TestTheOperatorSaysConnectingNotTheContact:
    """The contact, not the operator, said "Connecting".

    The switchboard line has to be SYNTHESISED while the relay is still
    wearing the operator's voice. _radio_dial applied the persona swap and
    then returned the line, so by the time it was spoken the character was
    already the contact - which is precisely what the comment in that function
    warned would happen.

    Order: say the line, then swap, then rebuild, then let them answer.
    """

    def test_the_dial_is_not_applied_before_the_line_is_returned(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager._radio_dial)
        assert "apply_dial_to_character" not in source, (
            "the persona is swapped inside _radio_dial, so the connecting "
            "line is spoken in the CONTACT's voice")

    def test_the_directive_carries_the_swap_to_run_afterwards(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager._radio_dial)
        assert '"then"' in source or "'then'" in source

    def test_the_conversation_speaks_then_swaps_then_rebuilds(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation)
        spoke = source.index("speak_switchboard_line(directive")
        swapped = source.index('directive.get("then")')
        assert spoke < swapped, "the swap still happens before the line"

    def test_applying_the_dial_is_still_available_to_call(self):
        from src.game_manager import GameStateManager
        assert callable(getattr(GameStateManager, "_apply_dial", None))


class TestTheSwitchboardSpeaksInItsOwnVoice:
    """The operator's line came out in a companion's voice.

    A radiant conversation started as the handset opened, so a companion was
    the last character added. speak_switchboard_line took its speaker from
    last_added_character, so the operator's line was synthesised in that
    companion's voice and logged as theirs.

    The relay had the right persona all along. The line simply came out of
    the wrong actor - the same fault as the goodbye speaking as whoever
    happened to be last added.
    """

    def _talk(self, characters):
        import types
        from src.conversation.conversation import Conversation
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = types.SimpleNamespace(
            npcs_in_conversation=types.SimpleNamespace(
                last_added_character=characters[-1],
                get_all_characters=lambda: list(characters)))
        return talk

    def _character(self, name, game_name):
        import types
        return types.SimpleNamespace(name=name, game_name=game_name,
                                     is_player_character=False)

    def test_the_relay_speaks_not_whoever_was_added_last(self):
        from src.conversation.conversation import Conversation
        relay = self._character("Radio Operator", "Mantella Radio")
        maccready = self._character("MacCready", "MacCready")
        talk = self._talk([relay, maccready])       # the companion added last
        assert Conversation._Conversation__switchboard_speaker(talk) is relay

    def test_a_dialled_contact_still_counts_as_the_relay(self):
        # After a dial the relay keeps game_name "Mantella Radio" so Papyrus
        # can still address it - that is how it stays findable.
        from src.conversation.conversation import Conversation
        relay = self._character("Cait", "Mantella Radio")
        piper = self._character("Piper", "Piper")
        talk = self._talk([relay, piper])
        assert Conversation._Conversation__switchboard_speaker(talk) is relay

    def test_without_a_relay_it_falls_back(self):
        from src.conversation.conversation import Conversation
        piper = self._character("Piper", "Piper")
        talk = self._talk([piper])
        assert Conversation._Conversation__switchboard_speaker(talk) is piper

    def test_an_empty_conversation_gives_nobody(self):
        from src.conversation.conversation import Conversation
        import types
        talk = Conversation.__new__(Conversation)
        talk._Conversation__context = types.SimpleNamespace(
            npcs_in_conversation=types.SimpleNamespace(
                last_added_character=None, get_all_characters=lambda: []))
        assert Conversation._Conversation__switchboard_speaker(talk) is None

    def test_speak_switchboard_line_uses_it(self):
        import inspect
        from src.conversation.conversation import Conversation
        source = inspect.getsource(Conversation.speak_switchboard_line)
        assert "__switchboard_speaker" in source
        assert "last_added_character" not in source


class TestTheOperatorExplainsTheTone:
    """A beep only means something if you were told it was coming.

    A beep out of nowhere means nothing to the player. The switchboard now says what the tone is for, and the tone follows it.
    """

    def test_the_greeting_mentions_the_tone(self):
        from src.radio_operator import RadioOperator
        greeting = RadioOperator().greet()
        assert "tone" in greeting.lower() or "beep" in greeting.lower()

    def test_the_greeting_asks_for_a_name(self):
        from src.radio_operator import RadioOperator
        assert "name" in RadioOperator().greet().lower()

    def test_the_retry_also_points_at_the_tone(self):
        from src.radio_operator import RadioOperator

        class Book:
            def names(self):
                return ["Cait", "Piper"]

            def match(self, spoken):
                return None

        line = RadioOperator().hail("qqqq", Book()).line
        assert "tone" in line.lower() or "beep" in line.lower()

    def test_the_retry_still_lists_who_is_reachable(self):
        from src.radio_operator import RadioOperator

        class Book:
            def names(self):
                return ["Cait", "Piper"]

            def match(self, spoken):
                return None

        assert "Cait" in RadioOperator().hail("qqqq", Book()).line

    def test_the_greeting_is_still_short(self):
        from src.radio_operator import RadioOperator
        assert len(RadioOperator().greet()) < 90


class TestBothSwitchboardPathsUseTheRelay:
    """There are TWO places that speak a switchboard line, and only one was
    fixed at first.

    Conversation.speak_switchboard_line was corrected to find the relay by
    game_name. GameStateManager._send_switchboard_line - the path that
    speaks the GREETING, which is the line in the original report ("i got
    macready voice for operator") - was left on last_added_character and had
    no test at all.
    """

    def test_the_greeting_path_does_not_use_last_added(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager._send_switchboard_line)
        assert "last_added_character" not in source, (
            "the greeting is still spoken by whoever joined last")

    def test_both_paths_share_one_way_of_finding_the_relay(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager._send_switchboard_line)
        assert "switchboard_speaker" in source or "Mantella Radio" in source

    def test_the_relay_is_chosen_over_a_later_arrival(self):
        import types
        from src.game_manager import GameStateManager
        relay = types.SimpleNamespace(name="Radio Operator",
                                      game_name="Mantella Radio",
                                      is_player_character=False)
        bystander = types.SimpleNamespace(name="MacCready", game_name="MacCready",
                                          is_player_character=False)
        npcs = types.SimpleNamespace(last_added_character=bystander,
                                     get_all_characters=lambda: [relay, bystander])
        assert GameStateManager._switchboard_speaker(npcs) is relay

    def test_it_falls_back_when_there_is_no_relay(self):
        import types
        from src.game_manager import GameStateManager
        piper = types.SimpleNamespace(name="Piper", game_name="Piper",
                                      is_player_character=False)
        npcs = types.SimpleNamespace(last_added_character=piper,
                                     get_all_characters=lambda: [piper])
        assert GameStateManager._switchboard_speaker(npcs) is piper


class TestTheBeepBelongsToTheOperatorOnly:
    """The radio beeped at odd times during a conversation.

    The cue fired on EVERY microphone open for the whole call. At the old
    near-inaudible volume nobody noticed; making it properly loud turned a
    hidden defect into a tone blaring after every line. It plays only while
    the switchboard is still asking for a name - after that, the contact's
    voice is the turn cue.
    """

    def _gm(self, active=True, operator=None):
        from src.game_manager import GameStateManager
        gm = GameStateManager.__new__(GameStateManager)
        gm._GameStateManager__radio_call_active = active
        gm._GameStateManager__radio_operator = operator
        return gm

    def _operator(self, connected):
        from src.radio_operator import RadioOperator
        op = RadioOperator()
        op._RadioOperator__connected = connected
        return op

    def test_waiting_for_a_name_wants_the_beep(self):
        gm = self._gm(operator=self._operator(connected=False))
        assert gm._radio_awaiting_name() is True

    def test_a_connected_call_does_not(self):
        gm = self._gm(operator=self._operator(connected=True))
        assert gm._radio_awaiting_name() is False

    def test_no_call_does_not(self):
        assert self._gm(active=False, operator=None)._radio_awaiting_name() is False

    def test_the_cue_respects_the_gate(self):
        import inspect
        from src.conversation.conversation import Conversation
        src = inspect.getsource(Conversation)
        body = src[src.index("def __cue_microphone"):]
        body = body[:body.index("\n    def ")]
        assert "radio_cue_wanted" in body
