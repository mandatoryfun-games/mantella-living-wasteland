Scriptname MantellaListenerScript extends ReferenceAlias
; ---------------------------------------------
; KGTemplates:GivePlayerItemsOnModStart.psc - by kinggath
; ---------------------------------------------
; Reusage Rights ------------------------------
; You are free to use this script or portions of it in your own mods, provided you give me credit in your description and maintain this section of comments in any released source code (which includes the IMPORTED SCRIPT CREDIT section to give credit to anyone in the associated Import scripts below).
; 
; Warning !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
; Do not directly recompile this script for redistribution without first renaming it to avoid compatibility issues with the mod this came from.
; 
; IMPORTED SCRIPT CREDITS
; N/A
; ---------------------------------------------

Import F4SE
Import F4SE_HTTP
Spell property MantellaSpell auto
Actor property PlayerRef auto
Weapon property MantellaGun auto
Holotape property MantellaSettingsHolotape auto
Quest Property MantellaActorList  Auto  
ReferenceAlias Property PotentialActor1  Auto  
ReferenceAlias Property PotentialActor2  Auto
MantellaRepository property repository auto
MantellaConversation property conversation auto
Keyword Property AmmoKeyword Auto Const
GlobalVariable property MantellaRadiantEnabled auto
GlobalVariable property MantellaRadiantDistance auto
; (v172) How close two people stand to be talking to each other: about 5 m. It was 1000 units (13 m) for the pair
; and for each extra measured from the first of the pair only, so a radiant chat spread over 28 m - a settler
; across the square was in it, and joined the player's conversation when the player spoke up.
float RADIANT_TALK_UNITS = 400.0 const
GlobalVariable property MantellaRadiantFrequency auto
int RadiantFrequencyTimerID=1
int CleanupconversationTimer=2
int DictionaryCleanTimer=3
; (v86) incoming radio calls: ask the server now and then whether anyone is calling
int IncomingCheckTimerID=4
int IncomingPollTimerID=5
float IncomingCheckSeconds = 180.0    ; about one game hour at the default timescale
int _incomingPollsLeft = 0
; (v154) the load check: does the server hold memories dated after the save just loaded?
int LoadCheckPollTimerID=6
; (v187) open mic: while no conversation runs, ask the MantellaGazeVR plugin four times a second whether the server
; ordered one (the player spoke to someone, no grip). One call into the plugin a tick; nothing without the plugin.
int OpenMicTimerID=7
float OPEN_MIC_SECONDS = 0.1 const       ; (v192) was 0.25: up to a quarter second lost on every start by voice
; (v191) one tick's work at a time: with the conversation script locked, every tick waited on it and the next was
; set already - a stuck event four times a second until the game ran out of stack memory. A mark left behind by
; a fault is ignored after this long.
bool _openMicBusy = false
int _cleanupSerial = 0
float _openMicBusySince = 0.0
float OPEN_MIC_STUCK_SECONDS = 30.0 const
int _loadPollsLeft = 0
; (v204) the player just left the vault and the server has not been told yet (the next incoming-call check says it)
bool _prologueToTell = false

Float meterUnits = 78.74
Worldspace PrewarWorldspace
bool itemsGiven
; (v158) the Radio Handset is handed over once per save, on its own flag: saves that got the items above
; before the handset existed get it too
bool radioHandsetGiven
Quest Property MantellaNPCCollectionQuest Auto 
RefCollectionAlias Property MantellaNPCCollection  Auto
Faction Property MantellaFunctionTargetFaction Auto
Message property MantellaTutorialMessage auto

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Initialization events and functions  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Event OnInit ()
	PrewarWorldspace = Game.GetFormFromFile(0x000A7FF4, "Fallout4.esm") as Worldspace
    LoadMantellaEvents()
	TryToGiveItems()
    ; (v193) here too: started only when a save is loaded, the watch never ran in the first session of a new
    ; game or with the mod just added
    StartOpenMicWatch()
    
EndEvent

Event OnPlayerTeleport()
    if !itemsGiven
	    TryToGiveItems()
    endif
    TryToGiveRadioHandset()
    If !(conversation.IsRunning())
        Actor[] ActorsInCell = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
        repository.DispelAllMantellaMagicEffectsFromActors(ActorsInCell)
        repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionTargetFaction)
    endif
EndEvent

Function TryToGiveItems()
	Worldspace PlayerWorldspace = Game.GetPlayer().GetWorldspace()
	if(PlayerWorldspace == PrewarWorldspace || PlayerWorldspace == None)
		;RegisterForPlayerTeleport() ;not nessary to interact with this anymore as it's handled in LoadMantellaEvents()
	else
		;UnregisterForPlayerTeleport()  ;not nessary to interact with this anymore as it's handled in LoadMantellaEvents()
        ; no tutorial: it told a VR player to grip people and set keys, out of date with the open mic. Every
        ; tutorial box is off, as the answer "No" left them (the holotape can still turn them on)
        repository.TriggerTutorialVariables(false)
        repository.allowCrosshairTracking = true
        ; no Mantella Gun: conversations start by speaking to someone
        PlayerRef.AddItem(MantellaSettingsHolotape, 1, false)
        If !(PlayerRef.HasPerk(repository.ActivatePerk))
            PlayerRef.AddPerk(repository.ActivatePerk, False)
        Endif
        itemsGiven=true
        StartTimer(MantellaRadiantFrequency.getValue(),RadiantFrequencyTimerID)
        ; (v204) out of the vault: the open mic starts now, and the server hears it with an incoming-call check
        ; in a few seconds (retried while a menu or a conversation holds it off)
        repository.prologueOver = true
        StartOpenMicWatch()
        _prologueToTell = true
        StartTimer(3.0, IncomingCheckTimerID)
	endif
EndFunction

; (v158) The Radio Handset (MantellaRadio.esp): given once per save, at the same point as the items above -
; the first time the player is out in the world after the pre-war intro (out of the vault on a new game).
; Before this it only came from the console. A player who already has one (console, crafted) gets nothing
; more; one who sells or loses it can make another at a chemistry station (MantellaRadio.esp v2).
Function TryToGiveRadioHandset()
    if radioHandsetGiven
        return
    endif
    ; claimed before any call out of this script: such a call lets the teleport, load and timer events in,
    ; and two of them seeing the flag still false gave two handsets
    radioHandsetGiven = true
    ; without the plugin, nothing to give - and no lookup, which logs an error each time
    if !Game.IsPluginInstalled("MantellaRadio.esp")
        radioHandsetGiven = false
        return
    endif
    Worldspace PlayerWorldspace = PlayerRef.GetWorldspace()
    if PlayerWorldspace == PrewarWorldspace || PlayerWorldspace == None
        radioHandsetGiven = false
        return
    endif
    Form handset = Game.GetFormFromFile(0x800, "MantellaRadio.esp")
    if !handset
        radioHandsetGiven = false
        return
    endif
    if PlayerRef.GetItemCount(handset) < 1
        PlayerRef.AddItem(handset, 1, false)
        Debug.Notification("Use the Radio Handset (Aid) to call your companions, settlers and pilot")
    endif
EndFunction



;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Message and tutorial resolution  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

function showAndResolveTutorialMessage()
    int aButton=MantellaTutorialMessage.show()
    if aButton==1 ;player chose no
        repository.TriggerTutorialVariables(false)
        Debug.MessageBox("You can reactivate the tutorial at any time by using the holotape in main settings.")
    elseif aButton==0 ;player chose yes
        repository.TriggerTutorialVariables(true)
        
    endif 
Endfunction




;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Events and functions at player load  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function StartOpenMicWatch()
    CancelTimer(OpenMicTimerID)
    ; (v204) not in the pre-war prologue or the vault: started when the items are given (TryToGiveItems)
    if !itemsGiven
        Debug.Trace("[Mantella][OpenMic] held until the player is out of the vault")
        return
    endif
    if MantellaGazeVR.GetVersion() >= 12
        Debug.Trace("[Mantella][OpenMic] the plugin is here: watching for the server's orders")
        StartTimer(OPEN_MIC_SECONDS, OpenMicTimerID)
    else
        Debug.Trace("[Mantella][OpenMic] no MantellaGazeVR plugin (or an older one): speaking to someone starts nothing")
    endif
EndFunction

Event OnPlayerLoadGame()
    repository.WatchWorkshopEvents()        ; (v174) the event-cleared caches start empty at a load
    repository.ForgetAllStock()             ; (v179) traders' stock lists too
    LoadMantellaEvents()
    conversation.OnLoadGame()
    TryToGiveRadioHandset()
    StartOpenMicWatch()
EndEvent

Function LoadMantellaEvents()
    conversation.SetGameRefs()
    repository.reloadKeys()
    registerForPlayerEvents()
    ; not carried over from the session the save was made in: said again if still true, and no chat
    ; held off for a server that is answering now
    repository.serverSilent = false
    repository.ForgetCrouch()               ; (v205) a crouch saved open was timed by the last launch's clock
    ;Will clean up all all conversation loops if they're still occuring
    ; repository.endFlagMantellaConversationOne = True    
    StartTimer(3000,DictionaryCleanTimer)
    ; (v86) the first check one interval after a load: a fresh load is never met by a ring
    StartTimer(IncomingCheckSeconds, IncomingCheckTimerID)
    ; (v204) said with the check below: before the items are given (the pre-war prologue, the vault) the
    ; server's open mic starts nothing
    repository.prologueOver = itemsGiven
    ; (v154) a save loaded from before the server's last known moment: the server counts the memories dated
    ; after it and the player chooses whether they go (MantellaWorld.esp's two-button message)
    conversation.SendLoadCheck()
    _loadPollsLeft = 40
    StartTimer(0.5, LoadCheckPollTimerID)
    ; (v97) and no ring saved with the game survives it: real time restarts near 0 at launch,
    ; so a ring stamped 3 h into the last session "rang" for 3 h more and blocked every check
    repository.SetIncomingCall(None, "", 0.0)
    ; (v88) a mood left from a conversation the save interrupted: own faces back (everyone
    ; in the list who is alive; the list is emptied)
    repository.ResetFaces()
    If (conversation.IsRunning())
        Actor[] ActorsInCell = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
        repository.DispelAllMantellaMagicEffectsFromActors(ActorsInCell)
        repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionTargetFaction)
        conversation.conversationIsEnding=false  ;just here as a safety to prevent locking out the player out of initiating conversations
        conversation.EndConversation();Should there still be a running conversation after a load, end it
        _cleanupSerial = repository.convSerial      ; (v193) the reset below is for THIS conversation only
        StartTimer(5,CleanupconversationTimer) ;Start a timmer to make second hard reset if conversation is still running after
    EndIf
        Worldspace PlayerWorldspace = PlayerRef.GetWorldspace()
    if(PlayerWorldspace != PrewarWorldspace && PlayerWorldspace != None)
        StartTimer(MantellaRadiantFrequency.getValue(),RadiantFrequencyTimerID)
    endif
    CheckGameVersionForMantella()
Endfunction

Function CheckGameVersionForMantella()
    string MantellaVersion="Mantella.esp 0.13.0"
    if  !IsF4SEProperlyInstalled() 
        debug.messagebox("F4SE not properly installed, Mantella will not work correctly")
    endif
    repository.currentFO4version = Debug.GetVersionNumber()
    Debug.Notification("Version " + repository.currentFO4version)
    repository.isFO4VR = false
    if repository.currentFO4version == "1.10.984.0"
        debug.notification("Currently running "+ MantellaVersion + " NG")
    elseif repository.currentFO4version == "1.10.163.0"
        debug.notification("Currently running "+ MantellaVersion)
    elseif repository.currentFO4version == "1.2.72.0"
        repository.isFO4VR = true
        debug.notification("Currently running "+ MantellaVersion+" VR")
        repository.microphoneEnabled = repository.isFO4VR
    else
        debug.messagebox("The current FO4 version doesn't support Mantella.")
    endif
Endfunction

bool Function IsF4SEProperlyInstalled() 
    int major = F4SE.GetVersion()
    int minor = F4SE.GetVersionMinor()
    int beta = F4SE.GetVersionBeta()
    int release = F4SE.GetVersionRelease()

    return (major != 0 || minor != 0 || beta != 0 || release != 0)
EndFunction

Function registerForPlayerEvents()
        ;resets AddInventoryEventFilter, necessary for OnItemAdded & OnItemRemoved to work properl
        RemoveAllInventoryEventFilters()
        AddInventoryEventFilter(none) 
        ;Register for player sleep events
        RegisterForPlayerSleep()
        ;resets RegisterForHitEvent & RegisterForRadiationDamageEvent at load, necessary for Onhit to work properly
        UnregisterForAllHitEvents()
        RegisterForHitEvent(PlayerRef)
        UnregisterForAllRadiationDamageEvents()
        RegisterForRadiationDamageEvent(PlayerRef)
        RegisterForPlayerTeleport()
        ; (v151) how this VR build reports the player's crouch, measured: the alias event and the behaviour
        ; graph's sneak events, each logged with what IsSneaking() says at that moment. The player state
        ; line never said "sneaking" while the player crouched and talked, so IsSneaking() was false then.
        ListenForCrouch()
        WatchPlayerDoings()
Endfunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   (v178) What the player does  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
; Reported as facts in a fixed shape ("mantella_fact|<kind>|..."); the server words them (src/game_facts.py).
; Measured first (scripts v176): in a trade the goods and caps all move at Accept, through one or more of the
; vendor's lockers; the stat names below are the game's own; "workbench used" never fires in VR but each fitted
; mod does; a body the game gave a special item carries SpawnedLegendaryItem > 0.
; A fact while a conversation runs goes to it; otherwise the next conversation the player starts may hear of it
; (MantellaRepository.TakeEarlierFor).
bool _barterOpen = false
Actor _tradeWith
string[] _boughtNames
int[] _boughtCounts
string[] _soldNames
int[] _soldCounts
int _capsPaid
int _capsGot
float _waitFrom = -1.0
Keyword _bobbleKw
Keyword _magazineKw
ActorValue _legendaryGivenAV

string[] Function WatchedStats()
    string[] s = new string[0]
    s.Add("Locks Picked")
    s.Add("Computers Hacked")
    s.Add("Pockets Picked")
    s.Add("Items Stolen")
    s.Add("Locations Discovered")
    s.Add("Dungeons Cleared")
    Return s
EndFunction

Function WatchPlayerDoings()
    _bobbleKw = Game.GetFormFromFile(0x135E6C, "Fallout4.esm") as Keyword                ; BobbleheadKeyword
    _magazineKw = Game.GetFormFromFile(0x1D4A70, "Fallout4.esm") as Keyword              ; PerkMagKeyword
    _legendaryGivenAV = Game.GetFormFromFile(0x1CD0AA, "Fallout4.esm") as ActorValue     ; SpawnedLegendaryItem
    _barterOpen = false
    UnregisterForMenuOpenCloseEvent("BarterMenu")
    RegisterForMenuOpenCloseEvent("BarterMenu")
    RegisterForPlayerWait()
    UnregisterForAllTrackedStatsEvents()
    string[] stats = WatchedStats()
    int i = 0
    While i < stats.Length
        RegisterForTrackedStatsEvent(stats[i], Game.QueryStat(stats[i]) + 1)
        i += 1
    EndWhile
EndFunction

; to the running conversation, or kept for the next one (with whom it was, for a trade)
Function TellFact(string fact, Actor about)
    if conversation.IsRunning()
        conversation.AddIngameEvent(fact)
    else
        repository.RememberEarlier(fact, about)
    endif
EndFunction

; no separator of the fact's shape inside a name
string Function FactField(string s)
    s = SUP_F4SEVR.StringReplace(s, "|", "/", 0)
    s = SUP_F4SEVR.StringReplace(s, ";", ",", 0)
    return SUP_F4SEVR.StringReplace(s, "~", "-", 0)
EndFunction

Function AddTraded(string[] names, int[] counts, Form item, int count)
    string name = FactField(item.GetName())
    if name == ""
        return
    endif
    int at = names.Find(name)
    if at >= 0
        counts[at] = counts[at] + count
    elseif names.Length < 64
        names.Add(name)
        counts.Add(count)
    endif
EndFunction

string Function TradedList(string[] names, int[] counts)
    string out = ""
    int i = 0
    while i < names.Length
        if i > 0
            out += ";"
        endif
        out += names[i] + "~" + counts[i]
        i += 1
    endwhile
    return out
EndFunction

Event OnMenuOpenCloseEvent(string asMenuName, bool abOpening)
    if asMenuName != "BarterMenu"
        return
    endif
    if abOpening
        _tradeWith = PlayerRef.GetDialogueTarget()
        _boughtNames = new string[0]
        _boughtCounts = new int[0]
        _soldNames = new string[0]
        _soldCounts = new int[0]
        _capsPaid = 0
        _capsGot = 0
        _barterOpen = true
        return
    endif
    _barterOpen = false
    repository.ForgetStock(_tradeWith)          ; (v179) their stock changed: built again when next needed
    if !_tradeWith || (_boughtNames.Length == 0 && _soldNames.Length == 0)
        return
    endif
    TellFact("mantella_fact|trade|" + FactField(_tradeWith.GetDisplayName()) + "|" + TradedList(_boughtNames, _boughtCounts) + "|" + TradedList(_soldNames, _soldCounts) + "|" + _capsPaid + "|" + _capsGot, _tradeWith)
EndEvent

Event OnPlayerModArmorWeapon(Form akBaseObject, ObjectMod akModBaseObject)
    if akBaseObject && akModBaseObject && akBaseObject.GetName() != "" && akModBaseObject.GetName() != ""
        TellFact("mantella_fact|modded|" + FactField(akBaseObject.GetName()) + "|" + FactField(akModBaseObject.GetName()), None)
    endif
EndEvent

Event OnPlayerWaitStart(float afWaitStartTime, float afDesiredWaitEndTime)
    _waitFrom = Utility.GetCurrentGameTime()
EndEvent

Event OnPlayerWaitStop(bool abInterrupted)
    if _waitFrom < 0.0
        return
    endif
    int hours = Math.Floor((Utility.GetCurrentGameTime() - _waitFrom) * 24.0 + 0.5)
    _waitFrom = -1.0
    if hours >= 1
        TellFact("mantella_fact|waited|" + hours, None)
    endif
EndEvent

Event OnPlayerFallLongDistance(float afDamage)
    float most = PlayerRef.GetBaseValue(Game.GetHealthAV())
    if most > 0.0
        TellFact("mantella_fact|fall|" + ((afDamage * 100.0 / most) as int), None)
    endif
EndEvent

Event OnTrackedStatsEvent(string arStatName, int aiStatValue)
    RegisterForTrackedStatsEvent(arStatName, aiStatValue + 1)
    string place = ""
    Location here = PlayerRef.GetCurrentLocation()
    if here
        place = FactField(here.GetName())
    endif
    TellFact("mantella_fact|stat|" + arStatName + "|" + aiStatValue + "|" + place, None)
EndEvent

; a bobblehead, a magazine, or the special weapon or armour off a body the game gave one to; the rest of the
; loot stays unremarked (loot events derail a conversation)
Function NoteFind(Form item, ObjectReference source)
    if !item
        return
    endif
    if _bobbleKw && item.HasKeyword(_bobbleKw)
        TellFact("mantella_fact|find|bobblehead|" + FactField(item.GetName()) + "|", None)
    elseif _magazineKw && item.HasKeyword(_magazineKw)
        TellFact("mantella_fact|find|magazine|" + FactField(item.GetName()) + "|", None)
    elseif _legendaryGivenAV && ((item as Weapon) || (item as Armor))
        Actor body = source as Actor
        if body && body.IsDead() && body.GetValue(_legendaryGivenAV) > 0
            TellFact("mantella_fact|find|special|" + FactField(item.GetName()) + "|" + FactField(body.GetDisplayName()), None)
        endif
    endif
EndFunction

Function ListenForCrouch()
    UnregisterForAnimationEvent(PlayerRef, "sneakStateEnter")
    UnregisterForAnimationEvent(PlayerRef, "sneakStateExit")
    RegisterForAnimationEvent(PlayerRef, "sneakStateEnter")
    RegisterForAnimationEvent(PlayerRef, "sneakStateExit")
EndFunction

Event OnEnterSneaking()
    Debug.Trace("[Mantella][Sneak] alias OnEnterSneaking: IsSneaking=" + PlayerRef.IsSneaking())
    CrouchStarts()
    ; (v205) asked for again with each crouch: power armour replaces the player's animations, and the event that
    ; reports the end was not heard from then on. This event comes either way.
    ListenForCrouch()
EndEvent

; (v169) each crouch is timed: only one that lasted is sneaking (MantellaRepository.constructPlayerState).
; The alias event and the animation event both report the start; the first one opens the crouch.
Function CrouchStarts()
    float now = Utility.GetCurrentRealTime()
    ; (v205) open since before this start: the last one's end was never reported. The two events that report one
    ; start come within a second.
    if !repository.playerCrouchOpen || now - repository.playerSneakSeenAt > 1.0 || now < repository.playerSneakSeenAt
        repository.playerSneakStartedAt = now
        repository.playerCrouchOpen = true
    endif
    repository.playerSneakSeenAt = now
EndFunction

Function CrouchEnds()
    float now = Utility.GetCurrentRealTime()
    if repository.playerCrouchOpen
        repository.playerLastCrouchSeconds = now - repository.playerSneakStartedAt
        repository.playerCrouchOpen = false
        Debug.Trace("[Mantella][Sneak] crouch lasted " + repository.playerLastCrouchSeconds + " s")
    endif
    repository.playerSneakSeenAt = now
EndFunction

Event OnAnimationEvent(ObjectReference akSource, string asEventName)
    Debug.Trace("[Mantella][Sneak] animation " + asEventName + ": IsSneaking=" + PlayerRef.IsSneaking())
    ; (v152) the crouch's start and end both count as "seen crouched now": the hold runs from the end
    if asEventName == "sneakStateEnter"
        CrouchStarts()
    elseif asEventName == "sneakStateExit"
        CrouchEnds()
    endif
EndEvent

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Timer management  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Event Ontimer( int TimerID)
    if TimerID == OpenMicTimerID
        ; set again first: a fault below must not stop the watch
        StartTimer(OPEN_MIC_SECONDS, OpenMicTimerID)
        ; (v193) not negative: real time starts at zero with each launch, and a mark saved in a longer session
        ; read as set a moment ago
        float busyFor = Utility.GetCurrentRealTime() - _openMicBusySince
        if _openMicBusy && busyFor >= 0.0 && busyFor < OPEN_MIC_STUCK_SECONDS
            return
        endif
        _openMicBusy = true
        _openMicBusySince = Utility.GetCurrentRealTime()
        if !conversation.IsRunning()
            int who = MantellaGazeVR.TakeOpenMicTarget()
            if who != 0
                repository.OpenMicStart(Game.GetForm(who) as Actor)
            endif
        endif
        _openMicBusy = false
        return
    endif
    if TimerID==RadiantFrequencyTimerID
        ; Rescheduled FIRST, before any of the work below. Papyrus aborts the
        ; whole event on a runtime error, so while this sat at the end of the
        ; branch any fault in the body - a torn-down conversation across the
        ; Utility.Wait yield, a missing form, an actor unloaded mid-scan - took
        ; the reschedule with it and radiant dialogue stopped for the rest of
        ; the save, with nothing in the log to say why. Only reloading restarted
        ; it. The timer must outlive whatever the body does.
        StartTimer(MantellaRadiantFrequency.getValue(),RadiantFrequencyTimerID)
        ; Diagnostic: radiant stopped firing and there is no way to tell from
        ; outside whether the timer is dead, radiant is switched off, or the pair
        ; selection is rejecting everyone. Report the state at every tick.
        Debug.Trace("[Mantella][RAD] tick enabled=" + MantellaRadiantEnabled.GetValue() + \
            " convRunning=" + conversation.IsRunning() + \
            " freq=" + MantellaRadiantFrequency.GetValue())
        if MantellaRadiantEnabled.GetValue()==1.000
            ; (v129) not while a call rings: a radiant chat started just before a call rang would
            ; hold the line when the player picked up
            ; nor while the game has the player in its own dialogue: the talk would run under a chat
            ; nor while the server is not answering: the chat would only time out
            if !conversation.IsRunning() && !repository.IncomingCallRinging() && !repository.serverSilent && !conversation.PlayerHeldByTheGame()
                ; The pair used to come from two singleton ReferenceAliases on
                ; MantellaActorList. They do not fill: PotentialActor2 practically
                ; never resolves and PotentialActor1 rarely does, so no pair was ever evaluated and radiant could not fire no
                ; matter who was standing nearby. A wait loop was tried first, on
                ; the theory that Quest.Start() was racing the alias fill; it ran
                ; its full 1.5s every single time, which rules timing out.
                ;
                ; Both aliases are flagged ClosestToPlayer and carry the same 27
                ; conditions, so they compete for one slot rather than yielding two
                ; different actors.
                ;
                ; Use the RefCollection scan instead. It is the same call the
                ; player's own conversation uses to find NPCs, and it is already
                ; trusted a few lines below to pick bystanders - a collection alias
                ; fills with every match instead of competing for a single slot.
                Actor[] radiantPool = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
                Actor Actor1 = None
                Actor Actor2 = None

                ; Humanoids only, tested per CANDIDATE. Tested after the pick,
                ; Dogmeat or a brahmin - routinely the nearest actor - won the
                ; selection and then failed the check, killing the whole tick.
                ; ActorTypeNPC keyword = 0x13794 in Fallout4.esm
                Keyword kActorTypeNPC = Game.GetFormFromFile(0x00013794, "Fallout4.esm") as Keyword

                ; Actor1: nearest live NPC to the player, matching what
                ; ClosestToPlayer was meant to give.
                float bestToPlayer = 1000000.0
                int poolIdx = 0
                while poolIdx < radiantPool.Length
                    Actor candA = radiantPool[poolIdx]
                    ; an NPC in a scene or talking to the player is waiting for a mission line, not free to chat
                    if candA && candA != playerRef && !candA.IsDead() && !candA.IsInCombat() && !conversation.HeldByTheGame(candA) && !IsBusySinger(candA) && candA.GetSleepState() < 2 && candA != repository.DrunkPassedOut && (kActorTypeNPC == None || candA.HasKeyword(kActorTypeNPC))
                        float dA = playerRef.GetDistance(candA)
                        if dA < bestToPlayer
                            bestToPlayer = dA
                            Actor1 = candA
                        endif
                    endif
                    poolIdx += 1
                endwhile

                ; Actor2: nearest other NPC on the same storey and close enough to
                ; plausibly already be talking to Actor1. Choosing a partner that
                ; satisfies the pair tests here means the checks below reject far
                ; less often than a blind pick would.
                if Actor1
                    float bestToActor1 = 1000000.0
                    poolIdx = 0
                    while poolIdx < radiantPool.Length
                        Actor candB = radiantPool[poolIdx]
                        if candB && candB != playerRef && candB != Actor1 && !candB.IsDead() && !candB.IsInCombat() && !conversation.HeldByTheGame(candB) && !IsBusySinger(candB) && candB.GetSleepState() < 2 && candB != repository.DrunkPassedOut && (kActorTypeNPC == None || candB.HasKeyword(kActorTypeNPC))
                            float dB = Actor1.GetDistance(candB)
                            float dzB = candB.GetPositionZ() - Actor1.GetPositionZ()
                            if dB < bestToActor1 && dB <= RADIANT_TALK_UNITS && dzB < 100.0 && dzB > -100.0
                                bestToActor1 = dB
                                Actor2 = candB
                            endif
                        endif
                        poolIdx += 1
                    endwhile
                endif
                Debug.Trace("[Mantella][RAD] candidates a1=" + Actor1 + " a2=" + Actor2 + \
                    " pool=" + radiantPool.Length)

                if (Actor1 && Actor2)
                    ; Candidates were already keyword-filtered above; this stays
                    ; as a belt-and-braces re-check.
                    if kActorTypeNPC == None || (Actor1.HasKeyword(kActorTypeNPC) && Actor2.HasKeyword(kActorTypeNPC))
                        float distanceToClosestActor = game.getplayer().GetDistance(Actor1)
                    float maxDistance = ConvertMeterToGameUnits(RadiantMeters())
                    if distanceToClosestActor <= maxDistance
                        float distanceBetweenActors = Actor1.GetDistance(Actor2)
                        ; Re-checked here rather than relying on the test at the
                        ; top of the timer: several calls happen in between, and
                        ; starting a radiant conversation on top of one the player
                        ; just began is what this whole guard exists to prevent.
                        ; Same reasoning for the pair: two NPCs a floor apart are not
                        ; having a conversation with each other either.
                        ; HasDetectionLOS was tried here and is unusable: it returned
                        ; false for two NPCs standing 155 units apart on level ground.
                        ; It reports whether the actor is actively DETECTING the target,
                        ; not whether geometry permits sight, and idle NPCs detect
                        ; nothing - so nothing ever passed and radiant stopped entirely.
                        ;
                        ; Vertical separation is the honest test for the actual problem,
                        ; which was a settler joining from another storey. Measured: same
                        ; floor gives dz of 0-1, one floor down gives 145. Simple geometry
                        ; that cannot silently fail.
                        float pairDz = Actor2.GetPositionZ() - Actor1.GetPositionZ()
                        ; NO line-of-sight test here, and not for want of trying.
                        ; Both natives are unusable in FO4VR:
                        ;   HasDetectionLOS - reports AI detection, not geometry
                        ;   HasDirectLOS    - returned false 8 times out of 8,
                        ;                     including two settlers 127 units
                        ;                     apart with dz=0 in the open
                        ; Gating on either kills radiant outright. Height only.
                        Debug.Trace("[Mantella][RAD] pair " + Actor1.GetDisplayName() + " -> " + \
                            Actor2.GetDisplayName() + " dist=" + (distanceBetweenActors as int) + \
                            " dz=" + (pairDz as int) + \
                            " playerDist=" + (distanceToClosestActor as int) + \
                            " max=" + (maxDistance as int))
                        ; (v191) the call is asked after again here: the search for a pair above takes seconds, and
                        ; a call that began to ring during it was answered as this chat started
                        if (distanceBetweenActors <= RADIANT_TALK_UNITS) && (pairDz < 100.0 && pairDz > -100.0) && !conversation.IsRunning() && !repository.IncomingCallRinging()
                            MantellaSpell.Cast(Actor2 as ObjectReference, Actor1 as ObjectReference)
                            ; After starting 2-NPC conversation, randomly add 0-3 nearby NPCs
                            Utility.Wait(0.5) ; let conversation initialize
                            ; Papyrus yields on that Wait, so by the time we get
                            ; here the running conversation may not be the radiant
                            ; one we just cast — the player can have started their
                            ; own in the meantime. IsRunning() alone cannot tell
                            ; them apart, and adding bystanders to the player's
                            ; conversation mid-start grew Participants underneath
                            ; StartConversation and destroyed it. Only extend a
                            ; conversation that is still the two NPCs we started,
                            ; with the player not in it.
                            if conversation.IsRunning() && !conversation.IsPlayerInConversation() && conversation.IsActorInConversation(Actor1) && conversation.IsActorInConversation(Actor2)
                                Actor[] nearby = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
                                ; Shuffle and pick up to 3 extras
                                int extras = Utility.RandomInt(0, 3)
                                int added = 0
                                int attempts = 0
                                while added < extras && attempts < nearby.Length
                                    int pick = Utility.RandomInt(0, nearby.Length - 1)
                                    Actor candidate = nearby[pick]
                                    if candidate && candidate != Actor1 && candidate != Actor2 && candidate != game.getplayer() && !conversation.HeldByTheGame(candidate) && !IsBusySinger(candidate) && candidate.HasKeyword(kActorTypeNPC)
                                        ; GetDistance is 3D, so one floor down is only a
                                        ; few metres and passed this test - a settler
                                        ; joined from another storey and spoke into a
                                        ; conversation she could not see or hear. Fix it
                                        ; at admission: if there is no line of sight to
                                        ; the pair, she is not part of this.
                                        ; Same reasoning as the pair above: no LOS test,
                                        ; because HasDetectionLOS reports detection rather
                                        ; than sight. A bystander on another storey is
                                        ; what actually went wrong, and height catches it.
                                        ; near either of the pair, not only the first
                                        float dist = Actor1.GetDistance(candidate)
                                        float dist2 = Actor2.GetDistance(candidate)
                                        if dist2 < dist
                                            dist = dist2
                                        endif
                                        float candDz = candidate.GetPositionZ() - Actor1.GetPositionZ()
                                        if dist <= RADIANT_TALK_UNITS && (candDz < 100.0 && candDz > -100.0)
                                            Actor[] toAdd = new Actor[1]
                                            toAdd[0] = candidate
                                            conversation.AddActorsToConversation(toAdd)
                                            added += 1
                                        endif
                                    endif
                                    attempts += 1
                                endwhile
                            endif
                        endIf
                    endIf
                    endIf
                endIf

                ; MantellaActorList is no longer started here - see the pair
                ; selection above - so there is nothing to stop.
            endIf
        endIf
    elseif TimerID==CleanupconversationTimer 
        ; (v193) only the conversation the timer was set for: a start by voice is quick enough to be running
        ; five seconds later, and was torn down a second in with the server never told
        if conversation.IsRunning() && repository.convSerial == _cleanupSerial ;attempts to make a hard reset of the conversation if it's still going on for some reason
            ;previous conversation detected, forcing conversation to end.
            debug.notification("Previous conversation detected on load : Cleaning up.")
            Conversation.CleanupConversation()
            conversation.conversationIsEnding = false
        endif
    elseif TimerID==IncomingCheckTimerID
        ; rescheduled first, like the radiant timer: a fault below must not stop the checks
        StartTimer(IncomingCheckSeconds, IncomingCheckTimerID)
        ; a save loaded indoors gets the handset once out in the world, without needing a door
        TryToGiveRadioHandset()
        if CanCheckIncoming()
            _prologueToTell = false
            conversation.SendIncomingCheck(FollowerNames())
            _incomingPollsLeft = 30
            StartTimer(0.3, IncomingPollTimerID)
        elseif _prologueToTell
            ; (v204) the server is still to hear that the player is out of the vault: soon, not in three minutes
            StartTimer(5.0, IncomingCheckTimerID)
        endif
    elseif TimerID==IncomingPollTimerID
        ; the server answers at once (no model call); a conversation that started meanwhile
        ; polls the same reply queue and hands an incoming reply back (OnHttpReplyReceived)
        if conversation.IsRunning()
            return
        endif
        int replyHandle = F4SE_HTTP.GetHandle()
        if replyHandle == -1
            _incomingPollsLeft -= 1
            if _incomingPollsLeft > 0
                StartTimer(0.3, IncomingPollTimerID)
            else
                Debug.Trace("[Mantella][Call] no answer to the incoming-call check")
                repository.NoteServerSilent()
            endif
        elseif replyHandle < 100000
            repository.NoteServerAnswered()
            if !conversation.HandleIncomingReply(replyHandle)
                ; (v154) the load check's answer is handed on; a stale reply left from an earlier conversation
                ; is skipped; either way this check's own answer is still awaited
                if !conversation.HandleLoadCheckReply(replyHandle)
                    Debug.Trace("[Mantella][Call] skipped a stale reply while checking for calls: " + F4SE_HTTP.getString(replyHandle, "mantella_reply_type", "?"))
                endif
                _incomingPollsLeft -= 1
                if _incomingPollsLeft > 0
                    StartTimer(0.3, IncomingPollTimerID)
                endif
            else
                if conversation.TakeRingSent()
                    ; a ring was asked for: its answer is read here too, not left for the next reader
                    _incomingPollsLeft = 30
                    StartTimer(0.3, IncomingPollTimerID)
                endif
            endif
        else
            ; an error handle (a failed request, possibly an earlier one's): keep waiting
            Debug.Trace("[Mantella][Call] error handle while checking for calls - still waiting")
            _incomingPollsLeft -= 1
            if _incomingPollsLeft > 0
                StartTimer(0.3, IncomingPollTimerID)
            endif
        endif
    elseif TimerID==LoadCheckPollTimerID
        ; (v154) the load check's answer, then the rollback's: the same reply queue as the incoming check,
        ; so each poll hands the other's reply on rather than dropping it
        if conversation.IsRunning()
            ; a conversation (a save made mid-conversation, one started right after the load) reads the queue
            ; itself and hands the answer on (OnHttpReplyReceived); this poll waits for it to end
            StartTimer(0.5, LoadCheckPollTimerID)
            return
        endif
        int loadHandle = F4SE_HTTP.GetHandle()
        if loadHandle == -1
            _loadPollsLeft -= 1
            if _loadPollsLeft > 0
                StartTimer(0.5, LoadCheckPollTimerID)
            else
                Debug.Trace("[Mantella][Load] no answer to the load check (server not up yet?) - memories kept")
            endif
        elseif loadHandle < 100000
            repository.NoteServerAnswered()
            if conversation.HandleLoadCheckReply(loadHandle)
                if conversation.LoadCheckPending()
                    _loadPollsLeft = 40
                    StartTimer(0.5, LoadCheckPollTimerID)
                endif
            else
                ; an incoming-call answer is handed on, a stale reply skipped; either way this check's own
                ; answer is still awaited
                if !conversation.HandleIncomingReply(loadHandle)
                    Debug.Trace("[Mantella][Load] skipped a stale reply while waiting for the load check: " + F4SE_HTTP.getString(loadHandle, "mantella_reply_type", "?"))
                endif
                _loadPollsLeft -= 1
                if _loadPollsLeft > 0
                    StartTimer(0.5, LoadCheckPollTimerID)
                endif
            endif
        else
            _loadPollsLeft -= 1
            if _loadPollsLeft > 0
                StartTimer(0.5, LoadCheckPollTimerID)
            endif
        endif
    elseif TimerID==DictionaryCleanTimer
        if conversation.IsRunning() 
            StartTimer(3000,DictionaryCleanTimer) 
            ;debug.Notification("Can't empty dictionaries because there's an ongoing conversation")
        else
            F4SE_HTTP.clearAllDictionaries() ;This function might lead to crash, monitor if players are reporting crashes
            StartTimer(3000,DictionaryCleanTimer) 
            ;debug.Notification("Emptying dictionaries after a long period of inactivity to prevent memory leaks")
        endif
    endif
EndEvent

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Game event listeners  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

; Loot is not reported (loot events derail a conversation). (v178) What changes hands in a trade is counted for
; the trade's fact; outside one, only a notable find is noted (NoteFind).
Event OnItemAdded(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    if _barterOpen
        repository.NoteStockChest(_tradeWith, akSourceContainer)       ; (v179) where this trader keeps their goods
        if akBaseItem == Game.GetCaps()
            _capsGot += aiItemCount
        elseif akBaseItem
            AddTraded(_boughtNames, _boughtCounts, akBaseItem, aiItemCount)
        endif
        return
    endif
    NoteFind(akBaseItem, akSourceContainer)
EndEvent

Event OnItemRemoved(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akDestContainer)
    if _barterOpen
        repository.NoteStockChest(_tradeWith, akDestContainer)
        if akBaseItem == Game.GetCaps()
            _capsPaid += aiItemCount
        elseif akBaseItem
            AddTraded(_soldNames, _soldCounts, akBaseItem, aiItemCount)
        endif
    endif
    ; The radio handset is an AID "consumable": using it is the call button.
    ; Consuming is the only removal with neither a world reference (a drop
    ; has one) nor a destination container (a transfer has one). The handset
    ; is never actually used up - it goes straight back in the player's
    ; pocket either way. No inventory event filter is involved: this alias
    ; already runs with AddInventoryEventFilter(none), and narrowing that
    ; filter would break every other mod's player item events.
    ; A drop or a container transfer still has the item (in the world or the
    ; container) - re-adding there would duplicate it, so only the consumed
    ; case replaces it.
    Form handset = Game.GetFormFromFile(0x800, "MantellaRadio.esp")
    if handset && akBaseItem == handset && akItemReference == None && akDestContainer == None
        PlayerRef.AddItem(handset, aiItemCount, true)
        conversation.StartRadioCall()
    endif
endEvent



String lastHitSource = ""
String lastAggressor = ""
Int timesHitSameAggressorSource = 0

; A friendly actor's beneficial area effect lands as a "hit" too: a settler
; robot's shield cloak, a regeneration field, a companion's Stimpak. That is
; not an attack, and reported as one it makes NPCs react as if under fire.
; It is still worth knowing, so it is reported as what it is, in Fallout
; words. Returns "" when this is a real hit.
String Function FriendlyEffectEvent(ObjectReference akAggressor, Form akSource, Actor victim, String victimName)
    Actor who = akAggressor as Actor
    Spell effect = akSource as Spell
    if !who || !effect || !victim || who == victim || who.IsHostileToActor(victim)
        return ""
    endif
    return who.getdisplayname() + "'s " + FieldName(effect.getname()) + " field washed over " + victimName + "."
EndFunction

; "DLC01EnchBot_Cloak_ShieldSpell" -> "Shield": drop everything up to
; "Cloak_" and a trailing "Spell" (SUP's regex replace - Fallout's Papyrus
; has no string functions of its own). Anything still unreadable, editor-id
; underscores or nothing left, becomes "protective".
String Function FieldName(String raw)
    String s = SUP_F4SEVR.StringRegexReplace(raw, "^.*Cloak_|Spell$", "", 0)
    if s == "" || SUP_F4SEVR.StringContains(s, "_")
        return "protective"
    endif
    return s
EndFunction

Event OnHit(ObjectReference akTarget, ObjectReference akAggressor, Form akSource, Projectile akProjectile, bool abPowerAttack, bool abSneakAttack, bool abBashAttack, bool abHitBlocked, string apMaterial)
    if repository.playerTrackingOnHit && !repository.EventOnHitSpamBlocker && !conversation.IsPlayerFlying()
        ; Neither is guaranteed. A hit can arrive with no source — falling, an
        ; environmental hazard, some mod effects — and calling through it faulted
        ; the handler before it could decide whether the hit was worth reporting.
        string aggressor = ""
        if akAggressor
            aggressor = akAggressor.getdisplayname()
        endIf
        string hitSource = ""
        if akSource
            hitSource = akSource.getname()
        endIf

        ; Filter out empty aggressors, and mod effects an add-on pack names (MantellaRepository.RegisterIgnoredHitSource)
        if aggressor == "" || repository.IsIgnoredHitSource(hitSource)
            RegisterForHitEvent(PlayerRef)
            return
        endif

        ; Only report first hit from each aggressor, ignore repeated hits
        if (aggressor != lastAggressor)
            lastAggressor = aggressor
            lastHitSource = hitSource

            String friendly = FriendlyEffectEvent(akAggressor, akSource, PlayerRef, "the player")
            if friendly != ""
                conversation.AddIngameEvent(friendly)
            elseif (hitSource == "None") || (hitSource == "")
                conversation.AddIngameEvent(aggressor + " punched the player.")
            else
                if aggressor == PlayerRef.getdisplayname()
                    if playerref.getleveledactorbase().getsex() == 0
                        conversation.AddIngameEvent("The player hit himself with " + hitSource+".")
                    else
                        conversation.AddIngameEvent("The player hit herself with " + hitSource+".")
                    endIf
                else
                    conversation.AddIngameEvent(aggressor + " hit the player with " + hitSource+".")
                endif
            endIf

            repository.HitCount += 1
            if repository.HitCount >= 2
                repository.EventOnHitSpamBlocker = true
                repository.HitCount = 0
            endif
        endIf
    endif
    RegisterForHitEvent(PlayerRef)
EndEvent

Event OnLocationChange(Location akOldLoc, Location akNewLoc)
    ; check if radiant dialogue is playing, and end conversation if the player leaves the area
    ; (v193) not a conversation the player has just started by voice: its request goes out before anyone is on
    ; the list, and for that second it looked like a chat between others
    If (conversation.IsRunning() && !conversation.IsPlayerInConversation() && !repository.OpenMicStartingNow())
        conversation.EndConversation()
    ElseIf (conversation.IsRunning())
        ; The player is in this one, so it is not ended — but anyone they have
        ; walked away from should not still be talking to them. Only reachable
        ; since the player could join a radiant conversation: everyone from the
        ; place they left stayed in it and answered from another cell.
        ;
        ; Deliberately NOT radiantDistance (20m). That is the range for noticing
        ; two NPCs worth starting a radiant conversation between, and using it
        ; here culled a companion merely trailing through a doorway. This is the
        ; range beyond which someone has plainly been left behind.
        conversation.RemoveDistantParticipants(ConvertMeterToGameUnits(100.0))
    EndIf

    if repository.playerTrackingOnLocationChange
        ; (v77) Parts of a settlement carry the worldspace's location: crossing
        ; into one of those is not leaving (see PlaceToAnnounce).
        String currLoc = conversation.PlaceToAnnounce(akNewLoc)
        ;Debug.MessageBox("Current location is now " + currLoc)
        if currLoc != ""
            conversation.AddIngameEvent("Current location is now " + currLoc+ ".")
        endif
    endif
endEvent

string _lastPlayerEquipEvent = ""

Event OnItemEquipped(Form akBaseObject, ObjectReference akReference)
    repository.ForgetPlayerWorn()           ; (v174) the outfit changed: built again at the next request
    if repository.playerTrackingOnObjectEquipped
        string itemEquipped = akBaseObject.getname()
        ; Filter junk: Mantella internals, jewelry, Pip-Boy, misc mod items
        if itemEquipped == "Mantella" || itemEquipped == "Pip-Boy" || itemEquipped == "Wedding Ring"
            return
        endif
        Enchantment ench = akBaseObject.GetEnchantment()
        if ench != None
            string msg = "The player equipped " + itemEquipped + "."
            ; Deduplicate rapid-fire equip events (mod automation)
            if msg != _lastPlayerEquipEvent
                _lastPlayerEquipEvent = msg
                conversation.AddIngameEvent(msg)
            endif
        endif
    endif
endEvent

Event OnItemUnequipped (Form akBaseObject, ObjectReference akReference)
    ; Disabled: unequip events are almost always noise (mod gear swaps, etc.)
    ; (v174) but the outfit did change: built again at the next request
    repository.ForgetPlayerWorn()
endEvent

Event OnSit(ObjectReference akFurniture)
    repository.ForgetPlayerWorn()           ; (v174) power armour is sat in
    ; Aboard-the-vertibird signal (VR: the furniture reference is None while
    ; seated in the aircraft, but this event carries it). Not gated by the
    ; chat-event toggle below.
    conversation.NotePlayerSeat(akFurniture, true)
    repository.NotePlayerChair(akFurniture, true)       ; (v133) reserved while the player sits
    if repository.playerTrackingOnSit && akFurniture && akFurniture.GetBaseObject()
        ;Debug.MessageBox("The player sat down.")
        String furnitureName = akFurniture.getbaseobject().getname()
        if furnitureName != "Power Armor" && furnitureName != ""
            conversation.AddIngameEvent("The player rested on / used a(n) "+furnitureName+ ".")
        endif
    endif
endEvent


Event OnGetUp(ObjectReference akFurniture)
    repository.ForgetPlayerWorn()           ; (v174)
    conversation.NotePlayerSeat(akFurniture, false)
    repository.NotePlayerChair(akFurniture, false)      ; (v133) previous owner back
    if repository.playerTrackingOnGetUp && akFurniture && akFurniture.getbaseobject()
        ; (v107) a get-up with no furniture (a vertibird seat going away, a scene marker) was two
        ; None-object errors
        ;Debug.MessageBox("The player stood up.")
        String furnitureName = akFurniture.getbaseobject().getname()
        if furnitureName != "Power Armor"
            conversation.AddIngameEvent("The player stood up from a(n) "+furnitureName+ ".")
        endif    
    endif
EndEvent


Event OnDying(Actor akKiller)
    If (conversation.IsRunning())
        conversation.EndConversation()
    EndIf
EndEvent

string lastWeaponFired =""
Event OnPlayerFireWeapon(Form akBaseObject)
    if repository.playerTrackingFireWeapon 
        string weaponName=akBaseObject.getname()
        if weaponName!="Mantella"
            if lastWeaponFired!=akBaseObject && !repository.EventFireWeaponSpamBlocker
                if weaponName!=""
                    conversation.AddIngameEvent("The player used their "+weaponName+" weapon.")
                else
                    conversation.AddIngameEvent("The player used an unarmed attack.")
                endif
                lastWeaponFired=akBaseObject
                repository.WeaponFiredCount+=1
                if repository.WeaponFiredCount>=3
                    repository.EventFireWeaponSpamBlocker=true
                    repository.WeaponFiredCount=0
                endif
            endif    
        endif
    endif
endEvent

Event OnRadiationDamage(ObjectReference akTarget, bool abIngested)
    if repository.playerTrackingRadiationDamage
        if ( abIngested )
            conversation.AddIngameEvent("The player consumed irradiated sustenance.")
        elseif repository.EventRadiationDamageSpamBlocker!=true
            ; Ticking rads are constant in a radstorm or the Glowing Sea, and every
            ; tick used to be reported as news - 35 in a single sample, each one
            ; remarked on. What matters is not that they took a tick, it is that the
            ; dose has become serious enough for anyone to notice: sores, sickness,
            ; the way someone moves. Below that, say nothing.
            float radNow = repository.getRadPercent(PlayerRef)
            if radNow >= 0.5
                if radNow >= 0.75
                    conversation.AddIngameEvent("The player is severely irradiated - visibly sick with it.")
                else
                    conversation.AddIngameEvent("The player has taken a serious dose of radiation and it is starting to show.")
                endif
                repository.EventRadiationDamageSpamBlocker=true
            endif
        endif
    endif
    RegisterForRadiationDamageEvent(PlayerRef)
EndEvent

float sleepstartTime
Event OnPlayerSleepStart(float afSleepStartTime, float afDesiredSleepEndTime, ObjectReference akBed)
    sleepstartTime=afSleepStartTime
EndEvent

Event OnPlayerSleepStop(bool abInterrupted, ObjectReference akBed)
    if repository.playerTrackingSleep
        float timeSlept= Utility.GetCurrentGameTime()-sleepstartTime
        string sleepMessage
        string bedName=akBed.getbaseobject().getname()
        string messagePrefix
        if abInterrupted
            messagePrefix="The player's sleep in a "+bedName+" was interrupted after "
        else
            messagePrefix="The player slept in a "+bedName+" for "
        endif
        ;if timeSlept>1
        ;    int daysPassed=Math.floor(timeSlept)
        ;    float remainingDayFraction=(timeSlept- daysPassed)
        ;    int hoursPassed=Math.Floor(remainingDayFraction*24)
        ;    sleepMessage=messagePrefix+daysPassed+" days and "+hoursPassed+" hours."
        ;    SUP_F4SE.WriteStringToFile("_mantella_in_game_events.txt", sleepMessage, 2)
        ;Else
            int hoursPassed=Math.Floor(timeSlept*24)
            sleepMessage=messagePrefix+hoursPassed+" hours."
            conversation.AddIngameEvent(sleepMessage)
        ;endif
    endif
EndEvent

Event OnCripple(ActorValue akActorValue, bool abCrippled)
    if repository.playerTrackingCripple
        string messageSuffix=" is crippled."
        if !abCrippled
            messageSuffix=" is now healed."
        endif
        if akActorValue
            conversation.AddIngameEvent("The player's "+akActorValue.getname()+messageSuffix)
        endif
    endif

EndEvent
Event OnPlayerHealTeammate(Actor akTeammate)
    if repository.playerTrackingHealTeammate
        string messageEvent="The player has healed "+akTeammate.getdisplayname()+"."
        conversation.AddIngameEvent(messageEvent)
    endif
EndEvent

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Math functions  ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

; (v86) Whether the player is idle enough for a call to ring: no conversation, fight,
; scene, menu or sleep, no call already ringing, and not in the pre-war prologue.
bool Function CanCheckIncoming()
    if conversation.IsRunning() || PlayerRef.IsInCombat() || PlayerRef.IsInScene() || Utility.IsInMenuMode()
        return false
    endif
    if PlayerRef.GetSleepState() > 0 || repository.IncomingCallRinging()
        return false
    endif
    return PlayerRef.GetWorldSpace() != PrewarWorldspace
EndFunction

; "Name1|Name2": the player's followers nearby, so a companion at their side never calls to check in.
String Function FollowerNames()
    String names = ""
    Actor[] nearby = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
    int i = 0
    while i < nearby.Length
        Actor a = nearby[i]
        if a && a != PlayerRef && a.IsPlayerTeammate()
            if names != ""
                names += "|"
            endif
            names += a.GetDisplayName()
        endif
        i += 1
    endwhile
    return names
EndFunction

; (v172) How far from the player a radiant chat may start, in metres: the Radiant Distance the player picked on
; Mantella's terminal (MantellaRadiantDistance, 10 to 150). The radiant code read the repository's own value, set
; to 20 once and never changed, so whatever was picked, it was 20. That value stays the fallback.
Float Function RadiantMeters()
    if MantellaRadiantDistance
        float picked = MantellaRadiantDistance.GetValue()
        if picked > 0.0
            return picked
        endif
    endif
    return repository.radiantDistance
EndFunction

Float Function ConvertMeterToGameUnits(Float meter)
    Return Meter * meterUnits
EndFunction

Float Function ConvertGameUnitsToMeter(Float gameUnits)
    Return gameUnits / meterUnits
EndFunction

; (v72) Bar singers (MantellaBarSingers.esp, optional): a singer carries
; MantellaSingerBusy while a song plays. A new line on them would cut the
; song, so they are not added to a conversation and do not speak until it ends.
bool Function IsBusySinger(Actor who)
    if !who
        return false
    endif
    Keyword busy = Game.GetFormFromFile(0x00000840, "MantellaBarSingers.esp") as Keyword
    return busy && who.HasKeyword(busy)
EndFunction
