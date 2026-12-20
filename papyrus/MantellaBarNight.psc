Scriptname MantellaBarNight extends Quest
{Bar Night for Mantella (MantellaBarNight.esp): settlers take a table at the bar
in the evening, sit down for the singer's show and stay in their chairs until
closing, leaving one by one.

Without it, settlers in a settlement bar keep standing up, sitting down and
walking about - the workshop sandbox re-rolls its furniture every few minutes and knows nothing of tables or of a show. This
quest gives them a chair and holds them in it: each patron goes into one of
the quest's aliases, every alias carries the BarNightSit package (sit at the
linked ref with the MantellaBarNightChair keyword) at quest priority 60, above
the workshop sandbox (25-30), so nothing re-rolls them.

Two ways in, both once a tick:
  - The table. From opening time, in a player-owned settlement the player is
    standing in, with a bar (bar stools, or a counter called a bar): the free
    chairs near the bar, a cluster of them within TableRadius of each other -
    that IS a table - and up to MaxAtTable off-work settlers, one chair each.
  - The audience. When a Singing Settler song starts, every off-work adult
    settler within StageRadius of the singer who is not seated yet gets the
    free chair nearest the stage. Never the singer, a guard, anyone on a
    24-hour job (vendors, the bartender), a companion, a child.
Everyone leaves at their own time, spread around closing; a patron in combat
or dead is released at once. Released: alias cleared, link removed, AI
re-evaluated - they stand up and go about their evening like anyone else.

Hours: Singing Settler's own schedule when it is installed (AkaSinger.esp
quest 0x1734, AkaSingerQuestScript: ScheduleWorkStartTime = the show,
ScheduleRelaxStartTime, ScheduleSleepStartTime, read with GetPropertyValue) -
the bar opens half an hour before the show, the audience drifts off between
relax and sleep time, the table around sleep time. Without it: 18:00 - 23:00.
Singing Settler is reached with GetFormFromFile, never as a master: this
plugin depends on Fallout4.esm only.

Everything the game needs to know is in the plugin (quest, 12 aliases,
package, keyword); everything it decides is here. No script properties: the
aliases are GetAlias(0..11) and the forms come from the plugin by id, so the
plugin is built without the Creation Kit (tools/bar_night/build.py).}

int TickTimerID = 1
int PATRONS = 12

; --- hours (Singing Settler's when installed, see ReadSchedule) -------------------
float OpenHour = 18.0        ; the bar fills from here
float ShowHour = 18.5        ; the singer's first set
float RelaxHour = 22.0       ; the show is over; the audience starts to drift off
float CloseHour = 23.0       ; everyone has gone to bed by about here
float CloseSpread = 1.0      ; table patrons leave CloseHour +/- this
float WorkEndHour = 20.0     ; assigned workers are not asked before this hour
int MaxAtTable = 4
float BarRadius = 1500.0     ; chairs further than this from the bar are not the bar's
float TableRadius = 220.0    ; chairs this close to each other share a table
float StageRadius = 1400.0   ; ~20 m: the audience and its chairs, around the singer

float[] leaveAt              ; per alias: game time (days) when the patron leaves
int lastNight = -1           ; the night the table was seated (see NightOf)
float nextTryAt = 0.0        ; game time before which the table is not tried again
int scheduleDay = -1         ; the day the schedule was last read
bool songWas = false
bool ssInstalled = false

; --- forms -------------------------------------------------------------------------

Keyword Function ChairLink()
    Return Game.GetFormFromFile(0x00000800, "MantellaBarNight.esp") as Keyword
EndFunction

ReferenceAlias Function Patron(int i)
    Return GetAlias(i) as ReferenceAlias
EndFunction

Quest Function SingingSettlerQuest()
    If (!ssInstalled)
        Return None
    EndIf
    Return Game.GetFormFromFile(0x00001734, "AkaSinger.esp") as Quest
EndFunction

; Singing Settler's song scenes (female, male, other): one of them plays while a song does
bool Function SongScenePlaying()
    If (!ssInstalled)
        Return False
    EndIf
    Scene s1 = Game.GetFormFromFile(0x00010383, "AkaSinger.esp") as Scene
    Scene s2 = Game.GetFormFromFile(0x00010390, "AkaSinger.esp") as Scene
    Scene s3 = Game.GetFormFromFile(0x000072E0, "AkaSinger.esp") as Scene
    Return (s1 && s1.IsPlaying()) || (s2 && s2.IsPlaying()) || (s3 && s3.IsPlaying())
EndFunction

Actor Function SingerOnStage()
    Quest ss = SingingSettlerQuest()
    If (!ss)
        Return None
    EndIf
    ReferenceAlias onStage = ss.GetAlias(0) as ReferenceAlias
    If (!onStage)
        Return None
    EndIf
    Return onStage.GetActorRef()
EndFunction

bool Function IsASinger(Actor a)
    Quest ss = SingingSettlerQuest()
    If (!ss)
        Return False
    EndIf
    RefCollectionAlias all = ss.GetAlias(2) as RefCollectionAlias
    Return all && all.Find(a) >= 0
EndFunction

; --- start -------------------------------------------------------------------------

Event OnInit()
    Setup()
EndEvent

Event Actor.OnPlayerLoadGame(Actor akSender)
    Setup()
EndEvent

Function Setup()
    RegisterForRemoteEvent(Game.GetPlayer(), "OnPlayerLoadGame")
    If (!leaveAt || leaveAt.Length != PATRONS)
        leaveAt = new float[12]
    EndIf
    ssInstalled = Game.IsPluginInstalled("AkaSinger.esp")
    scheduleDay = -1
    ReadSchedule()
    StartTimer(5.0, TickTimerID)
    Debug.Trace("[BarNight] ready: Singing Settler " + ssInstalled + ", open " + OpenHour + " show " + ShowHour + " relax " + RelaxHour + " close " + CloseHour)
EndFunction

; Singing Settler's schedule: hours as its quest script holds them. The values
; may be int or float; a Var cast to the wrong type gives 0.
float Function HourOf(Var v)
    float f = v as float
    If (f == 0.0)
        f = (v as int) as float
    EndIf
    Return f
EndFunction

Function ReadSchedule()
    Quest ss = SingingSettlerQuest()
    If (!ss)
        Return
    EndIf
    ScriptObject so = ss.CastAs("AkaSingerQuestScript")
    If (!so)
        Return
    EndIf
    float work = HourOf(so.GetPropertyValue("ScheduleWorkStartTime"))
    float relax = HourOf(so.GetPropertyValue("ScheduleRelaxStartTime"))
    float sleep = HourOf(so.GetPropertyValue("ScheduleSleepStartTime"))
    If (work <= 0.0 || sleep <= 0.0)
        Return
    EndIf
    ; a night can cross midnight (show 22, sleep 1): hours past midnight count on from 24
    If (relax < work)
        relax += 24.0
    EndIf
    If (sleep <= work)
        sleep += 24.0
    EndIf
    If (relax > sleep)
        relax = sleep - 1.0
    EndIf
    ShowHour = work
    OpenHour = work - 0.5
    RelaxHour = relax
    CloseHour = sleep
EndFunction

; The hour on the night's own clock: an hour before the bar's day starts (six hours
; before opening) counts on from 24, so a night crossing midnight compares simply.
float Function NightHour(float hour)
    If (hour < OpenHour - 6.0)
        Return hour + 24.0
    EndIf
    Return hour
EndFunction

; Which night this is: the day that began six hours before opening time.
int Function NightOf(float nowDays)
    Return Math.Floor(nowDays - (OpenHour - 6.0) / 24.0) as int
EndFunction

; --- the tick ----------------------------------------------------------------------

Event OnTimer(int aiTimerID)
    If (aiTimerID != TickTimerID)
        Return
    EndIf
    float nowDays = Utility.GetCurrentGameTime()
    float hour = NightHour((nowDays - Math.Floor(nowDays)) * 24.0)
    int today = Math.Floor(nowDays) as int
    If (today != scheduleDay)
        scheduleDay = today
        ReadSchedule()
    EndIf
    ReleaseDue(nowDays)
    WorkshopScript ws = CurrentWorkshop()
    bool open = ws && hour >= OpenHour && hour < CloseHour
    If (open)
        If (NightOf(nowDays) != lastNight && nowDays >= nextTryAt && hour < CloseHour - 1.0)
            If (TryStartNight(ws, nowDays, hour))
                lastNight = NightOf(nowDays)
            Else
                nextTryAt = nowDays + 0.25 / 24.0      ; a quarter hour, not every tick
            EndIf
        EndIf
        WatchTheShow(ws, nowDays, hour)
        StartTimer(3.0, TickTimerID)       ; a song must seat the audience within seconds
    Else
        songWas = False
        StartTimer(10.0, TickTimerID)
    EndIf
EndEvent

; The workshop of the settlement the player is standing in, if it is theirs.
WorkshopScript Function CurrentWorkshop()
    Location loc = Game.GetPlayer().GetCurrentLocation()
    If (!loc)
        Return None
    EndIf
    Keyword settlementKw = Game.GetForm(0x00083C9A) as Keyword   ; LocTypeWorkshopSettlement
    If (!settlementKw || !loc.HasKeyword(settlementKw))
        Return None
    EndIf
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    If (!wsParent)
        Return None
    EndIf
    WorkshopScript ws = wsParent.GetWorkshopFromLocation(loc)
    If (ws && ws.OwnedByPlayer)
        Return ws
    EndIf
    Return None
EndFunction

; --- who may sit -------------------------------------------------------------------

; Off work, on their feet, an adult, not the singer, not already a patron.
bool Function Eligible(Actor who, float hour)
    If (!who || who.IsDead() || !who.Is3DLoaded() || who.IsInCombat() || who.IsChild())
        Return False
    EndIf
    If (who == Game.GetPlayer() || who.IsPlayerTeammate() || who.GetSitState() != 0)
        Return False
    EndIf
    If (IsAlreadyAPatron(who) || IsASinger(who))
        Return False
    EndIf
    WorkshopNPCScript job = who as WorkshopNPCScript
    If (job)
        If (job.bIsGuard || job.bWork24Hours)
            Return False                   ; guards, vendors, the bartender: on duty
        EndIf
        If (job.bIsWorker && hour < WorkEndHour)
            Return False
        EndIf
    EndIf
    Return True
EndFunction

bool Function IsAlreadyAPatron(Actor who)
    int i = 0
    While (i < PATRONS)
        If (Patron(i).GetActorReference() == who)
            Return True
        EndIf
        i += 1
    EndWhile
    Return False
EndFunction

int Function FreeSlot()
    int i = 0
    While (i < PATRONS)
        If (!Patron(i).GetReference())
            Return i
        EndIf
        i += 1
    EndWhile
    Return -1
EndFunction

; Free, loaded chairs within radius of a reference.
ObjectReference[] Function FreeChairsNear(ObjectReference centre, float radius)
    Keyword chairKw = Game.GetForm(0x00030BB2) as Keyword      ; AnimFurnChairSitAnims
    ObjectReference[] near = centre.FindAllReferencesWithKeyword(chairKw, radius)
    ObjectReference[] chairs = new ObjectReference[0]
    int i = 0
    While (near && i < near.Length && chairs.Length < 64)
        If (near[i] && !near[i].IsFurnitureInUse() && near[i].Is3DLoaded())
            chairs.Add(near[i])
        EndIf
        i += 1
    EndWhile
    Return chairs
EndFunction

; Seat one patron: the alias, the chair link, their leaving time. False = no alias left.
bool Function Seat(Actor patron, ObjectReference chair, float nowDays, float hour, float leaveHour, string why)
    int slot = FreeSlot()
    If (slot < 0)
        Return False
    EndIf
    float hoursAway = leaveHour - hour
    If (hoursAway < 0.25)
        hoursAway = 0.25
    EndIf
    patron.SetLinkedRef(chair, ChairLink())
    Patron(slot).ForceRefTo(patron)
    leaveAt[slot] = nowDays + hoursAway / 24.0
    patron.EvaluatePackage()
    Debug.Trace("[BarNight] " + patron.GetDisplayName() + " takes a chair " + why + ", leaving around " + leaveHour)
    Return True
EndFunction

; --- the table ---------------------------------------------------------------------

; Where the bar is: the first of its stools, else a counter named as a bar.
ObjectReference Function FindBar(WorkshopScript ws)
    Keyword stoolKw = Game.GetForm(0x00074EC7) as Keyword      ; AnimFurnBarStool
    ObjectReference[] stools = ws.FindAllReferencesWithKeyword(stoolKw, 8000.0)
    If (stools && stools.Length > 0)
        Return stools[0]
    EndIf
    Keyword counterKw = Game.GetForm(0x0005BC4E) as Keyword    ; AnimFurnBarShopKeep
    ObjectReference[] counters = ws.FindAllReferencesWithKeyword(counterKw, 8000.0)
    int i = 0
    While (counters && i < counters.Length)
        Form base = counters[i].GetBaseObject()
        If (base && SUP_F4SEVR.StringContains(base.GetName(), "Bar"))
            Return counters[i]
        EndIf
        i += 1
    EndWhile
    Return None
EndFunction

bool Function TryStartNight(WorkshopScript ws, float nowDays, float hour)
    ObjectReference bar = FindBar(ws)
    If (!bar)
        Return False
    EndIf
    ObjectReference[] chairs = FreeChairsNear(bar, BarRadius)
    If (chairs.Length == 0)
        Return False
    EndIf
    ; A table: the chairs within TableRadius of a randomly chosen one.
    ObjectReference seed = chairs[Utility.RandomInt(0, chairs.Length - 1)]
    ObjectReference[] table = new ObjectReference[0]
    int i = 0
    While (i < chairs.Length && table.Length < MaxAtTable)
        If (chairs[i].GetDistance(seed) <= TableRadius)
            table.Add(chairs[i])
        EndIf
        i += 1
    EndWhile
    Actor[] free = FreeSettlers(ws, hour, None, 0.0)
    If (free.Length == 0)
        Return False
    EndIf
    int seated = 0
    int chairIndex = 0
    While (chairIndex < table.Length && free.Length > 0)
        int pick = Utility.RandomInt(0, free.Length - 1)
        Actor patron = free[pick]
        free.Remove(pick)
        float leaveHour = CloseHour + Utility.RandomFloat(0.0 - CloseSpread, CloseSpread / 2.0)
        If (!Seat(patron, table[chairIndex], nowDays, hour, leaveHour, "at the bar"))
            chairIndex = table.Length
        Else
            seated += 1
            chairIndex += 1
        EndIf
    EndWhile
    Return seated > 0
EndFunction

; This settlement's people who may sit now; within radius of centre when one is given.
Actor[] Function FreeSettlers(WorkshopScript ws, float hour, ObjectReference centre, float radius)
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    ObjectReference[] people = wsParent.GetWorkshopActors(ws)
    Actor[] free = new Actor[0]
    int i = 0
    While (people && i < people.Length && free.Length < 32)
        Actor who = people[i] as Actor
        If (Eligible(who, hour) && (!centre || who.GetDistance(centre) <= radius))
            free.Add(who)
        EndIf
        i += 1
    EndWhile
    Return free
EndFunction

; --- the audience ------------------------------------------------------------------

Function WatchTheShow(WorkshopScript ws, float nowDays, float hour)
    bool playing = SongScenePlaying()
    If (playing && !songWas)
        SeatAudience(ws, nowDays, hour)
    EndIf
    songWas = playing
EndFunction

; A song has started: everyone near the stage who may sit gets the nearest free chair.
Function SeatAudience(WorkshopScript ws, float nowDays, float hour)
    Actor singer = SingerOnStage()
    If (!singer || !singer.Is3DLoaded())
        Return
    EndIf
    ; nobody is seated for a show that begins as the bar closes: each took a chair with a leaving time
    ; already past and stood up again within the minute
    If (CloseHour - hour < 0.5)
        Return
    EndIf
    ObjectReference[] chairs = FreeChairsNear(singer, StageRadius)
    If (chairs.Length == 0)
        Return
    EndIf
    Actor[] free = FreeSettlers(ws, hour, singer, StageRadius)
    int seated = 0
    While (free.Length > 0 && chairs.Length > 0)
        int pick = Utility.RandomInt(0, free.Length - 1)
        Actor patron = free[pick]
        free.Remove(pick)
        ; the free chair nearest the stage
        int best = 0
        int c = 1
        While (c < chairs.Length)
            If (chairs[c].GetDistance(singer) < chairs[best].GetDistance(singer))
                best = c
            EndIf
            c += 1
        EndWhile
        ObjectReference chair = chairs[best]
        chairs.Remove(best)
        ; the audience drifts off between the end of the show and bedtime
        ; from now on when the show runs late: drawn from the whole evening, the time could lie behind
        float fromHour = hour
        If (fromHour < RelaxHour)
            fromHour = RelaxHour
        EndIf
        ; at least a quarter of an hour: less is the shortest stay there is, and half the room stood up at once
        float leaveHour = fromHour + Utility.RandomFloat(0.25, CloseHour - fromHour)
        If (!Seat(patron, chair, nowDays, hour, leaveHour, "for the show"))
            free = new Actor[0]
        Else
            seated += 1
        EndIf
    EndWhile
    If (seated > 0)
        Debug.Trace("[BarNight] audience: " + seated + " seated for " + singer.GetDisplayName())
    EndIf
EndFunction

; --- leaving -----------------------------------------------------------------------

; Every patron past their time, dead or fighting is released. Returns how many stay.
int Function ReleaseDue(float nowDays)
    int seated = 0
    int i = 0
    While (i < PATRONS)
        Actor patron = Patron(i).GetActorReference()
        If (patron)
            If (nowDays >= leaveAt[i] || patron.IsDead() || patron.IsInCombat())
                Release(i)
            Else
                seated += 1
            EndIf
        EndIf
        i += 1
    EndWhile
    Return seated
EndFunction

Function Release(int slot)
    Actor patron = Patron(slot).GetActorReference()
    Patron(slot).Clear()
    If (patron)
        patron.SetLinkedRef(None, ChairLink())
        patron.EvaluatePackage()
        Debug.Trace("[BarNight] " + patron.GetDisplayName() + " calls it a night")
    EndIf
    leaveAt[slot] = 0.0
EndFunction
