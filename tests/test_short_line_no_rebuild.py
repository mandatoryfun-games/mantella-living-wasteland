"""A line too short to hide a full rebuild behind is followed by the events alone (scripts v195).

Measured in game (a session with the timing lines on, 420 requests for the next line): the full build of every
person and the whole context took 6 s at the median (4.45 s for the people, 1.55 s for the context), and in 204 of
the 420 it was still running when the line it was built behind had ended - by 4.3 s at the median and 10 s at the
90th - so the next line, or the player's turn, waited. A short last line of a reply is the common case.

The game now times its own full build. When the line playing is shorter than the last full build took, nobody has
joined or left, and a full request went out recently, the request carries the events alone: the server keeps what
it last had in full, as it already does mid-reply and after a quiet turn. The player's turn that follows goes out
bare on the same terms - before, it went bare only within six seconds of a full request, and would have rebuilt
everything itself. The game's scripts are not run here: what they say is read.
"""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
CODE = "\n".join(line.split(";")[0] for line in PSC.splitlines())


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?function\s+" + name + r"\b.*?^\s*endfunction", CODE, re.S)
    assert m, name
    return m.group(0)


def _constant(name: str) -> float:
    m = re.search(r"(?im)^\s*float\s+" + name + r"\s*=\s*([0-9.]+)\s+const\b", CODE)
    assert m, name
    return float(m.group(1))


def _short_line_condition() -> tuple[str, str]:
    f = _body("RequestContinueConversation")
    m = re.search(r"bool\s+eventsOnly\s*=\s*firstTurn\s*\|\|\s*midReply\s*\|\|\s*quietTurn\s*\|\|\s*(\w+)", f)
    assert m, "the events alone after a line too short to hide the build is not one of the cases"
    var = m.group(1)
    a = re.search(r"bool\s+" + var + r"\s*=\s*(.+)", f)
    assert a, var
    return f, a.group(1)


class TestTheFullBuildIsTimed:

    def test_every_full_build_of_the_next_line_is_timed(self):
        f = _body("RequestContinueConversation")
        full = f[f.index("AddCurrentActorsAndContext(handle)") - 300:f.index("AddCurrentActorsAndContext(handle)") + 300]
        assert re.search(r"_fullBuildSeconds\s*=\s*Utility\.GetCurrentRealTime\(\)\s*-", full), full

    def test_and_the_players_turn_built_in_full(self):
        f = _body("sendRequestForPlayerInput")
        assert re.search(r"_fullBuildSeconds\s*=\s*Utility\.GetCurrentRealTime\(\)\s*-", f), f

    def test_the_timing_is_kept_whether_or_not_the_timing_lines_are_on(self):
        f = _body("RequestContinueConversation")
        at = f.index("_fullBuildSeconds = Utility.GetCurrentRealTime()")
        assert "ProfNow()" not in f[at - 200:at], "timed with the profiling clock, which reads 0 when it is off"


class TestALineTooShortToHideIt:

    def test_it_is_one_of_the_events_alone_cases(self):
        _short_line_condition()

    def test_only_when_the_line_left_is_shorter_than_the_last_build(self):
        _, cond = _short_line_condition()
        assert "_lineEndsAt" in cond and "_fullBuildSeconds" in cond, cond

    def test_never_after_someone_joined_or_left(self):
        _, cond = _short_line_condition()
        assert "_castGenAtFull == _castGen" in cond, cond

    def test_only_while_the_last_full_rebuild_is_fresh(self):
        # (v197, found by a review) counted from the last FULL rebuild: a light request (a start by voice, someone
        # called in) carries names and voices alone, and counted from it a newcomer's job and pack waited 45 s
        f, cond = _short_line_condition()
        assert re.search(r"sinceComplete\s*>=\s*0", cond), cond
        assert re.search(r"sinceComplete\s*<\s*FULL_REQUEST_FRESH_SECONDS", cond), cond
        assert re.search(r"float\s+sinceComplete\s*=\s*Utility\.GetCurrentRealTime\(\)\s*-\s*_lastCompleteRequestAt", f)
        assert 20.0 <= _constant("FULL_REQUEST_FRESH_SECONDS") <= 90.0

    def test_only_a_full_rebuild_is_counted_as_one(self):
        for name in ("RequestContinueConversation", "sendRequestForPlayerInput"):
            f = _body(name)
            assert "_lastCompleteRequestAt = Utility.GetCurrentRealTime()" in f, name
        for light in ("sendTranscriptWithNewcomers", "SendLightStartAhead"):
            assert "_lastCompleteRequestAt" not in _body(light), light

    def test_the_timing_and_the_failures_start_afresh_with_each_conversation(self):
        # the reset inside a function (indented), not the declaration at the top
        reset = re.search(r"(?ims)^[ \t]+_lastFullRequestAt\s*=\s*-1000\.0.*?^\s*endfunction", CODE).group(0)
        for name in ("_lastCompleteRequestAt = -1000.0", "_fullBuildSeconds = 0.0", "_patcherFailures = 0"):
            assert name in reset, name

    def test_a_line_long_enough_still_hides_a_full_build(self):
        f, _ = _short_line_condition()
        assert "AddCurrentActorsAndContext(handle)" in f

    def test_it_says_so_in_the_timing_lines(self):
        start = re.search(r"(?im)^\s*function\s+RequestContinueConversation\b", PSC).start()
        assert "too short to hide the build" in PSC[start:start + 12000]


class TestThePlayersTurnAfterIt:

    def _bare_condition(self) -> str:
        f = _body("sendRequestForPlayerInput")
        m = re.search(r"if\s+playerInput\s*==\s*\"\"\s*&&\s*(.+)", f)
        assert m, f
        return m.group(1)

    def test_goes_bare_while_the_last_full_request_is_fresh_and_nobody_joined(self):
        cond = self._bare_condition()
        assert "_castGenAtFull == _castGen" in cond, cond
        assert "_castGenAtFull == _castGen" in cond, cond

    def test_still_bare_just_after_a_full_request_as_before(self):
        assert "< 6.0" in self._bare_condition()


class TestTheTimingLinesAreOffAgain:

    def test_the_switch_is_off(self):
        assert re.search(r"(?im)^bool\s+_profile\s*=\s*false\b", PSC)


class TestTheTurnAfterThePlayersWords:
    """(v198) The request for the first line after the player's words was built in full whenever the last full build
    was more than 45 s old: ten seconds before the answer with three in the conversation, the model's reply ready
    and waiting. Nothing plays then to hide a build behind; the rebuild is left to the reply's last line."""

    def test_it_goes_with_the_events_alone(self):
        f = _body("RequestContinueConversation")
        m = re.search(r"bool\s+eventsOnly\s*=\s*(.+)", f)
        assert m and "playerTurn" in m.group(1), m and m.group(1)
        cond = re.search(r"bool\s+playerTurn\s*=\s*(.+)", f).group(1)
        assert "_playerJustSpoke" in cond and "_castGenAtFull == _castGen" in cond, cond
        assert "sinceComplete < PLAYER_TURN_FRESH_SECONDS" in cond, cond
        assert re.search(r"_playerJustSpoke\s*=\s*false", f)

    def test_a_picture_three_minutes_old_or_more_is_rebuilt(self):
        assert _constant("PLAYER_TURN_FRESH_SECONDS") == 180.0

    def test_the_words_mark_the_turn(self):
        assert re.search(r"_playerJustSpoke\s*=\s*true", _body("sendTranscriptWithEvents"))

    def test_the_players_turn_goes_bare_on_the_same_terms(self):
        f = _body("sendRequestForPlayerInput")
        cond = re.search(r"if\s+playerInput\s*==\s*\"\"\s*&&\s*(.+)", f).group(1)
        assert "(tBuild - _lastCompleteRequestAt) < PLAYER_TURN_FRESH_SECONDS" in cond, cond
