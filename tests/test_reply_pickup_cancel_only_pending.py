"""A reply the server had ready waited ~0.5 s to be read (scripts v183).

Measured in game (v182): the 0.1 s reply-poll timer fired on time and the plugin's GetHandle took ~22 ms, yet the
polls ran ~555 ms apart and an instant reply was read ~570 ms after the send. The time went to CancelTimer, called
before every StartTimer although a single-shot timer that has just fired, or was never set, has nothing to cancel.
The cancel now runs only while a poll timer is pending. The game's scripts are not run here: what they say is read.
"""
import pathlib
import re

PSC = (pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")


def _code(text: str) -> str:
    return "\n".join(line.split(";")[0] for line in text.splitlines())


CODE = _code(PSC)


def _body(name: str) -> str:
    m = re.search(r"(?im)^\s*(?:\w+\s+)?(?:function|event)\s+" + name + r"\b.*?^\s*end(?:function|event)", CODE, re.S)
    assert m, name
    return m.group(0)


class TestThePollTimerIsCancelledOnlyWhenPending:

    def test_the_poll_timer_is_cancelled_in_one_place(self):
        cancels = [m.start() for m in re.finditer(r"CancelTimer\(\s*_HttpPollTimer\s*\)", CODE)]
        assert len(cancels) == 1, len(cancels)
        assert "CancelTimer(_HttpPollTimer)" in _body("CancelPollTimer")

    def test_that_place_cancels_only_a_pending_timer(self):
        f = _body("CancelPollTimer")
        assert re.search(r"if\s+_pollTimerPending", f, re.I)
        assert f.index("_pollTimerPending") < f.index("CancelTimer(")

    def test_setting_the_timer_marks_it_pending(self):
        f = _body("SetPolling")
        start = f.index("StartTimer(HttpPeriod, _HttpPollTimer)")
        assert re.search(r"_pollTimerPending\s*=\s*true", f[start:], re.I)

    def test_a_fired_timer_is_no_longer_pending(self):
        f = _body("Ontimer")
        branch = f[f.index("TimerID == _HttpPollTimer"):]
        assert re.search(r"_pollTimerPending\s*=\s*false", branch, re.I)
        assert branch.index("_pollTimerPending") < branch.index("CheckForHttpReply()")

    def test_every_other_stop_of_the_poll_goes_through_it(self):
        for name in ("StartConversation", "CheckForHttpReply", "SetPolling"):
            assert "CancelPollTimer()" in _body(name), name


class TestTheVrPollPeriodIsTakenFromTheVersionCheck:
    """v183 in game: the cancel took 10 ms and the polls still ran ~555 ms apart - the fit for the flat-screen
    0.5 s backup period plus ~50 ms of code. The period followed only HttpPolling, set once at load; the version
    check's VR flag is read where the period is chosen, and the values are logged."""

    def test_the_period_follows_the_vr_check(self):
        f = _body("sendHTTPRequest")
        assert re.search(r"if\s+HttpPolling\s*\|\|\s*repository\.isFO4VR", f), f

    def test_the_values_in_use_are_logged(self):
        line = next(l for l in PSC.splitlines() if "poll: read at poll" in l)      # the whole line: ";" in its text
        assert "HttpPeriod" in line and "HttpPolling" in line and "repository.isFO4VR" in line


class TestTimingIsOffOutsideAMeasuringSession:
    """The timing lines were most of the script log and cost the build itself; they are switched on for a measuring
    session and off again once it is read."""

    def test_the_profile_switch_is_off(self):
        assert re.search(r"(?im)^bool\s+_profile\s*=\s*false\b", PSC)
