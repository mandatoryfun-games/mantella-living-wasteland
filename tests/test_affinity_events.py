"""A companion reacting to their own reaction.

Fallout 4's most characterful mechanic - the "<companion> liked that" moment -
was invisible to Mantella: the affinity score arrives every poll and was
rendered only as a static relationship sentence. The NPC knew the STATE of
the bond, never that it had just moved.

Now the delta between polls is the event. It fires only on a change (rare
- a handful of times an hour), per companion, on a cooldown, and never
mentions the number: eventful, not ambient, per the standing rule against
state spam.

The first sighting of a companion sets the baseline silently - meeting
someone is not them reacting to you.
"""
import pytest

from src.affinity_events import AffinityTracker, COOLDOWN_SECONDS


@pytest.fixture
def tracker():
    return AffinityTracker()


class TestTheMomentItself:

    def test_a_rise_is_approval(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        out = tracker.observe("Cait", "0001", 515, now=200.0)
        assert out == "Cait approved of what the player just did."

    def test_a_fall_is_disapproval(self, tracker):
        tracker.observe("MacCready", "0002", 500, now=100.0)
        out = tracker.observe("MacCready", "0002", 485, now=200.0)
        assert out == "MacCready disapproved of what the player just did."

    def test_a_large_swing_reads_strongly(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        assert "strongly approved" in tracker.observe("Cait", "0001", 535, now=200.0)
        tracker.observe("Danse", "0003", 500, now=100.0)
        assert "strongly disapproved" in tracker.observe("Danse", "0003", 460, now=200.0)

    def test_the_number_is_never_spoken(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        out = tracker.observe("Cait", "0001", 515, now=200.0)
        assert "515" not in out and "15" not in out


class TestItOnlyFiresOnAChange:

    def test_the_first_sighting_is_silent(self, tracker):
        # Meeting someone is not them reacting to you.
        assert tracker.observe("Cait", "0001", 500, now=100.0) == ""

    def test_no_change_is_silent(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        assert tracker.observe("Cait", "0001", 500, now=200.0) == ""
        assert tracker.observe("Cait", "0001", 500, now=300.0) == ""

    def test_a_tiny_drift_is_silent(self, tracker):
        # Engine noise, not a moment.
        tracker.observe("Cait", "0001", 500.0, now=100.0)
        assert tracker.observe("Cait", "0001", 500.4, now=200.0) == ""


class TestTheCooldown:

    def test_two_moments_close_together_report_once(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        assert tracker.observe("Cait", "0001", 515, now=110.0)
        assert tracker.observe("Cait", "0001", 530, now=115.0) == ""

    def test_but_the_swallowed_change_still_moves_the_baseline(self, tracker):
        # Otherwise the change fires late, attached to nothing.
        tracker.observe("Cait", "0001", 500, now=100.0)
        tracker.observe("Cait", "0001", 515, now=110.0)
        tracker.observe("Cait", "0001", 530, now=115.0)
        # After the cooldown, an UNCHANGED score stays silent.
        assert tracker.observe("Cait", "0001", 530,
                               now=115.0 + COOLDOWN_SECONDS + 1) == ""

    def test_each_companion_has_their_own_cooldown(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        tracker.observe("Piper", "0002", 500, now=100.0)
        assert tracker.observe("Cait", "0001", 515, now=110.0)
        assert tracker.observe("Piper", "0002", 485, now=111.0)


class TestIdentity:

    def test_tracked_by_ref_id_not_name(self, tracker):
        # Two settlers can share a name; a renamed companion keeps a ref.
        tracker.observe("Ada", "00A1", 500, now=100.0)
        assert tracker.observe("Ada", "00B2", 500, now=101.0) == ""
        assert tracker.observe("Ada", "00A1", 520, now=200.0)


class TestSafety:

    @pytest.mark.parametrize("value", [None, "", "abc", float("nan"), float("inf")])
    def test_junk_never_raises_and_never_fires(self, tracker, value):
        tracker.observe("Cait", "0001", 500, now=100.0)
        assert tracker.observe("Cait", "0001", value, now=200.0) == ""

    def test_junk_does_not_destroy_the_baseline(self, tracker):
        tracker.observe("Cait", "0001", 500, now=100.0)
        tracker.observe("Cait", "0001", None, now=200.0)
        assert tracker.observe("Cait", "0001", 515, now=300.0)


class TestTheEventRanksAsWorthMentioning:

    def test_it_outranks_chores(self):
        from src.event_priority import rank_of
        assert rank_of("Cait approved of what the player just did.") >= 2
