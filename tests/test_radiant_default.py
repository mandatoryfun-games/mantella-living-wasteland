"""Radiant conversations are on for a new playthrough, and being on must not disturb it.

Mantella.esp ships MantellaRadiantEnabled at 0, so the world script turns it on once, when a new playthrough gets
its world. A save that already had a world keeps whatever the player chose. These read the scripts: Papyrus has no
harness here, and the compiled build is checked by tools/mantella_scripts/build.py.
"""
import re
from pathlib import Path

PAPYRUS = Path(__file__).resolve().parents[1] / "papyrus"


def _script(name):
    return (PAPYRUS / f"{name}.psc").read_text(encoding="utf-8", errors="replace")


def _branch(source, start, end):
    body = source[source.index(start):]
    return body[:body.index(end)]


class TestOnForANewPlaythrough:
    def test_a_new_world_turns_radiant_on(self):
        new_world = _branch(_script("MantellaWorld"), "    elseif mine\n", "    endif\n    return id")
        assert "RADIANT_ENABLED" in new_world
        assert "SetValue(1.0)" in new_world

    def test_a_new_world_tries_once_a_minute(self):
        """The plugin's 10 seconds starts a new chat on the player's API credit nearly all the time."""
        new_world = _branch(_script("MantellaWorld"), "    elseif mine\n", "    endif\n    return id")
        assert "RADIANT_FREQUENCY" in new_world
        assert "SetValue(60.0)" in new_world
        assert re.search(r"int RADIANT_FREQUENCY = 0x015DC1 const", _script("MantellaWorld"))

    def test_a_save_with_a_world_keeps_the_players_choice(self):
        kept = _branch(_script("MantellaWorld"), "    if mine && had != \"\"\n", "    elseif mine\n")
        assert "SetValue" not in kept

    def test_the_global_is_the_one_in_mantella_esp(self):
        assert re.search(r"int RADIANT_ENABLED = 0x00D51E const", _script("MantellaWorld"))


class TestFirstConversationBoxes:
    def test_radiant_does_not_show_the_started_box(self):
        start = _branch(_script("MantellaConversation"), "function StartConversation(", "; FO4VR fix: drain stale")
        assert "if _playerOpened && repository.isFirstConvo" in start
        assert "if repository.isFirstConvo" not in start

    def test_the_player_being_in_it_is_decided_at_the_start(self):
        start = _branch(_script("MantellaConversation"), "function StartConversation(", "; FO4VR fix: drain stale")
        assert "_playerOpened = actorsToStartConversationWith.Find(Game.GetPlayer()) >= 0" in start

    def test_radiant_ending_does_not_say_something_went_wrong(self):
        source = _script("MantellaConversation")
        ending = _branch(source, "    if _quietCleanup\n", "    Stop()\n")
        assert "elseif _playerOpened && repository.isFirstConvo" in ending


class TestRefusedStart:
    def _error_branch(self):
        return _branch(_script("MantellaConversation"), 'string errorMessage = F4SE_HTTP.getString(typedDictionaryHandle, "mantella_message"',
                       "EndIf\nendFunction")

    def test_a_refusal_the_server_marked_quiet_shows_nothing(self):
        branch = self._error_branch()
        assert 'F4SE_HTTP.hasKey(typedDictionaryHandle, "mantella_quiet_error")' in branch

    def test_a_reply_from_the_server_does_not_claim_it_is_not_running(self):
        branch = self._error_branch()
        assert branch.index("_quietCleanup = true") < branch.index("CleanupConversation()")


class TestScenes:
    def test_radiant_leaves_anyone_in_the_games_dialogue_alone(self):
        listener = _script("MantellaListenerScript")
        for actor in ("candA", "candB", "candidate"):
            assert f"!conversation.HeldByTheGame({actor})" in listener, actor
        held = _branch(_script("MantellaConversation"), "bool Function HeldByTheGame(Actor who)", "EndFunction")
        assert "who.IsInScene()" in held and "who.IsInDialogueWithPlayer()" in held

    def test_no_chat_starts_while_the_player_is_in_the_games_dialogue(self):
        assert "!conversation.PlayerHeldByTheGame()" in _script("MantellaListenerScript")
        held = _branch(_script("MantellaConversation"), "bool Function PlayerHeldByTheGame()", "EndFunction")
        assert "playerRef.IsInScene()" in held and "playerRef.GetDialogueTarget()" in held

    def test_a_talk_that_is_over_does_not_hold_radiant_off(self):
        """The game names the last person spoken to for as long as nobody else is: on its own that kept radiant off."""
        held = _branch(_script("MantellaConversation"), "bool Function PlayerHeldByTheGame()", "EndFunction")
        assert "target != None && target.IsInDialogueWithPlayer()" in held
        assert "return inScene || talking" in held and "return inScene || target != None" not in held

    def test_a_chat_under_way_gives_way_before_its_next_line(self):
        talk = _branch(_script("MantellaConversation"), "elseIf(nextAction == mConsts.KEY_REPLYTYPE_NPCTALK)", "ProcessNpcSpeak(npcTalkHandle)")
        assert talk.index("RadiantCalledAway()") < talk.index("EndConversation()")
        called_away = _branch(_script("MantellaConversation"), "bool Function RadiantCalledAway()", "EndFunction")
        assert "_isRadioCall || IsPlayerInConversation()" in called_away
