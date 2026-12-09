"""A settler's bed is the one the workshop ASSIGNED them.

A settler should know which bed (or house) is theirs and whether they are in it.

The FAR case matters: a proximity scan alone (gated on GetAssignedActor)
tells a settler whose own bed is across the settlement nothing at all.
AssignedBedFor
resolves their bed wherever it is, and the wire carries home_owned so the
phrasing may say "their own" only when the assignment record backs it up.

Papyrus now only ever emits home_owned:1 - both its sources are
assignment-gated - but the 0 branch stays for the flag's absence: an older
build sends no flag, and claiming ownership without the record is exactly
what this exists to prevent.
"""
import pytest

from src.work_context import describe_post


def ctx(**kw):
    return "|".join(f"{k}:{v}" for k, v in kw.items())


class TestAnAssignedBed:

    def test_it_is_described_as_their_own(self):
        out = describe_post("Sam", ctx(home="Bunk Bed", home_dist=100,
                                        home_owned=1)).lower()
        assert "their own bunk bed" in out

    def test_the_bed_is_still_named(self):
        out = describe_post("Sam", ctx(home="Bunk Bed", home_dist=100,
                                        home_owned=1))
        assert "Bunk Bed" in out


class TestAnUnassignedBedNearby:
    """Standing beside someone else's bunk is not owning it."""

    def test_it_is_not_claimed_as_theirs(self):
        # "their own Bunk Bed" does not contain "own bed", so asserting on
        # that substring passed even when the flag was ignored. Assert on
        # what each branch actually renders.
        out = describe_post("Sam", ctx(home="Bunk Bed", home_dist=100,
                                        home_owned=0)).lower()
        assert "their own" not in out
        assert "the bunk bed" in out

    def test_the_old_format_without_the_flag_still_works(self):
        # An older Papyrus build sends no home_owned at all - ownership is
        # then not claimed.
        out = describe_post("Sam", ctx(home="Mattress", home_dist=100))
        assert out
        assert "their own" not in out.lower()


class TestNothingElseChanged:

    def test_a_post_only_context_is_unaffected(self):
        out = describe_post("Sam", ctx(post="Bar", post_dist=100, using=1))
        assert "Bar" in out

    def test_an_empty_context_is_still_empty(self):
        assert describe_post("Sam", "") == ""
        assert describe_post("Sam", None) == ""


class TestSafety:

    @pytest.mark.parametrize("raw", [
        "home_owned:1", "home:Bed|home_owned:banana",
        "home:Bed|home_dist:abc|home_owned:1", "|||", "home_owned:",
    ])
    def test_junk_never_raises(self, raw):
        out = describe_post("Sam", raw)
        assert isinstance(out, str)
        assert "None" not in out


# A companion who is not following lives at a settlement like any settler, bed and all, and a settler with no job
# has a bed too. Their bed was never looked up: the lookup sat behind "holds a job" (only someone with a post can
# be at it), so neither was ever told they were at home. Anyone who lives in a settlement is asked; the search
# for a post stays with those who hold one.
import pathlib as _pathlib
import re as _re

_PSC = (_pathlib.Path(__file__).resolve().parents[1] / "papyrus" / "MantellaConversation.psc").read_text(encoding="utf-8")
_CODE = "\n".join(line.split(";")[0] for line in _PSC.splitlines())


class TestABedWithoutAJob:

    def test_home_alone_reads_as_at_home(self):
        from src.work_context import describe_post
        line = describe_post("Piper", "home:Bed|home_dist:120|home_owned:1")
        assert "Piper is at home by their own Bed" in line

    def test_away_from_it_says_so_without_a_post(self):
        from src.work_context import describe_post
        line = describe_post("Piper", "home:Bed|home_dist:3000|home_owned:1")
        assert "away from their own Bed" in line and "post" not in line

    def test_the_game_asks_for_anyone_who_lives_in_a_settlement(self):
        assert _re.search(r"bool\s+livesHere\s*=\s*!hasPost\s*&&\s*npcWS\.GetWorkshopID\(\)\s*>=\s*0", _CODE)
        assert _re.search(r"if\s+wsParent\s*&&\s*\(hasPost\s*\|\|\s*livesHere\)", _CODE)

    def test_one_following_the_player_is_told_of_their_bed_only_when_by_it(self):
        # asked "is this your house?" in her own house, a companion recruited a moment before said she had none:
        # the bed of one who follows was never looked up. By it they know it; across the map nothing is said.
        m = _re.search(r"bool\s+livesHere\s*=\s*(.+)", _CODE)
        assert m and "IsPlayerTeammate" not in m.group(1)
        assert _re.search(r"if\s+bedToReport\s*&&\s*followsPlayer\s*&&\s*bedDistToReport\s*>\s*FOLLOWER_HOME_UNITS\s+bedToReport\s*=\s*None", _CODE)

    def test_what_the_game_knows_of_their_bed_is_logged(self):
        assert "[Mantella][Home] " in _PSC

    def test_the_wide_search_for_a_post_stays_with_those_who_hold_one(self):
        assert _re.search(r"elseif hasPost\s+nearby = actorToBuildCustomValuesFor\.FindAllReferencesWithKeyword\(", _CODE)
