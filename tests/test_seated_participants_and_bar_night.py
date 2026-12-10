"""Seated NPCs keep their chairs, and settlers take a table at the bar.

When a Mantella conversation starts the settlers stop moving, and a seated
one would stand up to join - the participant package is "stand near the
player" and is forced on every joiner. And in the evening bar they would
stand up, sit down and walk a bit - the vanilla sandbox re-rolls furniture
every 18 game minutes and knows nothing of tables.

The package records live in two small plugins made in the Creation Kit
(docs/ck_barnight_and_seated.md); the behaviour is in Papyrus here.

The script is built around the singers: one alias per patron reached
through Patron(i), a "night" that runs past midnight (NightOf), and an
audience seated when a Singing Settler song starts, nobody swapping chairs.
"""
import pytest
import pathlib

REPO = pathlib.Path(__file__).resolve().parent.parent


def _psc(name: str) -> str:
    return (REPO / "papyrus" / name).read_text(encoding="utf-8", errors="replace")


def _function(src: str, name: str) -> str:
    """One function's code, comment lines dropped."""
    body = src[src.index(f"Function {name}("):]
    body = body[:body.index("EndFunction")]
    return "\n".join(l for l in body.splitlines() if not l.strip().startswith(";"))


class TestSeatedJoinersAreNotYankedUp:

    def test_the_forced_evaluation_skips_a_sitting_participant(self):
        conv = _psc("MantellaConversation.psc")
        body = conv[conv.index("Function CauseReassignmentOfParticipantAlias"):]
        body = body[:body.index("EndFunction")]
        assert "if tmpActor && tmpActor.GetSitState() == 0" in body
        assert "tmpActor.EvaluatePackage(true)" in body


class TestTheBarNightScript:

    def test_it_exists_and_is_self_contained(self):
        src = _psc("MantellaBarNight.psc")
        assert src.startswith("Scriptname MantellaBarNight extends Quest")
        # depends on the game's workshop scripts and SUP, never on Mantella's own
        assert "MantellaConversation" not in src.split("{", 1)[1].split("}", 1)[1]
        assert "MantellaRepository" not in src

    def test_the_table_is_a_cluster_of_free_chairs_near_the_bar(self):
        src = _psc("MantellaBarNight.psc")
        assert "Game.GetForm(0x00074EC7) as Keyword" in src      # AnimFurnBarStool
        assert "Game.GetForm(0x00030BB2) as Keyword" in src      # AnimFurnChairSitAnims
        assert "IsFurnitureInUse()" in src
        assert "GetDistance(seed) <= TableRadius" in src

    def test_patrons_are_off_work_settlers_who_are_standing(self):
        src = _psc("MantellaBarNight.psc")
        assert "GetWorkshopActors(ws)" in _function(src, "FreeSettlers")
        who = _function(src, "Eligible")
        # anyone already sitting, a companion or the player is passed over ...
        assert "who == Game.GetPlayer() || who.IsPlayerTeammate() || who.GetSitState() != 0" in who
        # ... and so is anyone at work: guards and round-the-clock jobs always, workers until the day ends
        assert "job.bIsGuard || job.bWork24Hours" in who
        assert "job.bIsWorker && hour < WorkEndHour" in who
        # adults only, and never the singer or someone who has a chair already
        assert "who.IsChild()" in who
        assert "IsAlreadyAPatron(who) || IsASinger(who)" in who

    def test_each_patron_leaves_at_their_own_time(self):
        src = _psc("MantellaBarNight.psc")
        assert "Utility.RandomFloat(0.0 - CloseSpread, CloseSpread / 2.0)" in _function(src, "TryStartNight")
        # the time is kept per alias when the patron is seated ...
        assert "leaveAt[slot] = nowDays + hoursAway / 24.0" in _function(src, "Seat")
        # ... and checked every tick, along with the two things that end an evening early
        assert "nowDays >= leaveAt[i] || patron.IsDead() || patron.IsInCombat()" in _function(src, "ReleaseDue")
        release = _function(src, "Release")
        assert "Patron(slot).Clear()" in release
        assert "patron.SetLinkedRef(None, ChairLink())" in release
        assert "leaveAt[slot] = 0.0" in release

    def test_one_party_a_night(self):
        src = _psc("MantellaBarNight.psc")
        # a night runs past midnight, so it is counted from opening time, not by the calendar day
        assert "Math.Floor(nowDays - (OpenHour - 6.0) / 24.0) as int" in _function(src, "NightOf")
        tick = src[src.index("Event OnTimer(int aiTimerID)"):]
        tick = tick[:tick.index("EndEvent")]
        assert "NightOf(nowDays) != lastNight && nowDays >= nextTryAt" in tick
        assert "lastNight = NightOf(nowDays)" in tick
        # no table found: tried again in a quarter of an hour, not on every tick
        assert "nextTryAt = nowDays + 0.25 / 24.0" in tick

    def test_a_song_starting_seats_the_audience_once(self):
        # A chair each for the show, kept until their own leaving time -
        # no musical chairs.
        src = _psc("MantellaBarNight.psc")
        watch = _function(src, "WatchTheShow")
        assert "if (playing && !songwas)" in watch.lower()          # on the song's first tick only
        assert "SeatAudience(ws, nowDays, hour)" in watch
        seat = _function(src, "SeatAudience")
        assert "FreeChairsNear(singer, StageRadius)" in seat
        assert "FreeSettlers(ws, hour, singer, StageRadius)" in seat
        # each gets the free chair nearest the stage, and that chair is then taken off the list
        assert "chairs[c].GetDistance(singer) < chairs[best].GetDistance(singer)" in seat
        assert "chairs.Remove(best)" in seat
        # they drift off between the end of the show (or now, when it runs late) and closing - never a
        # leaving time that is already past, which stood them up again within the minute
        assert "fromHour + Utility.RandomFloat(0.25, CloseHour - fromHour)" in seat
        assert "If (CloseHour - hour < 0.5)" in seat          # a show at closing time seats nobody
        assert 'Seat(patron, chair, nowDays, hour, leaveHour, "for the show")' in seat
        assert '"[BarNight] audience: " + seated + " seated for "' in seat

    def test_a_seated_patron_is_not_picked_again(self):
        src = _psc("MantellaBarNight.psc")
        # the alias holds them and the chair link names their chair until Release
        seat = _function(src, "Seat")
        assert "patron.SetLinkedRef(chair, ChairLink())" in seat
        assert "Patron(slot).ForceRefTo(patron)" in seat
        assert "Patron(i).GetActorReference() == who" in _function(src, "IsAlreadyAPatron")
        # a chair somebody is using is never offered
        assert "!near[i].IsFurnitureInUse()" in _function(src, "FreeChairsNear")

    @pytest.mark.private_files
    def test_the_ck_spec_is_written(self):
        doc = (REPO / "docs" / "ck_barnight_and_seated.md").read_text(encoding="utf-8")
        assert "BarNightSit" in doc and "MantellaBarNightChair" in doc
        assert "GetSitState" in doc and "MantellaSeatedPatch.esp" in doc
