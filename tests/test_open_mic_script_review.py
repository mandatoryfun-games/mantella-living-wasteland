"""What the review of the game's scripts found in the open-mic work (scripts v193). Read, not run.

No lock-up was found; what was found are the cases the faster start by voice made reachable: a start that is now
quick enough to be caught by timers and checks written for a start that took ten seconds, a request that goes out
before the game has set anyone up, and a participant who never came through the grip and so never got the effect
that reports what happens to them.
"""
import pathlib
import re

_PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"


def _code(name: str) -> str:
    text = (_PAPYRUS / name).read_text(encoding="utf-8")
    return "\n".join(line.split(";")[0] for line in text.splitlines())


def _fn(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*(?:[\w\[\]]+\s+)?function\s+" + name + r"\(.*?^\s*endfunction", code, re.S)
    assert m, name
    return m.group(0)


def _event(code: str, name: str) -> str:
    m = re.search(r"(?im)^\s*event\s+" + name + r"\s*\(.*?^\s*endevent", code, re.S)
    assert m, name
    return m.group(0)


CONV = _code("MantellaConversation.psc")
LISTENER = _code("MantellaListenerScript.psc")
REPO = _code("MantellaRepository.psc")
EFFECT = _code("MantellaEffectScript.psc")


class TestTheWatchStartsWithoutASaveBeingLoaded:
    """It was started only when a save is loaded: in the first session of a new game, or with the mod just added,
    speaking to someone started nothing until a save had been loaded once."""

    def test_at_the_scripts_own_start_too(self):
        assert "StartOpenMicWatch()" in _event(LISTENER, "OnInit")
        assert "StartOpenMicWatch()" in _event(LISTENER, "OnPlayerLoadGame")


class TestTheSecondResetOnlyTakesTheConversationItWasSetFor:
    """After "stop all", or a load with a conversation in the save, a timer checks five seconds later whether a
    conversation is still running and tears it down. A start by voice is quick enough to be that conversation:
    it was torn down a second in, and the server was never told."""

    def test_the_repositorys_timer(self):
        stop = _fn(REPO, "StopConversations")
        assert re.search(r"_cleanupSerial\s*=\s*convSerial", stop)
        timer = _event(REPO, "Ontimer")
        assert re.search(r"if\s+conversation\.IsRunning\(\)\s*&&\s*convSerial\s*==\s*_cleanupSerial", timer)

    def test_the_listeners_timer_after_a_load(self):
        assert re.search(r"_cleanupSerial\s*=\s*repository\.convSerial\s+StartTimer\(5,\s*CleanupconversationTimer\)",
                         LISTENER)
        timer = _event(LISTENER, "Ontimer")
        assert re.search(r"if\s+conversation\.IsRunning\(\)\s*&&\s*repository\.convSerial\s*==\s*_cleanupSerial", timer)


class TestOneStarterAtATime:

    def test_the_light_mark_is_taken_once_as_the_start_begins(self):
        # held for the second and a half the start runs, it made a grip start arriving meanwhile go light too
        start = _fn(CONV, "StartConversation")
        head = start[:start.index("PollTimerActive = false")]
        assert re.search(r"bool\s+sendLight\s*=\s*_lightStart\s+_lightStart\s*=\s*false", head)
        assert re.search(r"if\s+sendLight\s+sentAhead\s*=\s*SendLightStartAhead\(", start)
        assert re.search(r"if\s+sendLight\s+AddLightActorsAndContext\(handle\)\s+else\s+AddCurrentActorsAndContext\(handle\)",
                         start)

    def test_no_start_by_voice_while_a_call_rings(self):
        f = _fn(REPO, "OpenMicStart")
        assert "IncomingCallRinging()" in f
        assert f.index("IncomingCallRinging()") < f.index("conversation.Start()")

    def test_a_start_the_quest_did_not_report_is_said_in_the_log(self):
        # whether the quest can refuse a start this close to the last one's stop is to be seen, not assumed:
        # the start goes on as a grip's does, and the log says what the quest answered
        f = _fn(REPO, "OpenMicStart")
        assert re.search(r"if\s+!conversation\.Start\(\)\s+Debug\.Trace\(", f)
        assert f.index("conversation.Start()") < f.index("conversation.StartConversationLight(pair)")


class TestTheSecondBeforeThePlayerIsOnTheList:
    """The request goes out before anyone is added, so for about a second the conversation runs with nobody on
    its list: leaving a place then ended it as "a chat between others", and a call coming in cleared it."""

    def test_the_start_marks_itself(self):
        f = _fn(REPO, "OpenMicStart")
        assert re.search(r"_openMicStartingUntil\s*=\s*Utility\.GetCurrentRealTime\(\)\s*\+\s*OPEN_MIC_STARTING_SECONDS", f)
        assert f.index("_openMicStartingUntil =") < f.index("conversation.Start()")

    def test_the_mark_holds_only_for_its_seconds_and_not_across_a_session(self):
        f = _fn(REPO, "OpenMicStartingNow")
        assert "left > 0.0" in f and "left <= OPEN_MIC_STARTING_SECONDS" in f

    def test_leaving_a_place_does_not_end_it(self):
        f = _event(LISTENER, "OnLocationChange")
        assert re.search(r"If\s*\(conversation\.IsRunning\(\)\s*&&\s*!conversation\.IsPlayerInConversation\(\)\s*&&\s*"
                         r"!repository\.OpenMicStartingNow\(\)\)", f)

    def test_a_call_coming_in_waits(self):
        f = _fn(REPO, "AutoAnswerIncoming")
        assert re.search(r"if\s+OpenMicStartingNow\(\)\s+StartTimer\(2\.0,\s*IncomingAnswerTimer\)\s+return", f)


class TestARequestSentAheadWhoseConversationEndedMeanwhile:
    """An answer can now be read while the game is still adding people: a refusal cleaned the conversation up,
    and the adding then put someone back on a list nothing would ever clear - which reads as "a conversation is
    running", so no start by voice was ordered again."""

    def test_the_start_cleans_up_after_itself(self):
        start = _fn(CONV, "StartConversation")
        after = start[start.index("AddActors(actorsToStartConversationWith)"):start.index("FollowCheckIfFollowed()")]
        assert re.search(r"if\s+sentAhead\s*&&\s*conversationIsEnding\s+.*?CleanupConversation\(\)\s+return", after, re.S)

    def test_so_does_a_call_into_it(self):
        f = _fn(CONV, "OpenMicJoin")
        after = f[f.index("AddActorsToConversation("):]
        assert re.search(r"if\s+conversationIsEnding\s+.*?CleanupConversation\(\)\s+return\s+true", after, re.S)

    def test_only_its_own_adding_counts_as_already_sent(self):
        start = _fn(CONV, "StartConversation")
        assert re.search(r"int\s+castBefore\s*=\s*_castGen\s+AddActors\(actorsToStartConversationWith\)", start)
        assert re.search(r"if\s+sentAhead\s*&&\s*_castGen\s*==\s*castBefore\s*\+\s*1\s+_castGenAtFull\s*=\s*_castGen", start)
        join = _fn(CONV, "OpenMicJoin")
        assert re.search(r"if\s+_castGen\s*==\s*castBefore\s*\+\s*1\s+_castGenAtFull\s*=\s*_castGen", join)


class TestTheWatchesMarkAcrossSessions:

    def test_a_mark_from_another_session_does_not_block_the_watch(self):
        # real time starts at zero with each launch: a saved stamp from a longer session read as "just now"
        timer = _event(LISTENER, "Ontimer")
        assert re.search(r"float\s+busyFor\s*=\s*Utility\.GetCurrentRealTime\(\)\s*-\s*_openMicBusySince", timer)
        assert re.search(r"if\s+_openMicBusy\s*&&\s*busyFor\s*>=\s*0\.0\s*&&\s*busyFor\s*<\s*OPEN_MIC_STUCK_SECONDS\s+return",
                         timer)


class TestTheOneSpokenToGetsTheEffectLikeAnyoneGripped:
    """A conversation started or joined by voice never cast the effect a grip casts on its partner - and with it
    went what the effect reports: things handed over, a change of clothes, a hit, their death (the conversation
    carried on with a corpse)."""

    def test_the_conversation_casts_it_on_them(self):
        f = _fn(CONV, "OpenMicEffectFor")
        assert "repository.OpenMicExpectEffect(who)" in f
        assert f.index("repository.OpenMicExpectEffect(who)") < f.index("MantellaSpell.Cast(playerRef as ObjectReference, who as ObjectReference)")
        assert "who == playerRef" in f

    def test_after_a_start_by_voice_and_after_a_call_into_it(self):
        start = _fn(CONV, "StartConversation")
        tail = start[start.index("if sentAhead", start.index("RestoreDrunk()")):]
        assert "OpenMicEffectFor(" in tail
        join = _fn(CONV, "OpenMicJoin")
        assert join.index("AddActorsToConversation(") < join.index("OpenMicEffectFor(who)")

    def test_the_effect_knows_it_was_cast_for_someone_already_in_it(self):
        # without this it would ask "they are already in the conversation: remove them?" on every start by voice
        start = _event(EFFECT, "OnEffectStart")
        assert re.search(r"if\s+caster\s*==\s*playerRef\s*&&\s*repository\.TakeOpenMicEffect\(target\)\s+"
                         r"ActivateEventsFilters\(\)\s+return", start)
        assert start.index("repository.TakeOpenMicEffect(target)") < start.index("if(!conversation.IsRunning())")

    def test_each_cast_is_expected_once(self):
        expect, take = _fn(REPO, "OpenMicExpectEffect"), _fn(REPO, "TakeOpenMicEffect")
        assert "_openMicEffectFor.Add(who)" in expect
        assert "_openMicEffectFor.Remove(" in take and "return true" in take and "return false" in take
