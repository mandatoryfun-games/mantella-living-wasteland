"""A call answered in the same second a background chat starts must not lock the game's scripts.

In game: a companion's call was auto-answered at the very moment a chat between two settlers was being started.
The chat's start had started the conversation quest, whose init event then held the conversation script while
it waited to read two values off the repository script; the call's answer, run from the repository, was at that
moment returning from the repository into the conversation script. Each held what the other waited for. Nothing
of Mantella ran again; the open-mic watch, set again four times a second before its work, piled up a stuck event
per tick until the script engine ran out of stack memory (five thousand of them in six minutes).

Three things, each enough to have prevented it:
  - the init event asks nothing of the repository;
  - a background chat is not started while a call rings, checked again after its slow search for a pair;
  - the open-mic watch does not start a tick's work while the last tick's is still in progress.
The game's side is read, not run.
"""
import pytest
import pathlib
import re

_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _block(code: str, start: str, end: str) -> str:
    m = re.search(r"(?im)^\s*" + start + r".*?^\s*" + end, code, re.S)
    assert m, start
    return m.group(0)


CONV = _code("MantellaConversation.psc")
LISTENER = _code("MantellaListenerScript.psc")


class TestTheInitEventWaitsOnNobody:

    def test_it_asks_nothing_of_the_repository(self):
        init = _block(CONV, r"event\s+OnInit\(\)", r"endEvent")
        assert "repository" not in init.lower(), init

    def test_vr_is_told_from_the_games_own_version(self):
        init = _block(CONV, r"event\s+OnInit\(\)", r"endEvent")
        assert 'Debug.GetVersionNumber() != "1.2.72.0"' in init

    def test_the_package_choice_is_cleared_as_the_conversation_starts_instead(self):
        start = _block(CONV, r"function\s+StartConversation\(Actor\[\]\s+actorsToStartConversationWith\)", r"endFunction")
        assert "repository.NPCAIPackageSelector=-1" in start.replace(" ", "")
        assert start.replace(" ", "").index("repository.NPCAIPackageSelector=-1") < start.index("AddActors(")


class TestNoBackgroundChatWhileACallRings:

    def test_asked_again_after_the_search_for_a_pair(self):
        timer = _block(LISTENER, r"Event\s+Ontimer\(\s*int\s+TimerID\)", r"EndEvent")
        cast = timer.index("MantellaSpell.Cast(Actor2 as ObjectReference, Actor1 as ObjectReference)")
        gate = timer.rfind("if ", 0, cast)
        condition = timer[gate:cast]
        assert "!conversation.IsRunning()" in condition and "!repository.IncomingCallRinging()" in condition


class TestTheOpenMicWatchDoesNotPileUp:

    def _tick(self) -> str:
        timer = _block(LISTENER, r"Event\s+Ontimer\(\s*int\s+TimerID\)", r"EndEvent")
        start = timer.index("if TimerID == OpenMicTimerID")
        return timer[start:timer.index("if TimerID==RadiantFrequencyTimerID", start)]

    def test_a_tick_whose_predecessor_is_still_at_work_does_nothing(self):
        tick = self._tick()
        guard = re.search(r"if\s+_openMicBusy\s*&&\s*busyFor\s*>=\s*0\.0\s*&&\s*busyFor\s*<\s*OPEN_MIC_STUCK_SECONDS\s+return", tick)
        assert guard, tick
        assert guard.start() < tick.index("conversation.IsRunning()")

    def test_the_watch_is_still_set_again_first(self):
        tick = self._tick()
        assert tick.index("StartTimer(OPEN_MIC_SECONDS, OpenMicTimerID)") < tick.index("_openMicBusy")

    def test_the_mark_is_set_for_the_work_and_cleared_after_it(self):
        tick = self._tick()
        work = tick.index("conversation.IsRunning()")
        assert tick.index("_openMicBusy = true") < work < tick.rindex("_openMicBusy = false")

    def test_a_mark_left_by_a_fault_does_not_stop_the_watch_for_good(self):
        assert re.search(r"float\s+OPEN_MIC_STUCK_SECONDS\s*=\s*\d+\.\d+\s+const", LISTENER)


class TestTheOrderIsPickedUpSoon:
    """The game asked the plugin for the server's order every quarter second: up to that long lost on every
    start by voice. With a tick that cannot pile up, it asks ten times a second."""

    def test_ten_times_a_second(self):
        assert re.search(r"float\s+OPEN_MIC_SECONDS\s*=\s*0\.1\s+const", LISTENER)


@pytest.mark.private_files
class TestWhatAStartUpEventReaches:
    """The game's documentation: until OnInit has finished, other scripts that call into the script are held, and
    nothing that can wait on another script belongs in OnInit "or in any function called by OnInit". The check
    above read the event's own lines; a call to another script inside a function the event calls was not seen.
    tools/papyrus_startup_audit.py follows them."""

    def _reached(self, name: str, event: str = "oninit") -> set[str]:
        """The scripts of the mod this script's start-up event reaches, by type."""
        from tools.papyrus_startup_audit import reaches, script_names
        ours = script_names(_PAPYRUS)
        text = (_PAPYRUS / name).read_text(encoding="utf-8")
        return {kind.lower() for _, _, _, kind in reaches(text, event) if kind.lower() in ours}

    def test_the_conversations_reaches_no_script_of_the_mod_through_what_it_calls(self):
        # the conversation quest is started with every conversation: its start-up event runs each time, in the
        # middle of everything else
        assert self._reached("MantellaConversation.psc") == set()

    def test_the_check_follows_the_functions_the_event_calls(self):
        from tools.papyrus_startup_audit import reaches
        script = "\n".join([
            "Scriptname Example extends Quest",
            "MantellaRepository property repository auto",
            "event OnInit()",
            "    Prepare()",
            "endEvent",
            "Function Prepare()",
            "    Later()",
            "EndFunction",
            "Function Later()",
            "    repository.NPCAIPackageSelector = -1",
            "EndFunction",
            "Function NeverCalled()",
            "    repository.Reset()",
            "EndFunction",
        ])
        assert reaches(script) == [("later", "repository", "NPCAIPackageSelector", "MantellaRepository")]

    def test_what_stands_in_quotes_or_a_comment_is_not_a_call(self):
        from tools.papyrus_startup_audit import reaches
        script = "\n".join([
            "Scriptname Example extends Quest",
            "event OnInit()",
            '    Form f = Game.GetFormFromFile(0x1, "mantella.esp")   ; repository.isFO4VR was read here once',
            "endEvent",
        ])
        assert [(target, member) for _, target, member, _ in reaches(script)] == [("Game", "GetFormFromFile")]

    def test_the_start_ups_that_run_once_a_save_reach_no_more_than_is_known(self):
        # The main quest starts once, with a new game or the first install, before anything else of the mod
        # runs; the game does not hold a call made from one start-up event into another script's. These reach
        # other scripts and are left as they are. Anything new here is a call that can lock: put it on a timer.
        known = {"MantellaListenerScript.psc": {"mantellarepository", "mantellaconversation"},
                 "MantellaRepository.psc": {"mantellaconversation", "mantellaconstants"},
                 "MantellaWorld.psc": {"mantellarepository"}}
        for path in sorted(_PAPYRUS.glob("*.psc")):
            for event in ("oninit", "onquestinit"):
                assert self._reached(path.name, event) <= known.get(path.name, set()), (path.name, event)
