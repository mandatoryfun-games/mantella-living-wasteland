Scriptname MantellaRepository extends Quest Conditional

Import MantellaLauncher
;keycode properties
int property textkeycode auto
int property textAndVisionKeycode auto
int property MantellaVisionKeycode auto
int property gameEventkeycode auto
int property startConversationkeycode auto

int property MenuEventSelector auto
MantellaConversation property conversation auto
MantellaConstants property ConstantsScript auto
Quest Property MantellaVisibleCollectionQuest Auto 
RefCollectionAlias Property MantellaVisibleNPCRefCollection  Auto
Quest Property MantellaNPCCollectionQuest Auto 
RefCollectionAlias Property MantellaNPCCollection  Auto


;endFlagMantellaConversationOne exists to prevent conversation loops from getting stuck on NPCs if Mantella crashes or interactions gets out of sync
bool property endFlagMantellaConversationOne auto
string property currentFO4version auto
bool property isFO4VR auto Conditional
bool property microphoneEnabled auto Conditional
bool property radiantEnabled auto
float property radiantDistance auto
; (v173) a settlement's ratings and supply lines (2.8 s to read, every caravan route walked), kept between
; conversations: the conversation's own copy went with each conversation, and every grip read them again
Location property settleCacheLoc auto
string property settleCacheStr auto
float property settleCacheAt = -1000.0 auto

; (v174) Caches kept until the event that changes them, between conversations too. Each has a generation, counted
; up by every clearing: a value built while an event cleared the cache (the build takes long enough for that) is
; not stored over the change.
; The player's outfit as last built for the server: cleared when the player equips or unequips anything, sits in or
; gets out of something (power armour), and at a load.
string property playerWornCache auto
bool property playerWornCached auto
int property playerWornGen auto

Function ForgetPlayerWorn()
    playerWornCached = false
    playerWornGen += 1
EndFunction

; (v178) What happened while nobody was talking: a conversation started with an empty list of events, so a trade,
; a fight or a find a minute before it was lost. The last few are kept here (in the save) with when and where, and
; told at the next conversation the player starts - to a companion, or to someone in the place it happened, within
; an hour of game time; a trade to the vendor it was with, within a day. Each is told once.
string[] _earlierText
float[] _earlierAt
Location[] _earlierWhere
Actor[] _earlierWho
int EARLIER_MAX = 10 const
float EARLIER_NEAR_DAYS = 0.0417 const          ; an hour
float EARLIER_WITH_DAYS = 1.0 const             ; a trade, to the vendor

Function RememberEarlier(string text, Actor who)
    if !_earlierText
        _earlierText = new string[0]
        _earlierAt = new float[0]
        _earlierWhere = new Location[0]
        _earlierWho = new Actor[0]
    endif
    while _earlierText.Length >= EARLIER_MAX
        _earlierText.Remove(0)
        _earlierAt.Remove(0)
        _earlierWhere.Remove(0)
        _earlierWho.Remove(0)
    endwhile
    _earlierText.Add(text)
    _earlierAt.Add(Utility.GetCurrentGameTime())
    _earlierWhere.Add(Game.GetPlayer().GetCurrentLocation())
    _earlierWho.Add(who)
EndFunction

; (v179) A trader's stock lockers, learnt from a trade with them (measured: a shop keeps goods and caps in one or
; more lockers; all move at Accept), and what is in them as last built for the server. The list is built again
; after a trade with them and at a load - the events that change it that a script can see (a restock raises none).
Actor[] _stockWho
ObjectReference[] _stockChest
Actor[] _stockBuiltFor
string[] _stockBuilt

Function NoteStockChest(Actor trader, ObjectReference chest)
    if !trader || !chest || chest == Game.GetPlayer()
        return
    endif
    if !_stockWho
        _stockWho = new Actor[0]
        _stockChest = new ObjectReference[0]
    endif
    int i = 0
    while i < _stockWho.Length
        if _stockWho[i] == trader && _stockChest[i] == chest
            return
        endif
        i += 1
    endwhile
    if _stockWho.Length < 120
        _stockWho.Add(trader)
        _stockChest.Add(chest)
    endif
EndFunction

ObjectReference[] Function StockChestsOf(Actor trader)
    ObjectReference[] out = new ObjectReference[0]
    if _stockWho && trader
        int i = 0
        while i < _stockWho.Length
            if _stockWho[i] == trader && _stockChest[i]
                out.Add(_stockChest[i])
            endif
            i += 1
        endwhile
    endif
    return out
EndFunction

Function ForgetStock(Actor trader)
    if _stockBuiltFor
        int i = _stockBuiltFor.Find(trader)
        if i >= 0
            _stockBuiltFor.Remove(i)
            _stockBuilt.Remove(i)
        endif
    endif
EndFunction

Function ForgetAllStock()
    _stockBuiltFor = new Actor[0]
    _stockBuilt = new string[0]
EndFunction

; "" when not built since the last change
string Function BuiltStock(Actor trader)
    if _stockBuiltFor
        int i = _stockBuiltFor.Find(trader)
        if i >= 0
            return _stockBuilt[i]
        endif
    endif
    return ""
EndFunction

Function KeepStock(Actor trader, string stock)
    if !_stockBuiltFor
        ForgetAllStock()
    endif
    ForgetStock(trader)
    if _stockBuiltFor.Length >= 32
        _stockBuiltFor.Remove(0)
        _stockBuilt.Remove(0)
    endif
    _stockBuiltFor.Add(trader)
    _stockBuilt.Add(stock)
EndFunction

; The earlier happenings these people may know of, as "mantella_fact|earlier|<minutes ago>|<event>", oldest first;
; those returned are forgotten.
string[] Function TakeEarlierFor(Actor[] people)
    string[] out = new string[0]
    if !_earlierText
        return out
    endif
    Actor player = Game.GetPlayer()
    float now = Utility.GetCurrentGameTime()
    int i = 0
    while i < _earlierText.Length
        float age = now - _earlierAt[i]
        bool tell = false
        if _earlierWho[i]
            tell = age <= EARLIER_WITH_DAYS && people.Find(_earlierWho[i]) >= 0
        elseif age <= EARLIER_NEAR_DAYS
            int j = 0
            while j < people.Length && !tell
                Actor a = people[j]
                if a && a != player
                    tell = a.IsPlayerTeammate() || (_earlierWhere[i] && a.GetCurrentLocation() == _earlierWhere[i])
                endif
                j += 1
            endwhile
        endif
        if tell
            out.Add("mantella_fact|earlier|" + ((age * 1440.0) as int) + "|" + _earlierText[i])
            _earlierText.Remove(i)
            _earlierAt.Remove(i)
            _earlierWhere.Remove(i)
            _earlierWho.Remove(i)
        elseif age > EARLIER_WITH_DAYS
            _earlierText.Remove(i)
            _earlierAt.Remove(i)
            _earlierWhere.Remove(i)
            _earlierWho.Remove(i)
        else
            i += 1
        endif
    endwhile
    return out
EndFunction

; A settler's job (vendor, farmer, guard...): cleared by the workshop's own events - someone assigned or unassigned,
; added to a settlement, sent on a caravan, a workshop object built or destroyed - and at a load. Their posts and
; bed are not kept: the game hands out beds with no event, and where they stand changes all the time.
string JOB_UNKNOWN = "?" const
Actor[] jobCacheActor
string[] jobCacheJob
int property jobCacheGen auto

; The job kept for them, or "?" when there is none.
string Function JobFor(Actor who)
    if !who || !jobCacheActor
        return JOB_UNKNOWN
    endif
    int i = jobCacheActor.Find(who)
    if i < 0
        return JOB_UNKNOWN
    endif
    return jobCacheJob[i]
EndFunction

; Kept only if nothing cleared the cache since the caller read jobCacheGen.
Function JobStore(Actor who, string job, int gen)
    if !who || gen != jobCacheGen
        return
    endif
    if !jobCacheActor || jobCacheActor.Length >= 64
        jobCacheActor = new Actor[0]
        jobCacheJob = new string[0]
    endif
    int i = jobCacheActor.Find(who)
    if i < 0
        jobCacheActor.Add(who)
        jobCacheJob.Add(job)
    else
        jobCacheJob[i] = job
    endif
EndFunction

Function ClearJobCache()
    jobCacheActor = new Actor[0]
    jobCacheJob = new string[0]
    jobCacheGen += 1
EndFunction

; At every load (the listener calls it): what was cached belongs to another moment of the game.
Function WatchWorkshopEvents()
    ClearJobCache()
    ForgetPlayerWorn()
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent
        return
    endif
    RegisterForCustomEvent(wsParent, "WorkshopActorAssignedToWork")
    RegisterForCustomEvent(wsParent, "WorkshopActorUnassigned")
    RegisterForCustomEvent(wsParent, "WorkshopAddActor")
    RegisterForCustomEvent(wsParent, "WorkshopActorCaravanAssign")
    RegisterForCustomEvent(wsParent, "WorkshopActorCaravanUnassign")
    RegisterForCustomEvent(wsParent, "WorkshopObjectBuilt")
    RegisterForCustomEvent(wsParent, "WorkshopObjectDestroyed")
EndFunction

Event WorkshopParentScript.WorkshopActorAssignedToWork(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopActorUnassigned(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopAddActor(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopActorCaravanAssign(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopActorCaravanUnassign(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopObjectBuilt(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent

Event WorkshopParentScript.WorkshopObjectDestroyed(WorkshopParentScript akSender, Var[] akArgs)
    ClearJobCache()
EndEvent
float property radiantFrequency auto

;vision parameters
bool property hideVisionMenu auto Conditional
; The "Listening..." notification covers the view in VR. False plays a short
; sound instead; the cue itself cannot be dropped, since the microphone takes
; a few seconds to open and the player would otherwise talk into nothing.
bool property showListeningText = false auto conditional

bool property allowVision auto Conditional
bool property allowVisionHints auto Conditional
bool property hasPendingVisionCheck auto
bool property isInWorkshopMode = false auto
string property visionResolution auto
int property visionResize auto Conditional
String property ActorsInCellArray auto
String property VisionDistanceArray auto

;function calling parameters
bool property hideFunctionMenu auto Conditional
bool property allowFunctionCalling auto Conditional
Quest Property MantellaFunctionNPCCollectionQuest Auto 
RefCollectionAlias Property MantellaFunctionNPCCollection  Auto
Actor[] Property MantellaFunctionInferenceActorList  Auto ;is this really necessary?
String Property MantellaFunctionInferenceActorNamesList  Auto
String Property MantellaFunctionInferenceActorDistanceList  Auto
String Property MantellaFunctionInferenceActorIDsList  Auto
int property NPCAIPackageSelector auto Conditional
bool property isAParticipantInteractingWithGroundItems auto conditional
;MantellaFunctionSourceFaction values
;-1 = default state
;0 = wait
;1 = follow non-player
;2 = attack
;3 = loot
;4 = use item (item must be specified below)
;5 = follow player
;6 = use spell (skyrim only)
int property NPCAIItemToUseSelector auto Conditional
;1 = stimpak
int property NPCAIItemToLootSelector auto Conditional
;0 = any
;1 = weapon
;2 = armor
;3 = junk
;4 = consumables


int Property HTTPTimeOutHolotapeValue Auto Conditional
bool property allowActionAggro auto Conditional
bool property allowNPCsStayInPlace auto Conditional
bool property allowFollow auto Conditional
bool property allowActionInventory auto Conditional
bool property allowCrosshairTracking auto Conditional
Spell property MantellaSpell auto
Perk property ActivatePerk auto
;variables below for Player game event tracking
bool property playerTrackingOnItemAdded auto Conditional
bool property playerTrackingOnItemRemoved auto Conditional
bool property playerTrackingOnHit auto Conditional
bool property playerTrackingOnLocationChange auto Conditional
bool property playerTrackingOnObjectEquipped auto Conditional
bool property playerTrackingOnObjectUnequipped auto Conditional
bool property playerTrackingOnSit auto Conditional
bool property playerTrackingOnGetUp auto Conditional
bool property playerTrackingFireWeapon auto Conditional
bool property playerTrackingRadiationDamage auto Conditional
bool property playerTrackingSleep auto Conditional
bool property playerTrackingCripple auto Conditional
bool property playerTrackingHealTeammate auto Conditional

bool property allowTrackPlayerState auto Conditional


;variables below for Mantella Target tracking
bool property targetTrackingItemAdded auto 
bool property targetTrackingItemRemoved auto
bool property targetTrackingOnHit auto
bool property targetTrackingOnCombatStateChanged auto
bool property targetTrackingOnObjectEquipped auto
bool property targetTrackingOnObjectUnequipped auto
bool property targetTrackingOnSit auto
bool property targetTrackingOnGetUp auto
bool property targetTrackingCompleteCommands auto
bool property targetTrackingGiveCommands auto


;variables below are to prevent game listener events from firing too often
bool property EventFireWeaponSpamBlocker auto
bool property EventRadiationDamageSpamBlocker auto
bool property EventOnHitSpamBlocker auto
int property WeaponFiredCount auto
int property HitCount auto


;player Variables
float property PlayerRadFactoredHealth auto
float property PlayerRadiationPercent auto
; (v152) when the player was last seen crouched (Utility.GetCurrentRealTime(), set by the listener's sneak
; events). The state line is built a few seconds after the player spoke, and the VR crouch drops as soon as
; the head rises - to look at who they are talking to - so IsSneaking() was false by then every time.
float property playerSneakSeenAt auto
float property SNEAK_HOLD_SECONDS = 10.0 autoReadOnly
; (v169) only a crouch that lasted is sneaking: bending to the bar for a drink dipped into sneak for a second,
; and the companions whispered their next replies. The listener times each crouch.
float property SNEAK_MEANT_SECONDS = 5.0 autoReadOnly
bool property playerCrouchOpen auto              ; a crouch is going on now
float property playerSneakStartedAt auto         ; when it began
float property playerLastCrouchSeconds auto      ; how long the last finished crouch lasted

;item variables
int property StimpackCount auto
int property RadAwayCount auto

;misc Variabales
ActorValue property HealthAV auto
ActorValue property RadsAV auto
float radiationToHealthRatio = 0.229
Actor property CrosshairActor auto
int CleanupconversationTimer=2
int _cleanupSerial = 0
; (v193) a start by voice sends its request before anyone is on the conversation's list: for these seconds the
; running conversation is the player's, whatever the list says (see OpenMicStartingNow)
float _openMicStartingUntil = 0.0
float OPEN_MIC_STARTING_SECONDS = 3.0 const
; (v193) those the conversation has just cast the Mantella effect on because they were spoken to by voice: the
; effect's start finds them here and does not ask whether to add or remove them
Actor[] _openMicEffectFor

;Callback variables for SimpleTextField
ScriptObject CBscript =  none
string CBfunction
bool Property isFirstConvo = true auto
; (v126) The drink state (MantellaConversation's drinking): kept here because MantellaConversation's own
; variables are wiped by Quest.Start() at every new conversation.
Actor[] Property DrunkActors Auto Hidden
float[] Property DrunkUnitsList Auto Hidden
float[] Property DrunkAtList Auto Hidden          ; game time (days) of each one's last drink
Actor Property DrunkPassedOut Auto Hidden
float Property DrunkPassedOutAt Auto Hidden       ; real time, for the 15 s to get down
ObjectReference Property DrunkSpot Auto Hidden    ; the ground marker
ObjectReference Property DrunkSplat Auto Hidden
bool Property DrunkInWorkshop Auto Hidden
int Property DrunkRelaid Auto Hidden              ; times laid back down after being stood up and moved
float Property DrunkWakeAt Auto Hidden            ; game time (days) the timers are due, 0 = none
float Property DrunkSickAt Auto Hidden
float Property DrunkWindAt Auto Hidden

; (v127) The drink timers live here: MantellaConversation is stopped at the end of every chat and its
; variables wiped at the next, which would leave a drinker on the floor past their wake-up.
; which: 0 wake up, 1 the noise half way, 2 the late sickness.
int DrunkTimerBase = 30 const

Function StartDrunkTimer(float hours, int which)
    if hours < 0.01
        hours = 0.01
    endif
    StartTimerGameTime(hours, DrunkTimerBase + which)
EndFunction

Function CancelDrunkTimer(int which)
    CancelTimerGameTime(DrunkTimerBase + which)
EndFunction

; (v147) the followers' hourly check (dead followers released) lives here too, for the same reason
int FollowCheckTimer = 40 const
bool _followCheckPending = false

; Started only when none is running: started again on every conversation, the hour began anew each time and
; with conversations a few real minutes apart the check never ran.
Function StartFollowCheckTimer()
    if _followCheckPending
        return
    endif
    _followCheckPending = true
    StartTimerGameTime(1.0, FollowCheckTimer)
EndFunction

Event OnTimerGameTime(int aiTimerID)
    if aiTimerID == FollowCheckTimer
        _followCheckPending = false
        conversation.FollowCheck()
    elseif aiTimerID == DrunkTimerBase
        conversation.DrunkWakeDue()
    elseif aiTimerID == DrunkTimerBase + 1
        conversation.WindNow()
    elseif aiTimerID == DrunkTimerBase + 2
        conversation.SickLate()
    endif
EndEvent

;tutorial variables
bool property tutorialActivated auto Conditional
bool property showHolotapeSettingsTutorial auto
bool property showHotkeysTutorial auto
bool property showHTTPSettingsTutorial auto
bool property showRadiantSettingsTutorial auto
bool property showVisionSettingsTutorial auto
bool property showNPCActionsTutorial auto
bool property showEventTrackingTutorial auto
bool property showConversationTimeoutTutorial auto

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Game management functions and events   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Event OnInit()
    reinitializeVariables()
    WatchWorkshopEvents()       ; (v174) a new game has no load to register them at
EndEvent


Function ResetEventSpamBlockers()
    EventFireWeaponSpamBlocker=false
    WeaponFiredCount=0
    EventRadiationDamageSpamBlocker=false
    EventOnHitSpamBlocker=false
    HitCount=0
Endfunction

Function reloadKeys()
    ;called at player load and when reinitializing variables
    setHotkey(textkeycode, "Dialogue")
    setHotkey(gameEventkeycode, "GameEvent")
    setHotkey(startConversationkeycode,"StartConversation")
    setHotkey(textAndVisionKeycode,"DialogueAndVision")
    setHotkey(MantellaVisionKeycode,"MantellaVision")
    RegisterForMenuOpenCloseEvent("WorkshopMenu")
    conversation.RestoreSettings()                              ; Make sure Game settings are restored after a load
Endfunction


Function StopConversations()
    If (conversation.IsRunning())
        conversation.EndConversation()
        _cleanupSerial = convSerial                         ; (v193) the reset below is for THIS conversation only
        StartTimer(5,CleanupconversationTimer)              ;Start a timer to make second hard reset if conversation is still running after
        conversation.conversationIsEnding = false
    EndIf
EndFunction

Function RestartMantellaExe()
    Debug.notification("Attempting to restart Mantella.exe")
    LaunchMantellaExe() 
Endfunction

Event Ontimer( int TimerID)
    if TimerID==TravelTimer
        AdvanceTravel()
    elseif TimerID==IncomingTimer
        IncomingRangOut()               ; (v121)
    elseif TimerID==IncomingAnswerTimer
        AutoAnswerIncoming()
    elseif TimerID==RadioRetryTimer
        RadioRetry()                    ; (v129)
    elseif TimerID==ArriveGreetTimer
        GreetRetry()                    ; (v140)
    elseif TimerID==CleanupconversationTimer 
        ;debug.notification("checking if conversation is still running")
        ; (v193) only the conversation the timer was set for (see the listener's)
        if conversation.IsRunning() && convSerial == _cleanupSerial ;attempts to make a hard reset of the conversation if it's still going on for some reason
             ;previous conversation detected, forcing conversation to end.
             debug.notification("Previous conversation detected after request to end : Cleaning up.")
             Conversation.CleanupConversation()
         endif
     endif
 EndEvent


Function reinitializeVariables()
    ;change the below this is for debug only
    textkeycode=72                  ;H
    gameEventkeycode=89             ;Y
    startConversationkeycode=71     ;G
    reloadKeys()
    radiantEnabled = true
    radiantDistance = 20
    radiantFrequency = 10
    allowVision = false
    allowVisionHints = true
    allowFunctionCalling = false
    visionResolution="auto"
    visionResize=1024
    allowActionAggro = false
    allowActionInventory = false
    allowFollow = false
    allowNPCsStayInPlace = true
    MenuEventSelector=0
    microphoneEnabled = isFO4VR
    ConstantsScript.HTTP_PORT = 4999
    togglePlayerEventTracking(true)
    toggleTargetEventTracking(true)
    HTTPTimeOutHolotapeValue = 240
    Actor PlayerRef = Game.GetPlayer()
    ; If !(PlayerRef.HasPerk(ActivatePerk))
    ;     PlayerRef.AddPerk(ActivatePerk, False)
    ; Endif
    conversation.conversationIsEnding = false
    hideFunctionMenu=true
    hideVisionMenu=false
    allowTrackPlayerState=true
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Toggling and setting functions   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function togglePlayerEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player event tracking is now ON")
    else
        Debug.notification("Player event tracking is now OFF")
    endif
    playerTrackingOnItemAdded = bswitch
    playerTrackingOnItemRemoved = bswitch
    playerTrackingOnHit = bswitch
    playerTrackingOnLocationChange = bswitch
    playerTrackingOnObjectEquipped = bswitch
    playerTrackingOnObjectUnequipped = bswitch
    playerTrackingOnSit = bswitch
    playerTrackingOnGetUp = bswitch
    playerTrackingFireWeapon = bswitch
    playerTrackingRadiationDamage=bswitch
    playerTrackingSleep = bswitch
    playerTrackingCripple = bswitch
    playerTrackingHealTeammate = bswitch
    allowTrackPlayerState = bswitch
EndFunction

Function toggleTrackPlayerState (bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player state tracking is now ON")
    else
        Debug.notification("Player state tracking is now OFF")
    endif
    allowTrackPlayerState = bswitch
EndFunction

Function togglePlayerItemEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player item pickup/drop event tracking is now ON")
    else
        Debug.notification("Player item pickup/drop event tracking is now OFF")
    endif
    playerTrackingOnItemAdded = bswitch
    playerTrackingOnItemRemoved = bswitch
EndFunction

Function togglePlayerHitEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player getting hit event tracking is now ON")
    else
        Debug.notification("Player getting hit event tracking is now OFF")
    endif
    playerTrackingOnHit = bswitch
EndFunction

Function togglePlayerLocationChangeEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player location change event tracking is now ON")
    else
        Debug.notification("Player location change event tracking is now OFF")
    endif
    playerTrackingOnLocationChange = bswitch
EndFunction

Function togglePlayerEquipEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player item equip/unequip event tracking is now ON")
    else
        Debug.notification("Player item equip/unequip event tracking is now OFF")
    endif
    playerTrackingOnObjectEquipped = bswitch
    playerTrackingOnObjectUnequipped = bswitch
EndFunction

Function togglePlayerSitEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player sitting or using workbenches event tracking is now ON")
    else
        Debug.notification("Player sitting or using workbenches event tracking is now OFF")
    endif
    playerTrackingOnSit = bswitch
    playerTrackingOnGetUp = bswitch
EndFunction

Function togglePlayerWeaponFireEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player using their weapon or melee event tracking is now ON")
    else
        Debug.notification("Player using their weapon or melee event tracking is now OFF")
    endif
    playerTrackingFireWeapon = bswitch
EndFunction

Function togglePlayerRadiationDmgEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player taking radiation damage event tracking is now ON")
    else
        Debug.notification("Player taking radiation damage event tracking is now OFF")
    endif
    playerTrackingRadiationDamage=bswitch
EndFunction

Function togglePlayerSleepEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player sleeping event tracking is now ON")
    else
        Debug.notification("Player sleeping event tracking is now OFF")
    endif
    playerTrackingSleep = bswitch
EndFunction

Function togglePlayerCrippleEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player getting crippled event tracking is now ON")
    else
        Debug.notification("Player getting crippled event tracking is now OFF")
    endif
    playerTrackingCripple = bswitch
EndFunction

Function togglePlayerHealTeammateEventTracking(bool bswitch)
    ;Player tracking variables below
    if bswitch
        Debug.notification("Player healing teammates event tracking is now ON")
    else
        Debug.notification("Player healing teammates event tracking is now OFF")
    endif
    playerTrackingHealTeammate = bswitch
EndFunction

    


Function toggleTargetEventTracking(bool bswitch)
    ;Target tracking variables below
    if bswitch
        Debug.notification("NPC in conversation  event tracking is now ON")
    else
        Debug.notification("NPCs in conversation event tracking is now OFF")
    endif
    targetTrackingItemAdded = bswitch 
    targetTrackingItemRemoved = bswitch
    targetTrackingOnHit = bswitch
    targetTrackingOnCombatStateChanged = bswitch
    targetTrackingOnObjectEquipped = bswitch
    targetTrackingOnObjectUnequipped = bswitch
    targetTrackingOnSit = bswitch
    targetTrackingOnGetUp = bswitch
    targetTrackingCompleteCommands = bswitch
    targetTrackingGiveCommands = bswitch
EndFunction

Function toggleAllowAggro(bool bswitch)
    allowActionAggro = bswitch
    if bswitch
        Debug.notification("NPCs are now allowed to aggro")
    else
        Debug.notification("NPCs are not allowed to aggro")
    endif
EndFunction

Function toggleAllowFollow(bool bswitch)
    allowFollow = bswitch
EndFunction

Function toggleActionInventory(bool bswitch)
    allowActionInventory = bswitch
EndFunction

Function toggleAllowNPCsStayInPlace(bool bswitch)
    allowNPCsStayInPlace = bswitch
EndFunction

Function togglemicrophoneEnabled(bool bswitch)
    microphoneEnabled = bswitch
    if bswitch
        Debug.notification("Microphone is now ON")
    else
        Debug.notification("Microphone is now OFF")
    endif
EndFunction

Function toggleAllowVision(bool bswitch)
    allowVision = bswitch
    if bswitch
        Debug.notification("Vision analysis is now ON")
    else
        Debug.notification("Vision analysis is now OFF")
    endif
EndFunction

Function toggleAllowFunctionCalling(bool bswitch)
    allowFunctionCalling = bswitch
    if allowFunctionCalling
        ;toggle NPC Stay in Place as well since function calling depends on it.
        toggleAllowNPCsStayInPlace(true)  
    endif
    if bswitch
        Debug.notification("Function Calling is now ON")
    else
        Debug.notification("Function Calling is now OFF")
    endif
EndFunction

Function toggleAllowVisionHints(bool bswitch)
    allowVisionHints = bswitch
    if bswitch
        Debug.notification("Vision hints are now ON")
    else
        Debug.notification("Vision hints are now OFF")
    endif
EndFunction


Function ToggleActivatePerk()
    Actor PlayerRef = Game.GetPlayer()
    If (PlayerRef.HasPerk(ActivatePerk))
		PlayerRef.RemovePerk(ActivatePerk)
        Debug.notification("Alt conversation activation option is now OFF")
	Else
        PlayerRef.AddPerk(ActivatePerk, False)
        Debug.notification("Alt conversation activation option is now ON")
	EndIf
EndFunction

Function SetVisionResolution(string resolution)
    visionResolution = resolution
    Debug.notification("Vision resolution is now "+resolution)
EndFunction

Function SetVisionResize(int resizeResolution)
    visionResize = resizeResolution
    Debug.notification("Vision images will now be resized to "+visionResize)
EndFunction

Function SetHTTPTimeoutInMinutes(int inputValue)
    HTTPTimeOutHolotapeValue = (inputValue*120)
    ;Debug.notification("Conversation timeout value now set to "+inputValue+" minutes")
EndFunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Pipboy Management    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function listMenuState(String aMenu)
    if aMenu=="Main_Settings"
        if !(Game.GetPlayer().HasPerk(ActivatePerk))
            debug.notification("Alt conversation start option is OFF")
        else
            debug.notification("Alt conversation start option is ON")
        endif
        doMainSettingsTutorial()
    elseif aMenu=="Radiant"
        showRadiantSettingsTutorial()
    elseif aMenu=="HTTP_Settings"
        debug.notification("The HTTP port is currently "+ConstantsScript.HTTP_PORT)
        doHTTPTutorial()
    elseif aMenu=="Hotkeys"
        if textkeycode!=0
            Debug.notification("Current text response hotkey is "+textkeycode)
        ElseIf (true)
            Debug.notification("Current text response hotkey is unassigned")
        endif
        if gameEventkeycode!=0
            Debug.notification("Current custom game event input hotkey is "+gameEventkeycode)
        ElseIf (true)
            Debug.notification("Current custom game event input hotkey is unassigned")
        endif
        if startConversationkeycode!=0
            Debug.notification("Current start conversation hotkey is "+startConversationkeycode)
        ElseIf (true)
            Debug.notification("Current start conversation hotkey is unassigned")
        endif
        if textAndVisionKeycode!=0
            Debug.notification("Current text response and vision hotkey is "+textAndVisionKeycode)
        ElseIf (true)
            Debug.notification("Current text response and vision hotkey is unassigned")
        endif
        if MantellaVisionKeycode!=0
            Debug.notification("Current Mantella Vision (screenshot) hotkey is "+MantellaVisionKeycode)
        ElseIf (true)
            Debug.notification("Current Mantella Vision (screenshot) hotkey is unassigned")
        endif
        doHotkeysTutorial()
    elseif aMenu=="Events"
        if playerTrackingOnItemAdded
            Debug.notification("Player events are being tracked by Mantella")
        else
            Debug.notification("Player events are NOT being tracked by Mantella")
        endif
        if targetTrackingItemAdded
            Debug.notification("NPCs events are being tracked by Mantella")
        else
            Debug.notification("NPCs events are NOT being tracked by Mantella")
        endif
        showEventTrackingTutorial()
    elseif aMenu=="Vision"
        debug.notification("Vision resolution is set to "+visionResolution)
        debug.notification("Images will be resized to "+visionResize)
        showVisionSettingsTutorial()
    elseif aMenu=="Conversation_timeout"
        showConversationTimeoutTutorial()
    elseif aMenu=="NPC_Actions"    
        showNPCActionsTutorial()
    endif
EndFunction

Event OnMenuOpenCloseEvent(string asMenuName, bool abOpening)
    if asMenuName == "WorkshopMenu"
        isInWorkshopMode = abOpening
        return
    endif
    if (asMenuName== "PipboyMenu") && MenuEventSelector==1 && !abOpening ;This triggers if the player chooses to change the text input hotkey
	    OpenHotkeyPrompt("playerInputTextHotkey")
    elseif (asMenuName== "PipboyMenu") && MenuEventSelector==2 && !abOpening ;This triggers if the player chooses to stop all conversations
        StopConversations()
        debug.notification("Attempting to stop all conversations")
        UnregisterForMenuOpenCloseEvent("PipboyMenu")
    elseif (asMenuName== "PipboyMenu") && MenuEventSelector==3 && !abOpening ;This triggers if the player chooses to change the HTTP port
        Open_HTTP_Port_Prompt()
    elseif(asMenuName== "PipboyMenu") && MenuEventSelector==4 && !abOpening
	    OpenHotkeyPrompt("gameEventHotkey")  
    elseif(asMenuName== "PipboyMenu") && MenuEventSelector==5 && !abOpening
	    OpenHotkeyPrompt("startConversationHotKey")  
    elseif(asMenuName== "PipboyMenu") && MenuEventSelector==6 && !abOpening
	    OpenHotkeyPrompt("playerInputTextAndVisionHotkey")     
    elseif(asMenuName== "PipboyMenu") && MenuEventSelector==7 && !abOpening
	    OpenHotkeyPrompt("playerInputMantellaVisionHotkey")    
    elseif(asMenuName== "PipboyMenu") && MenuEventSelector==8 && !abOpening
	    ResetTutorial()
        UnregisterForMenuOpenCloseEvent("PipboyMenu")
    endif
endEvent



;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Hotkey functions    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Event Onkeydown(int keycode)
    bool menuMode = TopicInfoPatcher.isMenuModeActive()
    if !menuMode
        if keycode == startConversationkeycode
            if allowCrosshairTracking
                float [] Actorxyz = TopicInfoPatcher.GetLastActorCoords()
                CrosshairActor = Game.FindClosestActor(Actorxyz[0], Actorxyz[1], Actorxyz[2], 20.0)
                ; FindClosestActor returns None routinely when not aimed at
                ; anyone; naming it before the check faulted the handler and
                ; the hotkey silently did nothing.
                if CrosshairActor != none
                    Debug.Notification("Crosshair actor is: " + CrosshairActor.GetDisplayName())
                endif
            endif
            if CrosshairActor != none
                String actorName = CrosshairActor.GetDisplayName()
                bool isTargetInConversation = conversation.IsActorInConversation(CrosshairActor)
                float distanceFromConversationTarget = Game.GetPlayer().GetDistance(CrosshairActor)

                if distanceFromConversationTarget<1500
                    ; if actor not already loaded or player is interrupting radiant dialogue
                    bool bIsPlayerInConversation = conversation.IsPlayerInConversation()
                    
                    if !isTargetInConversation
                        debug.notification("Attempting to start conversation with "+CrosshairActor.GetDisplayName())
                        MantellaSpell.cast(Game.GetPlayer(), CrosshairActor)
                    ElseIf !bIsPlayerInConversation
                        debug.notification("Adding player to radiant conversation with "+CrosshairActor.GetDisplayName())
                        MantellaSpell.cast(CrosshairActor, Game.GetPlayer())
                    elseif isTargetInConversation
                        debug.notification("Displaying conversation menu for "+CrosshairActor.GetDisplayName())
                        MantellaSpell.cast(Game.GetPlayer(), CrosshairActor)
                    endif
                    Utility.Wait(0.5)

                endif
            EndIf
        Endif

        if keycode == MantellaVisionKeycode
            GenerateMantellaVision()
        endif
        If conversation.IsRunning() 
            if (keycode == textAndVisionKeycode )
                conversation.GetPlayerTextInput("playerResponseTextAndVisionEntry")
            elseif (keycode == textkeycode )
                conversation.GetPlayerTextInput("playerResponseTextEntry")
            ElseIf keycode == gameEventkeycode
                conversation.GetPlayerTextInput("gameEventEntry")
            EndIf
        Endif

        
    EndIf
Endevent

function setHotkey(int keycode, string keyType)
    if keyType=="Dialogue"
        unRegisterForKey(textkeycode)
        textkeycode = keycode
        RegisterForKey(textkeycode)
    elseif keyType=="GameEvent"
        unRegisterForKey(gameEventkeycode)
        gameEventkeycode = keycode
        RegisterForKey(gameEventkeycode)
    elseif keyType=="StartConversation"
        unRegisterForKey(startConversationkeycode)
        startConversationkeycode = keycode
        RegisterForKey(startConversationkeycode)
    elseif keyType=="DialogueAndVision"
        unRegisterForKey(textAndVisionKeycode)
        textAndVisionKeycode = keycode
        RegisterForKey(textAndVisionKeycode)
    elseif keyType=="MantellaVision"
        unRegisterForKey(MantellaVisionKeycode)
        MantellaVisionKeycode = keycode
        RegisterForKey(MantellaVisionKeycode)
    endif
endfunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Crosshair functions    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function RegisterForOnCrosshairRefChange()
    ;disable for VR
    if !isFO4VR
        allowCrosshairTracking=true
    endif
EndFunction

Function UnRegisterForOnCrosshairRefChange()
    ;disable for VR
    if !isFO4VR
        CrosshairActor=none
        allowCrosshairTracking=false
    endif
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Textinput menu functions    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;


function OpenHotkeyPrompt(string entryType)
    ;disable for VR
    if !isFO4VR
        if entryType == "playerInputTextHotkey"
            SimpleTextField.Open(self as ScriptObject, "TIMSetDialogueHotkeyInput","Enter the DirectX Scancode for the dialogue hotkey")
            UnregisterForMenuOpenCloseEvent("PipboyMenu")
        elseif entryType == "gameEventHotkey"
            SimpleTextField.Open(self as ScriptObject, "TIMGameEventHotkeyInput","Enter the DirectX Scancode for the game event hotkey")
            UnregisterForMenuOpenCloseEvent("PipboyMenu")
        elseif entryType == "startConversationHotKey"
            SimpleTextField.Open(self as ScriptObject, "TIMStartConversationHotkeyInput","Enter the DirectX Scancode for the start converstion hotkey")
            UnregisterForMenuOpenCloseEvent("PipboyMenu")
        elseif entryType == "playerInputTextAndVisionHotkey"
            SimpleTextField.Open(self as ScriptObject, "TIMSetDialogueAndVisionHotkeyInput","Enter the DirectX Scancode for the dialogue and vision hotkey")
            UnregisterForMenuOpenCloseEvent("PipboyMenu")
        elseif entryType == "playerInputMantellaVisionHotkey"
            SimpleTextField.Open(self as ScriptObject, "TIMSetMantellaVisionHotkeyInput","Enter the DirectX Scancode for the Mantella Vision (screenshot) hotkey")
            UnregisterForMenuOpenCloseEvent("PipboyMenu")
        Endif
    endif

endfunction

Function TIMSetDialogueHotkeyInput(string keycode)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR
        keycode = SUPF4SEformatText(keycode)
        if keycode == ""
            return
        Endif
        setHotkey(keycode as int, "Dialogue")
    endif
EndFunction

Function TIMGameEventHotkeyInput(string keycode)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR
        keycode = SUPF4SEformatText(keycode)

        if keycode == ""
            return
        Endif
    setHotkey(keycode as int, "GameEvent")
    endif
EndFunction

Function TIMStartConversationHotkeyInput(string keycode)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR
        keycode = SUPF4SEformatText(keycode)
        if keycode == ""
            return
        Endif
        setHotkey(keycode as int, "StartConversation")
        allowCrosshairTracking=true
    endif
EndFunction

Function TIMSetDialogueAndVisionHotkeyInput(string keycode)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR    
        keycode = SUPF4SEformatText(keycode)
        if keycode == ""
            return
        Endif
        setHotkey(keycode as int, "DialogueAndVision")
    endif
EndFunction

Function TIMSetMantellaVisionHotkeyInput(string keycode)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR    
        keycode = SUPF4SEformatText(keycode)
        if keycode == ""
            return
        Endif
        setHotkey(keycode as int, "MantellaVision")
    endif
EndFunction

function Open_HTTP_Port_Prompt()
    if !isFO4VR
        SimpleTextField.Open(self as ScriptObject, "TIM_Set_HTTP_Port","Enter the HTTP port, use a value between 1 and 65535")
        UnregisterForMenuOpenCloseEvent("PipboyMenu")
    EndIf
endfunction

Function TIM_Set_HTTP_Port(string HTTP_port)
    ;Debug.notification("This text input was entered "+ text)
    if !isFO4VR
        HTTP_port = SUPF4SEformatText(HTTP_port)
        if HTTP_port ==""
            return
        Endif
        ConstantsScript.HTTP_PORT = (HTTP_port as int)
    endif
EndFunction
    

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Vision functions    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function GenerateMantellaVision()
    if isInWorkshopMode
        return
    endif
    hasPendingVisionCheck=true
    ; (v102) Mantella's original capture again: filetype 0, a raw bitmap under a .jpg name.
    ; v46 switched to PNG (3) to save disk space, and the PNG encode of the full-size
    ; VR frame froze the headset picture on every capture. The raw bitmap does not.
    TopicInfoPatcher.TakeScreenShot("Mantella_Vision.jpg", 0)
    if allowVisionHints
        ScanCellForActorsFilteredLOS()
    endif
EndFunction

bool Function checkAndUpdateVisionPipeline()
    ;automatically triggers to false to allow Camera and Spell to send the vision value only once per exchange.
    if allowVision || hasPendingVisionCheck
        hasPendingVisionCheck=false
        return true
    else
        return false
    endif
EndFunction




;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   NPC array management    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
Function ScanCellForActorsFilteredLOS() 
    Actor playerRef = Game.GetPlayer()
    Actor[] ActorsInCell = new Actor[0]
    float[] currentDistanceArray = new float[0]
    MantellaVisibleCollectionQuest.start()
    int icount = MantellaVisibleNPCRefCollection.GetCount()
    int iindex = 0
    while (iindex < icount)
        Actor Actori = MantellaVisibleNPCRefCollection.GetAt(iindex) as Actor
        float currentDistance = playerRef.GetDistance(Actori)
        if Actori.GetDisplayName()!="" && playerRef.HasDetectionLOS (Actori)
            ActorsInCell.add(Actori)
            currentDistanceArray.add(currentDistance)
        endif
        iindex = iindex + 1
    endwhile
    MantellaVisibleCollectionQuest.stop()
    ActorsInCellArray=ActorsArrayToString(ActorsInCell)
    VisionDistanceArray = currentDistanceArrayToString(currentDistanceArray)
Endfunction

; (v88) One scan at a time: the radiant timer and the incoming-call check (FollowerNames)
; are separate timers, the Wait below lets them interleave, and one caller's stop()
; emptied the collection the other was reading. A second caller
; waits for the first - at most 2 s, then goes ahead as before.
bool scanBusy = false

Actor[] Function ScanAndReturnNearbyActors(quest QuestForScan, RefCollectionAlias RefCollectionToUse, bool addPlayerToo)
    int waited = 0
    while scanBusy && waited < 20
        Utility.Wait(0.1)
        waited += 1
    endwhile
    scanBusy = true
    Actor[] ActorsInCell = new Actor[0]
    QuestForScan.start()
    Utility.Wait(0.1)
    int icount = RefCollectionToUse.GetCount()
    int iindex = 0
    while (iindex < icount)
        Actor Actori = RefCollectionToUse.GetAt(iindex) as Actor
        ActorsInCell.add(Actori)
        iindex = iindex + 1
    endwhile
    if addPlayerToo
        ActorsInCell.add(game.getplayer() as Actor)
    endif
    QuestForScan.stop()
    scanBusy = false
    return ActorsInCell
Endfunction

Function UpdateFunctionInferenceNPCArrays(Actor[] ActorArray) 
    actor playerRef = game.GetPlayer()
    Float[] currentDistanceArray = new Float[0]
    String[] currentFormIDArray = new String[0] ;is this line really necessary? 
    int icount = ActorArray.Length
    int iindex = 0
    MantellaFunctionInferenceActorList = new Actor[0] 
    while (iindex < icount)
        Actor Actori = ActorArray[iindex]
        float currentDistance = playerRef.GetDistance(Actori)
        string currentFormID = Actori.GetFormID() as string
        MantellaFunctionInferenceActorList.add(Actori) ;is this line really necessary? Could be done in one shot out of the loop
        currentDistanceArray.add(currentDistance)
        currentFormIDArray.add(currentFormID) ;is this line really necessary? 
        iindex = iindex + 1
    endwhile
    MantellaFunctionInferenceActorNamesList=ActorsArrayToString(MantellaFunctionInferenceActorList) 
    MantellaFunctionInferenceActorDistanceList = currentDistanceArrayToString(currentDistanceArray)
    MantellaFunctionInferenceActorIDsList = ActorsArrayToFormIDString(MantellaFunctionInferenceActorList)
Endfunction



;/ DEPRECATED TO REMOVE SUP_F4SE DEPENDENCIES
Actor[] Function ScanCellForActors(bool filteredByPlayerLOS, bool updateProperties) 
    ;if filteredByPlayerLOS is turned on this only returns an array of actors visible to the player
    ;if updateProperties is turned on it will fill the properties of ActorsInCellArray & currentDistanceArray with the scanned actors names and distances
    ;if updateProperties is turned off it will return the values of the actors in array form
    Actor playerRef = Game.GetPlayer()
    Actor[] ActorsInCellProcessed = new Actor[0]
    Actor[] ActorsInCell = new Actor[0]
    float[] currentDistanceArrayProcessed = new float[0]
    ActorsInCell = SUP_F4SEScanCellMethodSelector(playerRef)
    if filteredByPlayerLOS
        int i
            While i < ActorsInCell.Length
                Actor currentActor = ActorsInCell[i]
                if playerRef.HasDetectionLOS (currentActor)
                    float currentDistance = playerRef.GetDistance(currentActor)
                 if currentActor.GetDisplayName()!="" && currentDistance<5000 && currentActor != PlayerRef
                        ActorsInCellProcessed.add(ActorsInCell[i])
                    currentDistanceArrayProcessed.add(currentDistance)
                    endif
                endif
                i += 1
            EndWhile
    endif
    if updateProperties
        ActorsInCellArray=ActorsArrayToString(ActorsInCellProcessed)
        VisionDistanceArray = currentDistanceArrayToString(currentDistanceArrayProcessed)
    else
    return ActorsInCell
    endif
Endfunction
/;

String Function ActorsArrayToString (Actor[] ActorArray)
    string StringOutput
    int i = 0
    string currentActorName =""
    While i < ActorArray.Length
        Actor currentActor = ActorArray[i]
        currentActorName = ""
        if currentActor
            currentActorName = currentActor.GetDisplayName()
        endif
        StringOutput += "["+currentActorName+"]"
        if i != (ActorArray.Length-1)
            StringOutput += ","
        endif
        i += 1
    EndWhile
    return StringOutput
Endfunction

String Function currentDistanceArrayToString (Float[] currentDistanceArray)
    string StringOutput
    int i = 0
    While i < currentDistanceArray.Length
        float currentDistance = currentDistanceArray[i]
        StringOutput += "["+currentDistance+"]"
        if i != (currentDistanceArray.Length-1)
            StringOutput += ","
        endif
        i += 1
    EndWhile
    return StringOutput
Endfunction

String Function ActorsArrayToFormIDString (Actor[] ActorArray)
    string StringOutput
    int i = 0
    string currentActorFormID =""
    While i < ActorArray.Length
        Actor currentActor = ActorArray[i]
        currentActorFormID = currentActor.GetFormID()
        StringOutput += "["+currentActorFormID+"]"
        if i != (ActorArray.Length-1)
            StringOutput += ","
        endif
        i += 1
    EndWhile
    return StringOutput
Endfunction

Function resetVisionHintsArrays()
    ActorsInCellArray=""
    VisionDistanceArray = ""
Endfunction

Function resetFunctionInferenceNPCArrays()
    MantellaFunctionInferenceActorNamesList=""
    MantellaFunctionInferenceActorDistanceList=""
    MantellaFunctionInferenceActorIDsList=""
Endfunction

Actor Function getActorFromArray(string targetID, actor[] actorarray)
    int i = 0
    int convertedTargetID = targetID as int
    While i < actorarray.Length
        Actor currentActor = actorarray[i]
        if currentActor.GetFormID() == convertedTargetID
            return currentActor
        endIf
        i += 1
    EndWhile
    return none
Endfunction


Function DispelAllMantellaMagicEffectsFromActors(Actor[] ActorArray)
    int i=0
    While i < ActorArray.Length
        Actor actorToDispel = ActorArray[i]
        actorToDispel.DispelSpell(MantellaSpell)
        i += 1
    EndWhile
Endfunction

Function RemoveFactionFromActors(Actor[] ActorArray, faction FactionToRemove)
    ;This function is mostly used to remove NPCs from the MantellaFunctionTargetFaction 
    int i=0
    While i < ActorArray.Length
        Actor actorToDispel = ActorArray[i]
        actorToDispel.RemoveFromFaction(FactionToRemove)
        i += 1
    EndWhile
Endfunction
;/
Function ScanCellForActors(bool filtered) ;to implement to give cues on NPC locations
    Actor playerRef = Game.GetPlayer()
    Actor[] ActorsInCell
    String[] FilteredActorsInCellNames = new String[0]
    Float[] FilteredActorsInCellDistanceFromPlayer = new Float[0]
    ActorsInCell = SUP_F4SE.GetActorsInCell(playerRef.GetParentCell(), -1)
    int i
    int FilteredActorCount
        While i < ActorsInCell.Length
            Actor currentActor = ActorsInCell[i]
            if playerRef.HasDetectionLOS (currentActor)
                float currentDistance = playerRef.GetDistance(currentActor)
                if currentActor.GetDisplayName()!="" && currentDistance<5000
                    FilteredActorsInCellNames.Add(currentActor.GetDisplayName())
                    FilteredActorsInCellDistanceFromPlayer.Add(currentDistance)
                    FilteredActorCount += 1
                endif
            endif
            i += 1
        EndWhile
Endfunction
/;
String function ConvertActorAndDistanceArrayToString(Actor[] ActorNamesArray, Float[] DistanceArray)
    int k
    string actorList
    string distancelist
    While k < ActorNamesArray.Length
        actorList += "Name : "+ActorNamesArray[k]+", distance : "+DistanceArray[k]+", "
        k += 1
    EndWhile
    return actorList
Endfunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Player and NPC state reporting   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

bool sneakTracedLast = false

; (v205) No crouch is going on and none is held: at a load (real time starts again with each launch) and when an
; end was never reported.
function ForgetCrouch()
    playerCrouchOpen = false
    playerLastCrouchSeconds = 0.0
    playerSneakSeenAt = 0.0
endFunction

; (v205) Whether the player counts as sneaking: a crouch that has lasted SNEAK_MEANT_SECONDS and goes on, or ended
; within the hold. Power armour replaces the player's animations, and with them the event that reports a crouch's
; end: one stayed open and everyone whispered for the rest of the session. So an open crouch is checked against the
; game itself; with none open only the clock is read.
bool function PlayerCrouched()
    float now = Utility.GetCurrentRealTime()
    if playerCrouchOpen
        if Game.GetPlayer().IsSneaking()
            return now - playerSneakStartedAt >= SNEAK_MEANT_SECONDS
        endif
        if playerCrouchOpen         ; still: its end was not reported while the game was asked
            Debug.Trace("[Mantella][Sneak] a crouch ended unreported - forgotten")
            ForgetCrouch()
            return false
        endif
    endif
    float sinceSneak = now - playerSneakSeenAt
    return playerLastCrouchSeconds >= SNEAK_MEANT_SECONDS && sinceSneak < SNEAK_HOLD_SECONDS
endFunction

; (v170) the crouch alone, by the same rule as constructPlayerState, for the request sent as each NPC line ends:
; words the player says over a line are answered from that request.
string function CrouchStateLine()
    if PlayerCrouched()
        return "The player is sneaking"
    endif
    return ""
endFunction

string function constructPlayerState()
    String[] playerStateArray = new String[10]
    string playerState = "The player is "
    int playerStatePositiveCount=0
    Actor playerRef = Game.GetPlayer()
    ; not named "sneaking": the game's string pool keeps one entry per word regardless of case (v152 sent
    ; "The player is Sneaking"); the server reads either case now, and no identifier shares the word here
    bool crouchedNow = PlayerCrouched()
    ; (v156) traced while crouched or when the answer changes: the bare request asks every few seconds
    if crouchedNow || crouchedNow != sneakTracedLast
        Debug.Trace("[Mantella][Sneak] player line: IsSneaking=" + playerRef.IsSneaking() + " open " + playerCrouchOpen + " -> " + crouchedNow)
    endif
    sneakTracedLast = crouchedNow
    if playerRef.IsInPowerArmor()
        playerStateArray[playerStatePositiveCount]="in power armor"  
        playerStatePositiveCount+=1
    endif
    if playerRef.IsOverEncumbered()
        playerStateArray[playerStatePositiveCount]="overencumbered"  
        playerStatePositiveCount+=1
    endif
    if crouchedNow
        playerStateArray[playerStatePositiveCount]="sneaking"
        playerStatePositiveCount+=1
    endif
    if playerRef.IsBleedingOut()
        playerStateArray[playerStatePositiveCount]="bleeding out"  
        playerStatePositiveCount+=1
    endif
    PlayerRadFactoredHealth = getRadFactoredPercentHealth(playerRef)
    PlayerRadiationPercent = getRadPercent(playerRef)

    ; Wounds are reported from ACTUAL health, not rad-factored health. Rads lower max
    ; HP, so a player at full health carrying a little radiation was being described
    ; as "lightly wounded" - counting the rads twice, once as an injury they do not
    ; have and again in the irradiated line below.
    float PlayerActualHealth = playerRef.getvalue(HealthAV) / playerRef.getbasevalue(HealthAV)

    ; Only worth mentioning when it is actually visible. A scratch at 85% had NPCs
    ; asking why the player was bleeding every other line.
    if 0.25 > PlayerActualHealth && PlayerActualHealth >= 0.1
        playerStateArray[playerStatePositiveCount]="wounded"  
        playerStatePositiveCount+=1
    ElseIf 0.1 > PlayerActualHealth 
        playerStateArray[playerStatePositiveCount]="badly wounded" 
        playerStatePositiveCount+=1
    endif
    ; Same reasoning as the wound thresholds: a little background radiation is the
    ; normal state of the Commonwealth and not worth remarking on.
    if PlayerRadiationPercent > 0.5 && PlayerRadiationPercent <= 0.75
        playerStateArray[playerStatePositiveCount]="irradiated"  
        playerStatePositiveCount+=1
    ElseIf 0.75 < PlayerRadiationPercent 
        playerStateArray[playerStatePositiveCount]="badly irradiated" 
        playerStatePositiveCount+=1
    endif

    if playerStatePositiveCount>0
        playerState += playerStateArray[0]
        if playerStatePositiveCount>2
            playerState += ", "
         endif
    endif
    int i=1
    while i <= (playerStatePositiveCount-2)
        if i == playerStatePositiveCount
            playerState += playerStateArray[i]
        else
            playerState += playerStateArray[i] + ", "
        endif
        i+=1
    endwhile
    ; Add the last entry with a different separator if there is more than one entry
    If playerStatePositiveCount > 1
        playerState += " & " 
        playerState+= playerStateArray[playerStatePositiveCount - 1]
    EndIf
    

    ;debug.notification(playerState)
    if playerStatePositiveCount>0
        return playerState
    Else
        return ""
    endIf
endfunction

float function getRadPercent(actor currentActor)
    float radPercent
    radPercent=((currentActor.getvalue(RadsAV)) * radiationToHealthRatio) / (currentActor.getvalue(HealthAV)/currentActor.GetValuePercentage(HealthAV))
    return radPercent
endfunction

float function getRadFactoredMaxHealth(actor currentActor)
    float MaxHealth= currentActor.getvalue(HealthAV)/currentActor.GetValuePercentage(HealthAV)
    float radPercent
    float radFactoredMaxHealth=MaxHealth*(1-getRadPercent(currentActor))
    return radFactoredMaxHealth
endfunction

float function getRadFactoredPercentHealth(actor currentActor)
    float radFactoredPercentHealth= currentActor.getvalue(HealthAV)/getRadFactoredMaxHealth(currentActor)
  
    return radFactoredPercentHealth
endfunction


;Proxy functions for calling the SimpleTextField dialog
;The code handling the callback would occasionaly get confused
;When calling back to MantellaConversation because
;MantellaConversation quest has two scripts associated with it: MantellaConversation and
;MantellaConstants. It would sometimes try calling back to the wrong one.
;Since MantellaQuest has only a single script, no confusion occurs and
;we just call the requested function from here

Function TextInputCB(string text)
    var[] _args = new var[1]
    _args[0] = text
    CBscript.CallFunctionNoWait(CBfunction,_args)
EndFunction

Function GetTextInput(ScriptObject akReceiver, string asFunctionName, string asTitle = "", string asText = "")
    CBscript = akReceiver
    CBfunction = asFunctionName
    SimpleTextField.Open(self as ScriptObject, "TextInputCB", asTitle, asText)   
EndFunction

string function SUPF4SEformatText(string TextToFormat)
    TextToFormat = TopicInfoPatcher.StringRemoveWhiteSpace(TextToFormat)
    return TextToFormat
endfunction



;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   LLM Function Calling Functions   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Actor[] Function GetFunctionInferenceActorList()  
    return ScanAndReturnNearbyActors(MantellaFunctionNPCCollectionQuest ,MantellaFunctionNPCCollection, true)
Endfunction 

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Tutorial Functions   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function ResetTutorial()
    TriggerTutorialVariables(true)
    doTutorialIntro()
Endfunction

Function TriggerTutorialVariables(bool aBool)
    tutorialActivated=aBool
    showHolotapeSettingsTutorial=aBool
    showHotkeysTutorial=aBool
    isFirstConvo = aBool
    showHTTPSettingsTutorial = aBool
    showRadiantSettingsTutorial = aBool
    showVisionSettingsTutorial = aBool
    showNPCActionsTutorial = aBool
    showEventTrackingTutorial = aBool
    showConversationTimeoutTutorial = aBool
Endfunction

function doTutorialIntro()
    if tutorialActivated
        Debug.MessageBox("Mantella is now active. Start a conversation using one of the following options:")
        Utility.Wait(0.2)
        If !isFO4VR
            Debug.MessageBox("Approach an NPC and use the 'CONVERSATION' option ('R' key)")
        else
            Debug.MessageBox("Approach an NPC and use the 'CONVERSATION' option ('Grab' key)")
        endif
        Utility.Wait(0.2)
        If !isFO4VR
            Debug.MessageBox("OR: Approach an NPC and use the 'start conversation' key (currently 'G'). You can also use the Mantella Gun to shoot an NPC to start the conversation (the gun does no damage).")
            Utility.Wait(0.2)
        Endif
        Debug.MessageBox("Use the Mantella settings holotape to change key assignments or other options. Mantella will use the keyboard by default but you can turn on the microphone in your holotape.")
        Utility.Wait(0.2)
        Debug.MessageBox("We recommend that you quick save and reload the game to enable all of Mantella's function then try opening the Mantella Settings holotape. It should be in your Pipboy inventory under 'Misc'.")
        Utility.Wait(0.2)
    endif
Endfunction

function doMainSettingsTutorial()
    if tutorialActivated && showHolotapeSettingsTutorial
        debug.MessageBox("In this menu you can completely stop all conversations or reset the Mantella.exe. Do this if you're experiencing synchronization issues.")
        debug.MessageBox("You can toggle on or off the perk that allows the extra conversation option. Do this if you're experiencing conflicts with other mods such as Quick Trade or What's your name.")
        debug.MessageBox("You can turn the microphone on or off here. You can only use text responses if you turn the microphone OFF")
        debug.MessageBox("Finally you can reset all the settings and hotkeys to their default values with 'Reset default settings'.")
        showHolotapeSettingsTutorial=false
    endif
Endfunction

Function doHotkeysTutorial()
    if tutorialActivated && showHolotapeSettingsTutorial && !isFO4VR
        debug.MessageBox("To change the hotkeys you have to enter scan codes numbers. For example :'H' is 72. 'G' is 71. The complete list is in the holotape options of this submenu. ")
        debug.MessageBox("Text response will only work if the microphone is OFF.")
        debug.MessageBox("The initiate conversation button works by tracking the player crossshair and will only work if the crosshair event tracking is on (see event submenu)")
        debug.MessageBox("Game events are discrete blocks of information that you can send to the AI without having it respond immediately. You can use it to narrate game events out of character.")
        debug.MessageBox("Text/Vision response will take a screenshot and send your response to the LLM at the same time (require vision to be turned on and a vision capable LLM AI)")
        debug.MessageBox("Mantella Vision(screenshot) immedidately takes a screenshot, but that screenshot is only sent to the AI when you respond.")
        showHotkeysTutorial=false
    endif
EndFunction

Function doHTTPTutorial()
    if tutorialActivated && showHTTPSettingsTutorial
        debug.MessageBox("Here you can change the HTTP port for Mantella. This is only necessary if you're having firewall or using other programs that require port 4999")
        debug.MessageBox("You have to select a number between 1 and 65535. High numbers have a better chance of being unused.")
        debug.MessageBox("Keep in mind that this setting needs to be set in the Mantella.exe as well under the 'Others' tab in the advanced option.")
        showHTTPSettingsTutorial=false
    endif
EndFunction

Function    showRadiantSettingsTutorial()
    if tutorialActivated && showRadiantSettingsTutorial
        debug.MessageBox("Turn ON radiant dialogue to have NPCs start conversations between themselves at set intervals. Keep in mind this will use tokens from your AI subscription service")
        debug.MessageBox("You can jump in a radiant conversation at any time by using the usual conversation activation methods.")
        debug.MessageBox("you can adjust the frequency and distance at which at conversation will occuer (distance based on player and nearest eligible NPCs).")
        showRadiantSettingsTutorial=false
    endif
EndFunction

Function    showVisionSettingsTutorial()
    if tutorialActivated && showVisionSettingsTutorial
        debug.MessageBox("These options allow the AI to see what you see. You must be using a vision enabled LLM for this to work (refer to the description of the model in the Mantella.exe web interface)")
        debug.MessageBox("Turning on automatic vision will send a screenshot of the player view  to the AI at the time of the player's response.")
        debug.MessageBox("To accelerate response speed and dimish token costs, try reducing the resolution of the image or choosing a lower resize value.")
        debug.MessageBox("Visions hints will send the names of the NPCs in the player's field of view at the time of the image capture to help it roleplay better.")
        if !isFO4VR
            debug.MessageBox("You can also set hotkeys to capture images to send to the AI in the hotkey submenu.")
        endif
        showVisionSettingsTutorial = false
    endif
EndFunction

Function    showNPCActionsTutorial()
    if tutorialActivated && showNPCActionsTutorial
        debug.MessageBox("You can choose multiple additional actions in this tab.")
        debug.MessageBox("'NPC aggro' allow NPCs to get offended by your comments which means they might attack you. You can then beg for forgiveness to get them to stop.")
        debug.MessageBox("'NPC follow' allow NPCs to become your teammates for the duration fo the conversation.")
        debug.MessageBox("'NPC inventory' allow NPCs to show you their inventory when trading is being discussed.")
        debug.MessageBox("NPC aggro, follow, openInventory all need to be enabled in Mantella.exe to work as intended, see the 'other' tab in the browser interface.")
        debug.MessageBox("NPC stay in place does exactly what the name implies, it prevents the NPC from moving during the conversation (will not impact followers)")
        showNPCActionsTutorial = false
    endif
EndFunction

Function    showEventTrackingTutorial()
    if tutorialActivated && showEventTrackingTutorial
        debug.MessageBox("In here you can turn ON/OFF events that Mantella tracks. The player and NPC events will  be sent to the AI")
        debug.MessageBox("Player events are things like the player does like picking up objects, sleeping, sitting, firing their weapon, getting hit, chaning locations, etc.")
        debug.MessageBox("NPCs events are similar and will apply to the NPCs in the conversation. They also include entering combat & commands given to the NPC through the FO4 interface.")
        debug.MessageBox("Mantella will only track a maximum number of actions. This can be adjusted in the web interface.")
        debug.MessageBox("Considering turning event tracking OFF if you notice the AI getting confused by the game's feedback.")
        if !isFO4VR
            debug.MessageBox("The Crosshair tracking is used for the Initiate Conversation hotkey. It needs to be turned on for that key to work.")
        endif
        showEventTrackingTutorial = false
    endif
EndFunction

Function    showConversationTimeoutTutorial()
    if tutorialActivated && showConversationTimeoutTutorial
        debug.MessageBox("In here you can set how long Mantella will stay in listening mode before timing out.")
        debug.MessageBox("Consider increasing the value if you often see the 'HTTP Timeout' notification after periods of silence.")
        showConversationTimeoutTutorial = false
    endif
EndFunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Radio callee and companion travel                                        ;
;                                                                            ;
;   Lives here rather than in MantellaConversation because that quest is    ;
;   started and stopped with every conversation, and Start() re-initialises ;
;   its script variables - a walk that outlives the call would be wiped.    ;
;   This quest runs for the whole game.                                      ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

; The REAL person on the far end of the current handset call. Python swaps
; the relay's persona on the dial and tells the game who it chose with a
; "mantella_radio_callee_<refid>" action; the conversation script resolves
; that to an actor and parks it here. Cleared when the call ends.
Actor radioCallee = None

; Optional CK-side list of the major map markers used for "currently near".
; When left unfilled (it is not part of the shipped esp) the table in
; MajorMarkerTable() below is used instead - same content, no plugin edit.
FormList Property MantellaMajorMarkers Auto

; One walk at a time. Persistent, so a summons survives a save and load.
Actor travelActor = None
bool travelActive = false
float travelOriginX = 0.0
float travelOriginY = 0.0
WorldSpace travelOriginWs = None
String travelOriginName = ""
float travelStartedAt = 0.0     ; Utility.GetCurrentRealTime() at departure
float travelSeconds = 0.0       ; real seconds the whole walk takes
int travelStage = 0             ; quarters completed: 0 just left .. 4 arrived
String travelLastLine = ""      ; the last "[Radio] ..." line, for the prompt
int TravelTimer = 21 const

; 78.74 game units to the metre - Bethesda's constant, used throughout.
float UNITS_PER_METRE = 78.74 const
; A companion jogs at about the player's run speed: ~350 units/s (4.4 m/s)
; on flat ground. Rubble, hills and the odd firefight slow that, so 4 m/s.
float TRAVEL_SPEED_UNITS = 315.0 const
; Nobody crosses the Commonwealth in a straight line: navmesh routes run
; 30-50% over the crow's-flight distance, so the straight line is scaled.
float ROUTE_FACTOR = 1.4 const
; They still have to get up and go, and a walk that never ends is a bug:
; between 20 real seconds and 12 real minutes whatever the distance says.
float TRAVEL_MIN_SECONDS = 20.0 const
float TRAVEL_MAX_SECONDS = 720.0 const
; Another worldspace (Far Harbor, Nuka-World) has no measurable distance
; from here: a long walk, fixed.
float TRAVEL_OTHER_WORLD_SECONDS = 600.0 const
; Within this many units of the player they are "already here" and nothing
; needs summoning.
float ALREADY_HERE_UNITS = 3150.0 const   ; 40 m
; How far from the player the walk-in starts: they appear this far off,
; on the side they came from, and walk the rest.
float ARRIVAL_OFFSET_UNITS = 700.0 const  ; ~9 m

; (v88) Everyone whose face mood Mantella changed (MantellaConversation.SetFaceMood). Kept
; here, in the save: a crash, a quit or a reload mid-conversation must not leave anyone
; with a mood for good. ResetFaces gives them their own face back (ChangeAnimFaceArchetype
; None, as Bethesda resets Ellie, Clarke, Danny and Geneva) - at the end of every
; conversation and on every load - everyone in the list who is alive; the list is then
; emptied.
Actor[] facedActors

; True when the actor is (now) on the list; false when the list is full - the caller then
; changes nothing, so no mood is ever applied that could not be reset.
bool Function NoteFaceChanged(Actor who)
    if !who
        return false
    endif
    if !facedActors
        facedActors = new Actor[0]
    endif
    if facedActors.Find(who) >= 0
        return true
    endif
    if facedActors.Length >= 64
        return false
    endif
    facedActors.Add(who)
    return true
EndFunction

; Everyone alive gets their own face back, loaded or not - Bethesda changes faces on
; actors that are not on screen too (FFDiamondCity10: Danny, the Mayor) - so the list is
; empty after every reset and cannot fill up over a playthrough.
Function ResetFaces()
    if !facedActors || facedActors.Length == 0
        return
    endif
    int i = facedActors.Length - 1
    while i >= 0
        Actor who = facedActors[i]
        if who && !who.IsDead()
            who.ChangeAnimFaceArchetype(None)
            Debug.Trace("[Mantella][Face] " + who.GetDisplayName() + " -> own face (reset)")
        endif
        facedActors.Remove(i)
        i -= 1
    endwhile
EndFunction

; (v86) A call ringing for the player (src/incoming_calls.py). Kept here, not in
; MantellaConversation: every conversation's Start() re-initializes that script, and
; settlers chatting nearby start one about once a minute - the ring would be wiped.
Actor incomingCaller
String incomingCallerName = ""
float incomingUntil = 0.0

; This playthrough's world id: kept by MantellaWorld.esp's own quest (MantellaWorld.psc), which
; nothing resets. Before that plugin it was kept here, where this quest's resets (its menu
; stages call Reset()) wiped it; what is here is only read once, when MantellaWorld first starts.
String worldIdSaved = ""
bool worldStoreWarned = false

String Function WorldId()
    MantellaWorld store = Game.GetFormFromFile(0x800, "MantellaWorld.esp") as MantellaWorld
    if store
        return store.Get()
    endif
    Debug.Trace("[Mantella][World] MantellaWorld.esp is not loaded - this playthrough has no lasting world id")
    if !worldStoreWarned
        worldStoreWarned = true
        Debug.MessageBox("Mantella: MantellaWorld.esp is not loaded. Without it this playthrough's memories are not kept reliably - install it and load this save again.")
    endif
    return worldIdSaved
EndFunction

; the id kept here before MantellaWorld.esp (MantellaWorld reads it once)
String Function StoredWorldId()
    return worldIdSaved
EndFunction

Function SetWorldId(String id)
    worldIdSaved = id
EndFunction

int IncomingTimer = 22 const        ; (v121) the moment the ring runs out

; (v129) The handset used while a radiant chat held the line: that chat is told to end and the call is put
; through as soon as it is gone. The retry lived on MantellaConversation, whose quest the ending chat
; stops, so the line was cleared and the call never went through.
int RadioRetryTimer = 24 const
int radioRetriesLeft = 0

Function StartRadioRetry()
    radioRetriesLeft = 40               ; 40 x 0.5 s: ending a chat writes its summary, which takes several seconds
    StartTimer(0.5, RadioRetryTimer)
EndFunction

Function RadioRetry()
    if !conversation.IsRunning()
        Debug.Trace("[Mantella][Radio] the line is clear: putting the call through")
        conversation.StartRadioCall()
    elseif radioRetriesLeft > 0
        radioRetriesLeft -= 1
        StartTimer(0.5, RadioRetryTimer)
    else
        Debug.Notification("The radio is still busy - try again shortly.")
    endif
EndFunction

; The player's seat, reserved while they sit: Fallout 4 VR does not count it as in use, so a settler's
; sandbox package could pick it. Only furniture nobody owns is reserved - owned furniture (an inn's bed, a
; shop's bench, an assigned settler's bed) is left exactly as it is, since its crime setting cannot be read
; back - and only seats: a power armour frame is furniture too. Owned by the player for the sitting and
; unowned again when they stand up or move to another seat.
ObjectReference playerChair = None

Function NotePlayerChair(ObjectReference chair, bool seated)
    if playerChair && (!seated || chair != playerChair)
        ReleasePlayerChair()
    endif
    if !seated || !chair || (chair as Actor) || chair == playerChair
        return
    endif
    Keyword kFrame = Game.GetForm(0x0003430B) as Keyword    ; FurnitureTypePowerArmor
    if kFrame && chair.HasKeyword(kFrame)
        return
    endif
    if chair.GetActorRefOwner() || chair.GetActorOwner() || chair.GetFactionOwner()
        return
    endif
    playerChair = chair
    chair.SetActorRefOwner(Game.GetPlayer(), true)
    Debug.Trace("[Mantella][Chair] reserved " + chair + " for the player")
EndFunction

Function ReleasePlayerChair()
    ObjectReference chair = playerChair
    playerChair = None
    if !chair
        return
    endif
    ; only if it is still the player's: an owner given while they sat (a workshop assignment) stays
    if chair.GetActorRefOwner() == Game.GetPlayer()
        chair.SetActorOwner(None, true)
        Debug.Trace("[Mantella][Chair] released " + chair)
    endif
EndFunction

; (v130) the caller the game found dead when their call came in: told to the server with the next check
String Property deadCallerName = "" Auto Hidden
; (v145) an incoming caller the game found no actor for, told to the server with the next check
String Property unresolvedCallerName = "" Auto Hidden
; "name|form id" of a contact found under another load index than the stored one, told to the server
; with the next check so its book holds the id as it is now
String Property movedRefFix = "" Auto Hidden

; The server did not answer (a conversation timed out, or the idle check got nothing). Said once, and no
; chats between NPCs are started until it answers again: each one held the line for minutes and ended in a
; timeout the player had done nothing to cause.
bool Property serverSilent = false Auto Hidden
; (v204) the player is out of the vault (MantellaListenerScript gave its items): sent with the load and
; incoming-call checks, and the open mic starts nothing before it
bool Property prologueOver = false Auto Hidden

; The number of the conversation now running: one more at every start, sent with its requests and
; returned on their replies. Kept here because the conversation script's own variables are wiped by
; each start.
int Property convSerial = 0 Auto Hidden

Function NoteServerSilent()
    if !serverSilent
        serverSilent = true
        Debug.Notification("Mantella is not answering - check that it is running")
        Debug.Trace("[Mantella] the server is not answering")
    endif
EndFunction

Function NoteServerAnswered()
    if serverSilent
        serverSilent = false
        Debug.Trace("[Mantella] the server is answering again")
    endif
EndFunction
; (v154) the load check (MantellaConversation.SendLoadCheck): the game day the check was sent with, and whether
; the rollback's own answer is still awaited. Kept here, not on the conversation script, whose variables a
; conversation start wipes.
float Property loadCheckDay = 0.0 Auto Hidden
bool Property rollbackPending = false Auto Hidden

Function SetIncomingCall(Actor who, String callerName, float seconds)
    incomingCaller = who
    incomingCallerName = callerName
    incomingUntil = Utility.GetCurrentRealTime() + seconds
    StartTimer(seconds + 0.5, IncomingTimer)
    StartTimer(AUTO_ANSWER_SECONDS, IncomingAnswerTimer)
EndFunction

; The call answers itself after a few rings: finding the handset among the aid items before the ring ran
; out was a scramble. Not over a conversation the player is in, and it waits out a fight, a scene or an
; open menu - the ring still running out as a missed call if that lasts. The handset answers sooner.
int IncomingAnswerTimer = 26 const
float AUTO_ANSWER_SECONDS = 4.0 const

Function AutoAnswerIncoming()
    if !IncomingCallRinging()
        return
    endif
    if conversation.IsRunning() && conversation.IsPlayerInConversation()
        return
    endif
    Actor player = Game.GetPlayer()
    if Utility.IsInMenuMode() || player.IsInCombat() || player.IsInScene()
        StartTimer(2.0, IncomingAnswerTimer)
        return
    endif
    ; (v193) not into the second a start by voice takes: it was taken for a chat between others and cleared
    if OpenMicStartingNow()
        StartTimer(2.0, IncomingAnswerTimer)
        return
    endif
    Debug.Trace("[Mantella][Call] answering " + incomingCallerName + " for the player")
    conversation.StartRadioCall()
EndFunction

; (v121) When the ring runs out unanswered, the player is told - otherwise a caller who rang while the
; player was busy would simply vanish.
Function IncomingRangOut()
    if !incomingCaller
        return
    endif
    ExpireStaleRing()
    if Utility.GetCurrentRealTime() < incomingUntil
        StartTimer(incomingUntil - Utility.GetCurrentRealTime() + 0.5, IncomingTimer)
        return
    endif
    Debug.Trace("[Mantella][Call] " + incomingCallerName + " rang out unanswered")
    Debug.Notification("Missed call from " + incomingCallerName)
    incomingCaller = None
EndFunction

; Whether a call is ringing now; a ring that has run out is cleared (and logged).
; (v129 review) real time starts again at 0 with every launch: a ring saved late in a long session read as
; hours away after the next load. No ring lasts two minutes, so one that far off is from before the load.
Function ExpireStaleRing()
    if incomingCaller && incomingUntil - Utility.GetCurrentRealTime() > 120.0
        incomingUntil = Utility.GetCurrentRealTime()
    endif
EndFunction

bool Function IncomingCallRinging()
    ExpireStaleRing()
    if incomingCaller && Utility.GetCurrentRealTime() > incomingUntil
        IncomingRangOut()               ; (v121) told, not only logged
    endif
    return incomingCaller != None
EndFunction

; The ringing caller, taken: the call is answered (None when nothing rings).
Actor Function TakeIncomingCall()
    Actor who = None
    if IncomingCallRinging()
        who = incomingCaller
    endif
    incomingCaller = None
    return who
EndFunction

String Function IncomingCallerName()
    return incomingCallerName
EndFunction

Function SetRadioCallee(Actor who)
    radioCallee = who
    if who
        Debug.Trace("[Mantella][Radio] callee is " + who.GetDisplayName())
    endif
EndFunction

Function ClearRadioCallee()
    radioCallee = None
EndFunction

Actor Function GetRadioCallee()
    return radioCallee
EndFunction

bool Function IsTravelling(Actor who)
    return travelActive && who && who == travelActor
EndFunction

; The callee's whereabouts for the prompt (KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE).
; See src/callee_context.py for the format. "" when there is no call or the
; callee has not been named yet.
String Function BuildCalleeState(bool isRadioCall)
    if !isRadioCall || !radioCallee
        return ""
    endif
    String who = radioCallee.GetDisplayName()
    ; Reported first, before any whereabouts: the server rings the contact
    ; and waits for this before connecting. Without it a dead contact still
    ; answered calls, because nothing on either side asked.
    ; IsDead reads fine on an unloaded persistent reference.
    if radioCallee.IsDead()
        return "name:" + who + "|dead:1"
    endif
    if radioCallee.IsHostileToActor(Game.GetPlayer())
        return "name:" + who + "|hostile:1"
    endif
    if IsTravelling(radioCallee)
        if travelStage >= 4
            return "name:" + who + "|arrived:1"
        endif
        String near = TravelNearName()
        return "name:" + who + "|travel:1|from:" + travelOriginName + "|near:" + near \
            + "|eta:" + TravelEtaGameMinutes() + "|left:" + ((4 - travelStage) * 25)
    endif
    ; Not travelling: where they actually are. Persistent companions keep
    ; their position and location while unloaded, so this works from any
    ; distance - which is the whole point of a radio.
    String data = "name:" + who
    ; (v88) Where to read the position from. A persistent companion carries it while
    ; unloaded; FPV's pilot is a created actor (FF...) and does not - a call from the
    ; pilot reported a name only, and the prompt kept a stale last sighting. The pilot is
    ; always with the aircraft (the game's LinkVehicle link, crew -> aircraft), which is persistent.
    ObjectReference anchor = radioCallee
    ; (v90) FPV's pilot ("My Pilot") is placed by the aircraft ALWAYS: the pilot's own actor
    ; can report the player's location rather than where the pilot and aircraft were left.
    ; Both are traced.
    if who == "My Pilot" || (!radioCallee.GetWorldSpace() && !radioCallee.GetCurrentLocation())
        ObjectReference aircraft = None
        ; (v91/v92) HIS aircraft FIRST: the one FPV links back to this pilot (FPVLinkPilot,
        ; FPVertibird.esp 0x80E, followed backwards). The crew link (LinkVehicle) came first
        ; until v92 and pointed at FPV's CURRENT bird, which can be another pilot's aircraft
        ; far from this pilot's own.
        ; GetPersonalVertibird (the player's NEAREST bird) is never used: no link, no guess.
        Keyword pilotLink = Game.GetFormFromFile(0x0000080E, "FPVertibird.esp") as Keyword
        if pilotLink
            ObjectReference[] mine = radioCallee.GetRefsLinkedToMe(pilotLink)
            if mine && mine.Length > 0
                aircraft = mine[0]
            endif
        endif
        if !aircraft && who != "My Pilot"
            ; anyone else riding as crew (never an FPV pilot - see above)
            Keyword vehicleLink = Game.GetForm(0x000F8FDF) as Keyword
            if vehicleLink
                ; never GetLinkedRef(None): that is the actor's unkeyworded link (a patrol marker)
                aircraft = radioCallee.GetLinkedRef(vehicleLink)
            endif
        endif
        if aircraft
            anchor = aircraft
            String ownPlace = "(none)"
            Location ownLoc = radioCallee.GetCurrentLocation()
            if ownLoc
                ownPlace = ownLoc.GetName()
            endif
            String birdPlace = "(none)"
            Location birdLoc = aircraft.GetCurrentLocation()
            if birdLoc
                birdPlace = birdLoc.GetName()
            endif
            String birdNear = ""
            WorldSpace birdWs = aircraft.GetWorldSpace()
            if birdWs
                birdNear = NearestMarkerName(aircraft.GetPositionX(), aircraft.GetPositionY(), birdWs)
            endif
            Debug.Trace("[Mantella][Radio] " + who + " placed by the aircraft " + aircraft + ": at " + birdPlace + ", near " + birdNear + ", own actor at " + ownPlace)
        endif
    endif
    Location loc = anchor.GetCurrentLocation()
    if loc && loc.GetName() != ""
        data += "|at:" + loc.GetName()
    endif
    WorldSpace ws = anchor.GetWorldSpace()
    if ws
        String near = NearestMarkerName(anchor.GetPositionX(), anchor.GetPositionY(), ws)
        if near != ""
            data += "|near:" + near
        endif
        data += "|ws:" + ws.GetName()
        Actor player = Game.GetPlayer()
        if player.GetWorldSpace() == ws
            float km = player.GetDistance(anchor) / UNITS_PER_METRE / 1000.0
            data += "|km:" + (((km * 10.0) as int) as float / 10.0)
        endif
    else
        ; Indoors: no worldspace, no coordinates worth comparing. The
        ; location name above is what there is; failing that, the marker
        ; whose location this cell belongs to.
        if !loc || loc.GetName() == ""
            ObjectReference m = MarkerForLocation(loc)
            if m
                data += "|near:" + m.GetDisplayName()
            endif
        endif
    endif
    return data
EndFunction

; The dialled contact agreed to come. Work out where they are, how long the
; walk is, and start the clock. Returns the first "[Radio] ..." line so the
; caller can put it in front of the LLM straight away.
String Function StartCompanionTravel(Actor who)
    if !who
        return ""
    endif
    if who.GetDisplayName() == "My Pilot"
        ; (v99) never a pilot: the walk's MoveTo + PathToReference took him out of his
        ; aircraft's control and he froze after the landing. Pilots come by air (PilotOrder).
        Debug.Trace("[Mantella][Radio] travel refused for a pilot - he comes by air")
        return ""
    endif
    Actor player = Game.GetPlayer()
    ; Asked again while already walking: say where they are and leave the
    ; clock alone. Restarting it here would turn an "already on my way"
    ; reply into a second full walk from the start.
    if travelActive && travelActor == who && travelStage < 4
        Debug.Trace("[Mantella][Radio] " + who.GetDisplayName() + " summoned again while travelling; walk kept")
        travelLastLine = TravelStateLine()
        return travelLastLine
    endif
    if travelActive
        CancelTimer(TravelTimer)
        travelActive = false
    endif
    String name = who.GetDisplayName()
    WorldSpace ws = who.GetWorldSpace()
    WorldSpace playerWs = player.GetWorldSpace()

    ; Already standing with the player: nothing to summon.
    if ws && ws == playerWs && who.GetDistance(player) < ALREADY_HERE_UNITS
        return "[Radio] " + name + " is already close by."
    endif

    ; Origin. A named location (settlement, interior, town) is what a person
    ; would say - "from <settlement>", not a pair of coordinates. The
    ; coordinates are kept for the interpolation only.
    travelOriginName = ""
    Location loc = who.GetCurrentLocation()
    ; The worldspace's top-level location ("Commonwealth") has a name too, and
    ; it would skip the nearest-marker fallback ("summoned from
    ; Commonwealth"). Treat it as no name at all.
    if loc && loc.GetName() != "" && (!ws || loc.GetName() != ws.GetName())
        travelOriginName = loc.GetName()
    endif
    if ws
        travelOriginWs = ws
        travelOriginX = who.GetPositionX()
        travelOriginY = who.GetPositionY()
        if travelOriginName == ""
            travelOriginName = NearestMarkerName(travelOriginX, travelOriginY, ws)
        endif
    else
        ; Interior cells have local coordinates that mean nothing outside.
        ; Stand in for them with the map marker of the location the cell
        ; belongs to, so the road can still be interpolated.
        ObjectReference m = MarkerForLocation(loc)
        if m && m.GetWorldSpace()
            travelOriginWs = m.GetWorldSpace()
            travelOriginX = m.GetPositionX()
            travelOriginY = m.GetPositionY()
            if travelOriginName == ""
                travelOriginName = MarkerNameOf(m)
            endif
        else
            travelOriginWs = None
        endif
    endif
    if travelOriginName == ""
        travelOriginName = "wherever they were"
    endif

    ; ETA. Straight-line distance in game units, scaled by ROUTE_FACTOR for
    ; the road actually walked, over the jogging speed, clamped:
    ;   realSeconds = clamp(dist * ROUTE_FACTOR / TRAVEL_SPEED_UNITS, MIN, MAX)
    ; Across worldspaces there is no distance to measure, so a fixed long
    ; walk stands in.
    if travelOriginWs && travelOriginWs == playerWs
        float dx = player.GetPositionX() - travelOriginX
        float dy = player.GetPositionY() - travelOriginY
        float dist = Math.sqrt(dx * dx + dy * dy)
        travelSeconds = dist * ROUTE_FACTOR / TRAVEL_SPEED_UNITS
        if travelSeconds < TRAVEL_MIN_SECONDS
            travelSeconds = TRAVEL_MIN_SECONDS
        elseif travelSeconds > TRAVEL_MAX_SECONDS
            travelSeconds = TRAVEL_MAX_SECONDS
        endif
    else
        travelSeconds = TRAVEL_OTHER_WORLD_SECONDS
    endif

    travelActor = who
    travelActive = true
    travelStage = 0
    travelStartedAt = Utility.GetCurrentRealTime()
    ; Four quarters: 75%, 50%, 25% remaining, then arrival.
    StartTimer(travelSeconds / 4.0, TravelTimer)
    travelLastLine = TravelStateLine()
    Debug.Trace("[Mantella][Radio] " + name + " summoned from " + travelOriginName + ", " + travelSeconds + " s")
    return travelLastLine
EndFunction

; Real seconds elapsed since departure, as a fraction of the whole walk.
float Function TravelFraction()
    if travelSeconds <= 0.0
        return 1.0
    endif
    float f = (Utility.GetCurrentRealTime() - travelStartedAt) / travelSeconds
    if f < 0.0
        return 0.0
    elseif f > 1.0
        return 1.0
    endif
    return f
EndFunction

; In-game minutes still to walk. Real seconds remaining, times the game's
; TimeScale (game seconds per real second, default 20), over 60:
;   etaGameMinutes = realSecondsLeft * TimeScale / 60
int Function TravelEtaGameMinutes()
    float left = travelSeconds * (1.0 - TravelFraction())
    float timescale = 20.0
    GlobalVariable ts = Game.GetForm(0x0000003A) as GlobalVariable
    if ts && ts.GetValue() > 0.0
        timescale = ts.GetValue()
    endif
    int minutes = ((left * timescale / 60.0) + 0.5) as int
    if minutes < 1 && left > 0.0
        minutes = 1
    endif
    return minutes
EndFunction

; Where they are right now, as a place name: the point on the straight line
; from the origin to the player, at the elapsed fraction of the walk, and the
; major marker nearest to that point. The player's CURRENT position is the
; far end - they may have moved since the call, and the walk follows them.
String Function TravelNearName()
    Actor player = Game.GetPlayer()
    float f = TravelFraction()
    if !travelOriginWs || travelOriginWs != player.GetWorldSpace()
        ; No shared coordinates: name the ends instead.
        if f < 0.5
            return travelOriginName
        endif
        Location here = player.GetCurrentLocation()
        if here && here.GetName() != ""
            return "the road to " + here.GetName()
        endif
        return "the road to you"
    endif
    float x = travelOriginX + (player.GetPositionX() - travelOriginX) * f
    float y = travelOriginY + (player.GetPositionY() - travelOriginY) * f
    String near = NearestMarkerName(x, y, travelOriginWs)
    Debug.Trace("[Mantella][Travel] f=" + f + " at (" + (x as int) + ", " + (y as int) + ") near='" + near + "'")
    if near == ""
        return travelOriginName
    endif
    return near
EndFunction

; The event line, in the format Mantella's radio filter lets through to the
; callee ("[Radio] ..." is callee-side; everything else during a call is
; the player's surroundings and is withheld).
String Function TravelStateLine()
    if !travelActor
        return ""
    endif
    String name = travelActor.GetDisplayName()
    if travelStage >= 4
        return "[Radio] " + name + " has arrived and is walking over to you."
    endif
    return "[Radio] " + name + " is traveling from " + travelOriginName + ", currently near " \
        + TravelNearName() + ", ETA " + TravelEtaGameMinutes() + " in-game minutes."
EndFunction

; A quarter of the walk has passed.
Function AdvanceTravel()
    if !travelActive || !travelActor
        return
    endif
    travelStage += 1
    if travelStage >= 4
        ; (v115) A walk can be due to end while the player is flying: the arrival
        ; puts the walker next to the player and recruits them, which in the air is a fall. Held at the
        ; last quarter and looked at again every 20 s until the player is on the ground.
        if conversation && conversation.IsPlayerFlying()
            travelStage = 3
            Debug.Trace("[Mantella][Radio] " + travelActor.GetDisplayName() + " arrival held: the player is airborne; looked at again in 20 s")
            StartTimer(20.0, TravelTimer)
            return
        endif
        ArriveCompanion()
        return
    endif
    travelLastLine = TravelStateLine()
    ReportTravel(travelLastLine)
    StartTimer(travelSeconds / 4.0, TravelTimer)
EndFunction

; Put the walker down a short way from the player, on the side they came
; from, and RECRUIT them. MoveTo is the only way to bring an unloaded actor
; across the map; what happens next is decided by their AI package, and a
; dismissed companion's package is "sandbox at home", so a summoned
; companion left alone just walks home again. So a companion goes
; through the game's own Followers quest, exactly as if recruited by
; dialogue; the installed follower framework replaces that script and keeps
; the companions already following. Anyone without the companion script
; (a pilot) just walks the last stretch in.
Function ArriveCompanion()
    Actor who = travelActor
    Actor player = Game.GetPlayer()
    travelActive = false
    if !who
        return
    endif
    float ox = 0.0
    float oy = ARRIVAL_OFFSET_UNITS
    if travelOriginWs && travelOriginWs == player.GetWorldSpace()
        float dx = travelOriginX - player.GetPositionX()
        float dy = travelOriginY - player.GetPositionY()
        float len = Math.sqrt(dx * dx + dy * dy)
        if len > 1.0
            ox = dx / len * ARRIVAL_OFFSET_UNITS
            oy = dy / len * ARRIVAL_OFFSET_UNITS
        endif
    endif
    who.MoveTo(player, ox, oy, 0.0, true)
    ; Reported BEFORE the walk: PathToReference is latent, and the arrival
    ; line used to reach the conversation only once it returned, a minute
    ; after the companion was already standing there.
    travelLastLine = TravelStateLine()
    ReportTravel(travelLastLine)
    Debug.Trace("[Mantella][Radio] " + who.GetDisplayName() + " arrived")
    if !RecruitOnArrival(who)
        who.PathToReference(player, 1.0)
    endif
    ; (v140) the greeting, once they are within earshot
    GreetOnArrival(who)
EndFunction

; (v140) An arrival is a greeting, not a notification. Whoever was summoned over the radio joins the
; conversation the player is in (and the player joins it too if it was a radiant one), or opens a new one
; with the player when none is running - either way with an event that has them announce themselves.
; During a radio call nothing is done: nobody walks into a phone call, and when the call is with the one
; arriving, the callee state already reports the arrival to them. The walker is put down some metres off
; and a line spoken from there is not heard, so the greeting waits until they are within earshot; a
; conversation that is still ending (its summary is being written) is waited for the same way. Both are
; looked at every couple of seconds for a minute, then the greeting goes out regardless.
Actor greetActor = None
int greetRetriesLeft = 0
int ArriveGreetTimer = 25 const
float GREET_RETRY_SECONDS = 2.0 const
int GREET_RETRIES = 30 const
float GREET_EARSHOT_UNITS = 350.0 const     ; ~4.5 m: the distance of a conversation

Function GreetOnArrival(Actor who)
    if !who || !conversation
        return
    endif
    greetActor = who
    greetRetriesLeft = GREET_RETRIES
    GreetRetry()
EndFunction

; (v187) open mic: the player spoke to this one with no conversation running, and the server ordered it started
; (through the MantellaGazeVR plugin). Started like an arriving companion's greeting, with the grip's checks.
Function OpenMicStart(Actor who)
    if !who || who.IsDead() || who == Game.GetPlayer()
        Debug.Trace("[Mantella][OpenMic] the one ordered is gone or dead: nothing started")
        return
    endif
    if conversation.IsRunning()
        Debug.Trace("[Mantella][OpenMic] a conversation began meanwhile: the order for " + who.GetDisplayName() + " is dropped")
        return
    endif
    if !conversation.IsConversationalActor(who)
        return
    endif
    ; (v193) a call first: one ringing is about to be answered, and the two starts fought over the conversation
    if IncomingCallRinging()
        Debug.Trace("[Mantella][OpenMic] a call is ringing: the order for " + who.GetDisplayName() + " is dropped")
        return
    endif
    conversation.conversationIsEnding = false
    ResetEventSpamBlockers()
    hasPendingVisionCheck = false
    resetVisionHintsArrays()
    Actor[] pair = new Actor[2]
    pair[0] = Game.GetPlayer()
    pair[1] = who
    Debug.Trace("[Mantella][OpenMic] spoken to, no grip: starting a conversation with " + who.GetDisplayName())
    _openMicStartingUntil = Utility.GetCurrentRealTime() + OPEN_MIC_STARTING_SECONDS
    if !conversation.Start()
        ; (v193) to be seen in the log: whether the quest can refuse a start this close to the last one's stop
        Debug.Trace("[Mantella][OpenMic] the conversation quest did not report a start")
    endif
    conversation.StartConversationLight(pair)
EndFunction

; (v193) True for the few seconds a start by voice takes to put the player on the conversation's list. Never from
; a mark left by another session (real time starts at zero with each launch).
bool Function OpenMicStartingNow()
    float left = _openMicStartingUntil - Utility.GetCurrentRealTime()
    return left > 0.0 && left <= OPEN_MIC_STARTING_SECONDS
EndFunction

Function OpenMicExpectEffect(Actor who)
    if !_openMicEffectFor
        _openMicEffectFor = new Actor[0]
    endif
    if who && _openMicEffectFor.Find(who) < 0
        _openMicEffectFor.Add(who)
    endif
EndFunction

bool Function TakeOpenMicEffect(Actor who)
    if !_openMicEffectFor || !who
        return false
    endif
    int at = _openMicEffectFor.Find(who)
    if at < 0
        return false
    endif
    _openMicEffectFor.Remove(at)
    return true
EndFunction

String Function ArrivalGreeting(String name)
    return name + " has just arrived, having walked here after the player called on the radio and asked them to come, and has joined the conversation. " \
        + name + " speaks first: announce your arrival and greet the player in your own words."
EndFunction

Function GreetRetry()
    Actor who = greetActor
    if !who || !conversation
        greetActor = None
        return
    endif
    String name = who.GetDisplayName()
    float dist = who.GetDistance(Game.GetPlayer())
    if dist > GREET_EARSHOT_UNITS && greetRetriesLeft > 0
        greetRetriesLeft -= 1
        StartTimer(GREET_RETRY_SECONDS, ArriveGreetTimer)
        return
    endif
    if dist > GREET_EARSHOT_UNITS
        Debug.Trace("[Mantella][Radio] " + name + " still " + (dist as int) + " units off after the wait: greeting anyway")
    endif
    if conversation.IsRunning()
        if conversation.IsRadioCall()
            Debug.Trace("[Mantella][Radio] " + name + " arrived during a radio call: not added to it")
            greetActor = None
            return
        endif
        if conversation.conversationIsEnding
            if greetRetriesLeft > 0
                greetRetriesLeft -= 1
                StartTimer(GREET_RETRY_SECONDS, ArriveGreetTimer)
            else
                Debug.Trace("[Mantella][Radio] " + name + " arrived while a conversation kept ending: no greeting")
                greetActor = None
            endif
            return
        endif
        Actor[] toAdd
        if conversation.IsPlayerInConversation()
            toAdd = new Actor[1]
            toAdd[0] = who
        else
            toAdd = new Actor[2]
            toAdd[0] = Game.GetPlayer()
            toAdd[1] = who
        endif
        conversation.AddActorsToConversation(toAdd)
        conversation.AddIngameEvent(ArrivalGreeting(name))
        conversation.SendArrival(name)          ; (v156) the server hears of them now, not at the player's next line
        Debug.Trace("[Mantella][Radio] " + name + " joined the running conversation on arrival")
        greetActor = None
        return
    endif
    ; nothing running: a new conversation, the arrival its first event. conversationIsEnding is stale
    ; after every completed conversation (cleanup sets it and nothing resets it), so it is reset here
    ; the way the handset does
    conversation.conversationIsEnding = false
    ResetEventSpamBlockers()
    hasPendingVisionCheck = false
    resetVisionHintsArrays()
    Actor[] pair = new Actor[2]
    pair[0] = Game.GetPlayer()
    pair[1] = who
    conversation.Start()
    conversation.StartConversationWithEvent(pair, ArrivalGreeting(name))
    Debug.Trace("[Mantella][Radio] " + name + " opened a conversation on arrival")
    greetActor = None
EndFunction

; The game's Followers quest (Fallout4.esm 0x000289E4). Its script is what
; every companion's "let's go" dialogue calls; a follower framework that
; allows several companions replaces that very script, so calling it here
; inherits whatever rules the player's install has.
Quest Property FollowersQuest
    Quest Function Get()
        return Game.GetFormFromFile(0x000289E4, "Fallout4.esm") as Quest
    EndFunction
EndProperty

; True when the arrival was handed to the Followers quest.
bool Function RecruitOnArrival(Actor who)
    if !(who as CompanionActorScript)
        ; Not a companion by the game's definition: SetCompanion would end
        ; by casting them to a script they do not have.
        return false
    endif
    FollowersScript followers = FollowersQuest as FollowersScript
    if !followers
        Debug.Trace("[Mantella][Radio] Followers quest script not found - walking instead")
        return false
    endif
    ; SuppressDismissMessage: with the vanilla script this would dismiss the
    ; current companion; the message for that is the one thing worth muting
    ; either way, since the arrival line already tells the player.
    followers.SetCompanion(who, true, true, true)
    who.EvaluatePackage()
    Debug.Trace("[Mantella][Radio] " + who.GetDisplayName() + " recruited on arrival")
    return true
EndFunction

; Into the running conversation if there is one - the call, or whatever
; face-to-face talk is on - and on screen otherwise, so an arrival between
; conversations is not lost.
Function ReportTravel(String line)
    if line == ""
        return
    endif
    if conversation && conversation.IsRunning()
        conversation.AddIngameEvent(line)
    else
        Debug.Notification(line)
    endif
EndFunction

Function CancelCompanionTravel()
    if travelActive
        CancelTimer(TravelTimer)
    endif
    travelActive = false
    travelActor = None
EndFunction

; "StayPut:" - the dialled contact was told not to come after all. Only
; meaningful while that same person is still walking; otherwise nothing.
String Function StayPut(Actor who)
    if !who || !travelActive || travelActor != who || travelStage >= 4
        return ""
    endif
    String name = who.GetDisplayName()
    String origin = travelOriginName
    CancelCompanionTravel()
    Debug.Trace("[Mantella][Radio] " + name + " told to stay put; walk from " + origin + " cancelled")
    return "[Radio] " + name + " will stay in " + origin + "."
EndFunction

; ---- map markers ---------------------------------------------------------

ObjectReference[] majorMarkerCache = None
; Parallel to majorMarkerCache: each marker's name and the FULL name of its
; worldspace, known at generation time. Read from the reference instead,
; GetWorldSpace() and GetDisplayName() came back empty for every marker
; while it was unloaded - which a map marker across the map always is - so
; "currently near" always named the origin.
String[] majorMarkerNameCache = None
String[] majorMarkerWorldCache = None
Float[] majorMarkerXCache = None
Float[] majorMarkerYCache = None

; The major markers: the CK list when one has been filled in, else the
; script's own table. Built once; markers are persistent references so their
; positions can be read whether or not they are loaded.
ObjectReference[] Function MajorMarkers()
    if majorMarkerCache && majorMarkerCache.Length > 0
        return majorMarkerCache
    endif
    if MantellaMajorMarkers && MantellaMajorMarkers.GetSize() > 0
        int n = MantellaMajorMarkers.GetSize()
        if n > 128
            n = 128
        endif
        ObjectReference[] fromList = new ObjectReference[n]
        String[] names = new String[n]
        String[] worlds = new String[n]
        Float[] xs = new Float[n]
        Float[] ys = new Float[n]
        int i = 0
        while i < n
            ObjectReference m = MantellaMajorMarkers.GetAt(i) as ObjectReference
            fromList[i] = m
            ; Best effort for a CK list: these are what the built-in table
            ; carries as literals.
            if m
                names[i] = m.GetDisplayName()
                WorldSpace mws = m.GetWorldSpace()
                if mws
                    worlds[i] = mws.GetName()
                endif
                xs[i] = m.GetPositionX()
                ys[i] = m.GetPositionY()
            endif
            i += 1
        endwhile
        majorMarkerCache = fromList
        majorMarkerNameCache = names
        majorMarkerWorldCache = worlds
        majorMarkerXCache = xs
        majorMarkerYCache = ys
    else
        majorMarkerCache = MajorMarkerTable()
        majorMarkerNameCache = MajorMarkerNameTable()
        majorMarkerWorldCache = MajorMarkerWorldTable()
        majorMarkerXCache = MajorMarkerXTable()
        majorMarkerYCache = MajorMarkerYTable()
    endif
    return majorMarkerCache
EndFunction

; The name of the i-th major marker, from the table, else from the reference.
String Function MajorMarkerName(int i)
    String name = ""
    if majorMarkerNameCache && i < majorMarkerNameCache.Length
        name = majorMarkerNameCache[i]
    endif
    if name == "" && majorMarkerCache[i]
        name = majorMarkerCache[i].GetDisplayName()
    endif
    return name
EndFunction

; Whether the i-th major marker stands in this worldspace: by the recorded
; name first, by the reference only when nothing was recorded.
bool Function MajorMarkerInWorld(int i, WorldSpace ws)
    if !ws
        return false
    endif
    String recorded = ""
    if majorMarkerWorldCache && i < majorMarkerWorldCache.Length
        recorded = majorMarkerWorldCache[i]
    endif
    if recorded != ""
        return recorded == ws.GetName()
    endif
    return majorMarkerCache[i].GetWorldSpace() == ws
EndFunction

; Nearest major marker to a point in a worldspace, by name; "" if none of
; them is in that worldspace. 2D: height is irrelevant to "near".
String Function NearestMarkerName(float x, float y, WorldSpace ws)
    ; Pure arithmetic over the literal tables. The reference is never asked:
    ; GetPositionX() on an unloaded marker gave nothing, so no marker ever
    ; qualified and every report named the origin.
    MajorMarkers()
    int n = 0
    if majorMarkerXCache
        n = majorMarkerXCache.Length
    endif
    int best = -1
    float bestD2 = 0.0
    int i = 0
    while i < n
        if MajorMarkerInWorld(i, ws)
            float dx = majorMarkerXCache[i] - x
            float dy = majorMarkerYCache[i] - y
            float d2 = dx * dx + dy * dy
            if best < 0 || d2 < bestD2
                best = i
                bestD2 = d2
            endif
        endif
        i += 1
    endwhile
    if best >= 0
        return MajorMarkerName(best)
    endif
    return ""
EndFunction

; The recorded name of a major marker; the reference's own name for one
; that is not in the table.
String Function MarkerNameOf(ObjectReference m)
    if !m
        return ""
    endif
    ObjectReference[] markers = MajorMarkers()
    int i = markers.Find(m)
    if i >= 0
        return MajorMarkerName(i)
    endif
    return m.GetDisplayName()
EndFunction

; The major marker standing for a location (an interior's parent settlement,
; a town): the first whose own location is that location or a parent of it.
ObjectReference Function MarkerForLocation(Location loc)
    if !loc
        return None
    endif
    ObjectReference[] markers = MajorMarkers()
    int i = 0
    while i < markers.Length
        ObjectReference m = markers[i]
        if m
            Location mloc = m.GetCurrentLocation()
            if mloc && (mloc == loc || loc.IsChild(mloc))
                return m
            endif
        endif
        i += 1
    endwhile
    return None
EndFunction

; Generated from src/fo4_map_markers.py:
; settlements and the landmarks people navigate by, in the Commonwealth,
; on the Island and at Nuka-World. Plugin-local ids, so load order does not
; matter. A marker from a DLC that is not installed resolves to None and is
; skipped.
ObjectReference[] Function MajorMarkerTable()
    ObjectReference[] t = new ObjectReference[92]
    t[0] = Game.GetFormFromFile(0x00072A48, "Fallout4.esm") as ObjectReference ; Sanctuary (Commonwealth)
    t[1] = Game.GetFormFromFile(0x00024FBE, "Fallout4.esm") as ObjectReference ; Red Rocket Truck Stop (Commonwealth)
    t[2] = Game.GetFormFromFile(0x00082138, "Fallout4.esm") as ObjectReference ; Concord (Commonwealth)
    t[3] = Game.GetFormFromFile(0x0006F5D4, "Fallout4.esm") as ObjectReference ; Abernathy Farm (Commonwealth)
    t[4] = Game.GetFormFromFile(0x00024F95, "Fallout4.esm") as ObjectReference ; Starlight Drive In (Commonwealth)
    t[5] = Game.GetFormFromFile(0x0009B1B1, "Fallout4.esm") as ObjectReference ; Tenpines Bluff (Commonwealth)
    t[6] = Game.GetFormFromFile(0x00024FA0, "Fallout4.esm") as ObjectReference ; Sunshine Tidings Co-op (Commonwealth)
    t[7] = Game.GetFormFromFile(0x00024F9C, "Fallout4.esm") as ObjectReference ; Lexington (Commonwealth)
    t[8] = Game.GetFormFromFile(0x00024F92, "Fallout4.esm") as ObjectReference ; Corvega Assembly Plant (Commonwealth)
    t[9] = Game.GetFormFromFile(0x000EDCEE, "Fallout4.esm") as ObjectReference ; Drumlin Diner (Commonwealth)
    t[10] = Game.GetFormFromFile(0x0003DAB6, "Fallout4.esm") as ObjectReference ; Cambridge Police Station (Commonwealth)
    t[11] = Game.GetFormFromFile(0x0001CAD5, "Fallout4.esm") as ObjectReference ; Diamond City (Diamond City)
    t[12] = Game.GetFormFromFile(0x00022628, "Fallout4.esm") as ObjectReference ; Goodneighbor (Goodneighbor)
    t[13] = Game.GetFormFromFile(0x0002B880, "Fallout4.esm") as ObjectReference ; Bunker Hill (Commonwealth)
    t[14] = Game.GetFormFromFile(0x000F0C6D, "Fallout4.esm") as ObjectReference ; Covenant (Commonwealth)
    t[15] = Game.GetFormFromFile(0x0002BFFE, "Fallout4.esm") as ObjectReference ; Taffington Boathouse (Commonwealth)
    t[16] = Game.GetFormFromFile(0x0002B889, "Fallout4.esm") as ObjectReference ; Graygarden (Commonwealth)
    t[17] = Game.GetFormFromFile(0x0009B1CF, "Fallout4.esm") as ObjectReference ; Oberland Station (Commonwealth)
    t[18] = Game.GetFormFromFile(0x0016CA1D, "Fallout4.esm") as ObjectReference ; Hangman's Alley (Commonwealth)
    t[19] = Game.GetFormFromFile(0x00084BEB, "Fallout4.esm") as ObjectReference ; Boston Airport (Commonwealth)
    t[20] = Game.GetFormFromFile(0x0002BCA5, "Fallout4.esm") as ObjectReference ; The Castle (Commonwealth)
    t[21] = Game.GetFormFromFile(0x0005E630, "Fallout4.esm") as ObjectReference ; Jamaica Plain (Commonwealth)
    t[22] = Game.GetFormFromFile(0x0002C611, "Fallout4.esm") as ObjectReference ; Quincy Ruins (Commonwealth)
    t[23] = Game.GetFormFromFile(0x0002C855, "Fallout4.esm") as ObjectReference ; Warwick Homestead (Commonwealth)
    t[24] = Game.GetFormFromFile(0x0002CF9E, "Fallout4.esm") as ObjectReference ; Spectacle Island (Commonwealth)
    t[25] = Game.GetFormFromFile(0x0002BA8F, "Fallout4.esm") as ObjectReference ; The Slog (Commonwealth)
    t[26] = Game.GetFormFromFile(0x00026469, "Fallout4.esm") as ObjectReference ; Finch Farm (Commonwealth)
    t[27] = Game.GetFormFromFile(0x0009B1DA, "Fallout4.esm") as ObjectReference ; County Crossing (Commonwealth)
    t[28] = Game.GetFormFromFile(0x0009B1BF, "Fallout4.esm") as ObjectReference ; Nordhagen Beach (Commonwealth)
    t[29] = Game.GetFormFromFile(0x0002C26E, "Fallout4.esm") as ObjectReference ; Kingsport Lighthouse (Commonwealth)
    t[30] = Game.GetFormFromFile(0x0002BA8C, "Fallout4.esm") as ObjectReference ; Croup Manor (Commonwealth)
    t[31] = Game.GetFormFromFile(0x001ADA23, "Fallout4.esm") as ObjectReference ; Coastal Cottage (Commonwealth)
    t[32] = Game.GetFormFromFile(0x000BEB22, "Fallout4.esm") as ObjectReference ; Salem (Commonwealth)
    t[33] = Game.GetFormFromFile(0x0002495A, "Fallout4.esm") as ObjectReference ; Outpost Zimonja (Commonwealth)
    t[34] = Game.GetFormFromFile(0x0002C6AB, "Fallout4.esm") as ObjectReference ; Egret Tours Marina (Commonwealth)
    t[35] = Game.GetFormFromFile(0x0009B1E5, "Fallout4.esm") as ObjectReference ; Somerville Place (Commonwealth)
    t[36] = Game.GetFormFromFile(0x000C9BBE, "Fallout4.esm") as ObjectReference ; Murkwater Construction Site (Commonwealth)
    t[37] = Game.GetFormFromFile(0x0009F272, "Fallout4.esm") as ObjectReference ; Vault 111 (Commonwealth)
    t[38] = Game.GetFormFromFile(0x00047650, "Fallout4.esm") as ObjectReference ; Vault 81 (Commonwealth)
    t[39] = Game.GetFormFromFile(0x00024F9A, "Fallout4.esm") as ObjectReference ; Fort Hagen (Commonwealth)
    t[40] = Game.GetFormFromFile(0x0002BB46, "Fallout4.esm") as ObjectReference ; Cabot House (Commonwealth)
    t[41] = Game.GetFormFromFile(0x0002BBA3, "Fallout4.esm") as ObjectReference ; Faneuil Hall (Commonwealth)
    t[42] = Game.GetFormFromFile(0x0002112F, "Fallout4.esm") as ObjectReference ; Trinity Tower (Commonwealth)
    t[43] = Game.GetFormFromFile(0x0002B83E, "Fallout4.esm") as ObjectReference ; Mass Fusion Building (Commonwealth)
    t[44] = Game.GetFormFromFile(0x00090E59, "Fallout4.esm") as ObjectReference ; The Prydwen (Commonwealth)
    t[45] = Game.GetFormFromFile(0x0000ADB6, "DLCNukaWorld.esm") as ObjectReference ; Nuka-World Transit Center (Commonwealth)
    t[46] = Game.GetFormFromFile(0x0002BFE5, "Fallout4.esm") as ObjectReference ; Med-Tek Research (Commonwealth)
    t[47] = Game.GetFormFromFile(0x0002C561, "Fallout4.esm") as ObjectReference ; Malden Center (Commonwealth)
    t[48] = Game.GetFormFromFile(0x0002C07B, "Fallout4.esm") as ObjectReference ; Saugus Ironworks (Commonwealth)
    t[49] = Game.GetFormFromFile(0x0010985B, "Fallout4.esm") as ObjectReference ; Museum of Freedom (Commonwealth)
    t[50] = Game.GetFormFromFile(0x0010985E, "Fallout4.esm") as ObjectReference ; Weston Water Treatment Plant (Commonwealth)
    t[51] = Game.GetFormFromFile(0x0002C821, "Fallout4.esm") as ObjectReference ; Natick Banks (Commonwealth)
    t[52] = Game.GetFormFromFile(0x000ADD89, "Fallout4.esm") as ObjectReference ; Crater of Atom (Commonwealth)
    t[53] = Game.GetFormFromFile(0x0002C71D, "Fallout4.esm") as ObjectReference ; Atom Cats Garage (Commonwealth)
    t[54] = Game.GetFormFromFile(0x0002BBF3, "Fallout4.esm") as ObjectReference ; Fort Strong (Commonwealth)
    t[55] = Game.GetFormFromFile(0x0002C802, "Fallout4.esm") as ObjectReference ; Mass Pike Interchange (Commonwealth)
    t[56] = Game.GetFormFromFile(0x00078DB2, "Fallout4.esm") as ObjectReference ; Boston Common (Commonwealth)
    t[57] = Game.GetFormFromFile(0x00176078, "Fallout4.esm") as ObjectReference ; South Boston Police Department (Commonwealth)
    t[58] = Game.GetFormFromFile(0x0002C10F, "Fallout4.esm") as ObjectReference ; Wildwood Cemetery (Commonwealth)
    t[59] = Game.GetFormFromFile(0x00024FA2, "Fallout4.esm") as ObjectReference ; Walden Pond (Commonwealth)
    t[60] = Game.GetFormFromFile(0x0002C866, "Fallout4.esm") as ObjectReference ; Old North Church (Commonwealth)
    t[61] = Game.GetFormFromFile(0x00066905, "Fallout4.esm") as ObjectReference ; Hubris Comics (Commonwealth)
    t[62] = Game.GetFormFromFile(0x0002C16E, "Fallout4.esm") as ObjectReference ; Medford Memorial Hospital (Commonwealth)
    t[63] = Game.GetFormFromFile(0x0002BF2D, "Fallout4.esm") as ObjectReference ; National Guard Training Yard (Commonwealth)
    t[64] = Game.GetFormFromFile(0x0002BA87, "Fallout4.esm") as ObjectReference ; Revere Beach Station (Commonwealth)
    t[65] = Game.GetFormFromFile(0x0002C72B, "Fallout4.esm") as ObjectReference ; Hyde Park (Commonwealth)
    t[66] = Game.GetFormFromFile(0x0002C810, "Fallout4.esm") as ObjectReference ; University Point (Commonwealth)
    t[67] = Game.GetFormFromFile(0x0002BB48, "Fallout4.esm") as ObjectReference ; Gunners Plaza (Commonwealth)
    t[68] = Game.GetFormFromFile(0x0008F07F, "Fallout4.esm") as ObjectReference ; Vault-Tec Regional HQ (Commonwealth)
    t[69] = Game.GetFormFromFile(0x0015E9A7, "Fallout4.esm") as ObjectReference ; Edge of the Glowing Sea (Commonwealth)
    t[70] = Game.GetFormFromFile(0x0002C1D2, "Fallout4.esm") as ObjectReference ; Mystic Pines (Commonwealth)
    t[71] = Game.GetFormFromFile(0x0002B7DC, "Fallout4.esm") as ObjectReference ; Beantown Brewery (Commonwealth)
    t[72] = Game.GetFormFromFile(0x00078C76, "Fallout4.esm") as ObjectReference ; Fiddler's Green Trailer Estates (Commonwealth)
    t[73] = Game.GetFormFromFile(0x0002B9F6, "Fallout4.esm") as ObjectReference ; Wattz Consumer Electronics (Commonwealth)
    t[74] = Game.GetFormFromFile(0x0003FEE5, "DLCCoast.esm") as ObjectReference ; Far Harbor (Commonwealth)
    t[75] = Game.GetFormFromFile(0x00006128, "DLCCoast.esm") as ObjectReference ; Acadia (The Island)
    t[76] = Game.GetFormFromFile(0x0004FD24, "DLCCoast.esm") as ObjectReference ; Longfellow's Cabin (The Island)
    t[77] = Game.GetFormFromFile(0x00009351, "DLCCoast.esm") as ObjectReference ; National Park Visitor's Center (The Island)
    t[78] = Game.GetFormFromFile(0x0001FC9A, "DLCCoast.esm") as ObjectReference ; Echo Lake Lumber (The Island)
    t[79] = Game.GetFormFromFile(0x0004678C, "DLCCoast.esm") as ObjectReference ; The Nucleus (The Island)
    t[80] = Game.GetFormFromFile(0x00016E37, "DLCCoast.esm") as ObjectReference ; Cliff's Edge Hotel (The Island)
    t[81] = Game.GetFormFromFile(0x0002446D, "DLCNukaWorld.esm") as ObjectReference ; Nuka-Town USA (Nuka-World)
    t[82] = Game.GetFormFromFile(0x0004C76E, "DLCNukaWorld.esm") as ObjectReference ; Nuka-World Red Rocket (Nuka-World)
    t[83] = Game.GetFormFromFile(0x0004CD96, "DLCNukaWorld.esm") as ObjectReference ; Bradberton (Nuka-World)
    t[84] = Game.GetFormFromFile(0x0004DF85, "DLCNukaWorld.esm") as ObjectReference ; Fizztop Grille (Nuka-World)
    t[85] = Game.GetFormFromFile(0x000557ED, "DLCNukaWorld.esm") as ObjectReference ; Nuka-Town Market (Nuka-Town Market)
    t[86] = Game.GetFormFromFile(0x000260E3, "DLCNukaWorld.esm") as ObjectReference ; Safari Adventure (Nuka-World)
    t[87] = Game.GetFormFromFile(0x0004190A, "DLCNukaWorld.esm") as ObjectReference ; Dry Rock Gulch (Nuka-World)
    t[88] = Game.GetFormFromFile(0x0000E767, "DLCNukaWorld.esm") as ObjectReference ; Galactic Zone (Nuka-World)
    t[89] = Game.GetFormFromFile(0x0004190C, "DLCNukaWorld.esm") as ObjectReference ; Kiddie Kingdom (Nuka-World)
    t[90] = Game.GetFormFromFile(0x0004CD95, "DLCNukaWorld.esm") as ObjectReference ; Bradberton Overpass (Nuka-World)
    t[91] = Game.GetFormFromFile(0x0004C76C, "DLCNukaWorld.esm") as ObjectReference ; Nuka-World Power Plant (Nuka-World)
    return t
EndFunction

; The markers' names, same order. Literals: GetDisplayName() on an unloaded
; marker reference returned nothing in game.
String[] Function MajorMarkerNameTable()
    String[] t = new String[92]
    t[0] = "Sanctuary"
    t[1] = "Red Rocket Truck Stop"
    t[2] = "Concord"
    t[3] = "Abernathy Farm"
    t[4] = "Starlight Drive In"
    t[5] = "Tenpines Bluff"
    t[6] = "Sunshine Tidings Co-op"
    t[7] = "Lexington"
    t[8] = "Corvega Assembly Plant"
    t[9] = "Drumlin Diner"
    t[10] = "Cambridge Police Station"
    t[11] = "Diamond City"
    t[12] = "Goodneighbor"
    t[13] = "Bunker Hill"
    t[14] = "Covenant"
    t[15] = "Taffington Boathouse"
    t[16] = "Graygarden"
    t[17] = "Oberland Station"
    t[18] = "Hangman's Alley"
    t[19] = "Boston Airport"
    t[20] = "The Castle"
    t[21] = "Jamaica Plain"
    t[22] = "Quincy Ruins"
    t[23] = "Warwick Homestead"
    t[24] = "Spectacle Island"
    t[25] = "The Slog"
    t[26] = "Finch Farm"
    t[27] = "County Crossing"
    t[28] = "Nordhagen Beach"
    t[29] = "Kingsport Lighthouse"
    t[30] = "Croup Manor"
    t[31] = "Coastal Cottage"
    t[32] = "Salem"
    t[33] = "Outpost Zimonja"
    t[34] = "Egret Tours Marina"
    t[35] = "Somerville Place"
    t[36] = "Murkwater Construction Site"
    t[37] = "Vault 111"
    t[38] = "Vault 81"
    t[39] = "Fort Hagen"
    t[40] = "Cabot House"
    t[41] = "Faneuil Hall"
    t[42] = "Trinity Tower"
    t[43] = "Mass Fusion Building"
    t[44] = "The Prydwen"
    t[45] = "Nuka-World Transit Center"
    t[46] = "Med-Tek Research"
    t[47] = "Malden Center"
    t[48] = "Saugus Ironworks"
    t[49] = "Museum of Freedom"
    t[50] = "Weston Water Treatment Plant"
    t[51] = "Natick Banks"
    t[52] = "Crater of Atom"
    t[53] = "Atom Cats Garage"
    t[54] = "Fort Strong"
    t[55] = "Mass Pike Interchange"
    t[56] = "Boston Common"
    t[57] = "South Boston Police Department"
    t[58] = "Wildwood Cemetery"
    t[59] = "Walden Pond"
    t[60] = "Old North Church"
    t[61] = "Hubris Comics"
    t[62] = "Medford Memorial Hospital"
    t[63] = "National Guard Training Yard"
    t[64] = "Revere Beach Station"
    t[65] = "Hyde Park"
    t[66] = "University Point"
    t[67] = "Gunners Plaza"
    t[68] = "Vault-Tec Regional HQ"
    t[69] = "Edge of the Glowing Sea"
    t[70] = "Mystic Pines"
    t[71] = "Beantown Brewery"
    t[72] = "Fiddler's Green Trailer Estates"
    t[73] = "Wattz Consumer Electronics"
    t[74] = "Far Harbor"
    t[75] = "Acadia"
    t[76] = "Longfellow's Cabin"
    t[77] = "National Park Visitor's Center"
    t[78] = "Echo Lake Lumber"
    t[79] = "The Nucleus"
    t[80] = "Cliff's Edge Hotel"
    t[81] = "Nuka-Town USA"
    t[82] = "Nuka-World Red Rocket"
    t[83] = "Bradberton"
    t[84] = "Fizztop Grille"
    t[85] = "Nuka-Town Market"
    t[86] = "Safari Adventure"
    t[87] = "Dry Rock Gulch"
    t[88] = "Galactic Zone"
    t[89] = "Kiddie Kingdom"
    t[90] = "Bradberton Overpass"
    t[91] = "Nuka-World Power Plant"
    return t
EndFunction

; The FULL name of each marker's worldspace, same order, compared with
; WorldSpace.GetName() - GetWorldSpace() on an unloaded reference is None.
String[] Function MajorMarkerWorldTable()
    String[] t = new String[92]
    t[0] = "Commonwealth"
    t[1] = "Commonwealth"
    t[2] = "Commonwealth"
    t[3] = "Commonwealth"
    t[4] = "Commonwealth"
    t[5] = "Commonwealth"
    t[6] = "Commonwealth"
    t[7] = "Commonwealth"
    t[8] = "Commonwealth"
    t[9] = "Commonwealth"
    t[10] = "Commonwealth"
    t[11] = "Diamond City"
    t[12] = "Goodneighbor"
    t[13] = "Commonwealth"
    t[14] = "Commonwealth"
    t[15] = "Commonwealth"
    t[16] = "Commonwealth"
    t[17] = "Commonwealth"
    t[18] = "Commonwealth"
    t[19] = "Commonwealth"
    t[20] = "Commonwealth"
    t[21] = "Commonwealth"
    t[22] = "Commonwealth"
    t[23] = "Commonwealth"
    t[24] = "Commonwealth"
    t[25] = "Commonwealth"
    t[26] = "Commonwealth"
    t[27] = "Commonwealth"
    t[28] = "Commonwealth"
    t[29] = "Commonwealth"
    t[30] = "Commonwealth"
    t[31] = "Commonwealth"
    t[32] = "Commonwealth"
    t[33] = "Commonwealth"
    t[34] = "Commonwealth"
    t[35] = "Commonwealth"
    t[36] = "Commonwealth"
    t[37] = "Commonwealth"
    t[38] = "Commonwealth"
    t[39] = "Commonwealth"
    t[40] = "Commonwealth"
    t[41] = "Commonwealth"
    t[42] = "Commonwealth"
    t[43] = "Commonwealth"
    t[44] = "Commonwealth"
    t[45] = "Commonwealth"
    t[46] = "Commonwealth"
    t[47] = "Commonwealth"
    t[48] = "Commonwealth"
    t[49] = "Commonwealth"
    t[50] = "Commonwealth"
    t[51] = "Commonwealth"
    t[52] = "Commonwealth"
    t[53] = "Commonwealth"
    t[54] = "Commonwealth"
    t[55] = "Commonwealth"
    t[56] = "Commonwealth"
    t[57] = "Commonwealth"
    t[58] = "Commonwealth"
    t[59] = "Commonwealth"
    t[60] = "Commonwealth"
    t[61] = "Commonwealth"
    t[62] = "Commonwealth"
    t[63] = "Commonwealth"
    t[64] = "Commonwealth"
    t[65] = "Commonwealth"
    t[66] = "Commonwealth"
    t[67] = "Commonwealth"
    t[68] = "Commonwealth"
    t[69] = "Commonwealth"
    t[70] = "Commonwealth"
    t[71] = "Commonwealth"
    t[72] = "Commonwealth"
    t[73] = "Commonwealth"
    t[74] = "Commonwealth"
    t[75] = "The Island"
    t[76] = "The Island"
    t[77] = "The Island"
    t[78] = "The Island"
    t[79] = "The Island"
    t[80] = "The Island"
    t[81] = "Nuka-World"
    t[82] = "Nuka-World"
    t[83] = "Nuka-World"
    t[84] = "Nuka-World"
    t[85] = "Nuka-Town Market"
    t[86] = "Nuka-World"
    t[87] = "Nuka-World"
    t[88] = "Nuka-World"
    t[89] = "Nuka-World"
    t[90] = "Nuka-World"
    t[91] = "Nuka-World"
    return t
EndFunction

; World X and Y of each marker, same order, read from the masters at
; generation time. GetPositionX() on the reference needed it loaded, and a
; map marker across the map never is - so NearestMarkerName found nothing
; and every travel report named the origin.
Float[] Function MajorMarkerXTable()
    Float[] t = new Float[92]
    t[0] = -80768.2
    t[1] = -69379.0
    t[2] = -60286.0
    t[3] = -76640.0
    t[4] = -39208.8
    t[5] = -22154.8
    t[6] = -86685.5
    t[7] = -33029.7
    t[8] = -34808.2
    t[9] = -50291.5
    t[10] = -28908.5
    t[11] = -1080.9
    t[12] = 20826.1
    t[13] = 18232.3
    t[14] = -7896.4
    t[15] = 6617.5
    t[16] = -47985.4
    t[17] = -46180.3
    t[18] = -20574.6
    t[19] = 48073.9
    t[20] = 48321.9
    t[21] = 9968.9
    t[22] = 27461.7
    t[23] = 57336.4
    t[24] = 74770.7
    t[25] = 52512.5
    t[26] = 55168.0
    t[27] = 38674.2
    t[28] = 64214.7
    t[29] = 89557.9
    t[30] = 91189.4
    t[31] = 69518.9
    t[32] = 93443.7
    t[33] = -10606.7
    t[34] = -31166.3
    t[35] = -36033.7
    t[36] = 5154.4
    t[37] = -89272.0
    t[38] = -37803.2
    t[39] = -87978.5
    t[40] = 18353.6
    t[41] = 26407.4
    t[42] = 3739.3
    t[43] = 18693.8
    t[44] = 54805.5
    t[45] = -111604.3
    t[46] = 23112.8
    t[47] = 14824.6
    t[48] = 54454.3
    t[49] = -57011.8
    t[50] = -61250.7
    t[51] = -86800.0
    t[52] = -99710.9
    t[53] = 38379.5
    t[54] = 76976.0
    t[55] = -69224.6
    t[56] = 12705.6
    t[57] = 26155.5
    t[58] = -11694.4
    t[59] = -69326.5
    t[60] = 29036.9
    t[61] = 7149.0
    t[62] = 11072.0
    t[63] = 39114.2
    t[64] = 57612.6
    t[65] = 7100.9
    t[66] = 23471.9
    t[67] = -14182.4
    t[68] = 12480.8
    t[69] = -56092.3
    t[70] = -24233.2
    t[71] = -42142.9
    t[72] = -76395.4
    t[73] = -6048.0
    t[74] = 93942.1
    t[75] = 38868.4
    t[76] = 54576.4
    t[77] = 24294.8
    t[78] = -21159.8
    t[79] = -1128.2
    t[80] = 31357.1
    t[81] = 596.2
    t[82] = 22262.2
    t[83] = 29042.5
    t[84] = 610.2
    t[85] = 478.0
    t[86] = -1899.5
    t[87] = -14666.2
    t[88] = -15265.0
    t[89] = 11600.0
    t[90] = 28955.8
    t[91] = -57250.2
    return t
EndFunction

Float[] Function MajorMarkerYTable()
    Float[] t = new Float[92]
    t[0] = 88174.8
    t[1] = 80148.0
    t[2] = 72977.8
    t[3] = 67872.0
    t[4] = 57600.9
    t[5] = 89056.1
    t[6] = 38379.4
    t[7] = 41006.2
    t[8] = 32128.5
    t[9] = 55078.9
    t[10] = 10171.9
    t[11] = -2097.6
    t[12] = -11904.7
    t[13] = 14378.2
    t[14] = 47115.7
    t[15] = 46030.3
    t[16] = 18472.8
    t[17] = -4997.8
    t[18] = -17968.4
    t[19] = -3332.0
    t[20] = -46600.1
    t[21] = -63015.9
    t[22] = -85580.0
    t[23] = -74971.3
    t[24] = -59106.6
    t[25] = 70576.6
    t[26] = 47680.0
    t[27] = 31457.0
    t[28] = 3311.3
    t[29] = 59967.4
    t[30] = 37248.3
    t[31] = 89355.3
    t[32] = 80551.9
    t[33] = 100158.2
    t[34] = -62889.0
    t[35] = -91751.7
    t[36] = -95173.8
    t[37] = 91369.3
    t[38] = -23720.9
    t[39] = -5674.8
    t[40] = 2118.9
    t[41] = -5545.8
    t[42] = -24263.6
    t[43] = -7164.1
    t[44] = -9271.7
    t[45] = 20804.9
    t[46] = 54460.9
    t[47] = 58814.3
    t[48] = 59023.1
    t[49] = 70392.1
    t[50] = -1831.1
    t[51] = -47056.0
    t[52] = -116049.8
    t[53] = -71075.1
    t[54] = -17488.0
    t[55] = -34810.9
    t[56] = -17196.1
    t[57] = -42843.3
    t[58] = 67820.0
    t[59] = 44242.7
    t[60] = 1093.0
    t[61] = -19572.8
    t[62] = 59584.0
    t[63] = 39581.5
    t[64] = 29377.8
    t[65] = -75153.4
    t[66] = -57168.0
    t[67] = -78684.0
    t[68] = -9530.2
    t[69] = -78515.8
    t[70] = 46668.5
    t[71] = 4746.1
    t[72] = -294.5
    t[73] = 22912.0
    t[74] = 102910.2
    t[75] = 5734.2
    t[76] = 42429.7
    t[77] = 45805.0
    t[78] = 4785.0
    t[79] = -8282.2
    t[80] = 36893.0
    t[81] = -21443.8
    t[82] = 32637.0
    t[83] = 46955.3
    t[84] = -4877.2
    t[85] = -18702.2
    t[86] = 37960.1
    t[87] = 18836.5
    t[88] = -2598.1
    t[89] = 10585.3
    t[90] = 14969.5
    t[91] = 6310.8
    return t
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       Add-on packs          ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
; A pack's plugin registers here: this quest keeps its variables for the whole game, while the conversation quest's
; are wiped at every conversation start. Mantella names no pack. A pack registers again at each game load (a reset
; from the menu wipes this list too); registering twice keeps one. A pack removed from the game is called no more:
; its quest no longer loads, and a None entry is skipped.
;   RegisterAddon(quest, script)      the pack's script hears, by name, without Mantella waiting on it:
;                                       OnMantellaAction(Actor speaker, string line, string action) - an action
;                                         Mantella's own scripts do not handle
;                                       OnMantellaConversationEnd() - a conversation is ending
;                                       OnMantellaPoll() - each poll of a running conversation
;                                       OnMantellaIngameEvent(string text) - an in-game event it watches
;   RegisterRepeatableEvent(marker)   an event holding the marker counts again when it comes again (unless it is
;                                     the last one waiting already)
;   WatchIngameEvents(marker)         events holding the marker are passed to OnMantellaIngameEvent
;   RegisterStartReport(key, plugin)  each conversation start tells the server the key = whether the plugin is loaded
;   RegisterIgnoredHitSource(name)    a hit on the player from a spell or weapon of that name is not told (a mod's own
;                                     effect, no attack)
Quest[] _addonQuests
string[] _addonScripts
string[] _repeatablePrefixes
string[] _watchedPrefixes
string[] _reportKeys
string[] _reportPlugins
string[] _ignoredHitSources

Function RegisterAddon(Quest addonQuest, string addonScript)
    if !addonQuest || addonScript == ""
        return
    endif
    if !_addonQuests
        _addonQuests = new Quest[0]
        _addonScripts = new string[0]
    endif
    if _addonQuests.Find(addonQuest) >= 0
        return
    endif
    _addonQuests.Add(addonQuest)
    _addonScripts.Add(addonScript)
    Debug.Trace("[Mantella][Addon] registered: " + addonScript)
EndFunction

Function RegisterRepeatableEvent(string prefix)
    if !_repeatablePrefixes
        _repeatablePrefixes = new string[0]
    endif
    if prefix != "" && _repeatablePrefixes.Find(prefix) < 0
        _repeatablePrefixes.Add(prefix)
    endif
EndFunction

Function WatchIngameEvents(string prefix)
    if !_watchedPrefixes
        _watchedPrefixes = new string[0]
    endif
    if prefix != "" && _watchedPrefixes.Find(prefix) < 0
        _watchedPrefixes.Add(prefix)
    endif
EndFunction

Function RegisterIgnoredHitSource(string source)
    if !_ignoredHitSources
        _ignoredHitSources = new string[0]
    endif
    if source != "" && _ignoredHitSources.Find(source) < 0
        _ignoredHitSources.Add(source)
    endif
EndFunction

bool Function IsIgnoredHitSource(string source)
    return source != "" && _ignoredHitSources && _ignoredHitSources.Find(source) >= 0
EndFunction

Function RegisterStartReport(string reportKey, string pluginName)
    if !_reportKeys
        _reportKeys = new string[0]
        _reportPlugins = new string[0]
    endif
    if reportKey == "" || _reportKeys.Find(reportKey) >= 0
        return
    endif
    _reportKeys.Add(reportKey)
    _reportPlugins.Add(pluginName)
EndFunction

bool Function HoldsAny(string text, string[] markers)
    int i = 0
    while markers && i < markers.Length
        if SUP_F4SEVR.StringContains(text, markers[i])
            return true
        endif
        i += 1
    endwhile
    return false
EndFunction

bool Function IsRepeatableEvent(string text)
    return HoldsAny(text, _repeatablePrefixes)
EndFunction

Function TellAddons(string functionName, Var[] args)
    int i = 0
    while _addonQuests && i < _addonQuests.Length
        Quest q = _addonQuests[i]
        if q
            ScriptObject addon = q.CastAs(_addonScripts[i])
            if addon
                addon.CallFunctionNoWait(functionName, args)
            endif
        endif
        i += 1
    endwhile
EndFunction

Function TellAddonsAction(Actor speaker, string lineToSpeak, string actionIdentifier)
    Var[] args = new Var[3]
    args[0] = speaker
    args[1] = lineToSpeak
    args[2] = actionIdentifier
    TellAddons("OnMantellaAction", args)
EndFunction

Function TellAddonsEvent(string text)
    if HoldsAny(text, _watchedPrefixes)
        Var[] args = new Var[1]
        args[0] = text
        TellAddons("OnMantellaIngameEvent", args)
    endif
EndFunction

Function AddStartReports(int handle)
    int i = 0
    while _reportKeys && i < _reportKeys.Length
        F4SE_HTTP.setBool(handle, _reportKeys[i], Game.IsPluginInstalled(_reportPlugins[i]))
        i += 1
    endwhile
EndFunction
