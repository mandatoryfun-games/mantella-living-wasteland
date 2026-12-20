Scriptname MantellaConversation extends Quest hidden

Import F4SE
Import Utility

Topic property MantellaDialogueLine1 auto
Topic property MantellaDialogueLine2 auto
MantellaRepository property repository auto
MantellaConstants property mConsts auto
Spell property MantellaSpell auto
bool property conversationIsEnding auto
Faction Property MantellaConversationParticipantsFaction Auto
Faction Property MantellaFunctionTargetFaction Auto
Faction Property MantellaFunctionSourceFaction Auto
Faction Property MantellaFunctionModeFaction Auto
Faction Property MantellaFunctionWhoIsSourceTargeting Auto
FormList Property Participants auto
Quest Property MantellaConversationParticipantsQuest auto
SPELL Property MantellaIsTalkingSpell Auto
Spell Property MantellaIsUsingItem auto ;Used to track if a NPC is using attempting to use spell that is used a signal to signal that the NPC is using an item
bool Property UseSimpleTextField = true auto
Potion Property StimpackItem auto
Potion Property RadawayItem auto
Quest Property MantellaNPCCollectionQuest Auto 
RefCollectionAlias Property MantellaNPCCollection  Auto
ReferenceAlias Property Narrator Auto


CustomEvent MantellaConversation_Action_mantella_reload_conversation
CustomEvent MantellaConversation_Action_mantella_end_conversation
CustomEvent MantellaConversation_Action_mantella_remove_character
CustomEvent MantellaConversation_Action_mantella_npc_offended
CustomEvent MantellaConversation_Action_mantella_npc_forgiven
CustomEvent MantellaConversation_Action_mantella_npc_follow
CustomEvent MantellaConversation_Action_mantella_npc_inventory
CustomEvent DelayedCustomEventTrigger

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;           Globals           ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

String[] _ingameEvents
String[] _extraRequestActions
bool _does_accept_player_input = false
bool _listeningCuePlayed = false   ; cue is for the wait at the START of a
                                   ; conversation, not between every line
bool _hasBeenStopped
bool _allowTopicSwitching = true
int _PlayerTextInputTimer
string _PlayerTextInput
bool _useNarrator = True
; Radio handset call state. The relay is a protocol-only participant spawned
; disabled - it satisfies StartConversation's two-actor minimum and gives
; Python a named counterpart, but it is never rendered and never speaks:
; every radio line carries the in-head delivery flag (silent in VR) and the
; audible line is played in-ear by the Python side.
bool _isRadioCall = false
bool _quietCleanup = false           ; (v148) a start refused before anything began: cleaned up without a message
bool _playerOpened = false           ; the player is in this conversation (not a radiant one)
Actor _radioRelay = None
float RADIO_LIPS_UNITS = 4096.0      ; (v99) a caller this close (~58 m) and loaded speaks the call's lines
int _RadioRetryTimer = 13 const
int _radioRetriesLeft = 0
Faction CompanionFaction
Faction SettlerFaction
Faction PlayerFaction
actor[] CurrentFunctionTargetArray
int CurrentFunctionTargetPointer


VoiceType MantellaVoice
Topic MantellaTopic
Actor lastSpokenTo = none
Actor _lastNpcToSpeak = none
Actor property playerRef auto

Actor CurrentFunctionTargetNPC ;should be remove since actions can have multiple sources with multiple targets now.
bool _isTalking = false
; When the line now playing ends (real time). Set by NpcSpeak instead of
; waiting there, so the next request is BUILT while the line plays and only
; SENT once it has ended. The context build can take
; seconds (settlement jobs for many NPCs) on top of the audio.
float _lineEndsAt = 0.0
int HttpTimeout
int _HttpPollTimer = 12 const
float HttpPeriod = 0.2
; (v67) Timing profile: every step of a request build, a reply's handling and
; the poll, as "[Mantella][T] <step> <ms>" lines in Papyrus.0.log. The next
; request could go out seconds after the line had ended - dead air after
; every sentence - and the build's own parts were never timed. Off: set to false and rebuild.
bool _profile = false   ; (v172) ON for one measuring session: where the 13 s from the grip to the mic goes.
                        ; (v70) off: the timing lines were 80% of the log and cost the build itself
; (v69) when the last request carrying the full actors + context went out
float _lastFullRequestAt = -1000.0
; (v195) how long the last full build took, and how old a full request may be for a request to go without one when
; nobody has joined or left. A full build (every person and the whole context) took 6 s at the median; in 204 of
; 420 requests for the next line it was still running after the line it was built behind had ended.
float _fullBuildSeconds = 0.0
; (v197) when a request last carried a full rebuild of everyone and the whole context - not a light one (a start by
; voice, someone called in), which MarkFullRequestSent counts too: the 45 s rule for going without a rebuild counts
; from this, or a newcomer's job, outfit and pack waited up to 45 s
float _lastCompleteRequestAt = -1000.0
; (v197) how often the plugin that puts each line's words on the game's dialogue failed in this conversation: once it
; fails it keeps failing until the game is restarted, and the server tells the player so
int _patcherFailures = 0
float FULL_REQUEST_FRESH_SECONDS = 45.0 const
; (v198) the request for the first line after the player's words, and the player's turn, go without a full rebuild
; while the last one is younger than this and nobody joined or left: nothing plays then to hide a build behind, and
; with three in the conversation it held the answer up by ten seconds. The rebuild is left to the reply's last line.
float PLAYER_TURN_FRESH_SECONDS = 180.0 const
bool _playerJustSpoke = false       ; (v198) the player's words went to the server; the next line is their answer
bool _firstContinueSent = false     ; (v173) see RequestContinueConversation
; (v188) a start that carries only who is in it: a conversation opened by voice waited 7 to 10 s on the build of
; every person and the whole place before a word could be answered. The server completes it from what it last
; had in full; the full build goes with the request after the first line has begun.
bool _lightStart = false
; (v189) one following the player is told of their own bed within this of it (~20 m: the same house)
float FOLLOWER_HOME_UNITS = 1500.0 const
; (v175) the line being spoken said more of the same reply follows (the server's mantella_more_lines)
bool _moreLinesFollow = false
; (v175) bumped whenever someone joins or leaves; the value when the last full request went out
int _castGen = 0
int _castGenAtFull = -1
; when the poll timer was set, to spot the timer running late (a stalled
; script or a paused game held a reply up to 43 s)
float _pollSetAt = 0.0
; (v181, measuring) how often the reply polls really run: a reply that is ready waits a median 0.5 s to be read
; although the poll timer is 0.1 s
float _pollSentAt = 0.0
float _pollLastAt = 0.0
int _pollCount = 0
float _pollLongest = 0.0
string _pollGaps = ""
; (v182, measuring) each poll gap is ~530 ms: how much of it the timer waited past its 0.1 s, and how long the
; plugin's GetHandle call took
string _pollLates = ""
string _pollHandleMs = ""
; (v182, measuring) once per conversation: are all timers late by the same amount or rounded up to a step,
; and does a plain wait or a frame-bound call run late the same way
int _ProbeTimer = 31 const
int _probeStep = 0
float _probeSetAt = 0.0
float _probeAsked = 0.0
string _probeOut = ""
bool property HttpPolling = false auto             ; polling mode, used by VR
bool PollTimerActive
; (v183) a poll timer is set and has not fired: only then is there one to cancel. CancelTimer took ~430 ms
; (measured, v182) and ran before every poll, so a reply already waiting was read ~0.5 s late
bool _pollTimerPending = false
bool _shouldRespond = true
int _lastTopicInfo = 0
int[] _questIdsToCheck  ; FormIDs received from Python for quest stage checking
String[] _questPluginsToCheck ; Parallel: plugin each id belongs to
int[] _allQuestIds      ; All quest FormIDs for on-demand active quest lookup
String[] _allQuestPlugins ; Parallel: plugin each id belongs to ("" or Fallout4.esm = base game)
string _activeQuestResult = ""  ; Result of active quest scan, sent back to Python
int[] _milestoneIds     ; Milestone quest FormIDs — completions reported once per conversation
int[] _milestoneStages  ; (v83) each milestone's success stage, 0 = none known
bool _milestonesSent = false

int _delayedHandle
string[] _delayedActionIdentifier
actor[] _delayedSpeaker 
string[] _delayedlineToSpeak

;Ingame AI PackageManagement variables, used to track the position of an actor and reset their AI package in case they get stuck in the same place

int RestartLootTimer = 200 ;Reserving 200 to 204
float StoredActorPositionX
float StoredActorPositionY
float StoredActorPositionZ
Actor trackedPositionActor
Struct StoredActorData
    float PositionX
    float PositionY
    float PositionZ
    Actor ActorRef
EndStruct
StoredActorData[] CurrentStoredParticipantData

; (v68) Build caches. The request build ran 7.0 s median against a 4.8 s line
; (profiled): the next request went out 3.2 s after
; every line ended. Settlement data was 3.06 s of it (every caravan route,
; every request), the NPC blocks 2.28 s (0.73 s each, most of it fields that
; never change), the vertibird checks 0.85 s (the bird looked up four times).
; All cleared by ClearBuildCaches at the end of each conversation.
Struct ActorStatic
    Actor who
    int baseId
    int refId
    string actorName
    int sex
    string raceName
    string voiceName
EndStruct
ActorStatic[] _actorStatic
float SETTLE_DATA_SECONDS = 300.0 const
Location _mediaLoc = None
string _radioDataStr = ""
string _screenDataStr = ""
float _mediaAt = -1000.0
float MEDIA_SECONDS = 15.0 const
ObjectReference _vbMemo = None
float _vbMemoAt = -1000.0
float VB_MEMO_SECONDS = 1.0 const
string _ownedNamesMemo = ""
float _ownedNamesAt = -1000.0
float OWNED_NAMES_SECONDS = 300.0 const

; true while 'at' is younger than maxAge (a stamp from before a restart, in
; the future of this session's clock, is not)
bool Function CacheFresh(float at, float maxAge)
    float age = Utility.GetCurrentRealTime() - at
    return age >= 0.0 && age < maxAge
EndFunction

Function ClearBuildCaches()
    _actorStatic = new ActorStatic[0]
    _followQuestChecked = false        ; (v105) the follow plugin may have been added
    _useQuestChecked = false           ; (v106)
    _paRepaired = new Actor[0]         ; (v108)
    _mediaLoc = None
    _radioDataStr = ""
    _screenDataStr = ""
    _mediaAt = -1000.0
    _vbMemo = None
    _vbMemoAt = -1000.0
    _ownedNamesMemo = ""
    _ownedNamesAt = -1000.0
    _lastFullRequestAt = -1000.0   ; (v70) a new conversation starts with full requests
    _lastCompleteRequestAt = -1000.0
    _fullBuildSeconds = 0.0
    _patcherFailures = 0           ; (v197) counted for this conversation: a loaded save does not bring them back
    _playerJustSpoke = false
    _moreLinesFollow = false
    _castGenAtFull = -1
    ; (v175) who has been near the player is this conversation's: kept across conversations, someone near in an
    ; earlier one counted as walked away from at once, and once 32 were listed nobody new was ever added
    _wasNear = new Actor[0]
EndFunction

; (v175) The last request carried everyone and the whole context: when, and who was in it.
Function MarkFullRequestSent()
    _lastFullRequestAt = Utility.GetCurrentRealTime()
    _castGenAtFull = _castGen
EndFunction

int CurrentStoredParticipantDataPointer
bool SettingsSaved = false
bool SettingsApplied = false

event OnInit()
    _PlayerTextInputTimer = 11
    _ingameEvents = new String[0]
    _extraRequestActions = new String[0]    
    MantellaTopic = Game.GetFormFromFile(0x01ED1, "mantella.esp") as Topic
    MantellaVoice = Game.GetFormFromFile(0x2F7A0, "mantella.esp") as VoiceType
    SetGameRefs()
    SaveSettings()
    ; (v191) Nothing here asks the repository script for anything. This event holds the conversation script
    ; until it is done; a call answered from the repository, at that moment returning into this script, held
    ; the repository - and each waited on the other for good (a call auto-answered in the second a background
    ; chat was starting: no script of the mod ran again). The package choice is cleared in StartConversation.
    ; SimpleTextField provides the typed-input menu and is optional — it is not
    ; installed here. Calling straight through returned None and logged eight
    ; errors on every conversation start, which is noise in the one log used to
    ; work out why conversations misbehave.
    ; (v107) on FO4VR the plugin cannot exist (flat-only F4SE): the probe itself is the unbound
    ; native that logged two errors on every conversation start
    if Debug.GetVersionNumber() != "1.2.72.0" && !UI.isMenuRegistered(SimpleTextField.GetMenuName())
        SimpleTextField:Program textFieldProgram = SimpleTextField:Program.GetProgram()
        if textFieldProgram
            textFieldProgram.OnQuestInit()              ; Make sure SimpleTextField is initialized
        endIf
    Endif
    ;repository.microphoneEnabled = repository.isFO4VR
endEvent

;Get some important variables set before anything else starts
Function OnLoadGame()
    HttpPolling = repository.isFO4VR
    if !HttpPolling
        RegisterForKey(0x97)
        Debug.Notification("Interrupt mode")
    Else
        UnregisterForKey(0x97)
        Debug.Notification("Polling mode")
    EndIf
    ; (v137) the aircraft watch - boarding, FPV's log and the pilot's silent voice - is set up again at every
    ; load: the watched aircraft is saved with the game, so it was otherwise never redone after a load
    _watchedBird = None
    _vbMemoAt = -100000.0
    EnsureBirdWatch()
EndFunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;    Start new conversation   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

; This playthrough's world: MantellaRepository.WorldId (kept by MantellaWorld.esp), sent with every
; conversation start and idle call check. Not kept here: Start() wipes this script's variables.

; (v141) An in-game event sent with the start request itself, so the first line answers it - a companion
; arriving after a radio summons greets the player instead of waiting to be spoken to. Its own function, not an
; optional parameter on StartConversation: Papyrus fills default arguments when the CALLER is compiled, so a new
; parameter breaks every script compiled against the old signature until each is rebuilt (v140 did that - the
; effect script's call failed with "Expected 2, got 1" and no conversation could start).
String _openingEvent = ""

Function StartConversationWithEvent(Actor[] actorsToStartConversationWith, String openingEvent)
    _openingEvent = openingEvent
    StartConversation(actorsToStartConversationWith)
EndFunction

function StartConversation(Actor[] actorsToStartConversationWith)
    float tStart = ProfNow()
    ; (v193) the light mark is taken as the start begins: held for the second and a half the start runs, it made
    ; another start arriving meanwhile (a grip, a chat between others) go light as well
    bool sendLight = _lightStart
    _lightStart = false
    _listeningCuePlayed = false
    if(actorsToStartConversationWith.Length > 2)
        Debug.Notification("Can not start conversation. Conversation is already running.")
        return
    elseIf(actorsToStartConversationWith.Length < 2)
        Debug.Notification("Not enough characters to start a conversation")
        return
    endIf

    ; the first-conversation help is for the player's first talk: a radiant chat never reaches the step that
    ; clears the flag, so it would show these boxes every time
    _playerOpened = actorsToStartConversationWith.Find(Game.GetPlayer()) >= 0
    if _playerOpened && repository.isFirstConvo
        Debug.MessageBox("Mantella conversation started! NPC will speak first.")
        EndIf

    ; FO4VR fix: drain stale responses from F4SE_HTTP queue before starting.
    ; When a conversation ends, multiple concurrent continue_conversation threads
    ; each get an end_conversation response from Python. Only the first is consumed
    ; by Papyrus; the rest sit in the queue. Without this drain, starting a new
    ; conversation would READ a stale end_conversation and immediately kill it.
    PollTimerActive = false
    CancelPollTimer()
    int staleHandle = F4SE_HTTP.GetHandle()
    while staleHandle != -1
        staleHandle = F4SE_HTTP.GetHandle()
    endwhile
    if _profile
        _probeStep = 0
        _probeOut = ""
        ProbeTimerStart(2.0)
    endif

    ; a number of its own, not a count: a count repeats after an older save is loaded, and a late end
    ; for the earlier holder of the number closed the new conversation
    repository.convSerial = Utility.RandomInt(1, 1000000000)
    repository.NPCAIPackageSelector=-1      ; (v191) was the init event's: see OnInit
    int handle = F4SE_HTTP.createDictionary()
    ;F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_INIT)
    ; send request to initialize Mantella settings (set LLM connection, start up TTS service, load character_df etc) 
    ; while waiting for actor info and context to be prepared below
    ;sendHTTPRequest(handle, mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_INIT)

    _delayedHandle=0
    _delayedActionIdentifier = new String[100]
    _delayedSpeaker = new Actor[100]
    _delayedlineToSpeak = new String[100]
    _hasBeenStopped = false
    _ingameEvents = new string[0]
    if _openingEvent != ""
        _ingameEvents.Add(_openingEvent)
        _openingEvent = ""
    endif
    _extraRequestActions = new string[0]

    CurrentStoredParticipantData = new StoredActorData[5]
    int i = 0
    while i < CurrentStoredParticipantData.Length
        CurrentStoredParticipantData[i] = new StoredActorData
        i += 1
    endWhile
    CurrentStoredParticipantDataPointer = 0

    CurrentFunctionTargetArray = new Actor[5]
    CurrentFunctionTargetPointer = 0
    repository.isAParticipantInteractingWithGroundItems = false

    float tStep = ProfLog("start: drain + reset", tStart)
    ; (v190) A start by voice is sent before anyone is added. Measured: adding the two took 0.85 to 0.93 s (the
    ; quest that makes them stand and talk is stopped, reset and started) and the follow and drink checks 0.12 s,
    ; all before a word went to the server. Who is in it is known from the order; the server answers meanwhile.
    bool sentAhead = false
    float aheadFrom = Utility.GetCurrentRealTime()
    if sendLight
        sentAhead = SendLightStartAhead(handle, actorsToStartConversationWith)
    endif
    float aheadSent = Utility.GetCurrentRealTime()
    int castBefore = _castGen
    AddActors(actorsToStartConversationWith)
    ; (v193) only this adding itself: a change by anyone else meanwhile has not been sent
    if sentAhead && _castGen == castBefore + 1
        _castGenAtFull = _castGen
    endif
    ; (v193) the answer to a request sent ahead can be read while the adding above still runs: a refusal cleaned
    ; the conversation up, and the adding then left someone on a list nothing would clear
    if sentAhead && conversationIsEnding
        Debug.Trace("[Mantella][OpenMic] the conversation ended while it was being set up: cleaned up again")
        CleanupConversation()
        return
    endif
    tStep = ProfLog("start: add actors", tStep)
    if Participants.GetSize() < 2
        ; the other one was refused (a busy singer, a vertibird, an armor rack): nobody to talk to, and a
        ; conversation of one would run on the game side with nothing to end it
        int r = 0
        while r < actorsToStartConversationWith.Length
            Actor refused = actorsToStartConversationWith[r]
            if refused && refused != playerRef && !Participants.HasForm(refused)
                Debug.Trace("[Mantella] conversation not started: " + refused.GetDisplayName() + " cannot take part")
            endif
            r += 1
        endwhile
        if sentAhead
            EndConversation()
            return
        endif
        _quietCleanup = true            ; nothing went wrong and nothing ended: no message for it
        CleanupConversation()
        return
    endif
    FollowCheckIfFollowed()
    ; (v178) what happened just before the player started talking, for those who may know of it
    if _playerOpened
        string[] earlier = repository.TakeEarlierFor(actorsToStartConversationWith)
        int e = 0
        while e < earlier.Length
            AddIngameEvent(earlier[e])
            e += 1
        endwhile
    endif
    ; (v127) every conversation, the radio call's too, comes through here right after Start(): the drink
    ; state and the use slots are put right (v126 hooked StartRadioCall only, which missed every other conversation).
    ; (v129) after the events reset and the starting pair, so what it reports goes out with the start.
    RestoreDrunk()
    tStep = ProfLog("start: follow check + drunk", tStep)
    if sentAhead
        int fx = 0
        while fx < actorsToStartConversationWith.Length
            OpenMicEffectFor(actorsToStartConversationWith[fx])
            fx += 1
        endwhile
        Debug.Trace("[Mantella][OpenMic] light start: sent " + (((aheadSent - aheadFrom) * 1000.0) as int) + " ms in, the game's own setup took " + (((Utility.GetCurrentRealTime() - aheadSent) * 1000.0) as int) + " ms after it")
        ApplySettings()
        return
    endif

    if repository.microphoneEnabled
        F4SE_HTTP.setString(handle, mConsts.KEY_INPUTTYPE, mConsts.KEY_INPUTTYPE_MIC)
    Else
        F4SE_HTTP.setString(handle, mConsts.KEY_INPUTTYPE, mConsts.KEY_INPUTTYPE_TEXT)
    endIf

    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_STARTCONVERSATION)
    ; what add-on packs report at each start (MantellaRepository.RegisterStartReport)
    repository.AddStartReports(handle)
    ; this playthrough's world (MantellaWorld.esp): the server files everything under it, as sent
    F4SE_HTTP.setString(handle, "mantella_worldid", repository.WorldId())
    tStep = ProfLog("start: request head (add-ons, world)", tStep)
    if sendLight
        AddLightActorsAndContext(handle)
    else
        AddCurrentActorsAndContext(handle)
    endif
    tStep = ProfLog("start: actors + context", tStep)
    sendHTTPRequest(handle,mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_STARTCONVERSATION)
    ; (v173) the start carries every actor and the whole context: the server keeps it as the last full request
    ; (v188) after a light start too: the first continue fetches the answer and goes out at once with the events
    ; alone; the full build is the next request's, made while the first line plays
    MarkFullRequestSent()
    _firstContinueSent = false
    _moreLinesFollow = false
    tStep = ProfLog("start: sent", tStep)
    ApplySettings()
    ProfLog("start: settings", tStep)
    ProfLog("start: TOTAL", tStart)
endFunction

; The radio handset: using it from AID calls out over the radio. The remote
; party is not loaded - that is the point - so a relay actor stands in as the
; second participant. Python recognises the relay by name and answers in the
; voice of whoever was dialled.
Function StartRadioCall()
    ; NOT gated on conversationIsEnding when nothing is running: cleanup sets
    ; that flag true and the normal flow never resets it, so it is stale
    ; after every completed conversation - gating on it made the handset
    ; permanently "busy" after the first chat. The gun path (EffectScript)
    ; ignores it when not running for the same reason; mirror that.
    if IsRunning()
        ; A radiant conversation (two NPCs, player not in it) does not get to
        ; hold the line against the handset - it fires every 60s at
        ; settlements and made the radio "busy" most of the time. End it and
        ; dial as soon as it is gone. A conversation the PLAYER is in keeps
        ; the line: hang up first.
        if !IsPlayerInConversation()
            Debug.Notification("Clearing the channel...")
            EndConversation()
            ; 40 x 0.5s = 20 seconds. Ten was five seconds, and ending a
            ; conversation is an HTTP round trip that ALSO writes the
            ; conversation summary - which can take several seconds - so the
            ; handset gave up before the line could clear and reported
            ; "The radio is busy" while the hang-up was still in flight.
            repository.StartRadioRetry()        ; (v129) on the repository: this quest is stopped by the ending
        elseif _isRadioCall
            ; (v167) the handset used during a call puts it down. It answered "The radio is busy." and the
            ; call went on: the only ways out were a spoken goodbye or the Mantella item.
            Debug.Notification("Call ended.")
            EndConversation()
        else
            Debug.Notification("The radio is busy.")
        endif
        return
    endif
    conversationIsEnding = false
    ; (v86) Someone ringing: answer them instead of opening the switchboard. Taken only
    ; here, once the line is free - the "clearing the channel" retry above keeps the ring.
    ActorBase relayBase = Game.GetFormFromFile(0x801, "MantellaRadio.esp") as ActorBase
    if !relayBase
        Debug.Notification("MantellaRadio.esp is not loaded.")
        return
    endif
    ; (v97) taken after the plugin check: a refused call left the ring cleared with no call
    Actor answering = repository.TakeIncomingCall()
    String answeringName = repository.IncomingCallerName()
    ; A relay left over from a call that never reached cleanup (a crash, a
    ; quit mid-call) is persistent now - dispose of it before spawning the
    ; next one, or each such call would leak one forever.
    ; BEFORE Start(), not after: Start() re-initializes this script's
    ; variables, so by the time it has run _radioRelay is already None and
    ; this could never find anything to clean up.
    DisposeOfRadioRelay()
    ; Start() next. Quest.Start() re-initializes this script's variables,
    ; so anything assigned after this point survives, and anything assigned
    ; before it (_isRadioCall, the relay) was WIPED: the call then ran as a
    ; normal conversation - no in-head delivery, no radio EQ, a disabled
    ; actor mouthing a silent Say - dead air.
    Start()
    ; abInitiallyDisabled - the relay must never render, speak or be seen.
    ; abForcePersist=true and abDeleteWhenAble=FALSE: a disabled, never
    ; enabled actor is immediately "deletable", and the engine garbage
    ; collected the relay seconds into a call (its participant entry decayed
    ; to name="", refid=0 and the call collapsed). CleanupConversation
    ; deletes it explicitly instead.
    _radioRelay = playerRef.PlaceAtMe(relayBase, 1, true, true, false) as Actor
    if !_radioRelay
        ; Start() has already run by this point: returning bare left the
        ; quest running with zero participants and nothing armed to ever
        ; end it - the same permanent-lockout shape as an aborted cleanup.
        conversationIsEnding = false
        Stop()
        return
    endif
    _isRadioCall = true
    _incomingAnswered = 0
    if answering
        ; the repository reports where the caller really is from the first request on, and
        ; the server connects them without the operator (mantella_radio_incoming)
        repository.SetRadioCallee(answering)
        _incomingAnswered = answering.GetFormID()
        Debug.Notification("Answering " + answeringName + "...")
        Debug.Trace("[Mantella][Call] answered " + answeringName + " (" + _incomingAnswered + ")")
    else
        Debug.Notification("Opening radio channel...")
    endif
    repository.ResetEventSpamBlockers()
    repository.hasPendingVisionCheck = false
    repository.resetVisionHintsArrays()
    Actor[] callParticipants = new Actor[2]
    callParticipants[0] = playerRef
    callParticipants[1] = _radioRelay
    ; No second Start() here. The quest was started above and nothing since
    ; has stopped it, so this was a no-op - but a no-op that would have
    ; wiped _isRadioCall and the relay set just above it the moment it ever
    ; stopped being one.
    ; (v186) a call is between the player and the caller: whoever was left on the list (people added beside a
    ; background chat that was then refused) answered the player on the call
    Participants.Revert()
    StartConversation(callParticipants)
    ; (v89) static, a hum or the caller's radio under about half of all calls
    StartCallSound()
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;    Continue conversation    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

; Get rid of the relay actor spawned for a call.
;
; Disable() before Delete(): the relay is spawned with abForcePersist so the
; engine cannot garbage collect it mid-call (it did - the participant entry
; decayed to name="" and the call collapsed), and Delete() alone does not
; reliably remove a persistent reference. Without this every call that ended
; left an actor behind in the save.
Function DisposeOfRadioRelay()
    if _radioRelay
        _radioRelay.Disable()
        _radioRelay.Delete()
        _radioRelay = None
    endif
EndFunction

Function AddActorsToConversation(Actor[] actorsToAdd)
    ; Nobody walks into a phone call: the crosshair and radiant systems must
    ; not add bystanders to a radio call (a wild mongrel joined one once).
    ; (v186) nor into a conversation that is not running: the people near a refused background chat's pair were
    ; put on the list all the same, and the next conversation began with them in it
    if _isRadioCall || !IsRunning()
        return
    endif
    AddActors(actorsToAdd)
EndFunction

Function RemoveActorsFromConversation(Actor[] actorsToRemove)
    RemoveActors(actorsToRemove)
EndFunction

; The server heard the player speak into a radiant conversation and added
; them; do the same here so both sides agree who is in it. In VR there is no
; other way in: the hotkey path is dead and the grip on a participant only
; offers remove / stop / cancel.
Function JoinPlayerFromServer()
    if _isRadioCall || IsPlayerInConversation()
        return
    endif
    Actor[] toAdd = new Actor[1]
    toAdd[0] = playerRef
    AddActorsToConversation(toAdd)
    Debug.Trace("[Mantella] player joined the radiant conversation on the server's word")
EndFunction

; Drops anyone the player has walked away from.
; A conversation the player is NOT in is ended outright when they change location.
; One they ARE in is not, and until the player could join a radiant conversation
; that never mattered. Now it does: everyone from the place they left stayed in
; the conversation and could still answer them from another cell entirely.
; How close to the vertibird counts as being its crew. Roughly nineteen
; metres: inside it, or stood beside it on the pad.
float Property VERTIBIRD_CREW_RANGE = 1500.0 auto Const

; (v174) Walking away. Someone who is not a follower, who has been near the player in this conversation, and is now
; further than WALK_AWAY_UNITS (15 m) drops out of a conversation the player is in; when that leaves nobody, it
; ends. A follower never does: they go off and do things, through loading doors and back, and stay in it. Nor does
; anyone never near yet - the player who spoke up into a radiant chat 18 m off, someone called over the radio still
; on their way - nor one walking to a chair or a power armour frame on Mantella's order. A 1-on-1 ran on with the
; player 76 m away (nothing ended it), and words said anywhere later - at a workshop in another house - went to it.
; Checked every 3 s on the reply poll, which runs throughout a conversation. Not on a radio call; not for a pilot.
float WALK_AWAY_UNITS = 1050.0 const
float _walkCheckAt = 0.0
Actor[] _wasNear

Function WalkAwayCheck()
    float now = Utility.GetCurrentRealTime()
    if now >= _walkCheckAt && now - _walkCheckAt < 3.0
        return
    endif
    _walkCheckAt = now
    if _isRadioCall || _hasBeenStopped || conversationIsEnding
        return
    endif
    ; (v175) A radiant chat the player only overhears ends the same way: a radiant ran on with the player walked off
    ; from it. There a follower keeps nothing going - one at the player's side is not part of the chat left behind,
    ; and the one left in it with nobody to talk to ends it.
    bool overhearing = !IsPlayerInConversation()
    if !_wasNear
        _wasNear = new Actor[0]
    endif
    int count = Participants.GetSize()
    Actor[] gone = new Actor[0]
    int staying = 0
    int i = 0
    while i < count
        Actor a = Participants.GetAt(i) as Actor
        if a && a != playerRef
            ; the cheap test first: someone near costs one call
            if playerRef.GetDistance(a) <= WALK_AWAY_UNITS
                if !overhearing || !a.IsPlayerTeammate()
                    staying += 1
                endif
                if _wasNear.Find(a) < 0 && _wasNear.Length < 32
                    _wasNear.Add(a)
                endif
            elseif _wasNear.Find(a) < 0 || a == _mover || a == _radioRelay || IsFpvPilot(a)
                staying += 1
            elseif !overhearing && a.IsPlayerTeammate()
                staying += 1
            else
                gone.Add(a)
            endif
        endif
        i += 1
    endwhile
    if gone.Length == 0
        return
    endif
    if staying == 0
        if overhearing
            Debug.Trace("[Mantella] the player walked away from the chat they were overhearing - ended")
        else
            Debug.Trace("[Mantella] the player walked away from everyone in the conversation - ended")
        endif
        EndConversation()
        return
    endif
    Debug.Trace("[Mantella] the player walked away from " + gone.Length + " in the conversation - they drop out")
    RemoveActorsFromConversation(gone)
EndFunction

Function RemoveDistantParticipants(float maxDistance)
    ; Anyone aboard the vertibird - the pilot on follow/orbit, a follower
    ; riding gunner - is far from the player by design and reachable over
    ; the radio. That is handled PER ACTOR in the loop below rather than by
    ; suspending culling wholesale: boarding in one place and flying
    ; across the map would otherwise keep every participant left behind in the
    ; conversation, answering from another cell, which is the exact thing
    ; this function exists to prevent. The old wholesale early return on
    ; IsVertibirdAirborne() is gone: it never read true in
    ; practice, and had it ever fired it would have exempted the people
    ; left on the ground too.
    int count = Participants.GetSize()
    ; Never thin a conversation that is already down to the player and one
    ; other. This exists to drop bystanders left behind in another cell, not to
    ; end a conversation — and a companion trailing through a doorway is not a
    ; bystander. Culling below two ended the conversation on the game's side
    ; while Mantella carried on waiting, so the character simply went quiet.
    if count <= 2
        return
    endIf

    ; Anyone standing with the vertibird is reachable over the radio wherever
    ; it happens to be - flying, taxiing, docked or parked at a parking pad.
    ; The airborne test above covers only the first of those, so a pilot who
    ; had just LANDED was culled like any other distant NPC and the
    ; conversation lost him mid-sentence, a minute after landing.
    ; Matched by proximity to the aircraft rather than by name: Papyrus sees
    ; the pilot as "My Pilot" while his speaking name is assigned by Mantella,
    ; so there is no name here to test.
    ObjectReference crewBird = GetPersonalVertibird()
    ; FPV's crew link: an actor linked to an aircraft is its pilot. A pilot
    ; is never culled by distance - he has a radio and an aircraft, and the
    ; seat test below is read at the very moment the player stands up on
    ; landing, when it flickers exactly like the player's own aboard flag.

    Actor[] candidates = new Actor[count]
    int found = 0
    int i = 0
    While i < count
        Actor tmpActor = Participants.GetAt(i) as Actor
        if tmpActor && tmpActor != playerRef && playerRef.GetDistance(tmpActor) > maxDistance
            ; Asked of the ACTOR, so it holds when the player walks indoors
            ; and leaves the pilot sitting in the aircraft outside. The two
            ; tests below both depend on resolving the bird, and neither
            ; does so reliably: IsVertibirdAirborne() never read true
            ; in practice, and GetPersonalVertibird() only ever
            ; falls through to the FPVRecallLink target. The pilot was dropped
            ; from the conversation the moment the player stepped into a
            ; factory. This asks the pilot himself instead.
            if IsFpvPilot(tmpActor)
                ; A pilot. With his aircraft wherever it is, and on the radio.
            elseif IsActorAboardVertibird(tmpActor)
                ; In the aircraft. On the radio, not out of the conversation.
            elseif crewBird && crewBird.GetDistance(tmpActor) < VERTIBIRD_CREW_RANGE
                ; With the aircraft. Far from the player by design, and on
                ; the radio rather than out of the conversation.
            elseif tmpActor.IsPlayerTeammate()
                ; A follower is with the player by definition; if she is far
                ; she is catching up, and a companion who was dismissed is
                ; no longer a teammate and is culled like anyone else. This
                ; used to be gated on _playerSeatedInBird, which is the raw
                ; seat flag and flickers false mid-flight: a companion was
                ; culled in flight and had to be added back by hand. The same
                ; gate also lost companions during a worldspace jump.
            else
                candidates[found] = tmpActor
                found += 1
            endif
        endIf
        i += 1
    EndWhile

    ; Keep at least the player and one other, whatever the distances say.
    if found > (count - 2)
        found = count - 2
    endIf

    if found > 0
        Actor[] toRemove = new Actor[found]
        int j = 0
        While j < found
            toRemove[j] = candidates[j]
            j += 1
        EndWhile
        RemoveActors(toRemove)
    endIf
EndFunction

int Function GetNextTopicID()
    If (_lastTopicInfo == 0 || _lastTopicInfo == 2)
        return 1
    Else
        return 2
    EndIf
EndFunction

Topic Function GetTopicToUse(int transmittedID)
    If (transmittedID == 2 && _allowTopicSwitching)
        return MantellaDialogueLine2
    Else
        return MantellaDialogueLine1
    EndIf
EndFunction


function ContinueConversation(int handle)
    string nextAction = F4SE_HTTP.getString(handle, mConsts.KEY_REPLYTYPE, "Error: Did not receive reply type")
    ; The server admitted the player into a radiant conversation (they spoke
    ; into it). Mirror that here, or this script goes on treating it as a
    ; player-less radiant and ends it on the next location change.
    if F4SE_HTTP.getBool(handle, mConsts.KEY_PLAYER_JOINED, false)
        JoinPlayerFromServer()
    endif
    ; Vision is captured only when the server asks: the player said "look at
    ; this", or the model asked to see. Never per turn.
    ; It asks only when Vision is on in its settings: the switch kept in the save (allowVision, off in
    ; every new game) is not asked as well.
    if F4SE_HTTP.getBool(handle, mConsts.KEY_VISION_CAPTURE, false)
        repository.GenerateMantellaVision()
        Debug.Trace("[Mantella][Vision] captured on the server's request")
    endif
    ; (v77) Clothing changes addressed to one actor, on whatever reply this is.
    ; Until now a change rode on a spoken line and fell on its speaker: talked
    ; over, the line was never sent and the change went with it.
    if F4SE_HTTP.hasKey(handle, "mantella_outfit_refs")
        ApplyOutfitOrders(F4SE_HTTP.getIntArray(handle, "mantella_outfit_refs"), F4SE_HTTP.getStringArray(handle, "mantella_outfit_actions"))
    endif
    ; Debug.Notification(nextAction)
    if(nextAction == mConsts.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED)
        _hasBeenStopped = false
        ; the world the server filed this under: the one sent (only kept here without MantellaWorld.esp)
        if F4SE_HTTP.hasKey(handle, "mantella_worldid")
            String world = F4SE_HTTP.getString(handle, "mantella_worldid", "")
            if world != "" && world != repository.WorldId()
                Debug.Trace("[Mantella][World] this playthrough's world: " + world + " (was '" + repository.WorldId() + "')")
                repository.SetWorldId(world)
            endif
        endif
        if(F4SE_HTTP.hasKey(handle,mConsts.KEY_STARTCONVERSATION_USENARRATOR))
            _useNarrator = F4SE_HTTP.getBool(handle, mConsts.KEY_STARTCONVERSATION_USENARRATOR, false) as bool
        endif
        if F4SE_HTTP.hasKey(handle, mConsts.KEY_QUEST_IDS_TO_CHECK)
            _questIdsToCheck = F4SE_HTTP.getIntArray(handle, mConsts.KEY_QUEST_IDS_TO_CHECK)
        else
            _questIdsToCheck = new int[0]
        endif
        if F4SE_HTTP.hasKey(handle, mConsts.KEY_QUEST_PLUGINS_TO_CHECK)
            _questPluginsToCheck = F4SE_HTTP.getStringArray(handle, mConsts.KEY_QUEST_PLUGINS_TO_CHECK)
        else
            _questPluginsToCheck = new String[0]
        endif
        if F4SE_HTTP.hasKey(handle, mConsts.KEY_ALL_QUEST_IDS)
            _allQuestIds = F4SE_HTTP.getIntArray(handle, mConsts.KEY_ALL_QUEST_IDS)
            Debug.Trace("Mantella: Loaded " + _allQuestIds.Length + " quest FormIDs for active quest lookup")
        else
            _allQuestIds = new int[0]
        endif
        if F4SE_HTTP.hasKey(handle, mConsts.KEY_ALL_QUEST_PLUGINS)
            _allQuestPlugins = F4SE_HTTP.getStringArray(handle, mConsts.KEY_ALL_QUEST_PLUGINS)
        else
            _allQuestPlugins = new String[0]
        endif
        if F4SE_HTTP.hasKey(handle, "mantella_milestone_stages")
            _milestoneStages = F4SE_HTTP.getIntArray(handle, "mantella_milestone_stages")
        else
            _milestoneStages = new int[0]
        endif
        if F4SE_HTTP.hasKey(handle, mConsts.KEY_MILESTONE_IDS)
            _milestoneIds = F4SE_HTTP.getIntArray(handle, mConsts.KEY_MILESTONE_IDS)
        else
            _milestoneIds = new int[0]
        endif
        _milestonesSent = false
        _activeQuestResult = ""
        RequestContinueConversation()
    elseIf(nextAction == mConsts.KEY_REPLYTYPE_NPCTALK)
        if RadiantCalledAway()
            Debug.Trace("[Mantella][RAD] chat ended: the game needs one of its speakers")
            EndConversation()
            return
        endif
        int npcTalkHandle = F4SE_HTTP.getNestedDictionary(handle, mConsts.KEY_REPLYTYPE_NPCTALK)
        ; (v175) read before the line is spoken: the request built while it plays depends on it
        _moreLinesFollow = F4SE_HTTP.getBool(handle, mConsts.KEY_REPLY_MORE_LINES, false) as bool
        ProcessNpcSpeak(npcTalkHandle)
        RequestContinueConversation()
    elseIf(nextAction == mConsts.KEY_REPLYTYPE_PLAYERTALK)
        If (repository.microphoneEnabled)
            If repository.isFirstConvo
                Debug.MessageBox("Speak slowly and clearly into your microphone when you see the 'Listening...' prompt")
                Debug.MessageBox("Say 'goodbye' as a response to end the conversation")
                repository.isFirstConvo = false
            EndIf
            ; The mic really does open here, but not instantly - measured 2.1s to
            ; 7.9s from grabbing an NPC to the microphone actually listening, median
            ; 3.1s. So the cue cannot simply be removed or the player talks into
            ; nothing and wonders why nobody answers.
            ;
            ; A sound says the same thing without a wall of text across the view,
            ; which in VR sits between you and the person you are talking to. Set
            ; sListeningCue in the repository to fall back to the notification.
            if _isRadioCall
                ; The switchboard's own greeting is the cue on a radio call -
                ; it asks who you want, which says "talk now" far better than
                ; a sound does, and the dialling tone has already covered the
                ; wait. A cue on top just sounds like a cough on the line.
            elseif repository.showListeningText
                Debug.Notification("Listening...")
            elseif _listeningCuePlayed
                ; Already cued this conversation. The long wait is at the start - once
                ; talking, the mic reopens straight after each line and a cue every turn
                ; just sounds like the character has a cough.
            else
                _listeningCuePlayed = true
                ; Loaded from MantellaCue.esp rather than a vanilla form: both
                ; GetFormFromFile and GetForm returned None for the VATS sound, while
                ; GetFormFromFile against a mod plugin is the pattern already working
                ; for other mods' plugins.
                ; Fallout 4 is SNDR-based; SOUN is the legacy record and does NOT cast to the
                ; Papyrus Sound type - the trace showed formResolved=true with
                ; soundResolved=false, i.e. the record loaded but was the wrong type.
                ; 0x800 is the SNDR descriptor, 0x801 the SOUN wrapper.
                Sound listeningCue = Game.GetFormFromFile(0x00000800, "MantellaCue.esp") as Sound
                ; Separate "record not found" from "found but not a Sound": resolve as a
                ; plain Form first. If the Form is None the plugin is not being read at
                ; all; if the Form resolves but the Sound cast does not, the record type
                ; or the cast is the problem.
                Form cueForm = Game.GetFormFromFile(0x00000801, "MantellaCue.esp")
                Form cueDesc = Game.GetFormFromFile(0x00000800, "MantellaCue.esp")
                Debug.Trace("[Mantella][CUE] showText=" + repository.showListeningText +                     " soundResolved=" + (listeningCue as bool) +                     " formResolved=" + (cueForm as bool) +                     " descResolved=" + (cueDesc as bool) +                     " formId=" + cueForm)
                if listeningCue
                    int cueInstance = listeningCue.Play(playerRef)
                    Debug.Trace("[Mantella][CUE] played instance=" + cueInstance)
                else
                    ; Never leave the player with no cue at all.
                    Debug.Notification("Listening...")
                endif
            endif
            ; (vision: no capture here - see ContinueConversation, on request only)
            if repository.allowFunctionCalling
                repository.resetFunctionInferenceNPCArrays()
                repository.UpdateFunctionInferenceNPCArrays(repository.GetFunctionInferenceActorList())
            endif   
            sendRequestForVoiceTranscribe()
            repository.ResetEventSpamBlockers()  ;reset spam blockers to allow the Listener Script to pick up on those again
            
        Else
            If repository.isFirstConvo
                Debug.MessageBox("Use the 'H' key to enter your response")
                Debug.MessageBox("You can also use the 'Y' key to send events to the LLM")
                Debug.MessageBox("Type 'goodbye' as a response to end the conversation")
                repository.isFirstConvo = false
            Endif
            Debug.Notification("Awaiting player text input...")
            _does_accept_player_input = True
        EndIf

    elseIf (nextAction == mConsts.KEY_REQUESTTYPE_TTS) 
        string transcribe = F4SE_HTTP.getString(handle, mConsts.KEY_TRANSCRIBE, "*Complete gibberish*")
        ; (vision: captured above only if this reply carried the request)
        if repository.allowFunctionCalling
            repository.resetFunctionInferenceNPCArrays()
            repository.UpdateFunctionInferenceNPCArrays(repository.GetFunctionInferenceActorList())
        endif
        ; (v189) open mic: these words call in someone who is not in the conversation (the server says who). They
        ; are added before the words go back, so it is the one called who answers, not those already in it.
        ; (v196) everyone the line calls, at one go: one round trip each held "Hey guys" up 1.3 s a person
        int[] callsInAll = F4SE_HTTP.getIntArray(handle, "mantella_open_mic_joins")
        int callsIn = F4SE_HTTP.getInt(handle, "mantella_open_mic_join", 0)
        if callsInAll && callsInAll.Length > 0 && OpenMicJoinAll(transcribe, callsInAll)
        elseif callsIn != 0 && OpenMicJoin(transcribe, Game.GetForm(callsIn) as Actor)
        else
            sendTranscriptWithEvents(transcribe)
        endif
        if repository.showListeningText
            Debug.Notification("Thinking...")
        endif
        
        repository.ResetEventSpamBlockers()  ;reset spam blockers to allow the Listener Script to pick up on those again
    elseIf(nextAction == mConsts.KEY_REPLYTYPE_ENDCONVERSATION)
        CleanupConversation()
    endIf
endFunction

function RequestContinueConversation()
    if _hasBeenStopped ==false
        int serialAtBuild = repository.convSerial
        ; Drop participants abandoned in another cell BEFORE the actor list is
        ; serialised. This function existed for exactly that and was never
        ; called from anywhere - an NPC left at a settlement stayed in the
        ; conversation for the whole journey and "remembered" all of it.
        ; 4000 units is ~50 m: far past speaking range, but roomy enough that a
        ; companion lagging through a loading door is not culled.
        float tBuild = ProfNow()
        PurgeDeadParticipants()
        RemoveDistantParticipants(4000.0)
        float t = ProfLog("continue: purge + distant participants", tBuild)
        int handle = F4SE_HTTP.createDictionary()
        F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_CONTINUECONVERSATION)
        if _patcherFailures > 0
            F4SE_HTTP.setInt(handle, "mantella_patcher_failures", _patcherFailures)
        endif
        ; (v173) The first turn after the start is built with no line playing to hide it behind, and rebuilt every
        ; actor and the whole context the start had sent a moment before: 3 s more before the mic opened. It sends
        ; the events alone; the server keeps the start's actors and context. Every later turn is built in full,
        ; while the line plays.
        float sinceFull = Utility.GetCurrentRealTime() - _lastFullRequestAt
        bool firstTurn = !_firstContinueSent && sinceFull >= 0.0 && sinceFull < 10.0
        _firstContinueSent = true
        ; (v175) More of the same reply follows this line: the server answers this request from the reply, and reads
        ; nothing it carries until the reply is over. Every line rebuilt everyone and the whole context (about 3 s), and
        ; after a short line the next waited for the build. The events go alone; the reply's last line is followed by the
        ; full build, which the next reply is made from. Not when someone joined or left since the last full request.
        bool midReply = _moreLinesFollow && _castGenAtFull == _castGen && sinceFull >= 0.0
        _moreLinesFollow = false
        ; (v183) A quiet turn: the player said nothing and the server hands the turn to another character with no line
        ; yet. Nothing plays to hide a build behind, and the full request sent while the last line played still holds;
        ; rebuilding every actor and the whole context again held the next speaker up by ~4 s. Not when someone joined
        ; or left since that request.
        bool quietTurn = _lineEndsAt < Utility.GetCurrentRealTime() && _castGenAtFull == _castGen && sinceFull >= 0.0 && sinceFull < 20.0
        ; (v195) The line playing is shorter than the last full build took: built now, the build would still be running
        ; when the line ends, and the next line or the player's turn would wait for it. A recent full request stands.
        float sinceComplete = Utility.GetCurrentRealTime() - _lastCompleteRequestAt
        bool shortLine = _castGenAtFull == _castGen && sinceComplete >= 0.0 && sinceComplete < FULL_REQUEST_FRESH_SECONDS && (_lineEndsAt - Utility.GetCurrentRealTime()) < _fullBuildSeconds
        ; (v198) The first line after the player's words: nothing plays to hide a build behind.
        bool playerTurn = _playerJustSpoke && _castGenAtFull == _castGen && sinceComplete >= 0.0 && sinceComplete < PLAYER_TURN_FRESH_SECONDS
        _playerJustSpoke = false
        bool eventsOnly = firstTurn || midReply || quietTurn || shortLine || playerTurn
        if eventsOnly
            if firstTurn && repository.allowTrackPlayerState
                AddIngameEvent(repository.constructPlayerState())
            endif
            int handleContext = F4SE_HTTP.createDictionary()
            F4SE_HTTP.setBool(handleContext, "mantella_events_only", true)
            F4SE_HTTP.setStringArray(handleContext, mConsts.KEY_CONTEXT_INGAMEEVENTS, _ingameEvents)
            ; (v198) the aircraft as it is now: the picture the server keeps may be from before it landed
            int handleAircraft = F4SE_HTTP.createDictionary()
            AddAircraftNow(handleAircraft)
            F4SE_HTTP.setNestedDictionary(handleContext, mConsts.KEY_CONTEXT_CUSTOMVALUES, handleAircraft)
            F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_CONTEXT, handleContext)
            ClearIngameEvent()
            if _profile && playerTurn
                Debug.Trace("[Mantella][T] continue: the first line after the player's words - the events alone, the full build " + ((sinceComplete * 1000.0) as int) + " ms ago stands")
            elseif _profile && firstTurn
                Debug.Trace("[Mantella][T] first turn: the events alone, " + ((sinceFull * 1000.0) as int) + " ms after the start")
            elseif _profile && midReply
                Debug.Trace("[Mantella][T] continue: more of the reply follows - the events alone")
            elseif _profile && quietTurn
                Debug.Trace("[Mantella][T] continue: quiet turn, the full request " + ((sinceFull * 1000.0) as int) + " ms ago stands - the events alone")
            elseif _profile
                Debug.Trace("[Mantella][T] continue: the line is too short to hide the build (" + ((_fullBuildSeconds * 1000.0) as int) + " ms last time), the full request " + ((sinceFull * 1000.0) as int) + " ms ago stands - the events alone")
            endif
        else
            float tFull = Utility.GetCurrentRealTime()
            AddCurrentActorsAndContext(handle)
            _fullBuildSeconds = Utility.GetCurrentRealTime() - tFull
            _lastCompleteRequestAt = Utility.GetCurrentRealTime()
        endif
        if _allowTopicSwitching
            int nextTopicInfo = GetNextTopicID()
            F4SE_HTTP.setInt(handle, mConsts.KEY_CONTINUECONVERSATION_TOPICINFOFILE, nextTopicInfo)
            _lastTopicInfo = nextTopicInfo
        endif
        if(_extraRequestActions && _extraRequestActions.Length > 0)
            ;Debug.Trace("_extraRequestActions contains items. Sending them along with continue!")
            F4SE_HTTP.setStringArray(handle, mConsts.KEY_REQUEST_EXTRA_ACTIONS, _extraRequestActions)
            ClearExtraRequestAction()
            ;Debug.Trace("_extraRequestActions got cleared. Remaining items: " + _extraRequestActions.Length)
        endif
        ; The request above was built while the current line played; send it
        ; only once the line has ended, so lines never overlap and the build
        ; time is hidden behind the audio instead of added to it.
        float remaining = _lineEndsAt - Utility.GetCurrentRealTime()
        ProfLog("continue: BUILD TOTAL", tBuild)
        if _profile
            if remaining > 0.0
                Debug.Trace("[Mantella][T] continue: built " + ((remaining * 1000.0) as int) + " ms before the line ends - waiting")
            elseif remaining > -60.0
                Debug.Trace("[Mantella][T] continue: build OVERRAN the line by " + ((-remaining * 1000.0) as int) + " ms")
            else
                Debug.Trace("[Mantella][T] continue: no line playing")
            endif
        endif
        if remaining > 0.0
            Utility.Wait(remaining)
        endif
        if _hasBeenStopped || serialAtBuild != repository.convSerial
            ; ended while this request was being built or the line played out (and perhaps another
            ; begun): the server has no conversation for it any more and answered with an error
            Debug.Trace("[Mantella] continue not sent: the conversation ended meanwhile")
            return
        endif
        ; (v170) the crouch as the line ends, not as the request was built: words the player says over the line are
        ; answered from this request, and without it the reply went out on the crouch of the last player turn
        if repository.allowTrackPlayerState
            F4SE_HTTP.setString(handle, mConsts.KEY_PLAYER_STATE_LINE, repository.CrouchStateLine())
        endif
        t = ProfNow()
        sendHTTPRequest(handle,mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_CONTINUECONVERSATION)
        if !eventsOnly
            MarkFullRequestSent()
        endif
        ProfLog("continue: sent (send call)", t)
    endif
endFunction

function ProcessNpcSpeak(int handle)
    string speakerName = F4SE_HTTP.getString(handle, mConsts.KEY_ACTOR_SPEAKER, "Error: No speaker transmitted for action 'NPC talk'")
    Actor speaker = none
    bool isNarration = False
    float lineDuration = 0
    ; During a radio call the flag is a DELIVERY channel, not narration:
    ; in-head Say is silent in VR (tested), which is exactly right for a
    ; remote caller - no in-world speaker, while KEY_ACTOR_DURATION still
    ; paces the line. The audible line is played in-ear by the Python side.
    if _useNarrator || _isRadioCall
        isNarration = F4SE_HTTP.getBool(handle, mConsts.KEY_ACTOR_ISNARRATION, false) as bool
    endIf
    ; The caller in sight says the call's line out loud: on a call the game's copy of the line is silent (the
    ; voice plays in the player's ear) but carries the lip data, so their own mouth moves with it. In the head
    ; the line is the player's and no mouth moves - the earlier swap in NpcSpeak looked for the hidden relay as
    ; the speaker, which a call line never is by then.
    ; Someone who joined the call from beside the player is a participant of their own: their line is theirs
    ; to say, with the same silent copy and lips, and never goes to the caller or into the head.
    Actor callerInView = None
    if _isRadioCall && isNarration
        Actor present = GetActorInConversation(speakerName)
        if present && present != playerRef && present != _radioRelay
            if present.Is3DLoaded() && !present.IsDead() && present.GetDistance(playerRef) < RADIO_LIPS_UNITS \
                    && !IsBusySinger(present)
                callerInView = present
            endif
        else
            callerInView = CalleeInView()
        endif
    endif
    if callerInView
        speaker = callerInView
        speakerName = speaker.GetDisplayName()
        isNarration = false
        Debug.Trace("[Mantella][Radio] " + speakerName + " is in view - says the call's line")
    elseif isNarration
        ;speaker = Narrator.GetReference() as Actor
        speaker = playerRef ;Using player ref due to issues with narrator
        speakerName = "MantellaNarrator"
        ;Debug.Notification("Using Narrator.")
    ; If actor is already loaded, do not load again from actors list
    else
        speaker = GetActorInConversation(speakerName)
    endIf
    ; The server measures every voice file and sends its length. Used to
    ; be read for narration only; speech lines paced themselves on the
    ; IsTalking spell instead, and that wait ran a FIXED ~9 s per line
    ; whatever the line's length, for 3-5 s of audio.
    ; A three-sentence reply took half a minute with dead air between the
    ; sentences.
    lineDuration = F4SE_HTTP.getFloat(handle, mConsts.KEY_ACTOR_DURATION, 0)
    float t = ProfNow()

    if speaker != none
        Actor spokenTo = GetActorSpokenTo(speaker)
        if callerInView
            spokenTo = playerRef
        endif
        t = ProfLog("speak: find speaker + spoken to", t)
        if lineDuration <= 0
            ; Older server, no length sent: fall back to the spell.
            WaitForNpcToFinishSpeaking(speaker, _lastNpcToSpeak,-1)
        endif
        string lineToSpeakError = "Error: No line transmitted for actor to speak"
        string lineToSpeak = F4SE_HTTP.getString(handle, mConsts.KEY_ACTOR_LINETOSPEAK, "Error: No line transmitted for actor to speak")
        ;float duration = F4SE_HTTP.getFloat(handle, mConsts.KEY_ACTOR_DURATION, 0)
        string[] actions = F4SE_HTTP.getStringArray(handle, mConsts.KEY_ACTOR_ACTIONS)

        int topidID = F4SE_HTTP.getInt(handle, mConsts.KEY_CONTINUECONVERSATION_TOPICINFOFILE,1)
        t = ProfLog("speak: read line", t)
        RaiseActionEvent(speaker, lineToSpeak, actions, handle)
        int actionCount = 0
        if actions
            actionCount = actions.Length
        endif
        t = ProfLog("speak: actions (" + actionCount + ")", t)
        if lineToSpeak != lineToSpeakError
            Topic topicToUse = GetTopicToUse(topidID)
            NpcSpeak(speaker, lineToSpeak, topicToUse, isNarration, lineDuration, spokenTo)
            ProfLog("speak: topic + patch + look + Say", t)
        endif

        if speaker != playerRef
            _lastNpcToSpeak = speaker
        EndIf
    endIf
endFunction

; (v76) Should this actor have no recorded lines of their own once Mantella's line is said?
; True for anyone who carries the game's DefaultNoTalkingVoice as their override when we get
; to them (an override shows through GetVoiceType), and for Flyable Personal Vertibird's
; pilot: FPV gives the pilot that voice only once, when the pilot is made and its "Pilot's
; Voice" setting is None, and until v75 Mantella's own override wiped it at his first line.
; (v77) The pilot counts whatever that setting says. v76 asked for None; the save had
; Standard, and the pilot Mantella speaks for still shouted combat barks in the game's
; stock voice. A pilot with a Mantella voice has
; no use for recorded lines in another one.
VoiceType _noTalkingVoice
Actor[] _notPilotLogged
bool Function StaysSilent(Actor who)
    if !_noTalkingVoice
        _noTalkingVoice = Game.GetFormFromFile(0x00129A8B, "Fallout4.esm") as VoiceType   ; DefaultNoTalkingVoice
    endif
    if !_noTalkingVoice || !who
        return false
    endif
    if !_silenced
        _silenced = new Actor[0]
    endif
    if !_notPilotLogged
        _notPilotLogged = new Actor[0]
    endif
    ; (v149) by FPV's own pilot script first: the aircraft links found nothing for the pilot at times, and
    ; the pilot kept the game's combat barks ("at load ... not silenced")
    if IsFpvPilot(who)
        if _silenced.Find(who) < 0
            _silenced.Add(who)
            Debug.Trace("[Mantella][Voice] " + who.GetDisplayName() + " pilots a vertibird: no recorded lines of his own (override was " + who.GetVoiceType() + ")")
        endif
        return true
    endif
    ; (v136) Linked to an aircraft but not recognised as its pilot - the case where a pilot keeps the
    ; game's combat barks: what the links say, once per actor per session
    Keyword crewLink = Game.GetForm(0x000F8FDF) as Keyword                  ; LinkVehicle
    if crewLink && who.GetLinkedRef(crewLink) && _notPilotLogged.Find(who) < 0
        _notPilotLogged.Add(who)
        Debug.Trace("[Mantella][Voice] " + who.GetDisplayName() + " rides an aircraft but is not taken for its pilot: " \
                    + PilotLinks(who))
    endif
    ; (v80) Not a pilot (any more): the silent voice comes off. It used to be read as
    ; "silenced on purpose" forever - Mantella's own override answered the first test, so
    ; a pilot FPV replaced stayed mute for the rest of the save.
    ; Someone born with the silent voice keeps it: clearing the override changes nothing.
    int was = _silenced.Find(who)
    if was >= 0
        _silenced.Remove(was)
    endif
    if who.GetVoiceType() == _noTalkingVoice
        who.SetOverrideVoiceType(none)
        if who.GetVoiceType() == _noTalkingVoice
            return true
        endif
        Debug.Trace("[Mantella][Voice] " + who.GetDisplayName() + " no longer pilots a vertibird: own voice back (" + PilotLinks(who) + ")")
    endif
    return false
EndFunction

; (v136) The pilot was put on the silent voice only after his first Mantella line: from a load until then the
; game's own combat barks came through whenever FPV's "Pilot's Voice" setting gives him one. The aircraft's
; pilot - FPV's own link - is silenced as soon as the aircraft is watched, the voice he had logged.
Function SilencePilotAtLoad(ObjectReference bird)
    Keyword linkPilot = Game.GetFormFromFile(0x80E, "FPVertibird.esp") as Keyword      ; FPVLinkPilot: aircraft -> pilot
    if !bird || !linkPilot
        return
    endif
    Actor pilot = bird.GetLinkedRef(linkPilot) as Actor
    if !pilot || pilot.IsDead() || !StaysSilent(pilot)
        Debug.Trace("[Mantella][Voice] at load: aircraft " + bird + " pilot " + pilot + " - not silenced")
        return
    endif
    VoiceType was = pilot.GetVoiceType()
    pilot.SetOverrideVoiceType(_noTalkingVoice)
    Debug.Trace("[Mantella][Voice] at load: pilot " + pilot.GetDisplayName() + " silenced (voice was " + was + ")")
EndFunction

; What the aircraft links say about this actor, for the log.
String Function PilotLinks(Actor who)
    Keyword vehicleLink = Game.GetForm(0x000F8FDF) as Keyword
    Keyword linkPilot = Game.GetFormFromFile(0x80E, "FPVertibird.esp") as Keyword
    Keyword current = Game.GetFormFromFile(0x84F, "FPVertibird.esp") as Keyword
    if !vehicleLink || !linkPilot || !current
        return "no FPV keywords"
    endif
    ObjectReference own = who.GetLinkedRef(vehicleLink)
    ObjectReference players = playerRef.GetLinkedRef(current)
    String s = "own aircraft " + own
    if own
        s += " flown by " + own.GetLinkedRef(linkPilot)
    endif
    s += ", player's aircraft " + players
    if players
        s += " flown by " + players.GetLinkedRef(linkPilot)
    endif
    return s
EndFunction
Actor[] _silenced

; (v80) Everyone silenced as a pilot who no longer is one gets their voice back.
Function ReleaseFormerPilots()
    if !_silenced
        _silenced = new Actor[0]
        return
    endif
    int i = _silenced.Length - 1
    while i >= 0
        Actor who = _silenced[i]
        if !who || who.IsDeleted()
            _silenced.Remove(i)
        elseif !IsFpvPilot(who)
            StaysSilent(who)
        endif
        i -= 1
    endwhile
EndFunction

; (v78) The aircraft this actor is the pilot of, or None. Flyable Personal
; Vertibird links its crew to the aircraft with the GAME's own LinkVehicle
; keyword (Fallout4.esm 000F8FDF - read from the mod's script properties),
; and the aircraft back to its pilot with FPVLinkPilot (0x80E). Until v77
; the crew link was looked up as FPV_LinkVertibird (0x9E1), a keyword no
; script of the mod uses: the lookup never matched, so the pilot was never
; recognised - his recorded combat lines came back after every Mantella line
; (v76, v77), and "the pilot is in this conversation" was never true.
; LinkVehicle alone is not enough: companions riding along carry it too.
; A Flyable Personal Vertibird pilot: FPV puts its own pilot script on them. The aircraft links alone missed
; the pilot at times (on the ground, after a load), and the pilot then took the conversation package.
bool Function IsFpvPilot(Actor who)
    if !who
        return false
    endif
    if who.CastAs("FPVertibird:FPVPilotScript")
        return true
    endif
    return BirdPilotedBy(who) != None
EndFunction

ObjectReference Function BirdPilotedBy(Actor who)
    if !who
        return None
    endif
    Keyword vehicleLink = Game.GetForm(0x000F8FDF) as Keyword                          ; LinkVehicle: crew -> aircraft
    Keyword linkPilot = Game.GetFormFromFile(0x80E, "FPVertibird.esp") as Keyword      ; FPVLinkPilot: aircraft -> pilot
    if !vehicleLink || !linkPilot
        return None
    endif
    ObjectReference bird = who.GetLinkedRef(vehicleLink)
    if bird && bird.GetLinkedRef(linkPilot) == who
        return bird
    endif
    ; After the crew has got out and back in, the pilot's own link to the aircraft can be gone while
    ; the aircraft still names him as its pilot: ask the aircraft the player last boarded.
    Keyword current = Game.GetFormFromFile(0x84F, "FPVertibird.esp") as Keyword   ; FPVCurrent: player -> aircraft
    ObjectReference playersBird = None
    if current
        playersBird = playerRef.GetLinkedRef(current)
    endif
    if playersBird && playersBird != bird && playersBird.GetLinkedRef(linkPilot) == who
        return playersBird
    endif
    return None
EndFunction

; The person on the other end of a call when they are close enough to be seen talking: loaded, alive, within
; RADIO_LIPS_UNITS and not singing. None otherwise (the usual case: a caller somewhere else).
Actor Function CalleeInView()
    Actor callee = repository.GetRadioCallee()
    if callee && callee != playerRef && callee.Is3DLoaded() && !callee.IsDead() \
            && callee.GetDistance(playerRef) < RADIO_LIPS_UNITS && !IsBusySinger(callee)
        return callee
    endif
    return None
EndFunction

; (v177) Closing the workshop cut the companion's line short. The game's WorkshopScript starts
; WorkshopCompanionWhileBuildingScene for the companion when the workshop opens and stops it when it closes, and
; stopping a scene ends the dialogue of everyone in it (measured: Scene.Stop -> EndAllSceneDialogue cleared the
; companion's line timer at the close, 5 of 5; settlers were never cut). Stopped here instead, just before a line
; is said - when none plays - and only while the companion is in this conversation; the close finds it stopped.
; The companion then follows as usual in workshop mode rather than idling by the workbench.
Function EndWorkshopCompanionScene()
    Scene s = Game.GetFormFromFile(0x1D907A, "Fallout4.esm") as Scene          ; WorkshopCompanionWhileBuildingScene
    if !s || !s.IsPlaying()
        return
    endif
    WorkshopParentScript wp = Game.GetFormFromFile(0x2058E, "Fallout4.esm") as WorkshopParentScript
    Actor companion = None
    if wp
        companion = wp.CompanionAlias.GetActorRef()
    endif
    if companion && IsActorInConversation(companion)
        s.Stop()
        Debug.Trace("[Mantella] the workshop's companion scene stopped before a line: " + companion.GetDisplayName() + " is in the conversation")
    endif
EndFunction

function NpcSpeak(Actor actorSpeaking, string lineToSay, Topic topicToUse, bool isSpokenByNarrator, float duration, Actor actorToSpeakTo)
    if IsBusySinger(actorSpeaking)
        Debug.Trace("[Mantella][Line] " + actorSpeaking.GetDisplayName() + " is singing - line not said")
        _lineEndsAt = Utility.GetCurrentRealTime() + 0.1
        return
    endif
    ; (v197) Blank text is never patched or said. A line of nothing but spaces reached the game once: the patcher
    ; failed on it and on every line after ("does not match last usage") - old audio played in new mouths, and the
    ; game crashed minutes later.
    ; (plain comparisons, not the patcher's whitespace helper: the scripts use that helper outside VR only)
    if lineToSay == "" || lineToSay == " " || lineToSay == "  " || lineToSay == "   " || lineToSay == "    "
        Debug.Trace("[Mantella][Line] " + actorSpeaking.GetDisplayName() + " was handed a line with no words - not said")
        _lineEndsAt = Utility.GetCurrentRealTime() + 0.1
        return
    endif
    ; (v76) read before the override below replaces whatever voice they had
    bool keepSilent = StaysSilent(actorSpeaking)
    actorSpeaking.SetOverrideVoiceType(MantellaVoice)                       ;Force every line to 'MantellaVoice00'

    int ret = TopicInfoPatcher.PatchTopicInfo(topicToUse, lineToSay)          ;Patch the in-memory text to the new value
    if ret != 0
        Debug.Trace("Patcher returned " + ret);                              ; Logged only, no in-game notification
        _patcherFailures += 1
    Endif
    if !isSpokenByNarrator
        actorSpeaking.SetLookAt(actorToSpeakTo)
        AllSetLookAt(actorSpeaking)
    endif
    EndWorkshopCompanionScene()     ; (v177) now, while no line plays - not at the workshop's close, mid-line
    actorSpeaking.Say(topicToUse, abSpeakInPlayersHead=isSpokenByNarrator)
    if keepSilent
        ; (v76) someone silenced on purpose stays silenced: clearing the override here gave
        ; them their recorded lines back (FPV's pilot shouting combat barks in a voice
        ; that is not his, although the mod's "Pilot's Voice" was set to None)
        actorSpeaking.SetOverrideVoiceType(_noTalkingVoice)
    else
        actorSpeaking.SetOverrideVoiceType(none)
    endif
    ; (v72) a bar singer's song lines play in their own voice type: give it back
    Quest singers = Game.GetFormFromFile(0x00000800, "MantellaBarSingers.esp") as Quest
    if singers
        ScriptObject barSingers = singers.CastAs("MantellaBarSingers")
        if barSingers
            Var[] args = new Var[1]
            args[0] = actorSpeaking
            barSingers.CallFunctionNoWait("ApplyVoiceFor", args)
        endif
    endif

    ; Wait out the line itself, then ask for the next one. A hair over the
    ; measured length: Say takes a moment to start the audio, and a second
    ; Say on the same actor while the first is still playing cuts it off.
    float durationAdjusted = duration + 0.1
    if(durationAdjusted < 0)
        durationAdjusted = 0
    endIf
    Debug.Trace("[Mantella][Line] " + actorSpeaking.GetDisplayName() + " " + duration + " s")
    ; Not waited here: the next request is built while this line plays and
    ; RequestContinueConversation holds it until the line has ended.
    _lineEndsAt = Utility.GetCurrentRealTime() + durationAdjusted
endfunction

string function GetActorName(actor actorToGetName)
    string actorName = actorToGetName.GetDisplayName()
    int actorID = actorToGetName.GetFactionRank(MantellaConversationParticipantsFaction)
    if actorID > 0
        actorName = actorName + " " + actorID
    endIf
    return actorName
endFunction

Actor function GetActorInConversation(string actorName)
    int i = 0
    While i < Participants.GetSize()
        Actor currentActor = Participants.GetAt(i) as Actor
        if GetActorName(currentActor) == actorName
            return currentActor
        endIf
        i += 1
    EndWhile
    return none
endFunction

Function SetIsTalking(bool isTalking)
    _isTalking = isTalking
EndFunction

bool Function GetIsTalking()
    return _isTalking
EndFunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       End conversation      ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function EndConversation()
    ; Conversations have ended for no visible reason and nothing recorded who
    ; asked. Papyrus only logs errors, and this function is reachable from the
    ; player's own end action, the LLM's end action, an actor dying, a load, a
    ; location change, and participants dropping below two — indistinguishable
    ; after the fact. TraceStack prints the caller, so the next occurrence names
    ; itself in Papyrus.0.log. Remove once the cause is known.
    Debug.TraceStack("[Mantella] EndConversation called")
    ; add-on packs hear that the conversation is ending (what they run with it can end with it)
    Var[] noArgs = new Var[0]
    repository.TellAddons("OnMantellaConversationEnd", noArgs)
    _pilotChart = ""
    _hasBeenStopped=true
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE,mConsts.KEY_REQUESTTYPE_ENDCONVERSATION)
    F4SE_HTTP.setFloat(handle, mConsts.KEY_ENDCONVERSATION_TIMESTAMP, Utility.GetCurrentGameTime())
    SignalEndOutOfBand()
    sendHTTPRequest(handle,mConsts.HTTP_ROUTE_MAIN,mConsts.KEY_REQUESTTYPE_ENDCONVERSATION)
EndFunction

; The end, said on a second connection as well. The main one carries one request at a time, and the
; request waiting for the player to speak stays open for up to a minute: the end sat behind it, the mic
; stayed open and the conversation went on. Sent from the collision plugin's own thread; without that
; plugin nothing is sent and the end takes the old route alone.
Function SignalEndOutOfBand()
    VRACollision.PostToMantella("mcrelease", "{\"mantella_conv_serial\": " + repository.convSerial \
        + ", \"mantella_end_timestamp\": " + Utility.GetCurrentGameTime() + "}")
EndFunction

Function CleanupConversation()
    ; The poll chain must die with the conversation. Ending from outside
    ; the HTTP path (a cull, a cast, a script stop) left _HttpPollTimer
    ; live against a dead conversation, and the orphaned poll surfaced as
    ; a spurious "HTTP Timeout" a minute or two later - the drain loop in
    ; StartConversation was covering for it.
    PollTimerActive = false
    CancelPollTimer()
    _delayedHandle=0
    repository.NPCAIPackageSelector=-1
    repository.hasPendingVisionCheck=false
    conversationIsEnding = true
    ; (v88) everyone's own face back before they leave the conversation
    repository.ResetFaces()
    ; (v89) the call's static or radio stops with it
    StopCallSound()
    ; (v103) nobody is left standing at a cup
    CancelTimer(_DrinkTimer)
    EndDrink()
    ; (v104) no move waits past the conversation; a seated companion goes back to her packages
    EndMoves()
    ; the effect and the factions come off while the participants are still known (with the list
    ; cleared first, these walked an empty list and the effect stayed on everyone)
    DispelSpellFromActorsInConversation(MantellaSpell)
    DispelSpellFromActorsInConversation(MantellaIsTalkingSpell)
    RemoveAllParticipantsFromFaction(MantellaFunctionTargetFaction)
    RemoveAllParticipantsFromFaction(MantellaFunctionSourceFaction)
    RemoveAllParticipantsFromFaction(MantellaFunctionModeFaction)
    RemoveAllParticipantsFromFaction(MantellaFunctionWhoIsSourceTargeting)
    ClearParticipants()
    ClearBuildCaches()
    ReleaseFormerPilots()
    _inSettlementNow = false
    ; (v77) the roof check's marker and readings go with the conversation
    if _coverMarker
        _coverMarker.Delete()
        _coverMarker = None
    endif
    _coverActors = new Actor[0]
    _coverValues = new int[0]
    _coverTimes = new float[0]
    ClearIngameEvent() 
    _does_accept_player_input = false
    _isTalking = false
    ClearAllFunctionTargets()
    Actor[] ActorsInCell = repository.ScanAndReturnNearbyActors(MantellaNPCCollectionQuest, MantellaNPCCollection, false)
    repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionTargetFaction)
    repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionSourceFaction)
    repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionModeFaction)
    repository.RemoveFactionFromActors(ActorsInCell,MantellaFunctionWhoIsSourceTargeting)
    If (MantellaConversationParticipantsQuest.IsRunning())
        MantellaConversationParticipantsQuest.Stop()
    EndIf  
    ;F4SE_HTTP.clearAllDictionaries() ;This is commented out because it randomly leads to issue if a Mantella conversation is prematurely ended (infamous Error : Cannot retrieve Error bug)
    _lastNpcToSpeak = none
    ; The radio relay only lives for the duration of its call. Disposed of
    ; after every participant iteration above so nothing touches a dead
    ; reference.
    DisposeOfRadioRelay()
    _isRadioCall = false
    ; The line is closed; whoever was on it is no longer "the callee". A
    ; walk they agreed to carries on regardless (it lives in the repository).
    repository.ClearRadioCallee()
    RestoreSettings()
    if _quietCleanup
        _quietCleanup = false
    elseif _playerOpened && repository.isFirstConvo
        Debug.messagebox("The conversation started but something went wrong. Make sure that Mantella.exe is running and that your filepaths are correctly set.")
        Debug.messagebox("If the problem persists, come to the discord channel and ask for help in the #issues channel (link to the discord on the Mantella Nexus page)")
    Else
        debug.notification("Conversation has ended")
    endif
    Stop()
EndFunction

Function DispelSpellFromActorsInConversation(Spell SpellToDispel)
    int i=0
    
    While i < Participants.GetSize()
        Actor actorToDispel = Participants.GetAt(i) as actor
        actorToDispel.DispelSpell(SpellToDispel)
        i += 1
    EndWhile
Endfunction

Function RemoveAllParticipantsFromFaction(faction factionToRemove)
    int i=0
    
    While i < Participants.GetSize()
        Actor actorToRemove = Participants.GetAt(i) as actor
        actorToRemove.SetFactionRank(factionToRemove,0)
        actorToRemove.RemoveFromFaction(factionToRemove)
        i += 1
    EndWhile
Endfunction

function OnHttpReplyReceived(int typedDictionaryHandle)
    string replyType = F4SE_HTTP.getString(typedDictionaryHandle, mConsts.KEY_REPLYTYPE ,"error")
    ; (v86) the answer to an incoming-call check, picked off the shared queue by this
    ; conversation's polling: take the ring, then go on waiting for this conversation's reply
    if replyType == "mantella_incoming_call" || replyType == "mantella_incoming_none"
        HandleIncomingReply(typedDictionaryHandle)
        SetPolling()
        return
    endif
    ; (v154) the load check's or the rollback's answer, same treatment
    if IsLoadCheckReply(replyType)
        HandleLoadCheckReply(typedDictionaryHandle)
        SetPolling()
        return
    endif
    ; (v156) the server's receipt for an arrival: nothing to act on, this conversation's own reply is still due
    if replyType == mConsts.KEY_REPLYTYPE_ARRIVAL
        SetPolling()
        return
    endif
    ; A reply to a request of an earlier conversation, read only now (its request was still open when that
    ; conversation closed): taken for this one's, its end or its error closed the new conversation.
    int replySerial = F4SE_HTTP.getInt(typedDictionaryHandle, "mantella_conv_serial", -1)
    if replySerial != -1 && replySerial != repository.convSerial
        Debug.Trace("[Mantella] reply of an earlier conversation dropped (" + replySerial + ", now " + repository.convSerial + "): " + replyType)
        SetPolling()
        return
    endif
    IF replyType == mConsts.KEY_REPLYTTYPE_INITCOMPLETED
        _shouldRespond = false
    ElseIf (replyType != "error")
        _shouldRespond = true
        if _hasBeenStopped && replyType != mConsts.KEY_REPLYTYPE_ENDCONVERSATION
            ; The end request is in flight and this is the answer to an
            ; EARLIER request - the silence poll's no-op npc_talk, sent in
            ; just before something else ended the conversation.
            ; Acting on it set up no further poll (every continuation is
            ; gated on _hasBeenStopped), the end reply was never read, the
            ; quest stayed running, and the next talk showed "already in a
            ; conversation" until the player ended it by hand. Keep polling
            ; for the end reply instead; the timeout still cleans up.
            Debug.Trace("[Mantella] " + replyType + " after EndConversation - waiting for the end reply")
            SetPolling()
            return
        endif
        ContinueConversation(typedDictionaryHandle)
    Else
        string errorMessage = F4SE_HTTP.getString(typedDictionaryHandle, "mantella_message","Error: Could not retrieve error message")
        ; a radiant start the server refuses comes round on a timer: no message for it
        if !F4SE_HTTP.hasKey(typedDictionaryHandle, "mantella_quiet_error")
            Debug.Notification(errorMessage)
        endif
        ; the reason is on screen and the server answered, so the "is Mantella.exe running" boxes do not apply
        _quietCleanup = true
        CleanupConversation()
    EndIf
endFunction

; Send a request to Mantella app and setup polling if enabled
Function sendHTTPRequest(int handle, string route, string request)
    F4SE_HTTP.setInt(handle, "mantella_conv_serial", repository.convSerial)
    if _shouldRespond
        F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, route)
        if _profile
            _pollSentAt = Utility.GetCurrentRealTime()
            _pollLastAt = _pollSentAt
            _pollCount = 0
            _pollLongest = 0.0
            _pollGaps = ""
            _pollLates = ""
            _pollHandleMs = ""
        endif
    else
        _shouldRespond = true
    endIf

    ; Set two minute timeout, enough for LLM retries
    ; (v184) the version check's VR flag too: HttpPolling is set once at load, and the polls ran at the flat-screen
    ; 0.5 s (measured ~555 ms apart with the cancel at 10 ms) although VR asks for 0.1 s
    if HttpPolling || repository.isFO4VR                 ; Used for FO4VR
        ; (v177) every 0.1 s: at 0.3 s a ready answer waited 0.3-0.5 s to be picked up (median 510 ms once the server
        ; answered in 12 ms). The timeout counts polls: three times as many, the same seconds as before.
        HttpTimeout = (repository.HTTPTimeOutHolotapeValue*4.8) as int        ; should be in config, multiplied by 4.8 to compensation the HTTP period
        HttpPeriod = 0.1
    Else
        HttpPeriod = 0.5           ; Secondary data check, sometimes signal keystroke gets lost :-(
        HttpTimeout = repository.HTTPTimeOutHolotapeValue
    EndIf
    SetPolling()
EndFunction

int Function CheckForHttpReply()                   ; Retrieve messages from Mantella app, if available
    float tHandle = ProfNow()
    int handle = F4SE_HTTP.GetHandle()
    if _profile && _pollCount <= 8
        _pollHandleMs += " " + (((Utility.GetCurrentRealTime() - tHandle) * 1000.0) as int)
    endif
    If handle != -1
        PollTimerActive = false
        CancelPollTimer()
        if handle >= 100000                         ; Used to indicate error
            OnHttpErrorReceived(handle - 100000)
        Else
            repository.NoteServerAnswered()
            float t = ProfNow()
            if _profile
                Debug.Trace("[Mantella][T] reply read: " + F4SE_HTTP.getString(handle, mConsts.KEY_REPLYTYPE, "?"))
                Debug.Trace("[Mantella][T] poll: read at poll " + _pollCount + ", " + (((t - _pollSentAt) * 1000.0) as int) + " ms after the send; gaps (ms):" + _pollGaps + "; longest " + ((_pollLongest * 1000.0) as int) + "; period " + ((HttpPeriod * 1000.0) as int) + " ms, HttpPolling " + HttpPolling + ", VR " + repository.isFO4VR + ", game " + repository.currentFO4version)
                Debug.Trace("[Mantella][T] poll split: timer late (ms):" + _pollLates + "; GetHandle (ms):" + _pollHandleMs)
            endif
            OnHttpReplyReceived(handle)
            ProfLog("reply: HANDLED (incl. the next request's build and the wait for the line)", t)
        Endif
    Else
        SetPolling()
    EndIf
    return handle
EndFunction

; (v183) the only cancel of the reply poll: skipped when no poll timer is pending
Function CancelPollTimer()
    if _pollTimerPending
        CancelTimer(_HttpPollTimer)
        _pollTimerPending = false
    endif
EndFunction

Function SetPolling()                           ; Set timer for next message check
    HttpTimeout -= 1
    PollTimerActive = true
    If HttpTimeout > 0 
        CancelPollTimer()
        StartTimer(HttpPeriod, _HttpPollTimer)
        _pollTimerPending = true
        if _profile
            _pollSetAt = Utility.GetCurrentRealTime()
        endif
    Else
        Debug.Trace("[Mantella] no reply from the server before the timeout - the conversation is closed here")
        repository.NoteServerSilent()
        CleanupConversation()
    Endif
EndFunction

; F4SE_HTTP signals us that data is ready by sending a 0x97 keycode
Event OnKeyDown(int keycode)
    if keycode == 0x97 && !HttpPolling                ; 0x97 = Signal from F4SE_HTTP
        int gotData = CheckForHttpReply()
    EndIf
EndEvent

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Timer Management    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
Event Ontimer( int TimerID)
    If TimerID == _ProbeTimer
        ProbeStep()
        return
    endif
    If TimerID == _DrinkTimer
        EndDrink()
        return
    endif
    If TimerID == _MoveTimer
        ; (v104) its own thread: the walk is latent
        RunMove()
        return
    endif
    If TimerID==_PlayerTextInputTimer ;Spacing out the input send to avoid catching the interface
        sendRequestForPlayerInput(_PlayerTextInput)
        _does_accept_player_input = False
        repository.ResetEventSpamBlockers() ;reset spam blockers to allow the Listener Script to pick up on those again
        if repository.showListeningText
            Debug.Notification("Thinking...")
        endif
    elseif TimerID>=RestartLootTimer && TimerID<=(RestartLootTimer+4) ;Checking if the timer is within bounds of a restart loot timer
        int ArrayNumberForStoredData = (TimerID-RestartLootTimer) ;Deducing the Array number from the restart timer
        actor CurrentActor = CurrentStoredParticipantData[ArrayNumberForStoredData].ActorRef
        if CurrentActor.GetFactionRank(MantellaFunctionSourceFaction) == 3 ;Check if actor is still looting
            If CurrentActor.IsOverEncumbered()
                debug.notification(CurrentActor.GetDisplayName()+" cannot scavenge anymore because they are overemcumbered.") 
                CurrentActor.setFactionRank(MantellaFunctionSourceFaction, 0) ;Setting Source Faction rank to 0 which means "wait" 
                CauseReassignmentOfParticipantAlias() ;Forcing participant to wait
            EndIf
            float currentPositionX = CurrentActor.getpositionX()
            float currentPositionY = CurrentActor.getpositionY()
            float currentPositionZ = CurrentActor.getpositionZ()      
            if currentPositionX==CurrentStoredParticipantData[ArrayNumberForStoredData].PositionX && currentPositionY==CurrentStoredParticipantData[ArrayNumberForStoredData].PositionY &&  currentPositionZ==CurrentStoredParticipantData[ArrayNumberForStoredData].PositionZ
                CauseReassignmentOfParticipantAlias() ;Forcing participant to start looting again of if they haven't moved in the last four seconds
            endif
            CurrentStoredParticipantData[ArrayNumberForStoredData].PositionX=currentPositionX
            CurrentStoredParticipantData[ArrayNumberForStoredData].PositionY=currentPositionY
            CurrentStoredParticipantData[ArrayNumberForStoredData].PositionZ=currentPositionZ
            StartTimer(4,(RestartLootTimer+ArrayNumberForStoredData)) 
        endif
    ElseIf TimerID == _HttpPollTimer  ; Used with VR, need to poll for HTTP received data
        _pollTimerPending = false       ; (v183) single-shot: it has fired, nothing left to cancel
        if PollTimerActive
            ; (v67) the timer is due HttpPeriod after it was set; a late one
            ; means this script, or Papyrus as a whole, was held up
            if _profile
                float late = Utility.GetCurrentRealTime() - _pollSetAt - HttpPeriod
                if late > 0.5
                    Debug.Trace("[Mantella][T] poll timer fired " + ((late * 1000.0) as int) + " ms LATE")
                endif
                float pollAt = Utility.GetCurrentRealTime()
                float gap = pollAt - _pollLastAt
                _pollLastAt = pollAt
                _pollCount += 1
                if gap > _pollLongest
                    _pollLongest = gap
                endif
                if _pollCount <= 8
                    _pollGaps += " " + ((gap * 1000.0) as int)
                    _pollLates += " " + ((late * 1000.0) as int)
                endif
            endif
            int gotData = CheckForHttpReply()
            ;if gotData != -1
            ;Endif
        Endif
        WalkAwayCheck()     ; (v174) after the reply is read, never ahead of it
    ElseIf TimerID == _CallCrackleTimer
        CallCrackle()
    ElseIf TimerID == _CallRadioNextTimer
        CallRadioNext()
    ElseIf TimerID == _RadioRetryTimer
        ; The handset was used while a radiant conversation held the line;
        ; that conversation was told to end - dial as soon as it is gone.
        ; (StartRadioCall itself handles the stale conversationIsEnding flag.)
        if !IsRunning()
            StartRadioCall()
        elseif _radioRetriesLeft > 0
            _radioRetriesLeft -= 1
            StartTimer(0.5, _RadioRetryTimer)
        else
            Debug.Notification("The radio is still busy - try again shortly.")
        endif
    Endif
Endevent
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Handle player speaking    ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

function sendRequestForPlayerInput(string playerInput)
    if _hasBeenStopped==false
        float tBuild = Utility.GetCurrentRealTime()
        ; (v69) "Your turn" right after a continue that carried everything: the
        ; mic request goes out bare. It rebuilt every actor and the context a
        ; second after the same build had gone out - 2.9 s median, up to 6 s,
        ; before the server could even start listening (dead air in every
        ; group carry-on). The server keeps the state it has for a
        ; request with neither actors nor context (a probe); events not sent
        ; stay queued for the next request.
        ; (v195) ... and on the terms the request for the next line now goes without a full build (a line too short
        ; to hide it): a full request within FULL_REQUEST_FRESH_SECONDS and nobody joined or left. Rebuilt here, the
        ; build skipped behind the short line was only moved to the player's turn.
        if playerInput == "" && (tBuild - _lastFullRequestAt) >= 0.0 && ((tBuild - _lastFullRequestAt) < 6.0 || (_castGenAtFull == _castGen && (tBuild - _lastCompleteRequestAt) >= 0.0 && (tBuild - _lastCompleteRequestAt) < PLAYER_TURN_FRESH_SECONDS))
            int bare = F4SE_HTTP.createDictionary()
            F4SE_HTTP.setString(bare, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
            F4SE_HTTP.setString(bare, mConsts.KEY_REQUESTTYPE_PLAYERINPUT, "")
            ; (v155) the player's state rides on the bare request too: without it 47 of 65 lines in a session
            ; went out with no state and the whisper while sneaking never reached the server
            if repository.allowTrackPlayerState
                F4SE_HTTP.setString(bare, mConsts.KEY_PLAYER_STATE_LINE, repository.constructPlayerState())
            endif
            if _profile
                Debug.Trace("[Mantella][T] player input: bare (the continue carried everything " + (((tBuild - _lastFullRequestAt) * 1000.0) as int) + " ms ago)")
            endif
            sendHTTPRequest(bare, mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
            return
        endif
        if repository.allowTrackPlayerState
            AddIngameEvent(repository.constructPlayerState())
        endif
        float t = ProfLog("player input: player state", tBuild)
        float tFull = Utility.GetCurrentRealTime()
        int handle = F4SE_HTTP.createDictionary()
        F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
        F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE_PLAYERINPUT, playerinput)
        RefreshSettlementNow()
        int[] handlesNpcs = BuildNpcsInConversationArray()
        F4SE_HTTP.setNestedDictionariesArray(handle, mConsts.KEY_ACTORS, handlesNpcs)
        t = ProfLog("build.actors (" + handlesNpcs.Length + ")", t)
        int handleContext = BuildContext()
        F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_CONTEXT, handleContext)
        ProfLog("build.context", t)

        ClearIngameEvent()
        _fullBuildSeconds = Utility.GetCurrentRealTime() - tFull
        _lastCompleteRequestAt = Utility.GetCurrentRealTime()
        ProfLog("player input: BUILD TOTAL", tBuild)
        sendHTTPRequest(handle,mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
        MarkFullRequestSent()
        endif
endFunction

; (v167) The player's words, handed back by the server after a long pause so that what happened in the pause
; goes with them. This went through sendRequestForPlayerInput, which rebuilt every actor, the settlement and the
; whole context first: four to five seconds at a large settlement before the model was even asked. The words and
; the new events go alone now; the server keeps the actors and the context of the last full request, and the
; continue request built while the first line plays brings them up to date.
; (v189) open mic: the player, in this conversation, called to someone who is not in it - by name, or hailing
; the one looked at. A companion answered "you're talking to the air" when the player called to a man walking
; past: nobody was added by voice. Never into a call, nor a conversation the player is not in, nor one who
; cannot talk.
bool Function CanBeCalledIn(Actor who)
    if !who || who == playerRef || who.IsDead()
        Debug.Trace("[Mantella][OpenMic] the one called is gone or dead: nobody joins")
        return false
    endif
    if _hasBeenStopped || _isRadioCall || !IsRunning() || !IsPlayerInConversation()
        Debug.Trace("[Mantella][OpenMic] " + who.GetDisplayName() + " was called, but not into this conversation")
        return false
    endif
    if Participants.Find(who) >= 0
        return false
    endif
    return IsConversationalActor(who)
EndFunction

; (v193) The Mantella effect for someone spoken to by voice. A grip casts it on its partner; a start or a call by
; voice never did, and what the effect reports was lost with it: things handed over, a change of clothes, a hit,
; their death (the conversation went on with a corpse). The effect's own start is told to expect them, so it
; neither starts a conversation nor asks about one.
Function OpenMicEffectFor(Actor who)
    if !who || who == playerRef || Participants.Find(who) < 0
        return
    endif
    repository.OpenMicExpectEffect(who)
    MantellaSpell.Cast(playerRef as ObjectReference, who as ObjectReference)
EndFunction

; (v196) Everyone the reply names, at one go: who can be called in is added together and the words go back once.
; True when the words went back with them in it.
bool Function OpenMicJoinAll(string transcribe, int[] ids)
    Actor[] toAdd = new Actor[0]
    int i = 0
    while i < ids.Length
        Actor who = Game.GetForm(ids[i]) as Actor
        if who && toAdd.Find(who) < 0 && CanBeCalledIn(who)
            toAdd.Add(who)
        endif
        i += 1
    endwhile
    if toAdd.Length == 0
        return false
    endif
    float from = Utility.GetCurrentRealTime()
    sendTranscriptWithNewcomers(transcribe, toAdd, true)
    float sent = Utility.GetCurrentRealTime()
    int castBefore = _castGen
    AddActorsToConversation(toAdd)
    if _castGen == castBefore + 1
        _castGenAtFull = _castGen
    endif
    if conversationIsEnding
        ; (v193) ended while they were being added (see StartConversation)
        Debug.Trace("[Mantella][OpenMic] the conversation ended while " + toAdd.Length + " were being added: cleaned up again")
        CleanupConversation()
        return true
    endif
    int k = 0
    while k < toAdd.Length
        OpenMicEffectFor(toAdd[k])
        k += 1
    endwhile
    Debug.Trace("[Mantella][OpenMic] called over at one go: " + toAdd.Length + " - words sent back " + (((sent - from) * 1000.0) as int) + " ms in, adding them took " + (((Utility.GetCurrentRealTime() - sent) * 1000.0) as int) + " ms after it")
    return true
EndFunction

; (v190) True when the words went back with them in it. The server is told first, as for a start by voice:
; adding someone restarts the quest that makes everyone stand and talk (0.85 s and more, measured), and the
; answer was held up by it.
bool Function OpenMicJoin(string transcribe, Actor who)
    if !CanBeCalledIn(who)
        return false
    endif
    float from = Utility.GetCurrentRealTime()
    sendTranscriptWithNewcomer(transcribe, who)
    float sent = Utility.GetCurrentRealTime()
    Actor[] toAdd = new Actor[1]
    toAdd[0] = who
    int castBefore = _castGen
    AddActorsToConversation(toAdd)
    if _castGen == castBefore + 1
        _castGenAtFull = _castGen
    endif
    if conversationIsEnding
        ; (v193) ended while they were being added (see StartConversation)
        Debug.Trace("[Mantella][OpenMic] the conversation ended while " + who.GetDisplayName() + " was being added: cleaned up again")
        CleanupConversation()
        return true
    endif
    OpenMicEffectFor(who)
    Debug.Trace("[Mantella][OpenMic] called over: " + who.GetDisplayName() + " - words sent back " + (((sent - from) * 1000.0) as int) + " ms in, adding them took " + (((Utility.GetCurrentRealTime() - sent) * 1000.0) as int) + " ms after it")
    return true
EndFunction

; (v189) the words that called someone in go back with who is in it now, the newcomer, and nothing else, as a
; start by voice does: building every person and the whole place again would hold the answer up by seconds. The
; server completes it from what it last had in full; the first request after it fetches the answer and goes out
; with the events alone, and the full build follows while that line plays.
function sendTranscriptWithNewcomer(string transcribe, Actor newcomer)
    Actor[] one = new Actor[1]
    one[0] = newcomer
    sendTranscriptWithNewcomers(transcribe, one, false)
endFunction

; (v196) The words, with everyone in the conversation and the newcomers. all: these are everyone the server asked
; for that can be brought in - the server is told, and asks for nobody else on another round trip.
Function sendTranscriptWithNewcomers(string transcribe, Actor[] newcomers, bool all)
    if repository.allowTrackPlayerState
        AddIngameEvent(repository.constructPlayerState())
    endif
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE_PLAYERINPUT, transcribe)
    if all
        F4SE_HTTP.setBool(handle, "mantella_open_mic_joined_all", true)
    endif
    int count = Participants.GetSize()
    string[] lines = new string[count + newcomers.Length]
    int n = 0
    int i = 0
    while i < count
        Actor present = Participants.GetAt(i) as Actor
        if present
            lines[n] = LightPerson(present)
            n += 1
        endif
        i += 1
    endwhile
    int j = 0
    while j < newcomers.Length
        if newcomers[j]
            lines[n] = LightPerson(newcomers[j])
            n += 1
        endif
        j += 1
    endwhile
    if n < count + newcomers.Length
        string[] kept = new string[n]
        int k = 0
        while k < n
            kept[k] = lines[k]
            k += 1
        endwhile
        lines = kept
    endif
    ; (v192) packed, as a start by voice is (see LightPerson)
    F4SE_HTTP.setStringArray(handle, "mantella_light_people", lines)
    F4SE_HTTP.setStringArray(handle, "mantella_light_events", _ingameEvents)
    int handleAircraft = F4SE_HTTP.createDictionary()
    AddAircraftNow(handleAircraft)
    F4SE_HTTP.setNestedDictionary(handle, "mantella_light_aircraft", handleAircraft)
    ClearIngameEvent()
    sendHTTPRequest(handle, mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
    MarkFullRequestSent()
    _firstContinueSent = false
endFunction

function sendTranscriptWithEvents(string transcribe)
    if _hasBeenStopped
        return
    endif
    float sinceFull = Utility.GetCurrentRealTime() - _lastFullRequestAt
    ; nothing sent in full yet in this conversation, or so long ago that the place may be another: the full request
    if sinceFull < 0.0 || sinceFull > 180.0
        sendRequestForPlayerInput(transcribe)
        return
    endif
    if repository.allowTrackPlayerState
        AddIngameEvent(repository.constructPlayerState())
    endif
    _playerJustSpoke = true
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE_PLAYERINPUT, transcribe)
    int handleContext = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setBool(handleContext, "mantella_events_only", true)
    F4SE_HTTP.setStringArray(handleContext, mConsts.KEY_CONTEXT_INGAMEEVENTS, _ingameEvents)
    int handleAircraft = F4SE_HTTP.createDictionary()
    AddAircraftNow(handleAircraft)
    F4SE_HTTP.setNestedDictionary(handleContext, mConsts.KEY_CONTEXT_CUSTOMVALUES, handleAircraft)
    F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_CONTEXT, handleContext)
    ClearIngameEvent()
    sendHTTPRequest(handle, mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_PLAYERINPUT)
    Debug.Trace("[Mantella][T] words sent back with the events alone, " + ((sinceFull * 1000.0) as int) + " ms after the last full request")
endFunction

function sendRequestForVoiceTranscribe()
    sendRequestForPlayerInput("")
endFunction

function GetPlayerTextInput(string entrytype)
    ;disable for VR
    if !repository.isFO4VR
        if entryType == "playerResponseTextEntry" && _does_accept_player_input
            repository.GetTextInput(self as ScriptObject,"SetPlayerResponseTextInput","Enter Mantella text dialogue", "")
        elseif entryType == "gameEventEntry"
            repository.GetTextInput(self as ScriptObject, "SetGameEventTextInput","Enter Mantella a new game event log", "")
        elseif entryType == "playerResponseTextAndVisionEntry"
            repository.GetTextInput(self as ScriptObject, "SetPlayerResponseTextAndVisionInput","Enter Mantella text dialogue", "")
        endif
    endif
endFunction

Function SetPlayerResponseTextInput(string text)
    ;disable for VR
    if !repository.isFO4VR
        text = TopicInfoPatcher.StringRemoveWhiteSpace(text)
        if text == ""
            return
        Endif

        _PlayerTextInput=text
        if repository.allowFunctionCalling
            repository.resetFunctionInferenceNPCArrays()
            repository.UpdateFunctionInferenceNPCArrays(repository.GetFunctionInferenceActorList())
        endif
        if repository.allowVision
            StartTimer(0.3,_PlayerTextInputTimer) ;Spacing out the GenerateMantellaVision() to avoid taking a screenshot of the interface
        else
            sendRequestForPlayerInput(_PlayerTextInput)
            _does_accept_player_input = False
            repository.ResetEventSpamBlockers() ;reset spam blockers to allow the ListenerScript to pick up on those again
            if repository.showListeningText
                Debug.notification("Thinking...")
            endif
        Endif
    endif
EndFunction

Function SetPlayerResponseTextAndVisionInput(string text)
    if !repository.isFO4VR
        text = TopicInfoPatcher.StringRemoveWhiteSpace(text)
        if text == ""
            return
        Endif

        _PlayerTextInput = text
        repository.hasPendingVisionCheck=true
        StartTimer(0.3,_PlayerTextInputTimer)
    endif
EndFunction

Function SetGameEventTextInput(string text)
    ;disable for VR
    if !repository.isFO4VR
        text = TopicInfoPatcher.StringRemoveWhiteSpace(text)
        if text == ""
            return
        Endif
        AddIngameEvent(text)
    endif
EndFunction

    ;

function WaitForNpcToFinishSpeaking(Actor speaker, Actor lastNpcToSpeak, int handle)
    ; if this is the start of the conversation there is no need to wait, so skip this function entirely
    if lastNpcToSpeak != None
        ; if the current NPC did not speak last in a multi-NPC conversation, 
        ; wait for the last NPC to finish speaking to avoid interrupting
        if speaker != lastNpcToSpeak 
            WaitForSpecificNpcToFinishSpeaking(lastNpcToSpeak, handle)
        endIf
        ; wait for the current NPC to finish speaking before starting the next voiceline
        WaitForSpecificNpcToFinishSpeaking(speaker, handle)
    endIf
endFunction

function WaitForSpecificNpcToFinishSpeaking(Actor selectedNpc, int handle)
    selectedNpc.AddSpell(MantellaIsTalkingSpell, False)
   ; MantellaIsTalkingSpell.cast(selectedNpc as ObjectReference, selectedNpc as ObjectReference)
    float waitTime = 0.01
    float totalWaitTime = 0
    Utility.Wait(waitTime) ; allow time for _isTalking to be set
    while _isTalking == true ; wait until the NPC has finished speaking
        Utility.Wait(waitTime)
        totalWaitTime += waitTime
        if totalWaitTime > 10 ; note that this isn't really in seconds due to the overhead of the loop running
            Debug.Notification("NPC speaking too long, ending wait...")
            _isTalking = false
        endIf
    endWhile
    ;selectedNpc.DispelSpell(MantellaIsTalkingSpell)
    if handle>0
        var[] kargs = new Var[1]
        kargs[0]= _delayedHandle
        SendCustomEvent("DelayedCustomEventTrigger", kargs )
        UnregisterForCustomEvent(self, "DelayedCustomEventTrigger")
        selectedNpc.RemoveSpell(MantellaIsTalkingSpell)
    endif
 endFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       Action handler        ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Function RaiseActionEvent(Actor speaker, string lineToSpeak, string[] actions, int handle)
    if(!actions || actions.Length == 0)
        return ;dont send out an action event if there are no actions to act upon
    endIf

    int i = 0
    While i < actions.Length
        string extraAction = actions[i]
        if extraAction == mConsts.ACTION_NPC_INVENTORY
            RegisterForCustomEvent(self, "DelayedCustomEventTrigger")
            int delayedHandle = GenerateDelayedHandle()
            _delayedActionIdentifier[delayedHandle] = extraAction
            _delayedSpeaker[delayedHandle] = speaker
            _delayedlineToSpeak[delayedHandle] =lineToSpeak
            if _lastNpcToSpeak == None
                ; the first line of the conversation: the wait below skips everything when nobody has spoken
                ; yet, and the action it carries was never sent
                WaitForSpecificNpcToFinishSpeaking(speaker, delayedHandle)
            else
                WaitForNpcToFinishSpeaking(speaker, _lastNpcToSpeak, delayedHandle)
            endif
        endif
        if extraAction != mConsts.ACTION_NPC_INVENTORY
            TriggerCorrectCustomEvent(extraAction, speaker, lineToSpeak, handle)
        endif
        i += 1
    EndWhile    
EndFunction

Event MantellaConversation.DelayedCustomEventTrigger (MantellaConversation akSender, var[] kargs)
    int handle = kargs[0] as int
    TriggerCorrectCustomEvent(_delayedActionIdentifier[handle], _delayedSpeaker[handle], _delayedlineToSpeak[handle],-1)
EndEvent

Function TriggerCorrectCustomEvent(string actionIdentifier, Actor speaker, string lineToSpeak, int handle)
    Var[] kargs = new Var[2]
    kargs[0] = speaker
    kargs[1] = lineToSpeak
    if(actionIdentifier == mConsts.ACTION_RELOADCONVERSATION)
        SendCustomEvent("MantellaConversation_Action_mantella_reload_conversation", kargs)
        TriggerReloadConversation()        
    ElseIf (actionIdentifier == mConsts.ACTION_ENDCONVERSATION)
        SendCustomEvent("MantellaConversation_Action_mantella_end_conversation", kargs)
        EndConversation()
    ElseIf (actionIdentifier == mConsts.ACTION_REMOVECHARACTER)
        SendCustomEvent("MantellaConversation_Action_mantella_remove_character", kargs)
        Actor[] actors = new Actor[1]
        actors[0] = speaker as Actor
        RemoveActors(actors)
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_OFFENDED)
        SendCustomEvent("MantellaConversation_Action_mantella_npc_offended", kargs)
        if repository.allowActionAggro 
            speaker.StartCombat(playerRef)
        endif
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_fpv_fly_to_"))
        ; "take us to <settlement>" while seated aboard: the settlement name
        ; rides in the identifier (20-character prefix), see FlyVertibirdTo.
        FlyVertibirdTo(SUP_F4SEVR.StringErase(actionIdentifier, 0, 20))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_fpv_fly_marker_"))
        ; a map marker as plugin:localid:name (24-character prefix)
        FlyVertibirdToMarker(SUP_F4SEVR.StringErase(actionIdentifier, 0, 24))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_fpv_cmd:"))
        ; (v92) an order to the pilot - pick up, fly home, orbit, patrol, stop fighting, land
        PilotOrder(SUP_F4SEVR.StringErase(actionIdentifier, 0, 17))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_npc_face:"))
        ; (v88) "[mood: amused]" in the speaker's reply: an AnimFaceArchetype keyword's
        ; form id (Fallout4.esm, decimal), 0 = their own face back. See SetFaceMood.
        SetFaceMood(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 18) as int)
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_npc_move:"))
        ; (v104) "[enter power armour]" / "[exit power armour]" / "[sit]": the move's name
        ; rides after the 18-character prefix. See NpcMove.
        NpcMove(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 18))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_npc_use:"))
        ; (v86) "[use: Nuka-Cola]": the speaker eats, drinks or uses something they carry
        UseByName(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 17))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_npc_give:"))
        ; (v86) "[give: Stimpak]": the speaker hands one to the player
        GiveByName(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 18))
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, mConsts.ACTION_NPC_EQUIP_PREFIX))
        ; "[wear: Vault Suit]" in the speaker's line: the item name rides
        ; after the 19-character prefix. See EquipByName.
        EquipByName(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 19), true)
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, mConsts.ACTION_NPC_UNEQUIP_PREFIX))
        EquipByName(speaker, SUP_F4SEVR.StringErase(actionIdentifier, 0, 21), false)
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, "mantella_radio_calleename_"))
        ; the dialled contact's name, sent just before their id: an id whose plugin has moved is
        ; looked for again only as an actor of this name
        _calleeNameHint = SUP_F4SEVR.StringErase(actionIdentifier, 0, 26)
    ElseIf (SUP_F4SEVR.StringContains(actionIdentifier, mConsts.ACTION_RADIO_CALLEE_PREFIX))
        ; Python dialled somebody: the reference form id (decimal) rides
        ; after the 22-character prefix. From here on the game reports where
        ; that person really is, and can walk them over if they agree.
        int calleeId = SUP_F4SEVR.StringErase(actionIdentifier, 0, 22) as int
        Actor callee = Game.GetForm(calleeId) as Actor
        if !callee && _calleeNameHint != ""
            callee = FindMovedActor(calleeId, _calleeNameHint)
        endif
        _calleeNameHint = ""
        repository.SetRadioCallee(callee)
        if !callee
            Debug.Trace("[Mantella][Radio] no actor for callee id " + calleeId)
        elseif repository.IsTravelling(callee)
            ; Already on the road from an earlier call: say so at once.
            AddIngameEvent(repository.TravelStateLine())
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_SUMMON)
        ; "OnMyWay:" - the dialled contact agreed to come to the player.
        ; Only meaningful on a call with a known callee; face to face the
        ; keyword is a slip of the model's and does nothing.
        Actor summoned = repository.GetRadioCallee()
        if _isRadioCall && summoned && summoned.GetDisplayName() == "My Pilot"
            ; (v99) a pilot comes by air: FPV's own pick-up. The walk (MoveTo + PathToReference)
            ; pulled the pilot's actor out of his aircraft's control, and after the landing he stood
            ; frozen in the exit pose, weapon out
            PilotOrder("pickup")
        elseif _isRadioCall && summoned
            String line = repository.StartCompanionTravel(summoned)
            if line != ""
                AddIngameEvent(line)
            endif
        else
            Debug.Trace("[Mantella][Radio] summon ignored: not on a call with a known callee")
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_STAY)
        ; "StayPut:" - the dialled contact was told not to come after all.
        Actor stayer = repository.GetRadioCallee()
        if _isRadioCall && stayer
            String stayLine = repository.StayPut(stayer)
            if stayLine != ""
                AddIngameEvent(stayLine)
            else
                Debug.Trace("[Mantella][Radio] stay-put ignored: " + stayer.GetDisplayName() + " is not travelling")
            endif
        else
            Debug.Trace("[Mantella][Radio] stay-put ignored: not on a call with a known callee")
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_FORGIVEN)
        SendCustomEvent("MantellaConversation_Action_mantella_npc_forgiven", kargs)
        speaker.StopCombat()
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_FOLLOW)
        SendCustomEvent("MantellaConversation_Action_mantella_npc_follow", kargs)
        ;NPCs not yet available as companions have -1 faction rank
        if (repository.allowNPCsStayInPlace && repository.allowFollow && !speaker.IsinFaction(CompanionFaction)) || (speaker.GetFactionRank(CompanionFaction) < 0 && repository.allowFollow)
            Debug.Notification(speaker.GetDisplayName() + " is following")
            speaker.SetPlayerTeammate(true)
            speaker.EvaluatePackage()
        EndIf
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_INVENTORY)
        if (speaker)
            if repository.allowActionInventory
                speaker.OpenInventory(true) 
            else
                Debug.Notification("Inventory action not enabled in the Mantella MCM.")
            endif
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_MOVETO_NPC)
        debug.notification("Move to NPC action identifier recognized")
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList)
        
        if targetNPC
            speaker.AddToFaction(MantellaFunctionSourceFaction)
            speaker.SetFactionRank(MantellaFunctionSourceFaction, 1)
            CurrentFunctionTargetNPC=targetNPC
            If (CurrentFunctionTargetNPC==playerRef)
                speaker.SetFactionRank(MantellaFunctionSourceFaction, 5)
                speaker.SetPlayerTeammate(true)
                speaker.EvaluatePackage()
                repository.NPCAIPackageSelector=5
                debug.notification("Target NPC found, "+speaker.GetDisplayName()+" is following "+CurrentFunctionTargetNPC.GetDisplayName())
            else
                actor[] speakerArrayOfOne = new actor[1]
                speakerArrayOfOne[0]=speaker
                UpdateCurrentFunctionTarget(speakerArrayOfOne, CurrentFunctionTargetNPC)
                repository.NPCAIPackageSelector=1
                debug.notification("Target NPC found, "+speaker.GetDisplayName()+" is moving towards "+CurrentFunctionTargetNPC.GetDisplayName())
            EndIf
            CauseReassignmentOfParticipantAlias()
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_MULTI_MOVETO_NPC)
        debug.notification("Multi move to NPC action identifier recognized")
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList)
        if targetNPC
            actor[] ActorsToMove = BuildActorArrayFromFormlist(Participants)
            string[] sourceIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_SOURCE_IDS)
            ActorsToMove = FilterActorArrayFromIDs(sourceIDs, ActorsToMove)
            CurrentFunctionTargetNPC=targetNPC
            int i=0
            bool doOnce
            Actor currentActor
            While i < ActorsToMove.Length

                currentActor = ActorsToMove[i]
                currentActor.AddToFaction(MantellaFunctionSourceFaction)
                If (CurrentFunctionTargetNPC==playerRef)
                    currentActor.SetFactionRank(MantellaFunctionSourceFaction, 5)
                    currentActor.SetPlayerTeammate(true)
                    currentActor.EvaluatePackage()
                    repository.NPCAIPackageSelector=5
                    debug.notification(currentActor.GetDisplayName()+" is following "+CurrentFunctionTargetNPC.GetDisplayName())
                else
                    currentActor.SetFactionRank(MantellaFunctionSourceFaction, 1)
                    if !doOnce
                        UpdateCurrentFunctionTarget(ActorsToMove, CurrentFunctionTargetNPC)
                        doOnce=true
                    endif
                    repository.NPCAIPackageSelector=1
                    currentActor.EvaluatePackage()
                    debug.notification(currentActor.GetDisplayName()+" is moving towards "+CurrentFunctionTargetNPC.GetDisplayName())
                EndIf
                i+=1
            EndWhile
            CauseReassignmentOfParticipantAlias()
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_ATTACK_OTHER_NPC)
        debug.notification("Attack NPC action identifier recognized")
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList)
        if targetNPC
            repository.NPCAIPackageSelector=2
            CurrentFunctionTargetNPC=targetNPC
            actor[] speakerArrayOfOne = new actor[1]
            speakerArrayOfOne[0]=speaker
            speaker.SetFactionRank(MantellaFunctionSourceFaction, 2)
            UpdateCurrentFunctionTarget(speakerArrayOfOne, CurrentFunctionTargetNPC)
            speaker.StartCombat(CurrentFunctionTargetNPC)
            CauseReassignmentOfParticipantAlias()
            debug.notification("Target NPC found, "+speaker.GetDisplayName()+" is attacking "+CurrentFunctionTargetNPC.GetDisplayName())
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_MULTI_NPC_ATTACK_OTHER_NPC)
        debug.notification("Multi Attack NPC action identifier recognized")
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList) 
        if targetNPC
            actor[] ActorsToAttack = BuildActorArrayFromFormlist(Participants)
            string[] sourceIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_SOURCE_IDS)
            ActorsToAttack = FilterActorArrayFromIDs(sourceIDs, ActorsToAttack)
            
            CurrentFunctionTargetNPC=targetNPC
            int i=0
            Actor currentActor
            UpdateCurrentFunctionTarget(ActorsToAttack,CurrentFunctionTargetNPC)
            repository.NPCAIPackageSelector=2
            While i < ActorsToAttack.Length
                currentActor = ActorsToAttack[i]
                currentActor.SetFactionRank(MantellaFunctionSourceFaction, 2)
                debug.notification("Target NPC found, "+currentActor.GetDisplayName()+" is attacking "+CurrentFunctionTargetNPC.GetDisplayName())
                currentActor.StartCombat(CurrentFunctionTargetNPC)
                i+=1
            EndWhile
            CauseReassignmentOfParticipantAlias()
            
        endif
    ElseIf (actionIdentifier == mConsts. ACTION_MULTI_NPC_LOOT_ITEMS)
        
        actor[] LootingActors = BuildActorArrayFromFormlist(Participants)
        string[] sourceIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_SOURCE_IDS)
        LootingActors = FilterActorArrayFromIDs(sourceIDs, LootingActors)
        string[] item_type_to_loot = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_MODES)
        repository.NPCAIItemToLootSelector=0
        string lootNotification = "" 
        if item_type_to_loot[0] == "weapons"
            repository.NPCAIItemToLootSelector=1
            lootNotification=" will scavenge weapons for you."
        Elseif item_type_to_loot[0] == "armor"
            repository.NPCAIItemToLootSelector=2
            lootNotification=" will scavenge armor for you."
        Elseif item_type_to_loot[0] == "junk"
            repository.NPCAIItemToLootSelector=3
            lootNotification=" will scavenge junk for you."
        Elseif item_type_to_loot[0] == "consumables"
            repository.NPCAIItemToLootSelector=4
            lootNotification=" will scavenge consumables for you."
        Else
            repository.NPCAIItemToLootSelector
            lootNotification=" will scavenge any items for you."
        endif
        if !LootingActors
            return
        endif
        int i = 0
        actor currentActor
        repository.NPCAIPackageSelector=3
        repository.isAParticipantInteractingWithGroundItems=true ;Need to set this to true for the RefColls to be filled
        While i < LootingActors.Length
            currentActor = LootingActors[i]
            if currentActor.IsOverEncumbered()
                debug.notification(currentActor.GetDisplayName()+" cannot scavenge for you because they are overemcumbered.") 
            Else
                currentActor.SetFactionRank(MantellaFunctionModeFaction, repository.NPCAIItemToLootSelector) ;Attributing the mode number to the faction
                debug.notification(currentActor.GetDisplayName()+lootNotification)
                currentActor.SetFactionRank(MantellaFunctionSourceFaction, 3) ; MantellaFunctionSourceFaction Rank 3 means looting
                ;currentActor, not speaker: this loop runs once per looter,
                ;and storing the speaker meant every slot tracked the same
                ;person. It went unnoticed while the pointer never advanced
                ;and all of them overwrote slot zero; now that it does, five
                ;stuck-detection timers would all have watched the speaker
                ;and no actual looter.
                CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].ActorRef = currentActor
                CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionX = currentActor.getpositionX()
                CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionY = currentActor.getpositionY()
                CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionZ = currentActor.getpositionZ()
                StartTimer(4,RestartLootTimer+CurrentStoredParticipantDataPointer) ;Adding CurrentStoredParticipantDataPointer to the loot timer
                ;"pointer+1" was an expression, not an assignment: it
                ;compiled, did nothing, and every participant overwrote slot
                ;zero and shared timer 200. Length-1 because the array is
                ;five slots (0-4).
                if CurrentStoredParticipantDataPointer < CurrentStoredParticipantData.Length - 1
                    CurrentStoredParticipantDataPointer += 1
                else 
                    CurrentStoredParticipantDataPointer = 0
                endif
            endif
            i+=1
        EndWhile
        CauseReassignmentOfParticipantAlias()
        
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_LOOT_ITEMS)
        
        if speaker.IsOverEncumbered()
            debug.notification(speaker.GetDisplayName()+" cannot scavenge for you because they are overemcumbered.") 
            return
        endif
        repository.NPCAIItemToLootSelector=0
        speaker.SetFactionRank(MantellaFunctionSourceFaction, 3) ; MantellaFunctionSourceFaction Rank 3 means looting
        string[] item_type_to_loot = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_MODES)
        if item_type_to_loot[0] == "weapons"
            repository.NPCAIItemToLootSelector=1
            speaker.SetFactionRank(MantellaFunctionModeFaction, 1)
            debug.notification(speaker.GetDisplayName()+" will scavenge weapons for you.")
        Elseif item_type_to_loot[0] == "armor"
            repository.NPCAIItemToLootSelector=2
            speaker.SetFactionRank(MantellaFunctionModeFaction, 2)
            debug.notification(speaker.GetDisplayName()+" will scavenge armor for you.")
        Elseif item_type_to_loot[0] == "junk"
            repository.NPCAIItemToLootSelector=3
            speaker.SetFactionRank(MantellaFunctionModeFaction, 3)
            debug.notification(speaker.GetDisplayName()+" will scavenge junk for you.")
        Elseif item_type_to_loot[0] == "consumables"
            repository.NPCAIItemToLootSelector=4
            speaker.SetFactionRank(MantellaFunctionModeFaction, 4)
            debug.notification(speaker.GetDisplayName()+" will scavenge consumables for you.")
        Else
            speaker.SetFactionRank(MantellaFunctionModeFaction, 0)
            debug.notification(speaker.GetDisplayName()+" will scavenge any items for you.")
        endif
        repository.NPCAIPackageSelector=3
        
        repository.isAParticipantInteractingWithGroundItems=true ;Need to set this to true for the RefColls to be filled
        CauseReassignmentOfParticipantAlias()
        CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].ActorRef = speaker
        CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionX = speaker.getpositionX()
        CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionY = speaker.getpositionY()
        CurrentStoredParticipantData[CurrentStoredParticipantDataPointer].PositionZ = speaker.getpositionZ()
        StartTimer(4,RestartLootTimer+CurrentStoredParticipantDataPointer) ;Adding CurrentStoredParticipantDataPointer to the loot timer
        ;See the note in the looting branch above: this was a no-op too.
        if CurrentStoredParticipantDataPointer < CurrentStoredParticipantData.Length - 1
            CurrentStoredParticipantDataPointer += 1
        else 
            CurrentStoredParticipantDataPointer = 0
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_MAKE_NPC_WAIT)
        repository.NPCAIPackageSelector=0
        speaker.AddToFaction(MantellaFunctionSourceFaction)
        speaker.SetFactionRank(MantellaFunctionSourceFaction, 0)
        speaker.StopCombat()
        debug.notification(speaker.GetDisplayName()+" will wait")
        CauseReassignmentOfParticipantAlias()
    ElseIf (actionIdentifier == mConsts.ACTION_MULTI_MAKE_NPC_WAIT)
        actor[] ActorsToWait = BuildActorArrayFromFormlist(Participants)
        string[] sourceIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_SOURCE_IDS)
        ActorsToWait = FilterActorArrayFromIDs(sourceIDs, ActorsToWait)
        repository.NPCAIPackageSelector=0
        Actor currentActor
        int i=0
        While i < ActorsToWait.Length
            currentActor = ActorsToWait[i]
            currentActor.AddToFaction(MantellaFunctionSourceFaction)
            currentActor.SetFactionRank(MantellaFunctionSourceFaction, 0)
            currentActor.stopcombat()
            debug.notification(currentActor.GetDisplayName()+" will wait")
            i+=1
        EndWhile
        CauseReassignmentOfParticipantAlias()
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_HEAL_PLAYER)
        speaker.SetFactionRank(MantellaFunctionSourceFaction, 4)
        speaker.SetFactionRank(MantellaFunctionModeFaction, 1)
        debug.notification(speaker.GetDisplayName()+" will heal the player")
        CauseReassignmentOfParticipantAlias()
    ElseIf (actionIdentifier == mConsts.ACTION_NPC_USE_ITEM)
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList)
        
        
        string[] item_type_to_use = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_MODES)
        int factionModeRankToUse = 0
        if (item_type_to_use[0] == "stimpak") || (item_type_to_use[0] == "stimpak")
            factionModeRankToUse = 1
        Elseif item_type_to_use[0] == "radaway"
            factionModeRankToUse = 2
        Else
            debug.notification("No appropriate item detected, aborting 'multi use item' function.")
        endif
        if targetNPC && factionModeRankToUse!=0
            actor[] speakerArrayOfOne = new actor[1]
            speakerArrayOfOne[0]=speaker
            speaker.UnequipItem(MantellaIsUsingItem, false, false)
            speaker.RemoveSpell(MantellaIsUsingItem)
            speaker.RemoveItem(MantellaIsUsingItem,-1)
            CurrentFunctionTargetNPC=targetNPC
            UpdateCurrentFunctionTarget(speakerArrayOfOne,CurrentFunctionTargetNPC)
            speaker.SetFactionRank(MantellaFunctionSourceFaction, 4)
            speaker.SetFactionRank(MantellaFunctionModeFaction, factionModeRankToUse)
            debug.notification(speaker.GetDisplayName()+" is attempting to use "+item_type_to_use[0]+" on "+CurrentFunctionTargetNPC.GetDisplayName())
            CauseReassignmentOfParticipantAlias()
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_MULTI_NPC_USE_ITEM)
        string[] targetIDs= RetrieveTargetIDFunctionInferenceValues(handle)
        debug.notification("Target IDs array fetched "+targetIDs)
        actor targetNPC = repository.getActorFromArray(targetIDs[0],repository.MantellaFunctionInferenceActorList)
        
        
        string[] item_type_to_use = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_MODES)
        int factionModeRankToUse = 0
        if (item_type_to_use[0] == "stimpak") || (item_type_to_use[0] == "stimpak")
            factionModeRankToUse = 1
        Elseif item_type_to_use[0] == "radaway"
            factionModeRankToUse = 2
        Else
            debug.notification("No appropriate item detected, aborting 'multi use item' function.")
        endif
        if targetNPC && factionModeRankToUse!=0
            actor[] ActorsUsingItems = BuildActorArrayFromFormlist(Participants)
            string[] sourceIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_SOURCE_IDS)
            ActorsUsingItems = FilterActorArrayFromIDs(sourceIDs, ActorsUsingItems)

            CurrentFunctionTargetNPC=targetNPC
            int i=0
            Actor currentActor
            UpdateCurrentFunctionTarget(ActorsUsingItems,CurrentFunctionTargetNPC)
            While i < ActorsUsingItems.Length
                ; Assign FIRST. The old order used currentActor three lines
                ; before it was set, so iteration 0 sprayed None errors and
                ; every later pass cleaned the PREVIOUS actor - the last one
                ; was never cleaned at all. The
                ; single-actor variant above always had the right order.
                currentActor = ActorsUsingItems[i]
                currentActor.UnequipItem(MantellaIsUsingItem, false, false)
                currentActor.RemoveSpell(MantellaIsUsingItem)
                currentActor.RemoveItem(MantellaIsUsingItem,-1)
                currentActor.SetFactionRank(MantellaFunctionSourceFaction, 4)
                currentActor.SetFactionRank(MantellaFunctionModeFaction, factionModeRankToUse)
                debug.notification(currentActor.GetDisplayName()+" is attempting to use "+item_type_to_use[0]+" on "+CurrentFunctionTargetNPC.GetDisplayName())
                i+=1
            EndWhile
            CauseReassignmentOfParticipantAlias()
            
        endif
    ElseIf (actionIdentifier == mConsts.ACTION_GET_ACTIVE_QUEST)
        Debug.Trace("Mantella: GetActiveQuest action triggered, scanning " + _allQuestIds.Length + " quests")
        _activeQuestResult = ScanRunningQuests()
        Debug.Trace("Mantella: Running quests result: " + _activeQuestResult)
    Else
        ; an action Mantella's own scripts do not handle: an add-on pack's (MantellaRepository.RegisterAddon)
        repository.TellAddonsAction(speaker, lineToSpeak, actionIdentifier)
    endIf
endFunction

string[] Function RetrieveTargetIDFunctionInferenceValues(int handle)
    string[] targetIDs = F4SE_HTTP.getStringArray(handle, mConsts.FUNCTION_DATA_TARGET_IDS)
    return targetIDs
EndFunction
;;;;;;;;;;;;;;;;;
actor[] Function FilterActorArrayFromIDs(string[] IDArray, actor[] ActorArray)
    actor currentactor
    actor[] filteredArray = New actor [0]
    int i = 0
    While i < IDArray.Length
        currentactor = repository.getActorFromArray(IDArray[i], ActorArray)
        if currentactor
            filteredArray.Add(currentactor)
        endif
        i += 1
    EndWhile
    return filteredArray
EndFunction

actor[] Function BuildActorArrayFromFormlist (formlist FormlistToBuild)
    Actor[] ActorArray = new Actor[0]
    actor currentactor
    int i=0
    While i < Participants.GetSize()
        currentactor = Participants.GetAt(i) as Actor
        ActorArray.add(currentactor)
        i += 1
    EndWhile
    return ActorArray
EndFunction
;;;;;;;;;;;;;;;;

Function AddExtraRequestAction(string extraAction)
    if(!_extraRequestActions)
        _extraRequestActions = new string[0]
    endif
    _extraRequestActions.Add(extraAction)
EndFunction

Function ClearExtraRequestAction()
    _extraRequestActions.Clear()
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;        Ingame events        ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

Event Actor.OnDeath(Actor akSender, Actor akKiller)
    UnregisterForRemoteEvent(akSender, "OnDeath")
    string victim = akSender.GetDisplayName()
    if victim == ""
        return
    endif
    if akKiller == playerRef
        AddIngameEvent("The player killed " + victim + ".")
    elseif akKiller && akKiller.GetDisplayName() != ""
        AddIngameEvent(akKiller.GetDisplayName() + " killed " + victim + ".")
    else
        AddIngameEvent(victim + " is dead.")
    endif
EndEvent

int MAX_INGAME_EVENTS = 120 const
Function AddIngameEvent(string eventText)
    if !IsRunning()
        ; (v178) nobody is talking: a fact (a trade, a find, a lock...) or a death is kept for the next conversation
        ; (MantellaRepository.TakeEarlierFor); the rest is lost as before
        if SUP_F4SEVR.StringContains(eventText, "mantella_fact|") || SUP_F4SEVR.StringContains(eventText, " killed ")
            repository.RememberEarlier(eventText, None)
        endif
        return
    endif
    if(!_ingameEvents)
        _ingameEvents = new string[0]
    endif
    ; (v137) an array holds at most 128: a long conversation filled it (the same sit/stand arriving once per
    ; Mantella effect on the actor) and every later event was lost. The same event waiting already is not added
    ; again, and at the limit the oldest makes room.
    ; An add-on pack's marker it registered as repeatable is an event each time it comes, while the player has said
    ; nothing since the first - unless it is the last one waiting already (MantellaRepository.RegisterRepeatableEvent).
    bool isNew = _ingameEvents.Find(eventText) < 0
    if !isNew && _ingameEvents.Length > 0 && repository.IsRepeatableEvent(eventText)
        isNew = _ingameEvents[_ingameEvents.Length - 1] != eventText
    endif
    if isNew
        while _ingameEvents.Length >= MAX_INGAME_EVENTS
            _ingameEvents.Remove(0)
        endwhile
        _ingameEvents.Add(eventText)
    endif
    ; passed on to an add-on pack watching for it (MantellaRepository.WatchIngameEvents)
    repository.TellAddonsEvent(eventText)
EndFunction

Function ClearIngameEvent()
    _ingameEvents.Clear()
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
; Action: Reload conversation ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

function TriggerReloadConversation()
    AddExtraRequestAction(mConsts.ACTION_RELOADCONVERSATION)
endFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       Error handling        ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

function OnHttpErrorReceived(int typedDictionaryHandle)
    string errorMessage = F4SE_HTTP.getString(typedDictionaryHandle, mConsts.HTTP_ERROR ,"error")
    If (errorMessage != "error")
        Debug.Notification("Received F4SE_HTTP error: " + errorMessage)        
        CleanupConversation()
    Else
        Debug.Notification("Error: Could not retrieve error")
        CleanupConversation()
    EndIf
endFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;            Utils            ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

int Function GenerateDelayedHandle()
    _delayedHandle +=1
    return _delayedHandle
endfunction

function SetGameRefs()
    playerRef = game.getplayer()
    CompanionFaction = Game.GetForm(0x000023C01) as Faction
    SettlerFaction = Game.GetForm(0x000337F3) as Faction
    PlayerFaction = Game.GetForm(0x0001C21C) as Faction
endfunction

; (v77) One order per entry: the actor's form id and "mantella_npc_equip:Name"
; or "mantella_npc_unequip:Name", the same identifiers a spoken line carries.
; (v192) open mic: one of several in the conversation has been out of earshot for a while (the server watches
; who hears the player) and is out of it. Until now everyone stayed in until fifty metres off. Never the last one
; besides the player (that is the conversation ending, which the server does with a parting word), never on a
; call, and never one who follows the player or flies the aircraft: far off by design, they stay.
Function OpenMicLeave(Actor who)
    if !who || who == playerRef || _isRadioCall || _hasBeenStopped
        return
    endif
    if Participants.Find(who) < 0 || Participants.GetSize() <= 2
        return
    endif
    if who.IsPlayerTeammate() || IsFpvPilot(who)
        Debug.Trace("[Mantella][OpenMic] " + who.GetDisplayName() + " is out of earshot but stays: with the player, or the pilot")
        return
    endif
    Actor[] leaving = new Actor[1]
    leaving[0] = who
    Debug.Trace("[Mantella][OpenMic] " + who.GetDisplayName() + " is out of earshot: out of the conversation")
    RemoveActorsFromConversation(leaving)
EndFunction

Function ApplyOutfitOrders(int[] refs, String[] orders)
    if !refs || !orders
        return
    endif
    ForgetAllWorn()     ; (v174) wear / undress orders change outfits
    int i = 0
    while i < refs.Length && i < orders.Length
        Actor who = ParticipantByFormId(refs[i])
        String order = orders[i]
        if !who
            ; (v81) a companion who left the conversation still gets her order: the server
            ; had already told her it was done. Companions only.
            Actor other = Game.GetForm(refs[i]) as Actor
            if other && other.IsPlayerTeammate() && other.Is3DLoaded() && !other.IsDead()
                who = other
            endif
        endif
        if who && (who == playerRef || who.IsChild())
            Debug.Trace("[Mantella][Inventory] order '" + order + "' refused for " + who)
            who = None
        elseif !who
            Debug.Trace("[Mantella][Inventory] order '" + order + "': nobody in the conversation has form id " + refs[i])
        endif
        if !who
            ; nothing to do
        elseif order == "mantella_open_mic_leave"
            OpenMicLeave(who)
        elseif SUP_F4SEVR.StringContains(order, mConsts.ACTION_NPC_EQUIP_PREFIX)
            EquipByName(who, SUP_F4SEVR.StringErase(order, 0, 19), true)
        elseif SUP_F4SEVR.StringContains(order, mConsts.ACTION_NPC_UNEQUIP_PREFIX)
            EquipByName(who, SUP_F4SEVR.StringErase(order, 0, 21), false)
        elseif SUP_F4SEVR.StringContains(order, "mantella_npc_move:")
            ; (v104) a move addressed to the one who wrote the tag
            NpcMove(who, SUP_F4SEVR.StringErase(order, 0, 18))
        elseif SUP_F4SEVR.StringContains(order, "mantella_npc_use:")
            ; (v97) items addressed to the one who wrote the tag, not ridden on a line: a tag
            ; after the last sentence, on a narration line or in a group was lost or landed
            ; on the next speaker
            UseByName(who, SUP_F4SEVR.StringErase(order, 0, 17))
        elseif SUP_F4SEVR.StringContains(order, "mantella_npc_give:")
            GiveByName(who, SUP_F4SEVR.StringErase(order, 0, 18))
        endif
        i += 1
    endwhile
EndFunction

Actor Function ParticipantByFormId(int formId)
    int i = 0
    While i < Participants.GetSize()
        Actor candidate = Participants.GetAt(i) as Actor
        if candidate && (candidate as Form).GetFormID() == formId
            return candidate
        endif
        i += 1
    EndWhile
    return None
EndFunction

; (v77) The player-owned workshop whose build area - the green border - the
; player stands in, or None. The map location alone is not the test: parts of
; a settlement carry the worldspace's location, so a player sitting inside a
; settlement could be reported as in the open "Commonwealth" and back again.
WorkshopScript _lastSettlementWs = None
float _settlementScanAt = -1000.0
bool _inSettlementNow = false

; (v81) Whether the player is in a settlement, worked out before the actors are built:
; UnderCover reads it for each companion, and it was set only later, in BuildContext - so
; each request used the previous one's answer, and a new conversation the last one's.
Function RefreshSettlementNow()
    _inSettlementNow = PlayerSettlementWorkshop(playerRef.GetCurrentLocation()) != None
EndFunction

WorkshopScript Function PlayerSettlementWorkshop(Location loc)
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent
        return None
    endif
    ; the map does call it a settlement: the quick answer, as before
    if loc
        Keyword workshopKeyword = Game.GetForm(0x00083C9A) as Keyword  ; LocTypeWorkshopSettlement
        if workshopKeyword && loc.HasKeyword(workshopKeyword)
            WorkshopScript byLoc = wsParent.GetWorkshopFromLocation(loc)
            if byLoc && byLoc.OwnedByPlayer
                _lastSettlementWs = byLoc
                return byLoc
            endif
        endif
    endif
    ; still inside the border of the one the player was in
    if _lastSettlementWs && _lastSettlementWs.OwnedByPlayer && playerRef.IsWithinBuildableArea(_lastSettlementWs)
        return _lastSettlementWs
    endif
    ; walked in through a part the map calls something else: look for a
    ; workbench nearby - not on every request
    if CacheFresh(_settlementScanAt, 20.0)
        return None
    endif
    ; (v81) not from the aircraft: in flight the loaded area is large and this ran every 20 s
    ; for nothing
    if PlayerRidesAircraft()
        return None
    endif
    _settlementScanAt = Utility.GetCurrentRealTime()
    Keyword benchKeyword = Game.GetForm(0x00054BA7) as Keyword   ; WorkshopKeyword
    if !benchKeyword
        return None
    endif
    ObjectReference[] benches = playerRef.FindAllReferencesWithKeyword(benchKeyword, 12000.0)
    int i = 0
    while benches && i < benches.Length
        WorkshopScript ws = benches[i] as WorkshopScript
        if ws && ws.OwnedByPlayer && playerRef.IsWithinBuildableArea(ws)
            _lastSettlementWs = ws
            return ws
        endif
        i += 1
    endwhile
    return None
EndFunction

; (v77) The place a location change should be announced as, or "" when the
; player has not really gone anywhere: still inside the settlement's border,
; or the same name as last time.
String _lastAnnouncedPlace = ""
String Function PlaceToAnnounce(Location newLoc)
    String place = ""
    if newLoc
        place = newLoc.GetName()
    endif
    if _lastSettlementWs && _lastSettlementWs.myLocation && _lastSettlementWs.OwnedByPlayer && playerRef.IsWithinBuildableArea(_lastSettlementWs)
        place = _lastSettlementWs.myLocation.GetName()
    endif
    if place == ""
        place = "Commonwealth"
    endif
    if place == _lastAnnouncedPlace
        return ""
    endif
    _lastAnnouncedPlace = place
    return place
EndFunction

; (v77) Is this actor under a roof? 1 yes, 0 open sky, -1 not known. An
; interior cell is a roof. Outside, the game's own line-of-sight pick
; (ObjectReference.HasDirectLOS) is cast from a marker held above the actor
; down to their head: it is true only when the ray reaches the actor, so a
; built roof, a floor above or a vanilla building in between makes it false.
; A first cast from just over the head proves the pick sees this actor at
; all; when even that fails the answer is "not known", never a guess.
; Kept COVER_SECONDS per actor; only asked inside a player settlement.
Actor[] _coverActors
int[] _coverValues
float[] _coverTimes
ObjectReference _coverMarker = None
float COVER_SECONDS = 8.0 const

int Function UnderCover(Actor who)
    if !who || !who.Is3DLoaded()
        return -1
    endif
    if who.IsInInterior()
        return 1
    endif
    if !_inSettlementNow || IsPlayerFlying() || who.GetSitState() != 0 && IsActorAboardVertibird(who)
        return -1
    endif
    if !_coverActors
        _coverActors = new Actor[0]
        _coverValues = new int[0]
        _coverTimes = new float[0]
    endif
    int idx = _coverActors.Find(who)
    if idx >= 0 && CacheFresh(_coverTimes[idx], COVER_SECONDS)
        return _coverValues[idx]
    endif
    int value = CastForRoof(who)
    if idx >= 0
        if value != _coverValues[idx]
            Debug.Trace("[Mantella][Cover] " + who.GetDisplayName() + " under cover: " + value)
        endif
        _coverValues[idx] = value
        _coverTimes[idx] = Utility.GetCurrentRealTime()
    elseif _coverActors.Length < 32
        Debug.Trace("[Mantella][Cover] " + who.GetDisplayName() + " under cover: " + value)
        _coverActors.Add(who)
        _coverValues.Add(value)
        _coverTimes.Add(Utility.GetCurrentRealTime())
    endif
    return value
EndFunction

int Function CastForRoof(Actor who)
    if !_coverMarker
        Form xMarker = Game.GetForm(0x0000003B)   ; XMarker
        if xMarker
            _coverMarker = playerRef.PlaceAtMe(xMarker, 1, false, false, false)
        endif
    endif
    if !_coverMarker
        return -1
    endif
    _coverMarker.MoveTo(who, 0.0, 0.0, 140.0, false)
    if !_coverMarker.HasDirectLOS(who, "", "HEAD")
        return -1
    endif
    _coverMarker.MoveTo(who, 0.0, 0.0, 1000.0, false)
    if _coverMarker.HasDirectLOS(who, "", "HEAD")
        return 0
    endif
    return 1
EndFunction

bool Function IsPlayerSettlement(Location loc)
    if !loc
        return false
    endif
    Keyword workshopKeyword = Game.GetForm(0x00083C9A) as Keyword  ; LocTypeWorkshopSettlement
    if !workshopKeyword || !loc.HasKeyword(workshopKeyword)
        return false
    endif
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent
        return false
    endif
    WorkshopScript wsRef = wsParent.GetWorkshopFromLocation(loc)
    return wsRef && wsRef.OwnedByPlayer
EndFunction

; (v68) The settlement block: ratings and supply lines kept 5 minutes per
; location (they do not move within a conversation; every caravan route was
; walked on every request, 3.06 s median), nearby radio and screens 15 s
; (a station switched on still reaches the character within seconds).
Function BuildSettlementData(int customValuesHandle, Location loc)
    float t = ProfNow()
    ; (v173) kept on the repository: it lasts from one conversation to the next
    if !(loc == repository.settleCacheLoc && CacheFresh(repository.settleCacheAt, SETTLE_DATA_SECONDS))
        repository.settleCacheStr = SettlementRatingsAndRoutes(loc)
        repository.settleCacheLoc = loc
        repository.settleCacheAt = Utility.GetCurrentRealTime()   ; the cache's own clock, not the timing one
        t = ProfLog("    settlement: ratings + supply lines (read)", t)
    endif
    string settleStr = repository.settleCacheStr
    if settleStr == ""
        return   ; not a workshop location: nothing, as before
    endif
    F4SE_HTTP.setString(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_SETTLEMENT, settleStr)
    if loc == _mediaLoc && CacheFresh(_mediaAt, MEDIA_SECONDS)
        F4SE_HTTP.setString(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_NEARBY_RADIO, _radioDataStr)
        F4SE_HTTP.setString(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_NEARBY_SCREEN, _screenDataStr)
    else
        BuildRadioData(customValuesHandle)
        BuildScreenData(customValuesHandle)
        _mediaLoc = loc
        _mediaAt = Utility.GetCurrentRealTime()
        ProfLog("    settlement: radio + screens (read)", t)
    endif
EndFunction

; The ratings and supply-line string ("" when loc is no workshop).
string Function SettlementRatingsAndRoutes(Location loc)
    ; Get workshop reference for current location
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent
        return ""
    endif
    WorkshopScript wsRef = wsParent.GetWorkshopFromLocation(loc)
    if !wsRef
        return ""
    endif

    ; Get actor values from WorkshopParent's WorkshopRatings array (indices from WorkshopParentScript.psc)
    ; This is the canonical way — avoids fragile FormID lookups
    ActorValue avFood = wsParent.WorkshopRatings[0].resourceValue       ; WorkshopRatingFood
    ActorValue avHappiness = wsParent.WorkshopRatings[1].resourceValue  ; WorkshopRatingHappiness
    ActorValue avPopulation = wsParent.WorkshopRatings[2].resourceValue ; WorkshopRatingPopulation
    ActorValue avDefense = wsParent.WorkshopRatings[3].resourceValue    ; WorkshopRatingSafety
    ActorValue avWater = wsParent.WorkshopRatings[4].resourceValue      ; WorkshopRatingWater
    ActorValue avPower = wsParent.WorkshopRatings[5].resourceValue      ; WorkshopRatingPower
    ActorValue avBeds = wsParent.WorkshopRatings[6].resourceValue       ; WorkshopRatingBeds
    ; These are at higher indices, use the named constants
    ActorValue avRadio = wsParent.WorkshopRatings[9].resourceValue               ; WorkshopRatingRadio
    ActorValue avLastAttack = wsParent.WorkshopRatings[12].resourceValue         ; WorkshopRatingLastAttackDaysSince
    ActorValue avLastAttackFaction = wsParent.WorkshopRatings[23].resourceValue  ; WorkshopRatingLastAttackFaction
    ; Note: WorkshopRatings[34] (Caravan AV) only counts provisioners originating FROM this settlement.
    ; Use TradeCaravanWorkshops collection instead — it includes all workshops in the trade network.

    ; Build pipe-delimited settlement context string
    string data = ""
    data += "name:" + loc.GetName()
    if avPopulation
        data += "|population:" + (wsRef.GetValue(avPopulation) as int) as String
    endif
    if avBeds
        data += "|beds:" + (wsRef.GetValue(avBeds) as int) as String
    endif
    if avFood
        data += "|food:" + (wsRef.GetValue(avFood) as int) as String
    endif
    if avWater
        data += "|water:" + (wsRef.GetValue(avWater) as int) as String
    endif
    if avDefense
        data += "|defense:" + (wsRef.GetValue(avDefense) as int) as String
    endif
    if avPower
        data += "|power:" + (wsRef.GetValue(avPower) as int) as String
    endif
    if avHappiness
        data += "|happiness:" + (wsRef.GetValue(avHappiness) as int) as String
    endif
    if avLastAttack
        data += "|last_attack_days:" + (wsRef.GetValue(avLastAttack) as int) as String
    endif
    if avLastAttackFaction
        float factionFormID = wsRef.GetValue(avLastAttackFaction)
        if factionFormID > 0
            Faction attackFaction = Game.GetForm(factionFormID as int) as Faction
            if attackFaction && attackFaction.GetName() != ""
                data += "|last_attack_by:" + attackFaction.GetName()
            endif
        endif
    endif
    if avRadio
        data += "|radio:" + (wsRef.GetValue(avRadio) as int) as String
    endif
    ; Supply lines, WITH the provisioner and the direction. All of this was
    ; already being worked out here and then collapsed into a bare
    ; "supply_lines:1", so a settler was told "connected to a supply
    ; network" - an abstraction - rather than which provisioner hauls their
    ; surplus to which settlement. The provisioner is a person they watch
    ; come and go, or a robot; either way something concrete to talk about.
    int wsID = wsRef.GetWorkshopID()
    String outRoutes = ""
    String inRoutes = ""
    int ci = 0
    ; Hoisted: the collection is game-wide (every provisioner anywhere), and
    ; this runs on the latency-critical every-poll path.
    int caravanCount = wsParent.CaravanActorAliases.GetCount()
    while ci < caravanCount
        Actor caravanActor = wsParent.CaravanActorAliases.GetAt(ci) as Actor
        if caravanActor
            WorkshopNPCScript npcScript = caravanActor as WorkshopNPCScript
            if npcScript
                String who = SanitiseForRoute(caravanActor.GetDisplayName())
                if who != ""
                    int destID = npcScript.GetCaravanDestinationID()
                    int homeID = npcScript.GetWorkshopID()
                    if destID == wsID && homeID != wsID
                        ; Comes here from their own settlement.
                        String fromName = WorkshopNameForID(homeID)
                        if fromName != ""
                            if inRoutes != ""
                                inRoutes += ","
                            endif
                            inRoutes += who + "<" + SanitiseForRoute(fromName)
                        endif
                    elseif homeID == wsID && destID != wsID
                        ; Based here, hauls to somewhere else.
                        String toName = WorkshopNameForID(destID)
                        if toName != ""
                            if outRoutes != ""
                                outRoutes += ","
                            endif
                            outRoutes += who + ">" + SanitiseForRoute(toName)
                        endif
                    endif
                endif
            endif
        endif
        ci += 1
    endwhile
    data += "|supply_out:" + outRoutes
    data += "|supply_in:" + inRoutes
    return data
EndFunction

; Nearest workshop-built radio that is switched on, within earshot of the player.
;
; The workshop recipes build the ...ReceiverOff variants, and a built radio keeps
; that base object even while it is playing - the reference does not swap. So both
; variants are scanned and IsRadioOn() decides the actual state.
;
; Deliberately the NEAREST audible one only. A settlement can have several radios
; built in different spots, and reporting all of them would tell a settler by the
; water pump about one they cannot hear.
Function BuildRadioData(int customValuesHandle)
    string data = ""
    float bestDist = 999999.0
    ; 20 m in game units (78.74 units per metre), matching the radiant-distance
    ; convention used elsewhere. Roughly how far a radio carries in a settlement.
    float radius = 1574.8
    float d = 0.0

    ; Diamond City Radio - Travis
    d = NearestPlayingRadio(0x00082447, 0x00143AD1, radius)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:diamondcity"
        int dcSong = StationCurrentSong(0x0001FA58)
        if dcSong >= 0
            data += "|song:" + dcSong as String
        endif
    endif

    ; Radio Freedom - Minutemen
    d = NearestPlayingRadio(0x001642EE, 0x000C3CF9, radius)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:freedom"
    endif

    ; Institute Radio - classical. Mantella drops this once the Institute has
    ; fallen: the station goes off air permanently, so a receiver left switched
    ; on is broadcasting nothing.
    d = NearestPlayingRadio(0x000CA89D, 0x0014507B, radius)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:institute"
        int instSong = StationCurrentSong(0x00031C1A)
        if instSong >= 0
            data += "|song:" + instSong as String
        endif
    endif

    ; Atomic Radio (mod): its own receiver object, resolved by file so a
    ; missing plugin is simply None. It plays the Diamond City songbook with
    ; its own hosts; the track is not readable, so no song index.
    d = NearestPlayingRadioFromFile(0x003E8A, "AtomicRadio.esp", radius)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:atomicradio"
    endif

    ; Backlot Radio (mod, v75): its own ON/OFF receiver pair, resolved by file
    ; so a missing plugin is simply None. Its station quest keeps a CurrentSong
    ; the way Diamond City's does, so the track goes out with it.
    d = ClosestPlayingForm(Game.GetFormFromFile(0x000F9D, "BacklotRadio.esp"), radius, -1.0)
    d = ClosestPlayingForm(Game.GetFormFromFile(0x000F9E, "BacklotRadio.esp"), radius, d)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:backlot"
        int blSong = BacklotCurrentSong()
        if blSong > 0
            data += "|song:" + blSong as String
        endif
    endif

    ; WRVR (v140): Rex Goodman's station (WRVR.esp, built by this project) - its own ON/OFF
    ; receiver pair and a station quest that keeps a CurrentSong the way Backlot's does.
    d = ClosestPlayingForm(Game.GetFormFromFile(0x000806, "WRVR.esp"), radius, -1.0)
    d = ClosestPlayingForm(Game.GetFormFromFile(0x000807, "WRVR.esp"), radius, d)
    if d >= 0.0 && d < bestDist
        bestDist = d
        data = "station:wrvr"
        int wrvrSong = WRVRCurrentSong()
        if wrvrSong > 0
            data += "|song:" + wrvrSong as String
        endif
    endif

    ; Old World Radio's 36 stations, from the cached sweep. Mantella has no
    ; track for any of them - OWR names every audio file by number and its
    ; terminals hold only volume settings - so the station goes out on its own
    ; and radio_context says outright that the content is unknown.
    FindNearestOwr(radius)
    if owrNearestDist >= 0.0 && owrNearestDist < bestDist
        bestDist = owrNearestDist
        data = "station:" + owrNearestStation
    endif

    ; Distance to the nearest playing set, so Python can tell "in the room
    ; with it" from "somewhere across the settlement". The sweep reaches 20
    ; metres, and a receiver that far off was being described as though the
    ; NPC were standing beside it.
    if data != "" && bestDist >= 0.0
        data += "|dist:" + (bestDist as int)
    endif
    ; Nothing playing. Mantella needs to tell "the set beside the player was
    ; switched off" from "the player walked out of the sweep": both used to
    ; arrive as "" and every walk away from a radio was announced as
    ; switching it off. So: "off:<dist>" when the
    ; nearest receiver in the sweep is silent, "none" when there is no
    ; receiver at all. "" is left to mean an older script.
    if data == ""
        float silent = NearestSilentRadio(radius)
        if silent >= 0.0
            data = "off:" + (silent as int)
        else
            data = "none"
        endif
    endif
    _radioDataStr = data   ; (v68) kept for BuildSettlementData's 15 s cache
    F4SE_HTTP.setString(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_NEARBY_RADIO, data)
EndFunction

; Distance to the closest workshop receiver of any station that is switched
; OFF, or -1 if none is within the sweep. Same base objects as the playing
; scan, the opposite IsRadioOn test.
Float Function NearestSilentRadio(float radius)
    float best = -1.0
    int[] bases = new int[6]
    bases[0] = 0x00082447
    bases[1] = 0x00143AD1
    bases[2] = 0x001642EE
    bases[3] = 0x000C3CF9
    bases[4] = 0x000CA89D
    bases[5] = 0x0014507B
    int b = 0
    while b < bases.Length
        best = ClosestSilentForm(Game.GetFormFromFile(bases[b], "Fallout4.esm"), radius, best)
        b += 1
    endwhile
    ; Atomic Radio's receiver too, else a settlement whose only set is an
    ; Atomic one reports "none" and its switched-on/off events never fire.
    best = ClosestSilentForm(Game.GetFormFromFile(0x003E8A, "AtomicRadio.esp"), radius, best)
    ; Backlot Radio's pair (v75).
    best = ClosestSilentForm(Game.GetFormFromFile(0x000F9D, "BacklotRadio.esp"), radius, best)
    best = ClosestSilentForm(Game.GetFormFromFile(0x000F9E, "BacklotRadio.esp"), radius, best)
    ; WRVR's pair (v140).
    best = ClosestSilentForm(Game.GetFormFromFile(0x000806, "WRVR.esp"), radius, best)
    best = ClosestSilentForm(Game.GetFormFromFile(0x000807, "WRVR.esp"), radius, best)
    ; And Old World Radio's, from the cache the playing scan already built.
    best = ClosestSilentOwr(radius, best)
    return best
EndFunction

Float Function ClosestSilentForm(Form baseObj, float radius, float best)
    if !baseObj
        return best
    endif
    ObjectReference[] found = playerRef.FindAllReferencesOfType(baseObj, radius)
    int i = 0
    while found && i < found.Length
        if found[i] && !found[i].IsRadioOn()
            float dist = playerRef.GetDistance(found[i])
            if best < 0.0 || dist < best
                best = dist
            endif
        endif
        i += 1
    endwhile
    return best
EndFunction

; Same as NearestPlayingRadio for a receiver from another plugin.
Float Function NearestPlayingRadioFromFile(int baseFormID, String plugin, float radius)
    return ClosestPlayingForm(Game.GetFormFromFile(baseFormID, plugin), radius, -1.0)
EndFunction

; Distance to the closest reference of either base object that is actually
; playing, or -1 if none is in range.
Float Function NearestPlayingRadio(int onFormID, int offFormID, float radius)
    float best = -1.0
    best = ClosestPlaying(onFormID, radius, best)
    best = ClosestPlaying(offFormID, radius, best)
    return best
EndFunction

Float Function ClosestPlaying(int baseFormID, float radius, float best)
    return ClosestPlayingForm(Game.GetFormFromFile(baseFormID, "Fallout4.esm"), radius, best)
EndFunction

Float Function ClosestPlayingForm(Form baseObj, float radius, float best)
    if !baseObj
        return best
    endif
    ObjectReference[] found = playerRef.FindAllReferencesOfType(baseObj, radius)
    if !found || found.Length == 0
        return best
    endif
    int i = 0
    while i < found.Length
        if found[i] && found[i].IsRadioOn()
            float dist = playerRef.GetDistance(found[i])
            if best < 0.0 || dist < best
                best = dist
            endif
        endif
        i += 1
    endwhile
    return best
EndFunction

; ---------------------------------------------------------------------------
; Old World Radio: 36 stations across OWR.esp and OWR2.esp.
;
; Both plugins build their stations the way the game builds its own - a
; workshop-buildable Radio<CODE>Receiver / ...ReceiverOff pair - so the same
; scan finds them. What differs is the cost: 72 base objects swept on every
; poll is ten times the vanilla scan, on top of the per-turn work already
; there. A radio does not move, so the sweep is cached. The full sweep runs
; when the player changes cell or after OWR_RESCAN_SECONDS, and every other
; poll re-tests only the receivers already found - a distance and an
; IsRadioOn per set, rather than a reference search per station.
;
; The cost of that: a radio built during a conversation is not noticed until
; the next sweep. Both plugins resolve by file, so an uninstalled one is
; simply no stations rather than an error.
;
; The table is generated from src/owr_stations.py.
; ---------------------------------------------------------------------------
float property OWR_RESCAN_SECONDS = 30.0 auto hidden

; Papyrus arrays cap at 128, and 36 stations already need 72 entries.
int property OWR_MAX_FOUND = 120 auto hidden

Form[] owrReceivers          ; every receiver base object, on and off variants
String[] owrStations         ; the station code for each, same index
ObjectReference[] owrFound   ; receivers seen near the player at the last sweep
String[] owrFoundStation     ; their station codes, same index
Cell owrSweptIn
float owrSweptAt
String owrNearestStation     ; results of FindNearestOwr - Papyrus has no out
float owrNearestDist         ; parameters, so they come back in variables

Function BuildOwrIndex()
    if owrReceivers
        return
    endif
    owrReceivers = new Form[0]
    owrStations = new String[0]
    AddOwrStation("OWR.esp", 0x004CB7, 0x004CB8, "8bh")
    AddOwrStation("OWR.esp", 0x0030E1, 0x0030E2, "asr")
    AddOwrStation("OWR.esp", 0x003251, 0x003252, "bbb")
    AddOwrStation("OWR.esp", 0x0032F9, 0x0032FA, "cjrs")
    AddOwrStation("OWR.esp", 0x004E4F, 0x004E50, "ctdn")
    AddOwrStation("OWR.esp", 0x003F92, 0x003F93, "cvd")
    AddOwrStation("OWR.esp", 0x003A97, 0x003A98, "fngs")
    AddOwrStation("OWR.esp", 0x005AB6, 0x005AB7, "gnr")
    AddOwrStation("OWR.esp", 0x002C86, 0x002C87, "gop")
    AddOwrStation("OWR.esp", 0x0048D6, 0x0048D7, "mb")
    AddOwrStation("OWR.esp", 0x003909, 0x00390A, "msm")
    AddOwrStation("OWR.esp", 0x003E10, 0x003E11, "nfr")
    AddOwrStation("OWR.esp", 0x002D7E, 0x002D7F, "nin")
    AddOwrStation("OWR.esp", 0x0056D5, 0x0056D6, "nwr")
    AddOwrStation("OWR.esp", 0x0036B3, 0x0036B4, "owt")
    AddOwrStation("OWR.esp", 0x003F08, 0x003F09, "pew")
    AddOwrStation("OWR.esp", 0x004F35, 0x004F36, "ppt")
    AddOwrStation("OWR.esp", 0x002E44, 0x002E45, "rrrb")
    AddOwrStation("OWR.esp", 0x003039, 0x00303A, "sfm")
    AddOwrStation("OWR.esp", 0x002F37, 0x002F38, "tfc")
    AddOwrStation("OWR.esp", 0x003D09, 0x003D0A, "tsb")
    AddOwrStation("OWR.esp", 0x0033A1, 0x0033A2, "tt")
    AddOwrStation("OWR.esp", 0x0050BB, 0x0050BC, "ttz")
    AddOwrStation("OWR.esp", 0x005124, 0x005125, "tve")
    AddOwrStation("OWR.esp", 0x003516, 0x003517, "twc")
    AddOwrStation("OWR.esp", 0x00526E, 0x00526F, "waa")
    AddOwrStation("OWR.esp", 0x003FEF, 0x003FF0, "wvr")
    AddOwrStation("OWR.esp", 0x004042, 0x004043, "xm")
    AddOwrStation("OWR.esp", 0x003BEE, 0x003BEF, "zh")
    AddOwrStation("OWR2.esp", 0x0036B3, 0x0036B4, "enb")
    AddOwrStation("OWR2.esp", 0x003D09, 0x003D0A, "hcb")
    AddOwrStation("OWR2.esp", 0x006363, 0x006364, "rcr")
    AddOwrStation("OWR2.esp", 0x000FA5, 0x000FA6, "rrf")
    AddOwrStation("OWR2.esp", 0x003516, 0x003517, "tcl")
    AddOwrStation("OWR2.esp", 0x006A11, 0x006A12, "tcm")
    AddOwrStation("OWR2.esp", 0x0060CB, 0x0060CC, "wyn")
EndFunction

Function AddOwrStation(String plugin, int onFormID, int offFormID, String code)
    Form receiverOn = Game.GetFormFromFile(onFormID, plugin)
    if receiverOn
        owrReceivers.Add(receiverOn)
        owrStations.Add(code)
    endif
    ; The workshop recipe builds the Off variant and the reference keeps that
    ; base object even while it plays, exactly as the vanilla sets do.
    Form receiverOff = Game.GetFormFromFile(offFormID, plugin)
    if receiverOff
        owrReceivers.Add(receiverOff)
        owrStations.Add(code)
    endif
EndFunction

; Refresh the list of OWR receivers near the player, if it is due. An empty
; result still counts as a sweep: a settlement with none must not re-search 72
; base objects on every poll for the next thirty seconds.
Function SweepOwr(float radius)
    BuildOwrIndex()
    if owrReceivers.Length == 0
        return
    endif
    Cell here = playerRef.GetParentCell()
    float now = Utility.GetCurrentRealTime()
    if owrFound && here == owrSweptIn && (now - owrSweptAt) < OWR_RESCAN_SECONDS
        return
    endif
    owrSweptIn = here
    owrSweptAt = now
    owrFound = new ObjectReference[0]
    owrFoundStation = new String[0]
    int i = 0
    while i < owrReceivers.Length && owrFound.Length < OWR_MAX_FOUND
        ObjectReference[] hits = playerRef.FindAllReferencesOfType(owrReceivers[i], radius)
        int h = 0
        while hits && h < hits.Length && owrFound.Length < OWR_MAX_FOUND
            if hits[h]
                owrFound.Add(hits[h])
                owrFoundStation.Add(owrStations[i])
            endif
            h += 1
        endwhile
        i += 1
    endwhile
EndFunction

; Nearest OWR receiver that is playing. Leaves owrNearestDist at -1 when there
; is none, the way the vanilla scans report nothing in range.
Function FindNearestOwr(float radius)
    owrNearestStation = ""
    owrNearestDist = -1.0
    SweepOwr(radius)
    int i = 0
    while owrFound && i < owrFound.Length
        ObjectReference receiver = owrFound[i]
        if receiver
            float dist = playerRef.GetDistance(receiver)
            ; The cache outlives the player walking away from it, so the sweep
            ; radius is applied again here rather than trusted from before.
            if dist <= radius && receiver.IsRadioOn()
                if owrNearestDist < 0.0 || dist < owrNearestDist
                    owrNearestDist = dist
                    owrNearestStation = owrFoundStation[i]
                endif
            endif
        endif
        i += 1
    endwhile
EndFunction

; Nearest OWR receiver that is switched OFF, from the same cache. Without this
; a settlement whose only set is an OWR one reports "none", and the
; switched-on and switched-off events never fire for it.
Float Function ClosestSilentOwr(float radius, float best)
    SweepOwr(radius)
    int i = 0
    while owrFound && i < owrFound.Length
        ObjectReference receiver = owrFound[i]
        if receiver && !receiver.IsRadioOn()
            float dist = playerRef.GetDistance(receiver)
            if dist <= radius && (best < 0.0 || dist < best)
                best = dist
            endif
        endif
        i += 1
    endwhile
    return best
EndFunction

; The station quest tracks which track is playing as an int. It is an index, not
; a title - Mantella maps it, and ignores it when it has no mapping.
Int Function StationCurrentSong(int questFormID)
    Quest stationQuest = Game.GetFormFromFile(questFormID, "Fallout4.esm") as Quest
    if !stationQuest || !stationQuest.IsRunning()
        return -1
    endif
    RadioDiamondCityQuestScript dcScript = stationQuest as RadioDiamondCityQuestScript
    if dcScript
        return dcScript.CurrentSong
    endif
    RadioInstituteQuestScript instScript = stationQuest as RadioInstituteQuestScript
    if instScript
        return instScript.CurrentSong
    endif
    return -1
EndFunction

; Backlot Radio's CurrentSong (v75), or -1. The station quest (xx000FA0) carries
; RadioBacklotScript with an Int property CurrentSong, set by each song
; introduction's fragment. Read by name: Mantella does not compile against the
; mod's script.
Int Function BacklotCurrentSong()
    Quest stationQuest = Game.GetFormFromFile(0x000FA0, "BacklotRadio.esp") as Quest
    if !stationQuest || !stationQuest.IsRunning()
        return -1
    endif
    ScriptObject station = stationQuest.CastAs("RadioBacklotScript")
    if !station
        return -1
    endif
    return station.GetPropertyValue("CurrentSong") as int
EndFunction

; WRVR's CurrentSong (v140), or -1: the station quest (WRVR.esp 0x801) carries WRVRQuest with an Int
; property CurrentSong, set by each introduction's fragment. Read by name, as Backlot's is.
Int Function WRVRCurrentSong()
    Quest stationQuest = Game.GetFormFromFile(0x000801, "WRVR.esp") as Quest
    if !stationQuest || !stationQuest.IsRunning()
        return -1
    endif
    ScriptObject station = stationQuest.CastAs("WRVRQuest")
    if !station
        return -1
    endif
    return station.GetPropertyValue("CurrentSong") as int
EndFunction

; (v84) SKK Settlement Attack System's attack in progress, for the distress beacon:
;   ""                                      no attack, or SKK not installed
;   "warning|<settlement>"                  SKK's "may soon be attacked" step
;   "attack|<settlement>|<names>|<alive>"   attackers spawned; up to four names, comma separated
; Read by name from SKK_SASScript on its quest (SKKSettlementAttackSystem.esp 0x800):
; bAttackWarningShown / bAttackRunning, Alias_AttackLocation, Alias_Attackers. SKK takes
; each dead attacker out of that collection and resets both flags when the last one
; is gone (CleanupAttack), so "" after an attack is the all-clear. Asked once per
; request - attacks come hours apart, a timer would be waste.
String Function SKKAttackState()
    Quest sas = Game.GetFormFromFile(0x000800, "SKKSettlementAttackSystem.esp") as Quest
    if !sas || !sas.IsRunning()
        return ""
    endif
    ScriptObject sasScript = sas.CastAs("SKK_SASScript")
    if !sasScript
        return ""
    endif
    bool attacking = sasScript.GetPropertyValue("bAttackRunning") as bool
    bool warned = sasScript.GetPropertyValue("bAttackWarningShown") as bool
    if !attacking && !warned
        return ""
    endif
    String place = ""
    LocationAlias placeAlias = sasScript.GetPropertyValue("Alias_AttackLocation") as LocationAlias
    if placeAlias
        Location attacked = placeAlias.GetLocation()
        if attacked
            place = attacked.GetName()
        endif
    endif
    if !attacking
        return "warning|" + place
    endif
    String names = ""
    int alive = 0
    RefCollectionAlias attackers = sasScript.GetPropertyValue("Alias_Attackers") as RefCollectionAlias
    if attackers
        int i = 0
        ; the count is read again each pass: SKK drops the dead from the collection while this runs, and a
        ; count taken once read past the end ("Index 19 for GetAt is outside max range (19)")
        while i < attackers.GetCount()
            Actor attacker = attackers.GetAt(i) as Actor
            if attacker && !attacker.IsDead()
                alive += 1
                if alive <= 4
                    if names != ""
                        names += ","
                    endif
                    names += attacker.GetDisplayName()
                endif
            endif
            i += 1
        endwhile
    endif
    return "attack|" + place + "|" + names + "|" + alive
EndFunction

; (v86) Incoming radio calls - someone calls the player (src/incoming_calls.py).
; MantellaListenerScript asks every IncomingCheckSeconds while the player is idle; the
; server answers with a caller or none. A caller rings (the server plays the bell) and
; is kept for INCOMING_ANSWER_SECONDS: the Radio Handset used in that time opens the call
; straight to them (StartRadioCall). The ringing call itself lives in the repository - this
; script is re-initialized by every conversation's Start().
int _incomingAnswered = 0       ; the answered caller's form id while their call runs (set after Start())
float INCOMING_ANSWER_SECONDS = 30.0

; (v154) A save loaded from before the server's last known moment: the server counts the memories dated after
; it (src/remember/rollback.py), the player chooses with MantellaWorld.esp's two-button message, and "delete"
; removes them so the world matches the save - SkyrimNet's timeline check. The day is taken when the check is
; sent and sent again with the answer: the clock runs on while the reply is awaited. The server echoes the day,
; so an answer to an earlier load (two quickloads in a row) is told apart and ignored. State lives on the
; repository: a conversation start wipes this script's variables.
float LOAD_CHECK_SAME_DAY = 0.0005 const       ; under a game minute: the echoed day is the one sent

Function SendLoadCheck()
    repository.loadCheckDay = Utility.GetCurrentGameTime()
    repository.rollbackPending = false
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_LOADCHECK)
    F4SE_HTTP.setFloat(handle, "mantella_game_days", repository.loadCheckDay)
    F4SE_HTTP.setString(handle, "mantella_worldid", repository.WorldId())
    ; (v204) out of the vault yet: the server's open mic starts nothing before it
    F4SE_HTTP.setBool(handle, "mantella_prologue_over", repository.prologueOver)
    F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, mConsts.HTTP_ROUTE_MAIN)
EndFunction

bool Function LoadCheckPending()
    return repository.rollbackPending
EndFunction

bool Function IsLoadCheckReply(String replyType)
    return replyType == mConsts.KEY_REPLYTYPE_LOADCHECK || replyType == mConsts.KEY_REPLYTYPE_ROLLBACKDONE
EndFunction

; true when the reply was the load check's (or the rollback's); false for anything else
bool Function HandleLoadCheckReply(int handle)
    String replyType = F4SE_HTTP.getString(handle, mConsts.KEY_REPLYTYPE, "")
    if !IsLoadCheckReply(replyType)
        return false
    endif
    float echoed = F4SE_HTTP.getFloat(handle, "mantella_game_days", 0.0)
    if Math.abs(echoed - repository.loadCheckDay) > LOAD_CHECK_SAME_DAY
        Debug.Trace("[Mantella][Load] " + replyType + " for day " + echoed + " is an earlier load's (this one: " + repository.loadCheckDay + ") - ignored")
        return true
    endif
    if replyType == mConsts.KEY_REPLYTYPE_ROLLBACKDONE
        repository.rollbackPending = false
        int gone = F4SE_HTTP.getInt(handle, mConsts.KEY_ROLLBACK_COUNT, 0)
        if gone > 0
            Debug.Notification("Mantella: " + gone + " memories from after this save were deleted")
        endif
        Debug.Trace("[Mantella][Load] rollback done: " + gone + " record(s) removed")
        return true
    endif
    if repository.rollbackPending
        return true                     ; the check was answered already (sent twice on a first install)
    endif
    int count = F4SE_HTTP.getInt(handle, mConsts.KEY_ROLLBACK_COUNT, 0)
    float hours = F4SE_HTTP.getFloat(handle, mConsts.KEY_ROLLBACK_HOURS, 0.0)
    Debug.Trace("[Mantella][Load] load check: " + count + " record(s) dated after this save, " + hours + " game hours")
    if count <= 0
        return true
    endif
    Message box = Game.GetFormFromFile(0x801, "MantellaWorld.esp") as Message
    if !box
        Debug.Trace("[Mantella][Load] MantellaWorld.esp has no rollback message (old plugin) - memories kept")
        return true
    endif
    int choice = box.Show(hours, count as float)        ; 0 = keep them (first, the default), 1 = delete them
    SendRollback(choice == 1)
    return true
EndFunction

Function SendRollback(bool deleteThem)
    repository.rollbackPending = true
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_ROLLBACK)
    F4SE_HTTP.setFloat(handle, "mantella_game_days", repository.loadCheckDay)
    F4SE_HTTP.setString(handle, "mantella_worldid", repository.WorldId())
    if deleteThem
        F4SE_HTTP.setString(handle, mConsts.KEY_ROLLBACK_CHOICE, "delete")
    else
        F4SE_HTTP.setString(handle, mConsts.KEY_ROLLBACK_CHOICE, "keep")
    endif
    Debug.Trace("[Mantella][Load] the player chose to " + (deleteThem as string) + " delete the memories after day " + repository.loadCheckDay)
    F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, mConsts.HTTP_ROUTE_MAIN)
EndFunction

; (v156) A companion summoned over the radio has just been added to this running conversation, with their
; greeting queued as an event. Nothing goes to the server while the microphone waits, so it heard of them only
; with the player's next line and they stood there silent. This tells it now, with the actors and the context
; (the greeting event in it); the server ends the mic wait and the newcomer speaks.
Function SendArrival(String name)
    if _hasBeenStopped || _isRadioCall
        return
    endif
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_ARRIVAL)
    F4SE_HTTP.setString(handle, mConsts.KEY_ARRIVAL_NAME, name)
    AddCurrentActorsAndContext(handle)
    Debug.Trace("[Mantella][Radio] arrival of " + name + " sent to the server")
    F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, mConsts.HTTP_ROUTE_MAIN)
EndFunction

Function SendIncomingCheck(String followers)
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, "mantella_incoming_check")
    F4SE_HTTP.setFloat(handle, "mantella_game_days", Utility.GetCurrentGameTime())
    F4SE_HTTP.setString(handle, "mantella_skk_attack", SKKAttackState())
    ; the playthrough, so calls and attacks are filed under it before any conversation this session
    F4SE_HTTP.setString(handle, "mantella_worldid", repository.WorldId())
    F4SE_HTTP.setString(handle, "mantella_followers", followers)
    F4SE_HTTP.setString(handle, "mantella_pilot_status", PilotStatusForCall())
    ; (v204) out of the vault yet: the server's open mic starts nothing before it
    F4SE_HTTP.setBool(handle, "mantella_prologue_over", repository.prologueOver)
    ; (v130) a caller the game found dead: the server stops offering them (it rang a dead pilot otherwise)
    ; kept until a reply shows the check arrived (IncomingReportsDelivered): cleared here, a check sent to a
    ; server that was not running lost the report and the same caller was offered again
    _reportedDead = repository.deadCallerName
    _reportedUnresolved = repository.unresolvedCallerName
    _reportedFix = repository.movedRefFix
    if repository.movedRefFix != ""
        F4SE_HTTP.setString(handle, "mantella_ref_fix", repository.movedRefFix)
    endif
    _ringSent = false
    ; the ring is played once the caller has been found here (SendIncomingRinging), not with the offer
    F4SE_HTTP.setBool(handle, "mantella_ring_on_confirm", true)
    if repository.deadCallerName != ""
        F4SE_HTTP.setString(handle, "mantella_dead_caller", repository.deadCallerName)
    endif
    ; (v145) a caller the game found no actor for: the server rang the player for nobody and must not again
    if repository.unresolvedCallerName != ""
        F4SE_HTTP.setString(handle, "mantella_unresolved_caller", repository.unresolvedCallerName)
    endif
    F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, mConsts.HTTP_ROUTE_MAIN)
EndFunction

; The reply to SendIncomingCheck: true when it was one (handled here), false for anything else.
String _reportedDead = ""
String _reportedUnresolved = ""
String _reportedFix = ""
bool _ringSent = false

; The server answered a check: what that check reported has arrived. A name set since is kept for the next.
Function IncomingReportsDelivered()
    if _reportedDead != "" && repository.deadCallerName == _reportedDead
        repository.deadCallerName = ""
    endif
    if _reportedUnresolved != "" && repository.unresolvedCallerName == _reportedUnresolved
        repository.unresolvedCallerName = ""
    endif
    if _reportedFix != "" && repository.movedRefFix == _reportedFix
        repository.movedRefFix = ""
    endif
    _reportedDead = ""
    _reportedUnresolved = ""
    _reportedFix = ""
EndFunction

; The caller was found and the call is on screen: the server plays the ring now. Its answer is read by the
; same poll that read the offer (TakeRingSent).
Function SendIncomingRinging(String callerName)
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, "mantella_incoming_ringing")
    F4SE_HTTP.setString(handle, "mantella_incoming_name", callerName)
    F4SE_HTTP.sendLocalhostHttpRequest(handle, mConsts.HTTP_PORT, mConsts.HTTP_ROUTE_MAIN)
    _ringSent = true
EndFunction

; True once after a ring was asked for: one more reply is due on the queue.
bool Function TakeRingSent()
    bool sent = _ringSent
    _ringSent = false
    return sent
EndFunction

bool Function HandleIncomingReply(int handle)
    String replyType = F4SE_HTTP.getString(handle, mConsts.KEY_REPLYTYPE, "")
    if replyType == "mantella_incoming_none" || replyType == "mantella_incoming_call"
        IncomingReportsDelivered()
    endif
    if replyType == "mantella_incoming_none"
        return true
    elseif replyType != "mantella_incoming_call"
        return false
    endif
    String callerName = F4SE_HTTP.getString(handle, "mantella_incoming_name", "")
    String callerRef = F4SE_HTTP.getString(handle, "mantella_incoming_ref", "")
    Actor caller = ResolveCaller(callerRef, \
                                 F4SE_HTTP.getString(handle, "mantella_incoming_settler_ref", ""))
    if !caller && callerRef != "" && callerName != ""
        caller = FindMovedActor(callerRef as int, callerName)
    endif
    if !caller || caller.IsDead()
        Debug.Trace("[Mantella][Call] incoming call from " + callerName + " dropped - no living actor for it")
        if caller
            repository.deadCallerName = callerName      ; (v130) told to the server with the next check
        else
            repository.unresolvedCallerName = callerName    ; (v145) no actor at all: the server stops offering them
        endif
        return true
    endif
    repository.SetIncomingCall(caller, callerName, INCOMING_ANSWER_SECONDS)
    SendIncomingRinging(callerName)
    Debug.Notification("Incoming call: " + callerName)
    Debug.Trace("[Mantella][Call] incoming call from " + callerName + " (" + caller.GetFormID() + "), answer within " + INCOMING_ANSWER_SECONDS + " s")
    return true
EndFunction

; The caller's actor: a full form id (signed decimal), or for a registry settler "a|b" - its
; six digits under the two load indexes it may have.
; A stored form id carries its plugin's place in the load order, and that place moves when a plugin above
; it is added or removed: the id then names nothing, or something else. The same record is looked for
; under every other place. With a name it must be an actor of that name; without one it must be the only
; actor found, or nobody is taken. What is found is kept for the server (movedRefFix).
String _calleeNameHint = ""

Actor Function FindMovedActor(int fullId, String name)
    int low = fullId % 0x1000000
    if low < 0
        low += 0x1000000
    endif
    ; never without a name, and not for ids made in the save (FF) or from a light plugin (FE): those
    ; do not move this way, and a look-alike under another place would be a stranger
    int top = (fullId - low) / 0x1000000
    if name == "" || top == -1 || top == -2
        return None
    endif
    Actor found = None
    int matches = 0
    int index = 0
    while index < 0xFE
        int candidate = index * 0x1000000 + low
        if index >= 0x80
            candidate = (index - 0x100) * 0x1000000 + low       ; the same 32 bits, without overflow
        endif
        if candidate != fullId
            Actor a = Game.GetForm(candidate) as Actor
            if a && a.GetDisplayName() == name
                found = a
                matches += 1
            endif
        endif
        index += 1
    endwhile
    if matches != 1
        Debug.Trace("[Mantella][Call] id " + fullId + " (" + name + "): " + matches + " actors under other load places - nobody taken")
        return None
    endif
    Debug.Trace("[Mantella][Call] id " + fullId + " is " + found.GetDisplayName() + " at " + found.GetFormID() + " now: their plugin moved in the load order")
    repository.movedRefFix = found.GetDisplayName() + "|" + found.GetFormID()
    return found
EndFunction

Actor Function ResolveCaller(String fullId, String settlerIds)
    if fullId != ""
        return Game.GetForm(fullId as int) as Actor
    endif
    if settlerIds == ""
        return None
    endif
    int bar = SUP_F4SEVR.SUPStringFind(settlerIds, "|", 0, 0)
    if bar < 0
        return Game.GetForm(settlerIds as int) as Actor
    endif
    int total = SUP_F4SEVR.StringGetLength(settlerIds)
    Actor first = Game.GetForm(SUP_F4SEVR.StringErase(settlerIds, bar, total - bar) as int) as Actor
    if first
        return first
    endif
    return Game.GetForm(SUP_F4SEVR.StringErase(settlerIds, 0, bar + 1) as int) as Actor
EndFunction

; The pilot's aircraft for the check: "fuel:<0-100>|hull:<0-100>|state:<flying state>|aboard:<0/1>", "" without one.
; (v113) Fusion cores in the aircraft's hold, the fuel beyond the core in use.
int Function SpareCores(ObjectReference bird)
    Form core = Game.GetForm(0x00075FE4)        ; AmmoFusionCore
    if !bird || !core
        return 0
    endif
    return bird.GetItemCount(core)
EndFunction

String Function PilotStatusForCall()
    ObjectReference bird = GetPersonalVertibird()
    if !bird
        return ""
    endif
    ; Whose aircraft this is (FPVLinkPilot, aircraft -> pilot), sent as "pilot:": the server lets
    ; only that pilot call about it - one pilot's low fuel never has another calling (v91; the v94
    ; "his own bird" swap was a no-op - the pilot's own bird IS this one - and is gone, v97)
    Keyword pilotLink = Game.GetFormFromFile(0x0000080E, "FPVertibird.esp") as Keyword
    ObjectReference itsPilot = None
    if pilotLink
        itsPilot = bird.GetLinkedRef(pilotLink)
    endif
    String status = ""
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    if fpv
        status = "fuel:" + ((fpv.CallFunction("FPV_GetFuelRemaining", new Var[0]) as float) as int) + "|"
        ; (v113) the spare cores in the hold: FPV loads one by itself when the core in use runs dry,
        ; so 15% with four spares is no emergency
        status += "cores:" + SpareCores(bird) + "|"
    endif
    int hull = (bird.GetValuePercentage(Game.GetHealthAV()) * 100.0) as int
    int aboard = 0
    if IsPlayerAboardVertibird()
        aboard = 1
    endif
    status += "hull:" + hull + "|state:" + GetVertibirdFlyingState() + "|aboard:" + aboard
    ; (v91) whose aircraft this is (FPVLinkPilot, aircraft -> pilot): with two pilots, one's low fuel
    ; must not have the other calling about it
    if itsPilot
        status += "|pilot:" + itsPilot.GetFormID()
    endif
    return status
EndFunction

; Nearest Videos of the Wasteland film that is actually showing (v49).
;
; VOTW's media player places a VIDEO activator on the display while a tape
; plays (VotW_MediaPlayerScript: PlaceAtNode on the display's rendering node)
; and deletes it when playback stops or the tape is pulled. That placed video
; is the picture. The display's own on/off actor value, used up to v48, is
; not: after a reload it stays set on a dark screen (its video is gone with
; the save), and a projector "on" with no tape in it was reported as a film.
;
; Every video pack registers its videos and tapes into VOTW's master lists in
; lockstep (votw_addtolistsscript.AddToMainLists), so the video's index in the
; master video list is the tape's index in the master media list, and the
; tape's name ("Nosferatu Part 01") names the film.
;
; Wire: "type:projector|src:video|title:Nosferatu Part 01" ("title:" omitted
; when the lists disagree). src:video tells the server this reading came from
; a placed video, so readings from older scripts are ignored.
;
; 600 units and the same storey: neither LOS native works in FO4VR (see
; MantellaListenerScript), and FindAllReferencesOfType goes through walls.
;
; Silently does nothing when VOTW is not installed - GetFormFromFile returns
; None and the value stays empty.
Function BuildScreenData(int customValuesHandle)
    float radius = 600.0
    string data = PlayingVideo(0x00001EDA, 0x00001ED9, "projector", radius)
    if data == ""
        data = PlayingVideo(0x00000803, 0x00000802, "television", radius)
    endif
    _screenDataStr = data   ; (v68) kept for BuildSettlementData's 15 s cache
    F4SE_HTTP.setString(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_NEARBY_SCREEN, data)
EndFunction

; The first placed video from VOTW's master video list within reach, as a
; wire string, or "" when nothing is showing.
string Function PlayingVideo(int videoListID, int mediaListID, string kind, float radius)
    FormList videos = Game.GetFormFromFile(videoListID, "VotWMaster.esm") as FormList
    if !videos || videos.GetSize() == 0
        return ""
    endif
    ObjectReference[] found = playerRef.FindAllReferencesOfType(videos, radius)
    if !found || found.Length == 0
        return ""
    endif
    float playerZ = playerRef.GetPositionZ()
    int i = 0
    while i < found.Length
        ObjectReference video = found[i]
        if video && !video.IsDeleted() && !video.IsDisabled()
            float dz = video.GetPositionZ() - playerZ
            if dz < 100.0 && dz > -100.0
                string data = "type:" + kind + "|src:video"
                FormList media = Game.GetFormFromFile(mediaListID, "VotWMaster.esm") as FormList
                int idx = videos.Find(video.GetBaseObject())
                if media && idx >= 0 && idx < media.GetSize()
                    Form tape = media.GetAt(idx)
                    if tape && tape.GetName() != ""
                        data += "|title:" + tape.GetName()
                    endif
                endif
                return data
            endif
        endif
        i += 1
    endwhile
    return ""
EndFunction

; What this actor has on: outfit, armour layered over it, headwear, and whatever
; weapon is in their hands. Power armour is reported on its own - it covers
; everything else and is the only thing anyone would remark on.
;
; Worn apparel comes from F4SE's Actor.GetWornItem(), indexed from biped slot 30:
;   index 3      = slot 33, BODY - the outfit itself
;   index 11..15 = slots 41-45, the [A] ARMOR layer: torso, arms, legs
;   index 16     = slot 46, headband / hats
; Slots 36-40 are the [U] under layer, not where armour sits - scanning those
; reported a combat armour chest piece as headwear.
; An ARMA at a slot means the item lives in another slot, so those are skipped to
; avoid naming the same piece several times.
; Whether an actor is in a power armour frame, without Actor.IsInPowerArmor(),
; which is unreliable for NPCs (true for an NPC in plain clothes, false for
; one sitting in a frame). Two real signals instead: the frame ARMO in the body slot
; while the actor is loaded, and - loaded or not - the frame itself, which
; the actor is USING as furniture (keywords isPowerArmorFrame and
; FurnitureTypePowerArmor). The player's own flag is fine.
bool Function InPowerArmourFrame(Actor who)
    if !who
        return false
    endif
    if who == playerRef
        return playerRef.IsInPowerArmor()
    endif
    Armor bodyItem = GetWornArmorAt(who, 3)
    if bodyItem && SUP_F4SEVR.StringContains(bodyItem.GetName(), "Armor Frame")
        return true
    endif
    ObjectReference furn = who.GetFurnitureReference()
    if furn
        Keyword frameKw = Game.GetForm(0x0015503F) as Keyword
        Keyword furnKw = Game.GetForm(0x0003430B) as Keyword
        if (frameKw && furn.HasKeyword(frameKw)) || (furnKw && furn.HasKeyword(furnKw))
            return true
        endif
    endif
    return false
EndFunction

; Only adult humans and ghouls: never a child (IsChild, the child keyword), never another race.
bool Function AdultHumanOrGhoul(Actor a)
    if !a
        return false
    endif
    if a == playerRef
        return true
    endif
    if a.IsChild()
        return false
    endif
    Keyword childKw = Game.GetFormFromFile(0x001157E8, "Fallout4.esm") as Keyword
    if childKw && a.HasKeyword(childKw)
        return false
    endif
    Race r = a.GetRace()
    if !r
        return false
    endif
    return r == Game.GetFormFromFile(0x00013746, "Fallout4.esm") as Race || r == Game.GetFormFromFile(0x000EAFB6, "Fallout4.esm") as Race
EndFunction

; (v88) The face an NPC makes while speaking (src/face_mood.py). The engine's own
; Actor.ChangeAnimFaceArchetype - Bethesda's quests set moods on NPCs mid-scene (Danny
; InPain, the Mayor Irritated) and reset them with None (Ellie, Clarke, Danny, Geneva).
; Guards, each for a known or possible hazard:
;   - never the player: an archetype on the player breaks the camera;
;   - HumanRace / GhoulRace only: robots, super mutants and creatures have other faces;
;   - alive, with 3D loaded: Bethesda only does it to NPCs on screen;
;   - only Fallout4.esm's AnimFaceArchetype keywords (the server's list), checked here too.
; Everyone changed is noted in the repository and reset with None when the conversation
; ends and on every load (MantellaRepository.ResetFaces), so nobody keeps a mood.
Function SetFaceMood(Actor who, int keywordId)
    ; a reply still being handled as the conversation ends must not set a face after
    ; the reset in CleanupConversation
    if _hasBeenStopped || conversationIsEnding
        return
    endif
    if !who || who == playerRef || who.IsDead() || !who.Is3DLoaded()
        return
    endif
    Race r = who.GetRace()
    if !r || (r != Game.GetFormFromFile(0x00013746, "Fallout4.esm") as Race && r != Game.GetFormFromFile(0x000EAFB6, "Fallout4.esm") as Race)
        return
    endif
    Keyword mood = None
    if keywordId != 0
        ; a Fallout4.esm keyword (load index 00) - the server sends only its fixed list of
        ; AnimFaceArchetype ids; anything else is refused before it reaches the engine
        if keywordId < 0 || keywordId >= 0x01000000
            Debug.Trace("[Mantella][Face] " + keywordId + " is not a Fallout4.esm form - ignored")
            return
        endif
        mood = Game.GetForm(keywordId) as Keyword
        if !mood
            Debug.Trace("[Mantella][Face] " + keywordId + " is not a keyword - ignored")
            return
        endif
    endif
    ; noted FIRST: a mood is only applied when it is sure to be reset later
    if !repository.NoteFaceChanged(who)
        Debug.Trace("[Mantella][Face] reset list full - " + who.GetDisplayName() + " keeps their face")
        return
    endif
    who.ChangeAnimFaceArchetype(mood)
    Debug.Trace("[Mantella][Face] " + who.GetDisplayName() + " -> " + keywordId + " (0 = own face)")
EndFunction

; (v89) Sound under a radio-handset call (MantellaCallStatic.esp, the game's own sounds). Per call, at random:
;   ~45%: soft static - the Pip-Boy radio's background static (0x800) or the Easy City
;         Downs PA hum (Fallout4.esm 000CF6BA) - plus the one-off crackle (0x801) every
;         25-60 s;
;   ~10%: the caller's radio playing faintly in the room (0x802-0x809), and the server
;         is told the song (mantella_call_radio) so the caller can mention it;
;   else: nothing.
; Played on the game's sound system - the server's in-ear player is one sound at a time
; and would hold the caller's lines back. Stopped in CleanupConversation. Without the
; plugin nothing plays.
int _callSoundId = 0
String _callRadioSong = ""
int _CallCrackleTimer = 21 const
float CALL_STATIC_VOLUME = 0.15
float CALL_HUM_VOLUME = 0.12
float CALL_CRACKLE_VOLUME = 0.15
float CALL_RADIO_VOLUME = 0.036     ; ~30% of the preview's level: faint, in the background

Function StartCallSound()
    if _callSoundId > 0
        Sound.StopInstance(_callSoundId)        ; one left from a call that ended as this was starting
    endif
    _callSoundId = 0
    if !_isRadioCall
        return
    endif
    _callRadioSong = ""
    _callRadioPick = -1
    ; every way out is logged: the sound was never heard on any call and no log said which way it went
    if !Game.IsPluginInstalled("MantellaCallStatic.esp")
        Debug.Trace("[Mantella][Call] no call sound: MantellaCallStatic.esp is not loaded")
        return
    endif
    int roll = Utility.RandomInt(0, 99)
    Sound chosen = None
    String which = ""
    float volume = CALL_STATIC_VOLUME
    if roll < 10
        PlayCallRadio(Utility.RandomInt(0, 7))
        return
    elseif roll < 55
        if Utility.RandomInt(0, 1) == 0
            chosen = Game.GetFormFromFile(0x800, "MantellaCallStatic.esp") as Sound
            which = "static (MantellaCallStatic.esp)"
        else
            chosen = Game.GetFormFromFile(0x80A, "MantellaCallStatic.esp") as Sound
            which = "hum (MantellaCallStatic.esp)"
            volume = CALL_HUM_VOLUME
        endif
    else
        Debug.Trace("[Mantella][Call] roll " + roll + ": a quiet line this call")
        return
    endif
    if !chosen
        Debug.Trace("[Mantella][Call] roll " + roll + ": the " + which + " sound marker was not found - nothing plays")
        _callRadioSong = ""
        return
    endif
    _callSoundId = chosen.Play(playerRef)
    if _callSoundId > 0 && (!_isRadioCall || conversationIsEnding)
        ; the call ended while the sound was starting: its stop has already run, with nothing to stop
        Sound.StopInstance(_callSoundId)
        _callSoundId = 0
        return
    endif
    if _callSoundId > 0
        Sound.SetInstanceVolume(_callSoundId, volume)
        Debug.Trace("[Mantella][Call] call sound " + roll + " (" + chosen + ") at " + volume + ", instance " + _callSoundId)
        if _callRadioSong == ""
            StartTimer(Utility.RandomFloat(25.0, 60.0), _CallCrackleTimer)
        endif
    else
        Debug.Trace("[Mantella][Call] roll " + roll + ": " + chosen + " did not play (" + _callSoundId + ")")
        _callRadioSong = ""
    endif
EndFunction

; The caller's radio: one of the eight songs, then - like a station - another one when it
; ends (the game has no "sound finished" event: timed from each song's length).
int _callRadioPick = -1
int _CallRadioNextTimer = 22 const

Function PlayCallRadio(int pick)
    Sound song = Game.GetFormFromFile(0x802 + pick, "MantellaCallStatic.esp") as Sound
    if !song
        Debug.Trace("[Mantella][Call] caller's radio: song marker " + pick + " not found - nothing plays")
        return
    endif
    _callSoundId = song.Play(playerRef)
    if _callSoundId <= 0
        Debug.Trace("[Mantella][Call] caller's radio: " + song + " did not play (" + _callSoundId + ")")
        _callSoundId = 0
        _callRadioSong = ""
        return
    endif
    if !_isRadioCall || conversationIsEnding
        Sound.StopInstance(_callSoundId)
        _callSoundId = 0
        _callRadioSong = ""
        return
    endif
    Sound.SetInstanceVolume(_callSoundId, CALL_RADIO_VOLUME)
    _callRadioPick = pick
    _callRadioSong = CallRadioSongTitle(pick)
    Debug.Trace("[Mantella][Call] caller's radio: " + _callRadioSong + " at " + CALL_RADIO_VOLUME)
    StartTimer(CallRadioSongSeconds(pick) + 2.0, _CallRadioNextTimer)
EndFunction

; Called from OnTimer when the song has run its length: the next one, never the same twice.
Function CallRadioNext()
    if !_isRadioCall || _callRadioPick < 0
        return
    endif
    int pick = (_callRadioPick + Utility.RandomInt(1, 7)) % 8
    PlayCallRadio(pick)
EndFunction

float Function CallRadioSongSeconds(int pick)
    ; measured from the game's own files (Fallout4 - Sounds.ba2)
    if pick == 0
        return 129.1
    elseif pick == 1
        return 151.2
    elseif pick == 2
        return 153.3
    elseif pick == 3
        return 184.1
    elseif pick == 4
        return 68.4
    elseif pick == 5
        return 136.3
    elseif pick == 6
        return 187.8
    endif
    return 156.1
EndFunction

Function StopCallSound()
    CancelTimer(_CallRadioNextTimer)
    _callRadioPick = -1
    CancelTimer(_CallCrackleTimer)
    if _callSoundId > 0
        Sound.StopInstance(_callSoundId)
        Debug.Trace("[Mantella][Call] call sound stopped")
    endif
    _callSoundId = 0
    _callRadioSong = ""
EndFunction

; Called from OnTimer: a crackle now and then while the static runs.
Function CallCrackle()
    if !_isRadioCall || _callSoundId <= 0 || _callRadioSong != ""
        return
    endif
    Sound crackle = Game.GetFormFromFile(0x801, "MantellaCallStatic.esp") as Sound
    if crackle
        int id = crackle.Play(playerRef)
        if id > 0
            Sound.SetInstanceVolume(id, CALL_CRACKLE_VOLUME)
        endif
    endif
    StartTimer(Utility.RandomFloat(25.0, 60.0), _CallCrackleTimer)
EndFunction

String Function CallRadioSongTitle(int pick)
    if pick == 0
        return "Dear Hearts and Gentle People"
    elseif pick == 1
        return "Orange Colored Sky"
    elseif pick == 2
        return "Mighty Mighty Man"
    elseif pick == 3
        return "I Don't Want to Set the World on Fire"
    elseif pick == 4
        return "Accentuate the Positive"
    elseif pick == 5
        return "Atom Bomb Baby"
    elseif pick == 6
        return "Undecided"
    endif
    return "The End of the World"
EndFunction

; A companion character, following now or not: the teammate flag, or the
; faction every vanilla companion joins the first time they follow.
bool Function IsCompanionCharacter(Actor who)
    if who.IsPlayerTeammate()
        return true
    endif
    Faction hasBeen = Game.GetForm(0x000A1B85) as Faction   ; HasBeenCompanionFaction
    return hasBeen && who.IsInFaction(hasBeen)
EndFunction

; (v174) The outfit as built (150-300 ms each), kept until it changes: the player's on the repository, between
; conversations, cleared by the player's equip events; an NPC's for this conversation, cleared by their equip
; events (the Mantella effect reports them) and by the outfit orders Mantella itself carries out (wear, undress,
; power armour) - for a participant without the effect (a radiant partner, a radio arrival) those orders are the
; only changes seen. Between conversations nothing says an NPC's outfit stayed the same: it is built again.
; A build that an equip event cleared meanwhile is not kept (the generation counts the clearings).
Actor[] _wornActor
string[] _wornStr
int _wornGen = 0

String Function WornFor(Actor who)
    if who == playerRef
        if repository.playerWornCached
            return repository.playerWornCache
        endif
        int mineGen = repository.playerWornGen
        string mine = BuildWornData(who)
        if mineGen == repository.playerWornGen
            repository.playerWornCache = mine
            repository.playerWornCached = true
        endif
        return mine
    endif
    if !_wornActor
        _wornActor = new Actor[0]
        _wornStr = new string[0]
    endif
    int i = _wornActor.Find(who)
    if i >= 0
        return _wornStr[i]
    endif
    int gen = _wornGen
    string built = BuildWornData(who)
    ; not while they are on a move: a power armour swap runs for seconds, and the end of the move clears it
    if gen == _wornGen && who != _mover && _wornActor.Length < 32 && _wornActor.Find(who) < 0
        _wornActor.Add(who)
        _wornStr.Add(built)
    endif
    return built
EndFunction

Function ForgetWorn(Actor who)
    if who == playerRef
        repository.ForgetPlayerWorn()
        return
    endif
    _wornGen += 1
    if _wornActor
        int i = _wornActor.Find(who)
        if i >= 0
            _wornActor.Remove(i)
            _wornStr.Remove(i)
        endif
    endif
EndFunction

Function ForgetAllWorn()
    _wornGen += 1
    _wornActor = new Actor[0]
    _wornStr = new string[0]
    repository.ForgetPlayerWorn()
EndFunction

String Function BuildWornData(Actor actorToBuild)
    ; Only the PLAYER is trusted to IsInPowerArmor(). For an NPC that call is
    ; unreliable in FO4VR: it can flicker true for an NPC in plain clothes
    ; and false for one sitting in a frame, and it can stay true long after
    ; they climbed out, so every poll sent "power_armor:1" and the NPC
    ; argued with the player about it. The server already reads power
    ; armour from the worn gear to sidestep that flag - but this short-circuit
    ; built the worn string FROM the flag, so the guard never saw the gear.
    ; An NPC genuinely in power armour has the frame in the body slot
    ; ("Powered Armor Frame ..."), which the slot scan below reports and the
    ; server recognises.
    if actorToBuild == playerRef && playerRef.IsInPowerArmor()
        string paData = "power_armor:1"
        Weapon paWeap = actorToBuild.GetEquippedWeapon(0)
        if paWeap
            paData += "|weapon:" + paWeap.GetName()
        endif
        return paData
    endif

    string data = ""

    Armor bodyItem = GetWornArmorAt(actorToBuild, 3)
    if bodyItem
        data = "body:" + bodyItem.GetName()
    else
        data = "body:"
    endif

    string armorPieces = ""
    int slot = 11
    while slot <= 15
        Armor piece = GetWornArmorAt(actorToBuild, slot)
        if piece && piece != bodyItem
            string pieceName = piece.GetName()
            if pieceName != "" && !SUP_F4SEVR.StringContains(armorPieces, pieceName)
                if armorPieces != ""
                    armorPieces += ","
                endif
                armorPieces += pieceName
            endif
        endif
        slot += 1
    endwhile
    if armorPieces != ""
        data += "|armor:" + armorPieces
    endif

    ; Headwear can live at slot 30 (index 0), 31 (index 1) or 46 (index 16), and a
    ; hat spanning several returns an ARMA - not the ARMO - at every slot except
    ; the one it actually lives in. A chef's hat spans 30 and 46 and lives at 30,
    ; so checking 46 alone found nothing. Take the first real ARMO of the three.
    Armor headItem = GetWornArmorAt(actorToBuild, 0)
    if !headItem
        headItem = GetWornArmorAt(actorToBuild, 1)
    endif
    if !headItem
        headItem = GetWornArmorAt(actorToBuild, 16)
    endif
    if headItem && headItem != bodyItem
        string headName = headItem.GetName()
        if headName != "" && !SUP_F4SEVR.StringContains(data, headName)
            data += "|head:" + headName
        endif
    endif

    Weapon heldWeapon = actorToBuild.GetEquippedWeapon(0)
    if heldWeapon
        data += "|weapon:" + heldWeapon.GetName()
    endif

    return data
EndFunction

; The ARMO worn at a slot, or None. GetWornItem returns an ARMA when the real
; item lives in a different slot, which would otherwise name it twice.
; What "everything" takes off: what is worn, but not the Pip-Boy and not the skin. A slot with no clothes in it
; reports the actor's skin, a nameless armour; taking it off brought back the plain body without the actor's body
; shape, and clothes put on later did not fit.
bool Function TakesOffWithEverything(Armor onSlot)
    if !onSlot
        return false
    endif
    string name = onSlot.GetName()
    if name == ""
        return false
    endif
    return !SUP_F4SEVR.StringContains(name, "Pip")
EndFunction

Armor Function GetWornArmorAt(Actor actorToBuild, int slotIndex)
    Actor:WornItem worn = actorToBuild.GetWornItem(slotIndex)
    if !worn.item
        return None
    endif
    return worn.item as Armor
EndFunction

; The post/worn wire values are pipe and colon delimited, so an object named
; "Bob's Bar: Deluxe" would split into fields that mean nothing. Strip both.
; The supply-route fields have their own delimiters on top of the wire's:
; commas separate routes and > / < carry direction. A provisioner can be
; renamed at the robot workbench to anything - "X|food:0" overwrote the
; settlement's food in the prompt because the parser is
; last-wins and these fields are appended last.
String Function SanitiseForRoute(String txt)
    String cleaned = SanitiseForWire(txt)
    cleaned = SUP_F4SEVR.StringReplace(cleaned, ",", " ", 0)
    cleaned = SUP_F4SEVR.StringReplace(cleaned, ">", " ", 0)
    return SUP_F4SEVR.StringReplace(cleaned, "<", " ", 0)
EndFunction

String Function SanitiseForWire(String txt)
    ; iRequest 0 replaces every occurrence, so one call each is enough.
    String cleaned = SUP_F4SEVR.StringReplace(txt, "|", " ", 0)
    return SUP_F4SEVR.StringReplace(cleaned, ":", " ", 0)
EndFunction

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
; Companion inventory. Format in src/inventory_context.py:
;   weapons:A,B|apparel:C,D|aid:Stimpak x4|ammo:10mm Round x80|notable:Bottlecap x312
; A pack-mule companion holds hundreds of forms and every entry costs a few
; native calls, so the scan is event-driven: the script
; registers for the actor's own OnItemAdded / OnItemRemoved, the cached
; result is marked stale only when one fires, and the next poll rescans.
; No trade, no loot, no chem used - no rescan. INVENTORY_RESCAN_SECONDS is
; a backstop for a missed event, not a schedule.
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
float Property INVENTORY_RESCAN_SECONDS = 900.0 AutoReadOnly
; Per group, so a pack-mule whose first thirty forms are ammo and aid
; still reports its clothes - the group the outfit feature lives on.
int Property INVENTORY_MAX_PER_GROUP = 10 AutoReadOnly
; Clothing gets more room: the game files ARMO records that are not
; clothes at all under it (weapon plugs, vertibird seat rings) and they
; took the ten slots while ordinary hats never made the
; list. The server drops the known junk names; this keeps the rest in.
int Property INVENTORY_MAX_APPAREL = 15 AutoReadOnly

Actor[] _invActors
String[] _invData
float[] _invAt

String Function CachedInventory(Actor who)
    if !_invActors
        _invActors = new Actor[0]
        _invData = new String[0]
        _invAt = new float[0]
    endif
    float now = Utility.GetCurrentRealTime()
    int i = _invActors.Find(who)
    ; Stale is _invAt < 0 (an item event, or never scanned). The scan time
    ; lives in the save while real time restarts at 0 every launch, so a
    ; negative age after a reload counts as stale too.
    if i >= 0 && _invAt[i] >= 0.0 && (now - _invAt[i]) >= 0.0 && (now - _invAt[i]) < INVENTORY_RESCAN_SECONDS
        return _invData[i]
    endif
    String data = InventorySummary(who)
    if i >= 0
        _invData[i] = data
        _invAt[i] = now
    else
        _invActors.Add(who)
        _invData.Add(data)
        _invAt.Add(now)
        ; From now on the actor tells us when the pack changes.
        RegisterForRemoteEvent(who, "OnItemAdded")
        RegisterForRemoteEvent(who, "OnItemRemoved")
    endif
    return data
EndFunction

Function ForgetInventory(Actor who)
    if _invActors && who
        int i = _invActors.Find(who)
        if i >= 0
            _invAt[i] = -1.0
        endif
    endif
EndFunction

; The pack changed: a trade, loot picked up, a chem used, something
; dropped. Only the flag is set here - the rescan waits for the next poll,
; and a mule looting a whole room raises dozens of these in a row.
Event ObjectReference.OnItemAdded(ObjectReference akSender, Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    ForgetInventory(akSender as Actor)
EndEvent

Event ObjectReference.OnItemRemoved(ObjectReference akSender, Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akDestContainer)
    ForgetInventory(akSender as Actor)
EndEvent

String Function AppendEntry(String groupText, String itemName, int count)
    String entry = SUP_F4SEVR.StringReplace(SanitiseForWire(itemName), ",", " ", 0)
    if count > 1
        entry += " x" + count
    endif
    if groupText == ""
        return entry
    endif
    return groupText + "," + entry
EndFunction

; (v183) a stock entry with each item's worth in caps: "Stimpak x5 @75". A trader asked a price had none
; to go by and named several times the trade screen's.
String Function AppendStockEntry(String groupText, String itemName, int count, int worth)
    return AppendEntry(groupText, itemName, count) + " @" + worth
EndFunction

String Function AppendGroup(String data, String label, String entries)
    if entries == ""
        return data
    endif
    if data != ""
        data += "|"
    endif
    return data + label + ":" + entries
EndFunction

; Junk stays out - a sack of tin cans is not conversation. Caps and bobby
; pins are the misc items worth knowing about.
bool Function IsNotableMisc(Form item)
    int id = item.GetFormID()
    return id == 0x0000000F || id == 0x0000000A
EndFunction

String Function InventorySummary(Actor who)
    Form[] items = who.GetInventoryItems()
    String weapons = ""
    String apparel = ""
    String aid = ""
    String ammoText = ""
    String notable = ""
    int nWeapons = 0
    int nApparel = 0
    int nAid = 0
    int nAmmo = 0
    int nNotable = 0
    int i = 0
    while i < items.Length
        Form item = items[i]
        String itemName = ""
        if item
            itemName = item.GetName()
        endif
        if itemName != ""
            if (item as Weapon)
                if nWeapons < INVENTORY_MAX_PER_GROUP
                    weapons = AppendEntry(weapons, itemName, who.GetItemCount(item))
                    nWeapons += 1
                endif
            elseif (item as Armor)
                if nApparel < INVENTORY_MAX_APPAREL
                    apparel = AppendEntry(apparel, itemName, who.GetItemCount(item))
                    nApparel += 1
                endif
            elseif (item as Potion)
                if nAid < INVENTORY_MAX_PER_GROUP
                    aid = AppendEntry(aid, itemName, who.GetItemCount(item))
                    nAid += 1
                endif
            elseif (item as Ammo)
                if nAmmo < INVENTORY_MAX_PER_GROUP
                    ammoText = AppendEntry(ammoText, itemName, who.GetItemCount(item))
                    nAmmo += 1
                endif
            elseif ((item as Key) || (item as Holotape) || (item as Book) || ((item as MiscObject) && IsNotableMisc(item)))
                if nNotable < INVENTORY_MAX_PER_GROUP
                    notable = AppendEntry(notable, itemName, who.GetItemCount(item))
                    nNotable += 1
                endif
            endif
        endif
        i += 1
    endwhile
    String data = ""
    data = AppendGroup(data, "weapons", weapons)
    data = AppendGroup(data, "apparel", apparel)
    data = AppendGroup(data, "aid", aid)
    data = AppendGroup(data, "ammo", ammoText)
    data = AppendGroup(data, "notable", notable)
    return data
EndFunction

; (v179) What a trader has for sale, from the lockers a trade showed are theirs (MantellaRepository), in the
; carried-items format; "" for anyone no trade has shown. Kept until a trade with them or a load.
String Function TraderStock(Actor trader)
    String built = repository.BuiltStock(trader)
    ; (v184) "-" is a kept "nothing for sale": no locker, or lockers that read empty. Asked for everyone in the
    ; conversation every build (~14 game calls each), "" was never kept and asked again the next turn.
    if built == "-"
        return ""
    elseif built != ""
        return built
    endif
    ; (v180) a settler assigned to a store is linked to its lockers by the workshop, one keyword per vendor level
    ; (WorkshopParentScript: SetLinkedRef with VendorContainerKeywords): known before any trade with them
    ObjectReference[] chests = repository.StockChestsOf(trader)
    int fromTrades = chests.Length
    WorkshopParentScript wp = Game.GetFormFromFile(0x2058E, "Fallout4.esm") as WorkshopParentScript
    if wp && wp.VendorContainerKeywords
        int k = 0
        int kCount = wp.VendorContainerKeywords.GetSize()
        while k < kCount
            ObjectReference linked = trader.GetLinkedRef(wp.VendorContainerKeywords.GetAt(k) as Keyword)
            if linked && chests.Find(linked) < 0
                chests.Add(linked)
            endif
            k += 1
        endwhile
    endif
    if chests.Length == 0
        repository.KeepStock(trader, "-")
        return ""
    endif
    built = StockSummary(chests)
    Debug.Trace("[Mantella][Stock] " + trader.GetDisplayName() + ": " + chests.Length + " locker(s), " + fromTrades + " learnt from a trade: " + built)
    if built == ""
        repository.KeepStock(trader, "-")
        return ""
    endif
    repository.KeepStock(trader, built)
    return built
EndFunction

; Like InventorySummary, over several lockers; the same goods in two lockers are named once, and the trader's
; own caps are not goods.
String Function StockSummary(ObjectReference[] chests)
    String weapons = ""
    String apparel = ""
    String aid = ""
    String ammoText = ""
    String notable = ""
    int nWeapons = 0
    int nApparel = 0
    int nAid = 0
    int nAmmo = 0
    int nNotable = 0
    Form[] seen = new Form[0]
    int c = 0
    while c < chests.Length
        ObjectReference chest = chests[c]
        Form[] items = chest.GetInventoryItems()
        int i = 0
        while i < items.Length
            Form item = items[i]
            if item && item.GetFormID() != 0x0000000F && seen.Find(item) < 0 && item.GetName() != ""
                if seen.Length < 128
                    seen.Add(item)
                endif
                String itemName = item.GetName()
                int count = chest.GetItemCount(item)
                if (item as Weapon)
                    if nWeapons < INVENTORY_MAX_PER_GROUP
                        weapons = AppendStockEntry(weapons, itemName, count, item.GetGoldValue())
                        nWeapons += 1
                    endif
                elseif (item as Armor)
                    if nApparel < INVENTORY_MAX_APPAREL
                        apparel = AppendStockEntry(apparel, itemName, count, item.GetGoldValue())
                        nApparel += 1
                    endif
                elseif (item as Potion)
                    if nAid < INVENTORY_MAX_PER_GROUP
                        aid = AppendStockEntry(aid, itemName, count, item.GetGoldValue())
                        nAid += 1
                    endif
                elseif (item as Ammo)
                    if nAmmo < INVENTORY_MAX_PER_GROUP
                        ammoText = AppendStockEntry(ammoText, itemName, count, item.GetGoldValue())
                        nAmmo += 1
                    endif
                elseif ((item as Book) || (item as MiscObject))
                    if nNotable < INVENTORY_MAX_PER_GROUP
                        notable = AppendStockEntry(notable, itemName, count, item.GetGoldValue())
                        nNotable += 1
                    endif
                endif
            endif
            i += 1
        endwhile
        c += 1
    endwhile
    String data = ""
    data = AppendGroup(data, "weapons", weapons)
    data = AppendGroup(data, "apparel", apparel)
    data = AppendGroup(data, "aid", aid)
    data = AppendGroup(data, "ammo", ammoText)
    data = AppendGroup(data, "notable", notable)
    return data
EndFunction

; "[wear: Vault Suit]" / "[remove: Combat Helmet]" from the speaker's own
; line (server: src/inventory_context.py). The name is matched against what
; they carry; Papyrus string == is case-insensitive. Armour swaps the
; slot's occupant on its own. Power armour is not an item to equip - a frame
; is entered in the world - so it never arrives here.
bool Function IsHatName(String itemName)
    return SUP_F4SEVR.StringContains(itemName, "Hat") || SUP_F4SEVR.StringContains(itemName, "Cap") \
        || SUP_F4SEVR.StringContains(itemName, "Hood") || SUP_F4SEVR.StringContains(itemName, "Bandana") \
        || SUP_F4SEVR.StringContains(itemName, "Fedora") || SUP_F4SEVR.StringContains(itemName, "Beret") \
        || SUP_F4SEVR.StringContains(itemName, "Beanie")
EndFunction

bool Function IsEyewearName(String itemName)
    return SUP_F4SEVR.StringContains(itemName, "Glasses") || SUP_F4SEVR.StringContains(itemName, "Goggles")
EndFunction

; The armour-piece suffix an item name carries, or "" for clothing.
String Function PieceSuffix(String itemName)
    if SUP_F4SEVR.StringContains(itemName, "Chest Piece") || SUP_F4SEVR.StringContains(itemName, "Torso")
        return "chest"
    elseif SUP_F4SEVR.StringContains(itemName, "Left Arm")
        return "Left Arm"
    elseif SUP_F4SEVR.StringContains(itemName, "Right Arm")
        return "Right Arm"
    elseif SUP_F4SEVR.StringContains(itemName, "Left Leg")
        return "Left Leg"
    elseif SUP_F4SEVR.StringContains(itemName, "Right Leg")
        return "Right Leg"
    endif
    return ""
EndFunction

; An NPC's EquipItem fails silently when the slots are taken: putting on a
; dress traced success while the old body outfit stayed on, yet a
; hat on a bare head went straight on. So whatever occupies the slots
; the item wants comes off first: a hat clears the head, eyewear the eyes,
; an armour piece its twin, anything else the body outfit. The server adds
; "[remove: armour]" ahead of a dress that blocks the plates.
Function ClearSlotsFor(Actor who, Form item, String itemName)
    if !(item as Armor)
        ; A weapon or anything else occupies no clothing slot. Without this
        ; "[wear: Combat Shotgun]" fell through to the clothing branch and
        ; took the body outfit off.
        return
    endif
    if IsHelmetName(itemName) || IsHatName(itemName)
        int headSlot = 0
        while headSlot <= 16
            if headSlot == 0 || headSlot == 1 || headSlot == 16
                Armor onHead = GetWornArmorAt(who, headSlot)
                if onHead && onHead != item
                    who.UnequipItem(onHead, false, true)
                endif
            endif
            headSlot += 1
        endwhile
    elseif IsEyewearName(itemName)
        Armor onEyes = GetWornArmorAt(who, 17)
        if onEyes && onEyes != item
            who.UnequipItem(onEyes, false, true)
        endif
    elseif PieceSuffix(itemName) != ""
        String suffix = PieceSuffix(itemName)
        int slot = 11
        while slot <= 15
            Armor plate = GetWornArmorAt(who, slot)
            if plate && plate != item && PieceSuffix(plate.GetName()) == suffix
                who.UnequipItem(plate, false, true)
            endif
            slot += 1
        endwhile
    else
        Armor bodyItem = GetWornArmorAt(who, 3)
        if bodyItem && bodyItem != item
            who.UnequipItem(bodyItem, false, true)
        endif
    endif
EndFunction

bool Function IsHelmetName(String itemName)
    return SUP_F4SEVR.StringContains(itemName, "Helmet") || SUP_F4SEVR.StringContains(itemName, "Helm")         || SUP_F4SEVR.StringContains(itemName, "Gas Mask") || SUP_F4SEVR.StringContains(itemName, "Mask")
EndFunction

Function EquipByName(Actor who, String itemName, bool putOn)
    if !who || itemName == ""
        return
    endif
    ForgetWorn(who)     ; (v174)
    ; The frame locks the outfit. See InPowerArmourFrame.
    if InPowerArmourFrame(who)
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " is in power armour; outfit locked")
        return
    endif
    ; "[wear: armour]": every armour piece carried goes on, helmet included.
    ; The road offer lists a few pieces by name and the model put on
    ; exactly those, leaving the chest piece in the pack.
    if putOn && itemName == "armour"
        Form[] carried = who.GetInventoryItems()
        int c = 0
        int worn = 0
        while c < carried.Length
            Form piece = carried[c]
            if piece && (piece as Armor)
                String pieceName = piece.GetName()
                if PieceSuffix(pieceName) != "" || IsHelmetName(pieceName)
                    ClearSlotsFor(who, piece, pieceName)
                    who.EquipItem(piece, false, true)
                    worn += 1
                endif
            endif
            c += 1
        endwhile
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " put on all armour (" + worn + " pieces)")
        return
    endif
    ; "everything": every worn Armor form in the slots a person dresses - hair to eyes,
    ; body, hands, plates - comes off; the Pip-Boy stays (an add-on pack's order).
    if !putOn && itemName == "everything"
        int wornSlot = 0
        while wornSlot <= 17
            Armor onSlot = GetWornArmorAt(who, wornSlot)
            if TakesOffWithEverything(onSlot)
                Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " takes off " + onSlot.GetName() + " " + onSlot + " (slot " + wornSlot + ")")
                who.UnequipItem(onSlot, false, true)
            elseif onSlot
                Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " keeps " + onSlot + " named '" + onSlot.GetName() + "' (slot " + wornSlot + ")")
            endif
            wornSlot += 1
        endwhile
        ; The weapon too, or they stand there unclothed holding a gun.
        ; The worn string then drops its weapon field and the model
        ; stops talking about it. Companions re-arm themselves for combat.
        Weapon held = who.GetEquippedWeapon(0)
        if held
            who.UnequipItem(held, false, true)
        endif
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " took everything off")
        return
    endif
    ; "[remove: armour]": every armour piece at once - biped slots 41-45,
    ; worn-item indices 11-15, the same ones BuildWornData reads.
    if !putOn && itemName == "armour"
        ; By form, not UnequipItemSlot: in game the slot call
        ; traced success and changed nothing, while UnequipItem on the worn
        ; Armor did. Same indices BuildWornData reads.
        int slot = 11
        while slot <= 15
            Armor plate = GetWornArmorAt(who, slot)
            if plate
                who.UnequipItem(plate, false, true)
            endif
            slot += 1
        endwhile
        ; A helmet is armour too and comes off with the rest; a hat is not
        ; and stays. Head slots as BuildWornData reads them.
        int headSlot = 0
        while headSlot <= 16
            if headSlot == 0 || headSlot == 1 || headSlot == 16
                Armor onHead = GetWornArmorAt(who, headSlot)
                if onHead && IsHelmetName(onHead.GetName())
                    who.UnequipItem(onHead, false, true)
                endif
            endif
            headSlot += 1
        endwhile
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " took all armour off")
        return
    endif
    Form[] items = who.GetInventoryItems()
    ; (v101) a shortened name - "[wear: Ushanka]" for "Ushanka Hat" - when exactly one carried
    ; item contains it. The model writes from a list capped at 15 pieces of clothing, so the
    ; exact name is not always in front of it, and a shortened name would
    ; otherwise never match. Two or more candidates: no guess.
    Form partial = None
    int partialCount = 0
    int k = 0
    while k < items.Length
        Form candidate = items[k]
        if candidate
            String candidateName = candidate.GetName()
            if candidateName == itemName
                partial = None
                partialCount = 0
                k = items.Length
            elseif SUP_F4SEVR.StringContains(candidateName, itemName) && (candidate as Armor)
                partial = candidate
                partialCount += 1
            endif
        endif
        k += 1
    endwhile
    if partialCount == 1 && partial
        Debug.Trace("[Mantella][Inventory] '" + itemName + "' taken as '" + partial.GetName() + "'")
        itemName = partial.GetName()
    endif
    int i = 0
    while i < items.Length
        Form item = items[i]
        if item && item.GetName() == itemName
            if putOn
                ClearSlotsFor(who, item, itemName)
                who.EquipItem(item, false, true)
                Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " put on " + itemName)
            else
                who.UnequipItem(item, false, true)
                Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " took off " + itemName)
            endif
            ; Not ForgetInventory: what they carry has not changed, only
            ; what is on; the worn string carries that.
            return
        endif
        i += 1
    endwhile
    Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " is not carrying '" + itemName + "'")
EndFunction

; (v86) A carried item by the name the model wrote, or as the inventory list spelled it
; (commas replaced - SanitiseForWire). One pass, one GetName per item: Papyrus string ==
; already ignores case, and the actions run before the line is spoken, so a long search
; for a misspelled name held the line up.
Form Function CarriedItemNamed(Actor who, String itemName)
    Form[] items = who.GetInventoryItems()
    int i = 0
    while i < items.Length
        Form item = items[i]
        if item
            String itemText = item.GetName()
            if itemText == itemName
                return item
            elseif SUP_F4SEVR.StringContains(itemText, ",") && SUP_F4SEVR.StringReplace(SanitiseForWire(itemText), ",", " ", 0) == itemName
                return item
            endif
        endif
        i += 1
    endwhile
    return None
EndFunction

; (v86) "[use: X]": food, drink or aid the NPC carries is consumed (EquipItem on a potion
; uses it). Whatever happened goes back as an event, so the next line is about the truth.
Function UseByName(Actor who, String itemName)
    ; never the player: a narration line's speaker is the player
    if !who || who == playerRef || itemName == ""
        return
    endif
    Form item = CarriedItemNamed(who, itemName)
    if !item
        AddIngameEvent(who.GetDisplayName() + " reached for " + itemName + " but has none.")
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " has no '" + itemName + "' to use")
        return
    endif
    if IsOutCold(who)
        ; (v105) out cold on the ground: nothing is used until they come round
        AddIngameEvent(who.GetDisplayName() + " is out cold and cannot use anything.")
        Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " is passed out: '" + itemName + "' not used")
        return
    endif
    if !(item as Potion)
        AddIngameEvent(who.GetDisplayName() + " cannot eat, drink or use " + item.GetName() + " - it is not food, a drink or aid.")
        return
    endif
    who.EquipItem(item, false, true)
    ForgetInventory(who)         ; (v106) one less in the pack: the list rescans next poll
    if IsADrink(item)
        ; (v103) seen drinking, from the game's cup
        AddIngameEvent(who.GetDisplayName() + " drank " + item.GetName() + ".")
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " drank " + item.GetName())
        ; (v105) drink and get drunk: by the bottle, the prompt told at tipsy and drunk, and out cold
        ; on the ground at the end. No stagger idle: a drink is always taken inside the conversation,
        ; and the game refuses idles to an actor the dialogue package holds.
        Drank(who, item)
        if !IsOutCold(who)
            DrinkFromCup(who)
        endif
    else
        AddIngameEvent(who.GetDisplayName() + " used " + item.GetName() + ".")
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " used " + item.GetName())
    endif
EndFunction

; (v103) A drink is drunk where it can be seen. The game has no bottle animation for an
; NPC; it has the coffee-stand furniture NPCStandDrinkCoffee (Fallout4.esm 0x1A6AFC): the actor
; stands and sips from a cup (AnimObjectDrinkingCup). One is placed where the actor stands, they
; are snapped into it, and DrinkSeconds later it is taken away, which puts them back on their
; feet. Not while they sit, fight or wear power armour, and one at a time. Every path traces.
float DrinkSeconds = 8.0
int _DrinkTimer = 23 const
ObjectReference _drinkSpot = None
Actor _drinker = None
; (v114) a seated drinker keeps their chair: the eating-allowed sit package on it for the drink
bool _drinkSeated = false
ObjectReference _drinkChair = None
bool _drinkWasSitter = false

; (v114) The game's companion command ("go there" / "use that" from the command wheel) is an engine
; package override - CommandMode_Travel 0xD153A / CommandMode_Activate 0xD153C - that no quest alias
; outranks: a drink or a pass-out ordered then is lost to it. Said, not swallowed.
bool Function UnderPlayerCommand(Actor who)
    if !who
        return false
    endif
    Package p = who.GetCurrentPackage()
    if !p
        return false
    endif
    return p == Game.GetForm(0x000D153A) || p == Game.GetForm(0x000D153C)
EndFunction

Function SayUnderCommand(Actor who, String what)
    String name = who.GetDisplayName()
    Debug.Trace("[Mantella][Use] " + name + " " + what + ": under the player's own companion command (" + who.GetCurrentPackage() + "), not ours to move")
    AddIngameEvent(name + " is still carrying out the player's direct order from the command wheel and can do nothing else until it is done or cancelled.")
EndFunction

bool Function IsADrink(Form item)
    if !item
        return false
    endif
    ; (v104) food is eaten, never sipped from the cup: gum (BuzzBites) carries both keywords
    Keyword food = Game.GetForm(0x00055ECC) as Keyword        ; ObjectTypeFood
    if food && item.HasKeyword(food)
        return false
    endif
    Keyword[] drinks = new Keyword[5]
    drinks[0] = Game.GetForm(0x000F4AEC) as Keyword        ; ObjectTypeDrink
    drinks[1] = Game.GetForm(0x0010C416) as Keyword        ; ObjectTypeAlcohol
    drinks[2] = Game.GetForm(0x00249F30) as Keyword        ; ObjectTypeNukaCola
    drinks[3] = Game.GetForm(0x00249F31) as Keyword        ; ObjectTypeCaffeinated
    drinks[4] = Game.GetForm(0x000F4AED) as Keyword        ; ObjectTypeWater (v104: purified water has no drink keyword)
    int i = 0
    while i < drinks.Length
        if drinks[i] && item.HasKeyword(drinks[i])
            return true
        endif
        i += 1
    endwhile
    return false
EndFunction

bool Function DrinkFromCup(Actor who)
    if !who
        return false
    endif
    String name = who.GetDisplayName()
    if _drinker
        Debug.Trace("[Mantella][Drink] " + name + " not animated: " + _drinker.GetDisplayName() + " is still drinking")
        return false
    endif
    if UnderPlayerCommand(who)
        SayUnderCommand(who, "drink")
        return false
    endif
    ; (v114) already in a chair: the drink is had there
    if who.GetSitState() == 3 && !who.IsInCombat() && !InPowerArmourFrame(who) && who.Is3DLoaded()
        return DrinkSeated(who)
    endif
    ; (v106) the worn-gear check, never the game's IsInPowerArmor(): that is HasPerk(PowerArmorPerk)
    ; in Actor.psc and the perk can stay stuck on an actor out of any armour
    if who.IsInCombat() || who.GetSitState() != 0 || InPowerArmourFrame(who) || !who.Is3DLoaded()
        Debug.Trace("[Mantella][Drink] " + name + " not animated: combat " + who.IsInCombat() + ", sit state " + who.GetSitState() + ", power armor " + InPowerArmourFrame(who))
        return false
    endif
    Furniture cup = Game.GetForm(0x001A6AFC) as Furniture
    if !cup
        Debug.Trace("[Mantella][Drink] NPCStandDrinkCoffee (0x1A6AFC) not found")
        return false
    endif
    ObjectReference spot = who.PlaceAtMe(cup, 1, false, false, false)      ; (v108) ours to delete, not "when able"
    if !spot
        Debug.Trace("[Mantella][Drink] the cup could not be placed by " + name)
        return false
    endif
    spot.SetAngle(0.0, 0.0, who.GetAngleZ())
    if TakeUse(who, spot, USE_DRINKER, "cup")
        ; (v106) the package puts them at the cup and holds them there until the timer takes it away
        _drinkSpot = spot
        _drinker = who
        Debug.Trace("[Mantella][Drink] " + name + " at the cup by package for " + (DrinkSeconds + 2.0) + " s")
        StartTimer(DrinkSeconds + 2.0, _DrinkTimer)
        return true
    endif
    if who.SnapIntoInteraction(spot)
        _drinkSpot = spot
        _drinker = who
        Debug.Trace("[Mantella][Drink] " + name + " drinking from the cup for " + DrinkSeconds + " s (sit state " + who.GetSitState() + ")")
        StartTimer(DrinkSeconds, _DrinkTimer)
        return true
    else
        Debug.Trace("[Mantella][Drink] " + name + " could not be put at the cup")
        spot.Disable()
        spot.Delete()
    endif
    return false
EndFunction

; (v114) The drinker is in a chair: the chair's own eating/drinking idles, through the plugin's copy of
; DefaultSitLinkCustom01AllowEating (alias 4) linked to that chair. Our own Sitter is moved across
; (alias 0 cleared without a re-evaluation first) and put back when the drink is over; anyone else
; just returns to their packages. Every path traces; an older plugin (no alias 4) means no animation.
bool Function DrinkSeated(Actor who)
    String name = who.GetDisplayName()
    ObjectReference chair = who.GetFurnitureReference()
    if !chair
        Debug.Trace("[Mantella][Drink] " + name + " seated (sit state 3) but no furniture reference: not animated")
        return false
    endif
    Quest uq = UseQuest()
    if !uq || !(uq.GetAlias(USE_SEATED) as ReferenceAlias)
        Debug.Trace("[Mantella][Drink] " + name + " seated at " + chair + ": MantellaFollow.esp v5 (SeatedDrinker alias) not installed, not animated")
        return false
    endif
    bool wasSitter = (who == _sitter)
    if wasSitter
        (uq.GetAlias(USE_SITTER) as ReferenceAlias).Clear()
    endif
    if !TakeUse(who, chair, USE_SEATED, "seated drink")
        if wasSitter
            TakeUse(who, chair, USE_SITTER, "sit again")
        endif
        return false
    endif
    _drinker = who
    _drinkSeated = true
    _drinkChair = chair
    _drinkWasSitter = wasSitter
    Debug.Trace("[Mantella][Drink] " + name + " drinking in the chair " + chair + " for " + (DrinkSeconds + 2.0) + " s (sit state " + who.GetSitState() + ", was our sitter " + wasSitter + ")")
    StartTimer(DrinkSeconds + 2.0, _DrinkTimer)
    return true
EndFunction

Function EndDrink()
    ObjectReference spot = _drinkSpot
    Actor who = _drinker
    _drinkSpot = None
    _drinker = None
    if _drinkSeated
        ; (v114) the chair stays; the eating package goes, the sitter package comes back if it was ours
        ObjectReference chair = _drinkChair
        bool wasSitter = _drinkWasSitter
        _drinkSeated = false
        _drinkChair = None
        _drinkWasSitter = false
        if who
            Debug.Trace("[Mantella][Drink] " + who.GetDisplayName() + " seated drink over: sit state " + who.GetSitState() + ", package " + who.GetCurrentPackage() + " before release")
            if wasSitter && chair
                Quest uq = UseQuest()
                ReferenceAlias a = None
                if uq
                    a = uq.GetAlias(USE_SEATED) as ReferenceAlias
                endif
                if a
                    a.Clear()
                endif
                TakeUse(who, chair, USE_SITTER, "sit again")
            else
                DropUse(who, USE_SEATED)
            endif
            Debug.Trace("[Mantella][Drink] " + who.GetDisplayName() + " done in the chair: sit state now " + who.GetSitState())
        endif
        return
    endif
    if who
        ; (v106) the sit state here says whether the cup package ever took: 0 = it never did
        Debug.Trace("[Mantella][Drink] " + who.GetDisplayName() + " cup over: sit state " + who.GetSitState() + ", package " + who.GetCurrentPackage() + " before release")
        DropUse(who, USE_DRINKER)
    endif
    if spot
        spot.Disable()
        spot.Delete()
    endif
    if who
        ; (review) taking the furniture away is the usual way out; the package re-evaluation
        ; is there in case this one leaves them in the sip pose
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Drink] " + who.GetDisplayName() + " done: cup taken away, sit state now " + who.GetSitState())
    endif
EndFunction

; (v104) Moves without an item: into or out of a power armour frame, onto a chair.
; "[enter power armour]" walks the companion to the nearest free frame (furniture keyword
; FurnitureTypePowerArmor, 0x3430B) and makes the game's own call, Actor.SwitchToPowerArmor -
; what the Brotherhood quests do to Danse and Brandis. "[exit power armour]" is that call with
; None (QF_BoS302 uses it to get Danse out). "[sit]" walks them to the nearest free chair or
; stool and snaps them into it, as the cup does. The walk is latent (PathToReference returns
; on arrival), so a move runs on its own timer thread, one at a time. Every path traces
; "[Mantella][Move]"; what came of it is told to the conversation as an event.
float FRAME_RADIUS = 2500.0 const
float CHAIR_RADIUS = 1500.0 const
float ARRIVE_UNITS = 350.0 const
float FRAME_NEAR_SECONDS = 30.0 const
int _MoveTimer = 24 const
Actor _mover = None
; (v174) a move ends: the mover's outfit as cached may be from before it (power armour climbed into or out of)
Function MoverDone()
    if _mover
        ForgetWorn(_mover)
    endif
    _mover = None
EndFunction
ObjectReference _moveTarget = None
int _moveKind = 0          ; 1 = a frame, 2 = a chair, 3 = out of the frame (no walk)
Actor _sitter = None
Actor[] _frameActors
int[] _frameValues
float[] _frameTimes

Function NpcMove(Actor who, String move)
    if !who
        return
    endif
    if move == "enter_power_armor"
        EnterPowerArmour(who)
    elseif move == "exit_power_armor"
        ExitPowerArmour(who)
    elseif move == "sit"
        SitDown(who)
    elseif move == "follow"
        FollowPlayer(who)
    elseif move == "stay"
        StayHere(who)
    else
        Debug.Trace("[Mantella][Move] unknown move '" + move + "' for " + who.GetDisplayName())
    endif
EndFunction

bool Function CanMove(Actor who, String what)
    String name = who.GetDisplayName()
    if _mover
        Debug.Trace("[Mantella][Move] " + name + " " + what + ": not now, " + _mover.GetDisplayName() + " is on the move")
        return false
    endif
    if who.IsInCombat() || !who.Is3DLoaded() || who.IsDead()
        Debug.Trace("[Mantella][Move] " + name + " " + what + ": not now, combat " + who.IsInCombat() + ", loaded " + who.Is3DLoaded())
        return false
    endif
    return true
EndFunction

; The nearest loaded, enabled, unoccupied furniture with the keyword, or None.
ObjectReference Function NearestFree(Actor who, Keyword kw, float radius)
    if !kw
        return None
    endif
    ObjectReference[] found = who.FindAllReferencesWithKeyword(kw, radius)
    ObjectReference best = None
    float bestDist = 0.0
    int i = 0
    while found && i < found.Length
        ObjectReference ref = found[i]
        if ref && ref.Is3DLoaded() && !ref.IsDisabled() && !ref.IsFurnitureInUse(true)
            float d = who.GetDistance(ref)
            if !best || d < bestDist
                best = ref
                bestDist = d
            endif
        endif
        i += 1
    endwhile
    return best
EndFunction

Function EnterPowerArmour(Actor who)
    String name = who.GetDisplayName()
    if InPowerArmourFrame(who)
        Debug.Trace("[Mantella][Move] " + name + " enter: already in a frame")
        return
    endif
    if !CanMove(who, "enter")
        return
    endif
    ObjectReference frame = NearestFree(who, Game.GetForm(0x0003430B) as Keyword, FRAME_RADIUS)
    if !frame
        Debug.Trace("[Mantella][Move] " + name + " enter: no free frame within " + FRAME_RADIUS)
        AddIngameEvent(name + " looked for power armor to climb into, but none is free nearby.")
        return
    endif
    Debug.Trace("[Mantella][Move] " + name + " walking to the frame " + frame + ", " + who.GetDistance(frame) + " away")
    StartMove(who, frame, 1)
EndFunction

Function ExitPowerArmour(Actor who)
    String name = who.GetDisplayName()
    if !InPowerArmourFrame(who)
        Debug.Trace("[Mantella][Move] " + name + " exit: not in a frame")
        return
    endif
    if who.GetSitState() != 0
        ; (review) seated - aboard the vertibird: not from a seat
        Debug.Trace("[Mantella][Move] " + name + " exit: seated (sit state " + who.GetSitState() + ")")
        return
    endif
    if !CanMove(who, "exit")
        return
    endif
    ; (review) the call and its check run on the move timer, off the reply path
    StartMove(who, who, 3)
EndFunction

Function SitDown(Actor who)
    String name = who.GetDisplayName()
    if who.GetSitState() != 0
        Debug.Trace("[Mantella][Move] " + name + " sit: already seated (sit state " + who.GetSitState() + ")")
        return
    endif
    if InPowerArmourFrame(who)
        Debug.Trace("[Mantella][Move] " + name + " sit: not in a frame")
        return
    endif
    if !CanMove(who, "sit")
        return
    endif
    ObjectReference chair = NearestFree(who, Game.GetForm(0x00030BB2) as Keyword, CHAIR_RADIUS)     ; AnimFurnChairSitAnims
    ObjectReference stool = NearestFree(who, Game.GetForm(0x00074EC7) as Keyword, CHAIR_RADIUS)     ; AnimFurnBarStool
    if stool && (!chair || who.GetDistance(stool) < who.GetDistance(chair))
        chair = stool
    endif
    if !chair
        Debug.Trace("[Mantella][Move] " + name + " sit: no free chair within " + CHAIR_RADIUS)
        AddIngameEvent(name + " looked for somewhere to sit, but no chair is free nearby.")
        return
    endif
    Debug.Trace("[Mantella][Move] " + name + " walking to the chair " + chair + ", " + who.GetDistance(chair) + " away")
    StartMove(who, chair, 2)
EndFunction

; (v109) The frame activated by the actor: the engine's own entry, animation included, as for the
; player. Watched for ENTER_WAIT_SECONDS; then the quests' instant swap as the fallback.
float FRAME_WAIT_SECONDS = 40.0 const       ; the walk and the climb-in
float FRAME_CLIMB_SECONDS = 6.0 const       ; using the frame this long without getting in: the climb-in stalled

Function EnterFrame(Actor who, ObjectReference frame)
    ; (v110) without the plugin: the quests' instant swap (v109's Activate returned true and did
    ; nothing visible)
    String name = who.GetDisplayName()
    who.SwitchToPowerArmor(frame)
    ForgetWorn(who)     ; (v174) in power armour now
    Utility.Wait(1.0)
    if InPowerArmourFrame(who)
        Debug.Trace("[Mantella][Move] " + name + " is in the frame (instant swap)")
        AddIngameEvent(name + " climbed into the power armor.")
    else
        Debug.Trace("[Mantella][Move] " + name + " SwitchToPowerArmor did nothing (sit state " + who.GetSitState() + ")")
    endif
EndFunction

Function StartMove(Actor who, ObjectReference target, int kind)
    if UnderPlayerCommand(who)
        SayUnderCommand(who, "move")
        return
    endif
    _mover = who
    _moveTarget = target
    _moveKind = kind
    StartTimer(0.1, _MoveTimer)
EndFunction

float EXIT_RECHECK_SECONDS = 6.0 const

Function RunMove()
    Actor who = _mover
    ObjectReference target = _moveTarget
    int kind = _moveKind
    if !who || !target
        MoverDone()
        return
    endif
    String name = who.GetDisplayName()
    if kind == 3
        ; the move rides on the line that announces it and starts as the line does; the exit animation
        ; stops the voice, so the line is let finish first (the end is set as the line starts)
        Utility.Wait(0.5)
        float waited = 0.0
        while Utility.GetCurrentRealTime() < _lineEndsAt && waited < 20.0
            Utility.Wait(0.25)
            waited += 0.25
        endwhile
        who.SwitchToPowerArmor(None)
        ForgetWorn(who)     ; (v174)
        ; (v156) the climb-out animation runs longer than a second: checked once after 1 s, a good exit was
        ; logged as a failure. Looked at until they are out or EXIT_RECHECK_SECONDS have passed.
        Utility.Wait(1.0)
        float outWaited = 1.0
        while InPowerArmourFrame(who) && outWaited < EXIT_RECHECK_SECONDS
            Utility.Wait(0.5)
            outWaited += 0.5
        endwhile
        if InPowerArmourFrame(who)
            Debug.Trace("[Mantella][Move] " + name + " exit: still in the frame after SwitchToPowerArmor(None)" + " - waited " + outWaited + " s")
        else
            Debug.Trace("[Mantella][Move] " + name + " climbed out of the frame")
            AddIngameEvent(name + " climbed out of the power armor.")
        endif
        MoverDone()
        _moveTarget = None
        _moveKind = 0
        return
    endif
    if kind == 2 && TakeUse(who, target, USE_SITTER, "sit")
        ; (v106) the Sit package walks them there and keeps them seated
        _sitter = who
        _sitterSeated = false
        float t0 = Utility.GetCurrentRealTime()
        bool said = false
        ; still closing in on the chair when the time is up (a slow walk, a drunk one): twice as long
        float limit = USE_WAIT_SECONDS
        float lastDist = who.GetDistance(target)
        while who.GetSitState() == 0 && _mover == who && Utility.GetCurrentRealTime() - t0 < limit
            Utility.Wait(1.0)
            float dist = who.GetDistance(target)
            if dist < lastDist - 5.0 && limit == USE_WAIT_SECONDS && Utility.GetCurrentRealTime() - t0 >= USE_WAIT_SECONDS - 5.0
                limit = USE_WAIT_SECONDS * 2.0
                Debug.Trace("[Mantella][Move] " + name + " still on the way to the chair (" + dist + " away): waiting longer")
            endif
            lastDist = dist
            if !said && Utility.GetCurrentRealTime() - t0 >= 3.0
                said = true
                Debug.Trace("[Mantella][Move] " + name + " after 3 s: package " + who.GetCurrentPackage() + ", " + who.GetDistance(target) + " from the chair")
            endif
        endwhile
        if who.GetSitState() != 0
            _sitterSeated = true
            Debug.Trace("[Mantella][Move] " + name + " seated by the package after " + (Utility.GetCurrentRealTime() - t0) + " s (sit state " + who.GetSitState() + ")")
            AddIngameEvent(name + " sat down.")
        elseif _mover == who
            Debug.Trace("[Mantella][Move] " + name + " not seated after " + limit + " s, " + who.GetDistance(target) + " from the chair: released")
            AddIngameEvent(name + " could not reach the chair.")
            _sitter = None
            DropUse(who, USE_SITTER)
        else
            _sitter = None
        endif
        MoverDone()
        _moveTarget = None
        _moveKind = 0
        return
    endif
    if kind == 1 && TakeUse(who, target, USE_SITTER, "frame")
        ; (v110) the furniture-use package on the frame itself: walk there and use it, which for a
        ; power armour frame is the climb-in animation and the engine's own switch. The alias is
        ; held until they are in (v109 dropped it after the walk and the follow package pulled
        ; the actor back before the swap).
        float t1 = Utility.GetCurrentRealTime()
        bool saidFrame = false
        float usingSince = 0.0
        bool climbStalled = false
        while !InPowerArmourFrame(who) && _mover == who && !climbStalled && Utility.GetCurrentRealTime() - t1 < FRAME_WAIT_SECONDS
            Utility.Wait(1.0)
            if !saidFrame && Utility.GetCurrentRealTime() - t1 >= 4.0
                saidFrame = true
                Debug.Trace("[Mantella][Move] " + name + " after 4 s: package " + who.GetCurrentPackage() + ", " + who.GetDistance(target) + " from the frame, sit state " + who.GetSitState())
            endif
            ; at the frame and using it: the climb-in animation gets FRAME_CLIMB_SECONDS, then the swap below
            if who.GetSitState() >= 2 && who.GetDistance(target) <= ARRIVE_UNITS
                if usingSince == 0.0
                    usingSince = Utility.GetCurrentRealTime()
                elseif Utility.GetCurrentRealTime() - usingSince >= FRAME_CLIMB_SECONDS && !InPowerArmourFrame(who)
                    Debug.Trace("[Mantella][Move] " + name + " using the frame for " + FRAME_CLIMB_SECONDS + " s without getting in")
                    climbStalled = true
                endif
            else
                usingSince = 0.0
            endif
        endwhile
        if InPowerArmourFrame(who)
            Debug.Trace("[Mantella][Move] " + name + " is in the frame after " + (Utility.GetCurrentRealTime() - t1) + " s (entry by the furniture package)")
            AddIngameEvent(name + " climbed into the power armor.")
        elseif _mover != who
            Debug.Trace("[Mantella][Move] " + name + " frame entry abandoned")
        elseif who.GetDistance(target) > ARRIVE_UNITS
            Debug.Trace("[Mantella][Move] " + name + " not in the frame after " + FRAME_WAIT_SECONDS + " s and " + who.GetDistance(target) + " away: no swap from there")
            AddIngameEvent(name + " could not reach the power armor.")
        else
            Debug.Trace("[Mantella][Move] " + name + " at the frame but not in after " + (Utility.GetCurrentRealTime() - t1) + " s (sit state " + who.GetSitState() + "): instant swap")
            who.SwitchToPowerArmor(target)
            ForgetWorn(who)     ; (v174)
            Utility.Wait(1.0)
            if InPowerArmourFrame(who)
                Debug.Trace("[Mantella][Move] " + name + " is in the frame (instant swap)")
                AddIngameEvent(name + " climbed into the power armor.")
            else
                Debug.Trace("[Mantella][Move] " + name + " SwitchToPowerArmor did nothing (sit state " + who.GetSitState() + ")")
            endif
        endif
        DropUse(who, USE_SITTER)
        MoverDone()
        _moveTarget = None
        _moveKind = 0
        return
    endif
    bool arrived = who.PathToReference(target, 1.0)
    float dist = who.GetDistance(target)
    Debug.Trace("[Mantella][Move] " + name + " walk done: arrived " + arrived + ", " + dist + " from the target")
    if dist > ARRIVE_UNITS
        if kind == 1
            AddIngameEvent(name + " could not reach the power armor.")
        else
            AddIngameEvent(name + " could not reach the chair.")
        endif
    elseif kind == 1
        EnterFrame(who, target)
    elseif kind == 2
        if who.SnapIntoInteraction(target)
            _sitter = who
            _sitterSeated = true
            Debug.Trace("[Mantella][Move] " + name + " seated by snap (sit state " + who.GetSitState() + ")")
            AddIngameEvent(name + " sat down.")
        else
            Debug.Trace("[Mantella][Move] " + name + " could not be seated on " + target)
        endif
    endif
    MoverDone()
    _moveTarget = None
    _moveKind = 0
EndFunction

Function EndMoves()
    CancelTimer(_MoveTimer)
    MoverDone()
    _moveTarget = None
    _moveKind = 0
    if _sitter
        ; back to their own packages at the end of the conversation
        Actor s = _sitter
        _sitter = None
        _sitterSeated = false
        DropUse(s, USE_SITTER)
        Debug.Trace("[Mantella][Move] " + s.GetDisplayName() + " left to her packages (sit state " + s.GetSitState() + ")")
    endif
EndFunction

; 1 when a free, loaded frame is within FRAME_RADIUS of the actor, else 0; rescanned every
; FRAME_NEAR_SECONDS at most, the way the roof check is cached.
int Function FrameNear(Actor who)
    if !who || !who.Is3DLoaded()
        return 0
    endif
    if !_frameActors
        _frameActors = new Actor[0]
        _frameValues = new int[0]
        _frameTimes = new float[0]
    endif
    int idx = _frameActors.Find(who)
    if idx >= 0 && CacheFresh(_frameTimes[idx], FRAME_NEAR_SECONDS)
        return _frameValues[idx]
    endif
    int value = 0
    if NearestFree(who, Game.GetForm(0x0003430B) as Keyword, FRAME_RADIUS)
        value = 1
    endif
    if idx >= 0
        if value != _frameValues[idx]
            Debug.Trace("[Mantella][Move] " + who.GetDisplayName() + " free frame near: " + value)
        endif
        _frameValues[idx] = value
        _frameTimes[idx] = Utility.GetCurrentRealTime()
    elseif _frameActors.Length < 32
        Debug.Trace("[Mantella][Move] " + who.GetDisplayName() + " free frame near: " + value)
        _frameActors.Add(who)
        _frameValues.Add(value)
        _frameTimes.Add(Utility.GetCurrentRealTime())
    endif
    return value
EndFunction

; (v105) "[follow]" / "[stay]". A companion goes through the game's own Followers
; script (recruited, or told to wait, the calls the companion dialogue makes). Anyone else
; needs a follow package: MantellaFollow.esp's quest holds six aliases carrying the game's own
; FollowPlayer package (Fallout4.esm 0x2A105, the template every companion package is built
; on) at priority 50 - above a settler's workshop sandbox (25-30), below the story quests -
; so a quest that needs them wins, and clearing the alias puts them straight back to their
; own packages. Only adult humans and ghouls (AdultHumanOrGhoul) who are not unique - no
; named quest character is ever pulled away - not a pilot or a singer at work, alive, not
; fighting. While following they are a teammate (they fight with the player, trade works).
; Dead followers are released on an hourly check. Every path traces "[Mantella][Follow]".
int FOLLOW_SLOTS = 6 const
int _FollowTimer = 26 const        ; game-time timer

Quest _followQuest = None
bool _followQuestChecked = false

; (v106) MantellaFollow.esp v2: quest 0x801 "MantellaUse" at priority 95 (above the Followers quest's
; 90) with four optional aliases, each carrying one of the game's own linked-ref packages:
; 0 Sitter, 1 Drinker, 2 Sleeper = DefaultSitLinkCustom01NoEating (the Sit procedure on whatever
; furniture the actor's LinkCustom01 link points at - a chair, the coffee-cup marker, the ground
; sleep marker; the game's EMSystemLinkToSleepPackage is the same procedure on a bed), 3 Walker =
; defaultTravelToLinkCustom01. A snapped actor is stood up at the next package evaluation;
; an actor whose package IS the furniture walks there and stays. Released on combat
; (OnCombatStateChanged), on standing up (WatchUses), at conversation end (EndMoves/EndDrink/WakeUp).
Quest _useQuest = None
bool _useQuestChecked = false
int USE_SITTER = 0 const
int USE_DRINKER = 1 const
int USE_SLEEPER = 2 const
int USE_WALKER = 3 const
int USE_SEATED = 4 const           ; (v114, plugin v5) the chair they already sit in, eating allowed
float USE_WAIT_SECONDS = 30.0 const
float WALK_ARRIVE_UNITS = 160.0 const
bool _sitterSeated = false
ObjectReference _lastForeignSeat = None     ; (v114) the last chair someone else's package put a companion on

; (v112) the plugin's own link keyword: the game's LinkCustom01 is taken on some actors (a companion's
; quest link to a door control sent the sit package there instead of to the cup)
Keyword Function UseLink()
    return Game.GetFormFromFile(0x00000802, "MantellaFollow.esp") as Keyword
EndFunction

Quest Function UseQuest()
    if !_useQuestChecked
        _useQuest = Game.GetFormFromFile(0x00000801, "MantellaFollow.esp") as Quest
        _useQuestChecked = true
        EnsureRunning(_useQuest, "MantellaUse")
    endif
    return _useQuest
EndFunction

; (v108) a start-game-enabled quest added to a plugin the save already knew may never have been
; started; the alias fills then do nothing. Started here, and said so.
Function EnsureRunning(Quest q, String label)
    if !q
        return
    endif
    if q.IsRunning()
        Debug.Trace("[Mantella][Use] " + label + " quest is running")
    else
        bool ok = q.Start()
        Debug.Trace("[Mantella][Use] " + label + " quest was NOT running: Start() returned " + ok + ", running now " + q.IsRunning())
    endif
EndFunction

; The actor's LinkCustom01 link set to the furniture and the alias filled: their package is now
; "use that". False (with a trace) when the plugin is missing: the caller falls back to a snap.
bool Function TakeUse(Actor who, ObjectReference target, int slot, String what)
    Quest uq = UseQuest()
    if !uq
        Debug.Trace("[Mantella][Use] MantellaFollow.esp v2 is not installed: " + what + " for " + who.GetDisplayName() + " by snap")
        return false
    endif
    ReferenceAlias a = uq.GetAlias(slot) as ReferenceAlias
    if !a
        Debug.Trace("[Mantella][Use] alias " + slot + " missing in MantellaFollow.esp: " + what + " by snap")
        return false
    endif
    Actor before = a.GetActorReference()
    if before && before != who
        Debug.Trace("[Mantella][Use] " + what + ": slot " + slot + " still held by " + before.GetDisplayName() + ", released")
        DropUse(before, slot)
    endif
    Keyword link = UseLink()
    if !link
        Debug.Trace("[Mantella][Use] MantellaFollow.esp is older than v4 (no MantellaUseLink keyword): " + what + " by snap")
        return false
    endif
    who.SetLinkedRef(target, link)
    a.ForceRefTo(who)
    RegisterForRemoteEvent(who, "OnCombatStateChanged")
    who.EvaluatePackage()
    Debug.Trace("[Mantella][Use] " + who.GetDisplayName() + " given the " + what + " package (slot " + slot + ", " + who.GetDistance(target) + " from " + target + "; alias holds " + a.GetReference() + ", link " + who.GetLinkedRef(link) + ", quest running " + uq.IsRunning() + ")")
    return true
EndFunction

Function DropUse(Actor who, int slot)
    Quest uq = UseQuest()
    if uq
        ReferenceAlias a = uq.GetAlias(slot) as ReferenceAlias
        if a
            a.Clear()
        endif
    endif
    if who
        Keyword link = UseLink()
        if link
            who.SetLinkedRef(None, link)
        endif
        if who != _sitter && who != _drinker && who != repository.DrunkPassedOut && who != _mover
            UnregisterForRemoteEvent(who, "OnCombatStateChanged")
        endif
        who.EvaluatePackage()
    endif
EndFunction

; Combat ends every use at once: the sit package has no combat condition and at priority 95 it would
; hold them in the chair through a fight.
Event Actor.OnCombatStateChanged(Actor akSender, Actor akTarget, int aeCombatState)
    if aeCombatState == 0 || !akSender
        return
    endif
    String name = akSender.GetDisplayName()
    if akSender == _mover
        Debug.Trace("[Mantella][Use] " + name + " in combat: the move is off")
        MoverDone()
    endif
    if akSender == _sitter
        Debug.Trace("[Mantella][Use] " + name + " in combat: up from the chair")
        _sitter = None
        _sitterSeated = false
        DropUse(akSender, USE_SITTER)
        AddIngameEvent(name + " jumped up from the chair.")
    endif
    if akSender == _drinker
        Debug.Trace("[Mantella][Use] " + name + " in combat: the drink is over")
        EndDrink()
    endif
    if akSender == repository.DrunkPassedOut
        Debug.Trace("[Mantella][Use] " + name + " in combat while passed out: woken")
        repository.CancelDrunkTimer(0)
        WakeUp()
    endif
    DropUse(akSender, USE_WALKER)
EndEvent

; Per poll: the sitter who left the chair on their own (the player walked off, a quest took them)
Function WatchUses(Actor who)
    if who && who == _sitter && _sitterSeated && who.GetSitState() == 0
        Debug.Trace("[Mantella][Use] " + who.GetDisplayName() + " is up from the chair (sit state 0)")
        _sitter = None
        _sitterSeated = false
        DropUse(who, USE_SITTER)
        AddIngameEvent(who.GetDisplayName() + " stood up.")
    endif
    ; (v114) whose package seats them when it is not ours: otherwise an actor changes chairs
    ; every few seconds - traced once per new seat, with the package
    if who && who != _sitter && who.GetSitState() == 3
        ObjectReference seat = who.GetFurnitureReference()
        if seat != _lastForeignSeat
            _lastForeignSeat = seat
            Debug.Trace("[Mantella][Use] " + who.GetDisplayName() + " seated on " + seat + " by " + who.GetCurrentPackage() + " (not ours)")
        endif
    endif
EndFunction

Quest Function FollowQuest()
    if !_followQuestChecked
        _followQuest = Game.GetFormFromFile(0x00000800, "MantellaFollow.esp") as Quest
        _followQuestChecked = true
        EnsureRunning(_followQuest, "MantellaFollow")
    endif
    return _followQuest
EndFunction

; The slot holding who (None: a free slot), or -1.
int Function FollowSlot(Actor who)
    Quest fq = FollowQuest()
    if !fq
        return -1
    endif
    int i = 0
    while i < FOLLOW_SLOTS
        ReferenceAlias a = fq.GetAlias(i) as ReferenceAlias
        if a && a.GetReference() == (who as ObjectReference)
            return i
        endif
        i += 1
    endwhile
    return -1
EndFunction

Function FollowPlayer(Actor who)
    String name = who.GetDisplayName()
    if who == playerRef
        return
    endif
    if who as CompanionActorScript
        FollowersScript followers = Game.GetFormFromFile(0x000289E4, "Fallout4.esm") as FollowersScript
        if !followers
            Debug.Trace("[Mantella][Follow] Followers quest script not found: " + name + " cannot be recruited")
            return
        endif
        if followers.IsCompanionAndFollowing(who)
            Debug.Trace("[Mantella][Follow] " + name + " is already following")
            return
        endif
        if followers.IsCompanion(who)
            who.FollowerFollow()
            Debug.Trace("[Mantella][Follow] " + name + " (companion, was waiting) follows again")
        else
            followers.SetCompanion(who, true, true, true)
            Debug.Trace("[Mantella][Follow] " + name + " recruited as the companion")
        endif
        who.EvaluatePackage()
        AddIngameEvent(name + " is now following the player.")
        return
    endif
    if FollowSlot(who) >= 0
        Debug.Trace("[Mantella][Follow] " + name + " is already following")
        return
    endif
    if who.IsPlayerTeammate() && who.GetActorBase().IsUnique()
        ; (review) a follower from a mod without the game's companion script: never the alias
        ; (their mod's packages own them); the follower state as the game's dialogue sets it
        who.FollowerFollow()
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Follow] " + name + " (mod follower) follower state set to follow")
        return
    endif
    Quest fq = FollowQuest()
    if !fq
        Debug.Trace("[Mantella][Follow] MantellaFollow.esp is not installed: " + name + " cannot follow")
        AddIngameEvent(name + " cannot come along: only companions can follow.")
        return
    endif
    ; (v106) a unique actor is refused unless they are a workshop settler: Interesting Settlers are
    ; all unique; a settler's own quests outrank the follow quest anyway
    bool unique = who.GetActorBase().IsUnique()
    WorkshopNPCScript settlerScript = who as WorkshopNPCScript
    bool isSettler = settlerScript != None && settlerScript.GetWorkshopID() >= 0
    if !AdultHumanOrGhoul(who) || (unique && !isSettler) || who.IsDead() || IsBusySinger(who) || name == "My Pilot"
        Debug.Trace("[Mantella][Follow] " + name + " refused: unique " + unique + ", settler " + isSettler + ", adult human/ghoul " + AdultHumanOrGhoul(who) + ", dead " + who.IsDead() + ", singer " + IsBusySinger(who))
        AddIngameEvent(name + " cannot leave to follow the player.")
        return
    endif
    if who.IsInCombat()
        Debug.Trace("[Mantella][Follow] " + name + " refused: in combat")
        return
    endif
    int slot = FollowSlot(None)
    if slot < 0
        Debug.Trace("[Mantella][Follow] " + name + " refused: all " + FOLLOW_SLOTS + " slots taken")
        AddIngameEvent(name + " cannot come along: " + FOLLOW_SLOTS + " people are already following the player.")
        return
    endif
    (fq.GetAlias(slot) as ReferenceAlias).ForceRefTo(who)
    who.SetPlayerTeammate(true, true, false)
    ; (review) every Follow branch of FollowPlayer is conditioned on the FollowerState actor
    ; value being "follow" - what the companion dialogue sets; a settler's is 0 and they would
    ; just stand there. The same calls the game's dialogue makes:
    who.FollowerFollow()
    who.FollowerSetDistanceMedium()
    who.EvaluatePackage()
    repository.StartFollowCheckTimer()
    Debug.Trace("[Mantella][Follow] " + name + " follows in slot " + slot)
    AddIngameEvent(name + " is now following the player.")
EndFunction

Function StayHere(Actor who)
    String name = who.GetDisplayName()
    if who as CompanionActorScript
        FollowersScript followers = Game.GetFormFromFile(0x000289E4, "Fallout4.esm") as FollowersScript
        if followers && followers.IsCompanionAndFollowing(who)
            who.FollowerWait()
            Debug.Trace("[Mantella][Follow] " + name + " (companion) waits")
            AddIngameEvent(name + " waits here.")
        else
            Debug.Trace("[Mantella][Follow] " + name + " stay: not following")
        endif
        return
    endif
    int slot = FollowSlot(who)
    if slot < 0
        if who.IsPlayerTeammate() && who.GetActorBase().IsUnique()
            who.FollowerWait()
            who.EvaluatePackage()
            Debug.Trace("[Mantella][Follow] " + name + " (mod follower) follower state set to wait")
        else
            Debug.Trace("[Mantella][Follow] " + name + " stay: was not following")
        endif
        return
    endif
    ReleaseFollower(slot)
    AddIngameEvent(name + " stays here and goes back to their own business.")
EndFunction

Function ReleaseFollower(int slot)
    Quest fq = FollowQuest()
    if !fq
        return
    endif
    ReferenceAlias a = fq.GetAlias(slot) as ReferenceAlias
    Actor who = a.GetActorReference()
    a.Clear()
    if who
        who.SetPlayerTeammate(false)
        ActorValue followerState = Game.GetForm(0x00000344) as ActorValue      ; FollowerState
        if followerState
            who.SetValue(followerState, 0.0)
        endif
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Follow] " + who.GetDisplayName() + " released from slot " + slot)
    endif
EndFunction

; Hourly: the dead are released; while anyone follows the check goes on.
Function FollowCheck()
    Quest fq = FollowQuest()
    if !fq
        return
    endif
    bool anyone = false
    int i = 0
    while i < FOLLOW_SLOTS
        ReferenceAlias a = fq.GetAlias(i) as ReferenceAlias
        Actor who = None
        if a
            who = a.GetActorReference()
        endif
        if who
            if who.IsDead()
                ReleaseFollower(i)
            else
                anyone = true
            endif
        endif
        i += 1
    endwhile
    if anyone
        repository.StartFollowCheckTimer()
    endif
EndFunction

; (v105) Drink and get drunk. Units by the bottle - a beer 1, wine or a mixed
; drink 2, a bottle of spirits 4 (in the game they just drink
; the bottle) - on top of the drink's own effects, which the game applies as before. One
; unit wears off per game hour. 2+ tipsy, 5+ drunk, 9+ out cold: the game's own drunk idles
; (IdleDrunkSlower / IdleDrunkFaster), and at the end the ground sleep marker placed under
; them (as the cup), taken away after HANGOVER_HOURS. The units go to the server with the
; pack (mantella_actor_drinks) for how they talk. Every path traces "[Mantella][Drunk]".
int DRUNK_TIPSY = 2 const
int DRUNK_DRUNK = 5 const
int DRUNK_OUT = 8 const            ; (v119) two bottles of spirits
float HANGOVER_HOURS = 4.0 const
int _WakeTimer = 27 const          ; game-time timer
int _FartTimer = 28 const          ; (v117) game-time timer, half way through the sleep

; (v117) A noise half way through the sleep, 3D at the sleeper. (v127) always
; one now: a man farts (the plugin's MantellaFart, ten samples) or belches, one in two; a
; woman belches (Fallout4.esm's human belches).
Function MaybeWindLater(Actor who)
    String name = who.GetDisplayName()
    repository.StartDrunkTimer(HANGOVER_HOURS / 2.0, 1)
    repository.DrunkWindAt = Utility.GetCurrentGameTime() + HANGOVER_HOURS / 2.0 / 24.0    ; (v126)
    Debug.Trace("[Mantella][Drunk] " + name + " will let one go in " + (HANGOVER_HOURS / 2.0) + " game hours")
EndFunction

Function WindNow()
    Actor who = repository.DrunkPassedOut
    if !who || repository.DrunkWindAt <= 0.0
        Debug.Trace("[Mantella][Drunk] wind timer fired with nobody due")
        return
    endif
    if Utility.GetCurrentGameTime() < repository.DrunkWindAt - 0.002
        repository.StartDrunkTimer((repository.DrunkWindAt - Utility.GetCurrentGameTime()) * 24.0, 1)   ; (v129) early: again
        return
    endif
    repository.DrunkWindAt = 0.0                    ; (v126) once
    String name = who.GetDisplayName()
    ActorBase base = who.GetLeveledActorBase()
    bool female = base && base.GetSex() == 1
    String their = "his"
    if female
        their = "her"
    endif
    ; (v127) a man: fart or belch, one in two; a woman: belch. No fart sound installed: a belch.
    Sound wind = None
    String what = "a loud belch"
    if !female && Utility.RandomInt(0, 99) < 50
        wind = Game.GetFormFromFile(0x00000820, "MantellaFollow.esp") as Sound
        if wind
            what = "a loud fart"
        endif
    endif
    if !wind
        if female
            wind = Game.GetForm(0x00248019) as Sound        ; NPCHumanCannibalBelchFemale
        else
            wind = Game.GetForm(0x00248016) as Sound        ; NPCHumanCannibalBelchMale
        endif
    endif
    if !wind
        Debug.Trace("[Mantella][Drunk] no sound for " + name + " (belch forms missing): sleeps on")
        return
    endif
    ; the vanilla belches only play 40% of the time (a GetRandomPercent condition): each try rolls again
    int played = wind.Play(who)
    int tries = 1
    while played <= 0 && tries < 8
        played = wind.Play(who)
        tries += 1
    endwhile
    Debug.Trace("[Mantella][Drunk] " + name + " let out " + what + " in " + their + " sleep (Play " + played + ", try " + tries + ")")
    ; (v118) whoever is close enough to hear it joins the conversation and reacts first
    ; (v127) only a fart brings someone over; a belch is just heard
    Actor witness = None
    if what == "a loud fart"
        witness = NearestBystander(who, 500.0)
    endif
    ; (v129) and only when the sleeper is in this conversation or near the player: a far-away sleeper's
    ; neighbour does not walk into an unrelated chat
    if witness && !_isRadioCall && IsRunning() && !conversationIsEnding && (IsParticipant(who) || who.GetDistance(playerRef) < 1500.0)
        String wname = witness.GetDisplayName()
        Actor[] toAdd = new Actor[1]
        toAdd[0] = witness
        AddActorsToConversation(toAdd)
        Debug.Trace("[Mantella][Drunk] " + wname + " heard it from " + who.GetDistance(witness) + " away and joins the conversation")
        AddIngameEvent(name + " let out " + what + " in " + their + " sleep. " + wname + " was close enough to hear it and has come over: " + wname + " speaks first, reacting to it in a few words, in character.")
    else
        AddIngameEvent(name + " let out " + what + " in " + their + " sleep.")
    endif
    if !repository.DrunkSplat
        PlaceSplat(who)                 ; (v127) the spew comes with the noise, every time
    endif
EndFunction

; (v118) The nearest awake adult human or ghoul within the radius who is not the player, not the
; sleeper, not dead, not fighting and not already in the conversation.
Actor Function NearestBystander(Actor who, float radius)
    Keyword npcKw = Game.GetForm(0x00013794) as Keyword      ; ActorTypeNPC
    if !npcKw
        return None
    endif
    ObjectReference[] near = who.FindAllReferencesWithKeyword(npcKw, radius)
    Actor best = None
    float bestDist = radius + 1.0
    int i = 0
    while i < near.Length
        Actor a = near[i] as Actor
        if a && a != who && a != playerRef && !a.IsDead() && a.Is3DLoaded() && !a.IsInCombat() && a.GetSleepState() == 0 && AdultHumanOrGhoul(a) && !IsParticipant(a)
            float d = who.GetDistance(a)
            if d < bestDist
                best = a
                bestDist = d
            endif
        endif
        i += 1
    endwhile
    if !best
        Debug.Trace("[Mantella][Drunk] nobody within " + radius + " to hear " + who.GetDisplayName() + " (" + near.Length + " NPCs looked at)")
    endif
    return best
EndFunction

bool Function IsParticipant(Actor a)
    int i = 0
    while i < Participants.GetSize()
        if (Participants.GetAt(i) as Actor) == a
            return true
        endif
        i += 1
    endwhile
    return false
EndFunction
; (v126) the drink state - units, who is down, the ground marker, the splat, the timers' due times - lives
; on MantellaRepository: Quest.Start() at every new conversation wiped it here.

; (v116) One time in two, a dried splat (ClutterGenSlimeA) in front of whoever just went down.
int _LateSickTimer = 29 const      ; (v123) game-time timer, the start of the last hour on the ground

Function BeSick(Actor who)
    String name = who.GetDisplayName()
    ; (v127) not on going down: WindNow is sick
    ; together with the noise, half way through the sleep. The coin flips are off for now.
    return
    if false
        ; (v123) kept down now: another coin flip at the start of the last hour on the ground
        repository.StartDrunkTimer(HANGOVER_HOURS - 1.0, 2)
        repository.DrunkSickAt = Utility.GetCurrentGameTime() + (HANGOVER_HOURS - 1.0) / 24.0    ; (v126)
        Debug.Trace("[Mantella][Drunk] " + name + " kept it down - another chance in " + (HANGOVER_HOURS - 1.0) + " game hours")
        return
    endif
    PlaceSplat(who)
EndFunction

Function SickLate()
    Actor who = repository.DrunkPassedOut
    if !who || repository.DrunkSplat || repository.DrunkSickAt <= 0.0 || Utility.GetCurrentGameTime() < repository.DrunkSickAt - 0.002
        return
    endif
    repository.DrunkSickAt = 0.0                    ; (v126) once
    if Utility.RandomInt(0, 99) >= 50
        Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " kept it down to the end")
        return
    endif
    PlaceSplat(who)
EndFunction

Function PlaceSplat(Actor who)
    String name = who.GetDisplayName()
    Form splat = Game.GetForm(0x001944AF)       ; ClutterGenSlimeA
    if !splat
        Debug.Trace("[Mantella][Drunk] ClutterGenSlimeA (0x1944AF) not found")
        return
    endif
    ObjectReference puddle = who.PlaceAtMe(splat, 1, false, false, false)
    if !puddle
        Debug.Trace("[Mantella][Drunk] the splat could not be placed by " + name)
        return
    endif
    float ang = who.GetAngleZ()
    puddle.SetPosition(who.GetPositionX() + Math.sin(ang) * 60.0, who.GetPositionY() + Math.cos(ang) * 60.0, who.GetPositionZ() + 1.0)
    puddle.SetAngle(0.0, 0.0, ang)
    repository.DrunkSplat = puddle
    Debug.Trace("[Mantella][Drunk] " + name + " was sick on the ground (" + puddle + ")")
    AddIngameEvent(name + " was sick on the ground.")
EndFunction

Function ClearSplat()
    ObjectReference puddle = repository.DrunkSplat
    repository.DrunkSplat = None
    if puddle
        puddle.Disable()
        puddle.Delete()
    endif
EndFunction

; Still down on the marker. (review) A package re-evaluation or a cell unload can stand them
; up before the hangover timer: then they are no longer out, and the marker goes.
bool Function IsOutCold(Actor who)
    if !who || repository.DrunkPassedOut != who
        return false
    endif
    if who.GetSitState() != 0 || who.GetSleepState() != 0
        return true
    endif
    float age = Utility.GetCurrentRealTime() - repository.DrunkPassedOutAt
    if age >= 0.0 && age < 15.0
        return true         ; just laid down (by package: a few seconds to get there): not settled yet
    endif
    ; (v122) workshop mode stands everyone up: still out cold, the marker and
    ; the splat stay, and once the menu closes the package lays them back down (15 s to get there)
    if UI.IsMenuOpen("WorkshopMenu")
        if !repository.DrunkInWorkshop
            repository.DrunkInWorkshop = true
            Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " stood up by workshop mode - still out cold, back down when it closes")
        endif
        return true
    endif
    if repository.DrunkInWorkshop
        repository.DrunkInWorkshop = false
        repository.DrunkPassedOutAt = Utility.GetCurrentRealTime()
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Drunk] workshop mode closed: " + who.GetDisplayName() + " goes back down")
        return true
    endif
    ; The engine moves a follower to the player once the player is far enough away (the catch-up every
    ; companion has): that stands them up off the marker and they came round sober. Still out cold:
    ; the marker comes to where they now stand and the package lays them down again - a few times, so a
    ; marker that cannot be used where they are does not loop
    ObjectReference spot = repository.DrunkSpot
    if spot && !who.IsInCombat() && repository.DrunkRelaid < 3
        repository.DrunkRelaid += 1
        spot.MoveTo(who)
        repository.DrunkPassedOutAt = Utility.GetCurrentRealTime()
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " was stood up and moved (package " + who.GetCurrentPackage() + ") - laid back down where they stand (" + repository.DrunkRelaid + ")")
        return true
    endif
    Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " is up before the hangover timer (sit " + who.GetSitState() + ", sleep " + who.GetSleepState() + ", package " + who.GetCurrentPackage() + ")")
    repository.DrunkSpot = None
    repository.DrunkPassedOut = None
    repository.CancelDrunkTimer(0)      ; (v127)
    DropUse(who, USE_SLEEPER)           ; (v106)
    if spot
        spot.Disable()
        spot.Delete()
    endif
    ClearSplat()                        ; (v116)
    repository.CancelDrunkTimer(1)     ; (v117, v127 on the repository)
    repository.CancelDrunkTimer(2) ; (v123)
    repository.DrunkWakeAt = 0.0        ; (v126)
    repository.DrunkSickAt = 0.0
    repository.DrunkWindAt = 0.0
    return false
EndFunction

int Function DrinkUnits(Form item)
    Keyword alcohol = Game.GetForm(0x0010C416) as Keyword      ; ObjectTypeAlcohol
    if !item || !alcohol || !item.HasKeyword(alcohol)
        return 0
    endif
    String n = item.GetName()
    if SUP_F4SEVR.StringContains(n, "Beer") || SUP_F4SEVR.StringContains(n, "Gwinnett") || SUP_F4SEVR.StringContains(n, "Ale") || SUP_F4SEVR.StringContains(n, "Lager") || SUP_F4SEVR.StringContains(n, "Stout") || SUP_F4SEVR.StringContains(n, "Pils") || SUP_F4SEVR.StringContains(n, "Nuka-Cola")
        return 1
    elseif SUP_F4SEVR.StringContains(n, "Vodka") || SUP_F4SEVR.StringContains(n, "Whiskey") || SUP_F4SEVR.StringContains(n, "Whisky") || SUP_F4SEVR.StringContains(n, "Bourbon") || SUP_F4SEVR.StringContains(n, "Rum") || SUP_F4SEVR.StringContains(n, "Moonshine") || SUP_F4SEVR.StringContains(n, "Tequila")
        return 4
    endif
    return 2
EndFunction

; What they have in them now: the last total less one unit per game hour since.
float Function DrunkUnits(Actor who)
    Actor[] actors = repository.DrunkActors
    if !who || !actors
        return 0.0
    endif
    int idx = actors.Find(who)
    if idx < 0
        return 0.0
    endif
    float[] amounts = repository.DrunkUnitsList
    float[] times = repository.DrunkAtList
    float units = amounts[idx] - (Utility.GetCurrentGameTime() - times[idx]) * 24.0
    if units < 0.0
        return 0.0
    endif
    return units
EndFunction

Function SetDrunkUnits(Actor who, float units)
    if !repository.DrunkActors
        repository.DrunkActors = new Actor[0]
        repository.DrunkUnitsList = new float[0]
        repository.DrunkAtList = new float[0]
    endif
    Actor[] actors = repository.DrunkActors
    float[] amounts = repository.DrunkUnitsList
    float[] times = repository.DrunkAtList
    int idx = actors.Find(who)
    if idx >= 0
        amounts[idx] = units
        times[idx] = Utility.GetCurrentGameTime()
    elseif actors.Length < 64
        actors.Add(who)
        amounts.Add(units)
        times.Add(Utility.GetCurrentGameTime())
    endif
EndFunction

; Another drink in them: the running total, the prompt told at tipsy and at drunk, out cold past the limit.
; No stagger idle goes with it: an actor the dialogue package holds is refused idles (the game's idle call and
; its animation event alike), and every drink here is taken inside the conversation.
Function Drank(Actor who, Form item)
    int add = DrinkUnits(item)
    if add == 0
        return
    endif
    float units = DrunkUnits(who) + add
    SetDrunkUnits(who, units)
    String name = who.GetDisplayName()
    Debug.Trace("[Mantella][Drunk] " + name + " drank " + item.GetName() + " (" + add + "): " + units + " units")
    if units >= DRUNK_OUT
        PassOut(who)
    elseif units >= DRUNK_DRUNK
        AddIngameEvent(name + " is drunk.")
    elseif units >= DRUNK_TIPSY
        AddIngameEvent(name + " is getting tipsy.")
    endif
EndFunction

Function PassOut(Actor who)
    String name = who.GetDisplayName()
    if repository.DrunkPassedOut && IsOutCold(repository.DrunkPassedOut)
        Debug.Trace("[Mantella][Drunk] " + name + " blind drunk, but " + repository.DrunkPassedOut.GetDisplayName() + " is already down")
        AddIngameEvent(name + " is blind drunk.")
        return
    endif
    if UnderPlayerCommand(who)
        SayUnderCommand(who, "pass out")
        AddIngameEvent(name + " is blind drunk.")
        return
    endif
    if who.IsInCombat() || who.GetSitState() != 0 || InPowerArmourFrame(who) || !who.Is3DLoaded()
        Debug.Trace("[Mantella][Drunk] " + name + " blind drunk, not laid down: combat " + who.IsInCombat() + ", sit state " + who.GetSitState() + ", power armor " + InPowerArmourFrame(who))
        AddIngameEvent(name + " is blind drunk.")
        return
    endif
    ; (v108) NpcBedGroundSleep01 is a mattress model (it shows); the only invisible
    ; ground furniture for a human is the sit-on-the-ground marker: slumped on the ground it is
    Furniture bed = Game.GetForm(0x001ED773) as Furniture      ; NPCInvGroundSitNoWait
    if !bed
        Debug.Trace("[Mantella][Drunk] NPCInvGroundSitNoWait (0x1ED773) not found")
        AddIngameEvent(name + " is blind drunk.")
        return
    endif
    ObjectReference spot = who.PlaceAtMe(bed, 1, false, false, false)      ; (v108) ours to delete, not "when able"
    if !spot
        Debug.Trace("[Mantella][Drunk] the ground marker could not be placed by " + name)
        AddIngameEvent(name + " is blind drunk.")
        return
    endif
    spot.SetAngle(0.0, 0.0, who.GetAngleZ())
    repository.DrunkRelaid = 0
    if TakeUse(who, spot, USE_SLEEPER, "ground")
        ; (v106) the package lays them on the marker and keeps them there until WakeUp
        repository.DrunkSpot = spot
        repository.DrunkPassedOut = who
        repository.DrunkPassedOutAt = Utility.GetCurrentRealTime()
        repository.DrunkInWorkshop = false        ; (review) a fresh pass-out
        repository.StartDrunkTimer(HANGOVER_HOURS, 0)
        repository.DrunkWakeAt = Utility.GetCurrentGameTime() + HANGOVER_HOURS / 24.0    ; (v126)
        Debug.Trace("[Mantella][Drunk] " + name + " passed out on the ground by package for " + HANGOVER_HOURS + " game hours")
        AddIngameEvent(name + " slumped down on the ground, blind drunk and barely conscious.")      ; (v130) as the game shows it
        BeSick(who)                     ; (v116)
        MaybeWindLater(who)             ; (v117)
    elseif who.SnapIntoInteraction(spot)
        repository.DrunkSpot = spot
        repository.DrunkPassedOut = who
        repository.DrunkPassedOutAt = Utility.GetCurrentRealTime()
        repository.DrunkInWorkshop = false        ; (review) a fresh pass-out
        repository.StartDrunkTimer(HANGOVER_HOURS, 0)
        repository.DrunkWakeAt = Utility.GetCurrentGameTime() + HANGOVER_HOURS / 24.0    ; (v126)
        Debug.Trace("[Mantella][Drunk] " + name + " passed out on the ground for " + HANGOVER_HOURS + " game hours (sit state " + who.GetSitState() + ")")
        AddIngameEvent(name + " slumped down on the ground, blind drunk and barely conscious.")      ; (v130) as the game shows it
        BeSick(who)                     ; (v116)
        MaybeWindLater(who)             ; (v117)
    else
        Debug.Trace("[Mantella][Drunk] " + name + " could not be laid down")
        spot.Disable()
        spot.Delete()
        AddIngameEvent(name + " is blind drunk.")
    endif
EndFunction

; (v126) After Start(): someone still out cold from before this conversation keeps their wake-up, late
; sickness and wind timers (put back from the due times); overdue, they come round now. A sleeper slot
; held with no record of who is down (left by v125 and older) is let go.
Function RestoreDrunk()
    Actor who = repository.DrunkPassedOut
    float now = Utility.GetCurrentGameTime()
    ; (v127) Nothing holds a use slot between conversations - the chair, the cup and the
    ; walk end with the conversation (EndMoves, EndDrink) - except someone out cold in the sleeper slot.
    ; Anyone else found in one was left there (older scripts, a lost record) and could not follow or move
    ; even when told to through the game's own dialogue: let go, every slot, at every conversation start.
    Quest uq = UseQuest()
    if uq
        int slot = USE_SITTER
        while slot <= USE_SEATED
            ReferenceAlias a = uq.GetAlias(slot) as ReferenceAlias
            Actor held = None
            if a
                held = a.GetActorReference()
            endif
            if held && !(slot == USE_SLEEPER && held == who)
                Debug.Trace("[Mantella][Use] " + held.GetDisplayName() + " still held in slot " + slot + " from before this conversation: let go")
                DropUse(held, slot)
                if slot == USE_SLEEPER
                    SetDrunkUnits(held, DRUNK_TIPSY as float)
                endif
            endif
            slot += 1
        endwhile
    endif
    if !who
        return
    endif
    if repository.DrunkWakeAt > 0.0 && repository.DrunkWakeAt <= now
        Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " was due up while nobody talked: comes round now")
        WakeUp()
        return
    endif
    Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " is still out cold from before this conversation")
    ; (v129) the timers are put back from their due times every time - the same id replaces a pending one -
    ; so a save from v126/v127 (timers on the restarted script) or an early fire never leaves them down
    if repository.DrunkWakeAt <= 0.0
        repository.DrunkWakeAt = now + HANGOVER_HOURS / 24.0
    endif
    repository.StartDrunkTimer((repository.DrunkWakeAt - now) * 24.0, 0)
    if repository.DrunkWindAt > 0.0
        if repository.DrunkWindAt <= now
            WindNow()
        else
            repository.StartDrunkTimer((repository.DrunkWindAt - now) * 24.0, 1)
        endif
    endif
    if repository.DrunkSickAt > 0.0
        if repository.DrunkSickAt <= now
            SickLate()
        else
            repository.StartDrunkTimer((repository.DrunkSickAt - now) * 24.0, 2)
        endif
    endif
    RegisterForRemoteEvent(who, "OnCombatStateChanged")      ; (v129) the wake-on-combat, made again
    ; stood up meanwhile (workshop mode, a reload): the package lays them back down - 15 s to get there
    repository.DrunkPassedOutAt = Utility.GetCurrentRealTime()
    repository.DrunkInWorkshop = false
    who.EvaluatePackage()
EndFunction

; (v127) The repository's wake timer: only for someone down, and not before it is due (a stale timer).
Function DrunkWakeDue()
    if !repository.DrunkPassedOut
        return
    endif
    if repository.DrunkWakeAt > 0.0 && Utility.GetCurrentGameTime() < repository.DrunkWakeAt - 0.002
        Debug.Trace("[Mantella][Drunk] a wake timer fired early: still down")
        repository.StartDrunkTimer((repository.DrunkWakeAt - Utility.GetCurrentGameTime()) * 24.0, 0)   ; (v129)
        return
    endif
    WakeUp()
EndFunction

Function WakeUp()
    repository.CancelDrunkTimer(0)      ; (v127)
    ObjectReference spot = repository.DrunkSpot
    Actor who = repository.DrunkPassedOut
    repository.DrunkSpot = None
    repository.DrunkPassedOut = None
    if who
        DropUse(who, USE_SLEEPER)       ; (v106)
    endif
    if spot
        spot.Disable()
        spot.Delete()
    endif
    ClearSplat()                        ; (v116)
    repository.CancelDrunkTimer(1)     ; (v117, v127 on the repository)
    repository.CancelDrunkTimer(2) ; (v123)
    repository.DrunkWakeAt = 0.0        ; (v126)
    repository.DrunkSickAt = 0.0
    repository.DrunkWindAt = 0.0
    if who
        ; awake and hungover: tipsy's worth left in them
        SetDrunkUnits(who, DRUNK_TIPSY as float)
        who.EvaluatePackage()
        Debug.Trace("[Mantella][Drunk] " + who.GetDisplayName() + " came round (sit state " + who.GetSitState() + ")")
        AddIngameEvent(who.GetDisplayName() + " came round with a hangover.")
    endif
EndFunction

Event OnTimerGameTime(int aiTimerID)
    ; (v127) the drink timers run on MantellaRepository (OnTimerGameTime there); one left here by v126 or
    ; older is ignored - RestoreDrunk at the next conversation catches anything overdue
    ; a follow check left here by v146 or older: the repository runs it now
    if aiTimerID == _FollowTimer
        FollowCheck()
    endif
EndEvent

; At a conversation's start: anyone already following gets the hourly check back (a save from before
; the check moved to the repository had it cancelled with the conversation).
Function FollowCheckIfFollowed()
    Quest fq = FollowQuest()
    if !fq
        return
    endif
    int i = 0
    while i < FOLLOW_SLOTS
        ReferenceAlias a = fq.GetAlias(i) as ReferenceAlias
        if a && a.GetReference()
            repository.StartFollowCheckTimer()
            return
        endif
        i += 1
    endwhile
EndFunction

; (v86) "[give: X]": one of it from the NPC's pack to the player's.
float _handingOverUntil = 0.0
Function GiveByName(Actor who, String itemName)
    if !who || who == playerRef || itemName == ""
        return
    endif
    Form item = CarriedItemNamed(who, itemName)
    if !item
        AddIngameEvent(who.GetDisplayName() + " looked for " + itemName + " to give the player but has none.")
        Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " has no '" + itemName + "' to give")
        return
    endif
    ; not what they are wearing or holding
    if who.IsEquipped(item)
        AddIngameEvent(who.GetDisplayName() + " is using their " + item.GetName() + " and keeps it.")
        return
    endif
    _handingOverUntil = Utility.GetCurrentRealTime() + 3.0
    who.RemoveItem(item, 1, false, playerRef)
    ForgetInventory(who)         ; (v106)
    AddIngameEvent(who.GetDisplayName() + " handed the player " + item.GetName() + ".")
    Debug.Trace("[Mantella][Inventory] " + who.GetDisplayName() + " gave the player " + item.GetName())
EndFunction

; The effect script asks, so a [give: ...] is not reported again as "the player took".
bool Function IsNpcHandingOver()
    return Utility.GetCurrentRealTime() < _handingOverUntil
EndFunction

; (v140) whether the running conversation is a radio call (the repository asks before adding anyone)
bool Function IsRadioCall()
    return _isRadioCall
EndFunction

; The game's own dialogue has this NPC: a mission scene, or a talk with the player. Radiant leaves them alone, and
; the trace says which check fired.
bool Function HeldByTheGame(Actor who)
    bool inScene = who.IsInScene()
    bool talking = who.IsInDialogueWithPlayer()
    if inScene || talking
        Debug.Trace("[Mantella][RAD] " + who.GetDisplayName() + " held: scene=" + inScene + " talk=" + talking)
    endif
    return inScene || talking
EndFunction

; The same for the player, who may be talking to someone radiant would not have picked. The dialogue target
; alone is not enough: the game keeps naming the last person spoken to long after the talk is over, so the
; target must itself still be in dialogue with the player.
bool Function PlayerHeldByTheGame()
    bool inScene = playerRef.IsInScene()
    Actor target = playerRef.GetDialogueTarget()
    bool talking = target != None && target.IsInDialogueWithPlayer()
    if inScene || talking
        Debug.Trace("[Mantella][RAD] player held: scene=" + inScene + " talking to=" + target)
    endif
    return inScene || talking
EndFunction

; A radiant chat is checked again before each line: a scene can take one of its speakers after it began.
bool Function RadiantCalledAway()
    if _isRadioCall || IsPlayerInConversation()
        return false
    endif
    int i = 0
    While i < Participants.GetSize()
        Actor who = Participants.GetAt(i) as Actor
        if who && HeldByTheGame(who)
            return true
        endif
        i += 1
    EndWhile
    return false
EndFunction

bool Function IsPlayerInConversation()
    int i = 0
    While i < Participants.GetSize()
        if (Participants.GetAt(i) == playerRef)
            return true
        endif
        i += 1
    EndWhile
    return false    
EndFunction

Bool function IsActorInConversation(Actor ActorRef)      
    int i = 0
    While i < Participants.GetSize()
        Actor currentActor = Participants.GetAt(i) as Actor
        if currentActor == ActorRef
            return true
        endIf
        i += 1
    EndWhile
    return false
endFunction

Function CauseReassignmentOfParticipantAlias()
    ;This causes Mantella NPC to change AI packages so that they enter specific behavior (usually staying in place while the player talks to them) 
    If (MantellaConversationParticipantsQuest.IsRunning())
        MantellaConversationParticipantsQuest.Stop()
    EndIf
    if repository.allowFunctionCalling
        repository.isAParticipantInteractingWithGroundItems=CheckIfAtLeastOneParticipantHasSpecificFactionRank(MantellaFunctionSourceFaction,3) ;Confirming if a participant is looting by checking rank to avoid pointless refColl checks
    endif
    if repository.allowNPCsStayInPlace || repository.allowFunctionCalling
        MantellaConversationParticipantsQuest.Reset()
        MantellaConversationParticipantsQuest.Start()
        ; Utility.wait(1.0)
        ; Decrement BEFORE indexing. Starting at GetSize() and reading GetAt(i)
        ; asks for one past the end on the first pass, which returns None and
        ; throws "Cannot call EvaluatePackage() on a None object", and the loop
        ; then stops before ever reaching index 0 — so the first participant
        ; never had their package re-evaluated at all.
        int i = Participants.GetSize()
        While i > 0
            i -= 1
            Actor tmpActor = Participants.GetAt(i) as Actor
            ; A participant who is sitting keeps the chair: the conversation
            ; package is "stand near the player", and forcing it here yanked
            ; seated settlers to their feet the moment they joined.
            ; MantellaSeatedPatch.esp adds the matching
            ; GetSitState == 0 condition to the package itself; without the
            ; patch the game's own next evaluation still applies it.
            if tmpActor && tmpActor.GetSitState() == 0
                tmpActor.EvaluatePackage(true)
            endIf
        EndWhile
    endif
EndFunction

; Things that can never converse must never hold a participant slot. The
; Personal Vertibird is an Actor and was added like anyone else;
; Python skipped it in prompts, but Papyrus counted
; it - so the "keep at least two" guard in RemoveDistantParticipants was
; satisfied by a helicopter, and the cull removed the companion at a
; load door, leaving an empty cast and generation timeouts.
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

; (v171) Only those who talk are Mantella speakers: a humanoid NPC (ActorTypeNPC - people, ghouls, Gen-2 synths,
; a mod's humanoid race), a Gen-1 synth (ActorTypeSynth), a super mutant (ActorTypeSuperMutant) or a robot
; (ActorTypeRobot) - but not an eyebot, which only beeps, nor the alien, whose race carries the super mutant
; keyword. Never an animal, a creature, a feral, a turret or the vertibird: the grip opened conversations with
; the vertibird, cats and dogs. The race keywords of Fallout4.esm and its DLC decided the list. The player is, and
; so is the radio relay (placed disabled a moment before it is added).
bool Function IsMantellaSpeaker(Actor who)
    if !who
        return false
    endif
    if who == playerRef || (_radioRelay && who == _radioRelay)
        return true
    endif
    Race r = who.GetRace()
    if r == (Game.GetForm(0x000A563A) as Race) || r == (Game.GetForm(0x00184C4D) as Race) || r == (Game.GetForm(0x000D77E3) as Race)
        return false        ; EyeBotRace, AlienRace, VertibirdRace
    endif
    ; Contraptions' armor racks are ACTORS too, and their race carries the humanoid keyword. One radiant-paired with
    ; a settler, who chatted with furniture. Resolved by file so the check is inert without the DLC.
    if Game.IsPluginInstalled("DLCworkshop02.esm")
        Race rackRace = Game.GetFormFromFile(0x0008AB, "DLCworkshop02.esm") as Race
        if rackRace && r == rackRace
            return false
        endif
    endif
    return who.HasKeyword(Game.GetForm(0x00013794) as Keyword) || who.HasKeyword(Game.GetForm(0x0010C3CE) as Keyword) \
        || who.HasKeyword(Game.GetForm(0x0006D7B6) as Keyword) || who.HasKeyword(Game.GetForm(0x0002CB73) as Keyword)
EndFunction

bool Function IsConversationalActor(Actor who)
    if !who
        return false
    endif
    if !IsMantellaSpeaker(who)
        Debug.Trace("[Mantella] " + who.GetDisplayName() + " does not talk (race " + who.GetRace() + ") - not added")
        return false
    endif
    if IsBusySinger(who)
        Debug.Trace("[Mantella] " + who.GetDisplayName() + " is singing - not added")
        return false
    endif
    return true
EndFunction

Function AddActors(Actor[] actorsToAdd)
    int i = 0
    bool wasNewActorAdded = false
    While i < actorsToAdd.Length
        int pos = Participants.Find(actorsToAdd[i])
        if pos < 0 && !IsConversationalActor(actorsToAdd[i])
            Debug.Trace("[Mantella] refusing non-conversational participant: " + actorsToAdd[i].GetDisplayName())
        elseif(pos < 0)
            Participants.AddForm(actorsToAdd[i])
            wasNewActorAdded = true
            if IsFpvPilot(actorsToAdd[i])
                ; The faction fills the participant aliases, whose packages say "stand near the player".
                ; FPV seats its pilot by attaching them to the aircraft - no furniture, sit state 0 - so
                ; the package won over FPV's own and the pilot climbed out seconds after boarding, back
                ; in the seat only at take-off. The pilot talks like anyone else but keeps FPV's packages.
                actorsToAdd[i].RemoveFromFaction(MantellaConversationParticipantsFaction)    ; left over from before
                Debug.Trace("[Mantella][VB] " + actorsToAdd[i].GetDisplayName() + " joins as the pilot: FPV keeps their packages")
            else
                actorsToAdd[i].AddToFaction(MantellaConversationParticipantsFaction)
            endif

            ; check if there are multiple actors with the same name (not for a pilot: the rank would put
            ; them in the faction after all)
            int nameCount = 0
            int j = 0
            bool break = false
            if (actorsToAdd[i] != playerRef) && !IsFpvPilot(actorsToAdd[i]) ; ignore the player having the same name as an actor
                While (j < Participants.GetSize()) && (break==false)
                    Actor currentActor = Participants.GetAt(j) as Actor
                    if (currentActor.GetDisplayName() == actorsToAdd[i].GetDisplayName())
                        nameCount += 1
                        if (currentActor == actorsToAdd[i]) ; stop counting when the exact actor is found (not just the same name)
                            break = true
                        endIf
                    endIf
                    j += 1
                EndWhile

                if (nameCount > 1)
                    ; set an ID to this non-uniquely-named actor in the form of a faction rank
                    ; these uniquely ID'd names can be called via the GetActorName() function
                    actorsToAdd[i].SetFactionRank(MantellaConversationParticipantsFaction, nameCount)
                endIf
            endIf
        endIf
        i += 1
    EndWhile
    If (wasNewActorAdded)
        _castGen += 1       ; (v175) the next request goes in full
        CauseReassignmentOfParticipantAlias()
    EndIf

    ;PrintActorsInConversation()
EndFunction

Function StopFollowing(Actor tmpActor)
    tmpActor.RemoveFromFaction(MantellaConversationParticipantsFaction)
    if FollowSlot(tmpActor) >= 0
        ; told to follow ([follow]): they hold a MantellaFollow slot and keep following after the talk
        return
    endif
    if !tmpActor.IsinFaction(CompanionFaction) || tmpActor.GetFactionRank(CompanionFaction) < 0
        tmpActor.SetPlayerTeammate(false)
        ;speaker.EvaluatePackage()
    EndIf

EndFunction

Function RemoveActors(Actor[] actorsToRemove)
    ;PrintActorsArray("Actors to remove: ",actorsToRemove)
    bool wasActorRemoved = false
    int i = 0
    While (i < actorsToRemove.Length)
        Actor tmpActor = actorsToRemove[i] as Actor
        If (Participants.HasForm(tmpActor))
            Participants.RemoveAddedForm(tmpActor)
            ; their combat and hit events are no longer this conversation's
            tmpActor.DispelSpell(MantellaSpell)
            StopFollowing(tmpActor)
            tmpActor.RemoveFromFaction(MantellaFunctionSourceFaction)
            tmpActor.RemoveFromFaction(MantellaFunctionModeFaction)
            tmpActor.RemoveFromFaction(MantellaFunctionWhoIsSourceTargeting)
            wasActorRemoved = true
            _firstContinueSent = true      ; (v174) the start's cast no longer stands: the next turn is sent in full
            _castGen += 1                  ; (v175) and not the events alone mid-reply either
        EndIf
        i += 1
    EndWhile
    if (Participants.GetSize() < 2)
        EndConversation()
    ElseIf (wasActorRemoved)
        CauseReassignmentOfParticipantAlias()
    endIf
    ;PrintActorsInConversation()
EndFunction

Function ClearParticipants()
    int i = 0
    While i < Participants.GetSize()
        Actor tmpActor = Participants.GetAt(i) as Actor
        StopFollowing(tmpActor)
        i += 1
    EndWhile
    Participants.Revert()
    _castGen += 1
EndFunction

bool Function ContainsActor(Actor[] arrayToCheck, Actor actorCheckFor)
    int i = 0
    While i < arrayToCheck.Length
        If (arrayToCheck[i] == actorCheckFor)
            return True
        EndIf
        i += 1
    EndWhile
    return False
EndFunction

Function PrintActorsArray(string prefix, Actor[] actors)
    int i = 0
    string actor_message = ""
    While i < actors.Length
        actor_message += GetActorName(actors[i]) + ", "
        i += 1
    EndWhile
    Debug.Notification(prefix + actor_message)
EndFunction

Function PrintActorsInConversation()
    int i = 0
    string actor_message = ""
    While i < Participants.GetSize()
        actor_message += GetActorName(Participants.GetAt(i) as Actor) + ", "
        i += 1
    EndWhile
    Debug.Notification(actor_message)
EndFunction

int Function CountActorsInConversation()
    return Participants.GetSize()
EndFunction

Actor Function GetActorInConversationByIndex(int indexOfActor) 
    If (indexOfActor >= 0 && indexOfActor < Participants.getSize())
        return Participants.GetAt(indexOfActor) as Actor
    EndIf
    return none
EndFunction

; (v192) One person of a light request as one line: "base id|form id|sex|player (1/0)|race|voice|name". A
; dictionary and eight values each, and one more for the place, took 0.6 s of the start (measured: every call to
; the HTTP plugin is a frame); as lines the whole request is a handful of calls. The server unpacks them.
string Function LightPerson(Actor who)
    ActorStatic st = ActorStaticFor(who)
    string isPlayer = "0"
    if who == playerRef
        isPlayer = "1"
    endif
    return st.baseId + "|" + st.refId + "|" + st.sex + "|" + isPlayer + "|" + st.raceName + "|" + st.voiceName + "|" + st.actorName
EndFunction

; (v190) the light start, sent from the order itself: these two, this start's events, nothing the game has to
; set up first. False when it could not be (someone in it is gone): the start then goes the ordinary way.
bool Function SendLightStartAhead(int handle, Actor[] people)
    int count = people.Length
    string[] lines = new string[count]
    int i = 0
    while i < count
        if !people[i]
            return false
        endif
        lines[i] = LightPerson(people[i])
        i += 1
    endwhile
    if _playerOpened
        string[] earlier = repository.TakeEarlierFor(people)
        int e = 0
        while e < earlier.Length
            AddIngameEvent(earlier[e])
            e += 1
        endwhile
    endif
    if repository.microphoneEnabled
        F4SE_HTTP.setString(handle, mConsts.KEY_INPUTTYPE, mConsts.KEY_INPUTTYPE_MIC)
    Else
        F4SE_HTTP.setString(handle, mConsts.KEY_INPUTTYPE, mConsts.KEY_INPUTTYPE_TEXT)
    endIf
    F4SE_HTTP.setString(handle, mConsts.KEY_REQUESTTYPE, mConsts.KEY_REQUESTTYPE_STARTCONVERSATION)
    repository.AddStartReports(handle)
    F4SE_HTTP.setString(handle, "mantella_worldid", repository.WorldId())
    ; (v192) packed: everyone in one array of lines, this start's events in another (see LightPerson)
    F4SE_HTTP.setStringArray(handle, "mantella_light_people", lines)
    F4SE_HTTP.setStringArray(handle, "mantella_light_events", _ingameEvents)
    ; (v199) the aircraft's state: without it the opening words were judged "not aboard", and mid-flight the first
    ; prompt said the aircraft had set down where it took off
    int handleAircraft = F4SE_HTTP.createDictionary()
    AddAircraftStateNow(handleAircraft)
    F4SE_HTTP.setNestedDictionary(handle, "mantella_light_aircraft", handleAircraft)
    ClearIngameEvent()
    sendHTTPRequest(handle, mConsts.HTTP_ROUTE_MAIN, mConsts.KEY_REQUESTTYPE_STARTCONVERSATION)
    MarkFullRequestSent()
    _firstContinueSent = false
    _moreLinesFollow = false
    return true
EndFunction

; (v188) a conversation the player opened by speaking: the same start, sent light
Function StartConversationLight(Actor[] actorsToStartConversationWith)
    _lightStart = true
    StartConversation(actorsToStartConversationWith)
    _lightStart = false
EndFunction

; (v188) one person for a light start: who they are, and the mark that the rest is to come
int Function BuildActorLight(Actor who)
    int handle = F4SE_HTTP.createDictionary()
    ActorStatic st = ActorStaticFor(who)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_BASEID, st.baseId)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_REFID, st.refId)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_NAME, st.actorName)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISPLAYER, who == playerRef)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_GENDER, st.sex)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_RACE, st.raceName)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_VOICETYPE, st.voiceName)
    F4SE_HTTP.setBool(handle, "mantella_actor_light", true)
    return handle
EndFunction

; (v188) the light start's people and place: identities, and this start's events alone
Function AddLightActorsAndContext(int handleToAddTo)
    int count = Participants.GetSize()
    int[] actorHandles = new int[count]
    int n = 0
    int i = 0
    while i < count
        Actor who = Participants.GetAt(i) as Actor
        if who
            actorHandles[n] = BuildActorLight(who)
            n += 1
        endif
        i += 1
    endwhile
    if n < count
        int[] kept = new int[n]
        int k = 0
        while k < n
            kept[k] = actorHandles[k]
            k += 1
        endwhile
        actorHandles = kept
    endif
    F4SE_HTTP.setNestedDictionariesArray(handleToAddTo, mConsts.KEY_ACTORS, actorHandles)
    int handleContext = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setBool(handleContext, "mantella_light_start", true)
    F4SE_HTTP.setStringArray(handleContext, mConsts.KEY_CONTEXT_INGAMEEVENTS, _ingameEvents)
    int handleAircraft = F4SE_HTTP.createDictionary()
    AddAircraftNow(handleAircraft)
    F4SE_HTTP.setNestedDictionary(handleContext, mConsts.KEY_CONTEXT_CUSTOMVALUES, handleAircraft)
    F4SE_HTTP.setNestedDictionary(handleToAddTo, mConsts.KEY_CONTEXT, handleContext)
    ClearIngameEvent()
    Debug.Trace("[Mantella][OpenMic] light start: " + n + " in it, the full picture follows")
EndFunction

Function AddCurrentActorsAndContext(int handleToAddTo)
    float t = ProfNow()
    ;Add Actors
    RefreshSettlementNow()
    int[] handlesNpcs = BuildNpcsInConversationArray()
    F4SE_HTTP.setNestedDictionariesArray(handleToAddTo, mConsts.KEY_ACTORS, handlesNpcs)
    t = ProfLog("build.actors (" + handlesNpcs.Length + ")", t)
    ;add context
    int handleContext = BuildContext()
    F4SE_HTTP.setNestedDictionary(handleToAddTo, mConsts.KEY_CONTEXT, handleContext)
    ProfLog("build.context", t)
EndFunction

; (v182, measuring) one probe timer, noting when it was set and for how long
Function ProbeTimerStart(float seconds)
    _probeAsked = seconds
    _probeSetAt = Utility.GetCurrentRealTime()
    StartTimer(seconds, _ProbeTimer)
EndFunction

; (v182, measuring) runs once per conversation: a 2 s timer, three plain 0.1 s waits, the cost of a clock read,
; a player lookup and a position read, then 0.1 s timers three times, a 0.25 s and a 0.5 s one; one line at the end
Function ProbeStep()
    float firedAt = Utility.GetCurrentRealTime()
    _probeOut += " timer " + ((_probeAsked * 1000.0) as int) + " ms fired after " + (((firedAt - _probeSetAt) * 1000.0) as int) + ";"
    _probeStep += 1
    if _probeStep == 1
        int i = 0
        while i < 3
            float waitFrom = Utility.GetCurrentRealTime()
            Utility.Wait(0.1)
            _probeOut += " wait 100 ms took " + (((Utility.GetCurrentRealTime() - waitFrom) * 1000.0) as int) + ";"
            i += 1
        endwhile
        float c0 = Utility.GetCurrentRealTime()
        float c1 = Utility.GetCurrentRealTime()
        Actor p = Game.GetPlayer()
        float c2 = Utility.GetCurrentRealTime()
        float x = p.GetPositionX()
        float c3 = Utility.GetCurrentRealTime()
        _probeOut += " clock read " + (((c1 - c0) * 1000.0) as int) + " ms, GetPlayer " + (((c2 - c1) * 1000.0) as int) + " ms, GetPositionX " + (((c3 - c2) * 1000.0) as int) + " ms;"
        CancelTimer(_ProbeTimer)
        _probeOut += " CancelTimer (none pending) " + (((Utility.GetCurrentRealTime() - c3) * 1000.0) as int) + " ms;"
        ProbeTimerStart(0.1)
    elseif _probeStep <= 3
        ProbeTimerStart(0.1)
    elseif _probeStep == 4
        ProbeTimerStart(0.25)
    elseif _probeStep == 5
        ProbeTimerStart(0.5)
    else
        Debug.Trace("[Mantella][T] probe:" + _probeOut)
    endif
EndFunction

; (v70) The start of a timed block: the clock read only while profiling.
float Function ProfNow()
    if !_profile
        return 0.0
    endif
    return Utility.GetCurrentRealTime()
EndFunction

; (v67) Logs "<label> <ms since 'since'>" when profiling; returns now, so a
; caller can chain: t = ProfLog("step", t)
float Function ProfLog(string label, float since)
    if !_profile
        return 0.0
    endif
    float now = Utility.GetCurrentRealTime()
    if _profile
        Debug.Trace("[Mantella][T] " + label + " " + (((now - since) * 1000.0) as int) + " ms")
    endif
    return now
EndFunction

int[] function BuildNpcsInConversationArray()
    ; Size the array and bound the loop with the SAME count. Re-reading
    ; GetSize() each pass meant that if the collection grew while this ran —
    ; the radiant dialogue timer adds actors on its own thread — the index ran
    ; past an array that had already been sized, throwing
    ; "Array index 2 is out of range (0-1)" and losing the whole conversation.
    int count = Participants.GetSize()
    int[] actorHandles = new int[count]
    int n = 0
    int i = 0
    While i < count
        float t = ProfNow()
        Actor who = Participants.GetAt(i) as Actor
        ; a reference can die between the purge and this build (a random-encounter NPC despawning):
        ; its entry is left out rather than sent as a nameless actor
        if who
            actorHandles[n] = buildActorSetting(who)
            n += 1
            if _profile
                ProfLog("build.actor " + who.GetDisplayName(), t)
            endif
        else
            Debug.Trace("[Mantella] participant " + i + " is gone - left out of this request")
        endif
        i += 1
    EndWhile
    if n == count
        return actorHandles
    endif
    int[] live = new int[n]
    i = 0
    While i < n
        live[i] = actorHandles[i]
        i += 1
    EndWhile
    return live
endFunction

; Drop entries whose reference has died - a participant whose Actor cast
; comes back None. Cell changes with a conversation open (into an interior
; and out, then aboard the vertibird) left one
; such entry: every poll then logged a burst of "Cannot call ... on a None
; object" from the context build, the server was told a nameless participant
; had left, and the end sequence left this quest half-closed - the player
; could not start a conversation with anyone for five minutes, until a
; second end cleared it. The list is rebuilt from the live entries, the way
; ClearParticipants resets it.
Function PurgeDeadParticipants()
    int count = Participants.GetSize()
    Actor[] live = new Actor[count]
    int n = 0
    bool dead = false
    int i = 0
    While i < count
        Actor tmpActor = Participants.GetAt(i) as Actor
        if tmpActor
            live[n] = tmpActor
            n += 1
        else
            dead = true
        endif
        i += 1
    EndWhile
    if !dead
        return
    endif
    Debug.Trace("[Mantella] dropping " + (count - n) + " dead participant reference(s)")
    _castGen += 1
    Participants.Revert()
    i = 0
    While i < n
        Participants.AddForm(live[i])
        i += 1
    EndWhile
    CauseReassignmentOfParticipantAlias()
EndFunction

Function AllSetLookAt(Actor speaker)                        ; make sure everybody in converstation is looking at speaker
    int i = 0
    While i < Participants.GetSize()
        Actor tmpActor = Participants.GetAt(i) as Actor 
        if speaker != tmpActor
            tmpActor.SetLookAt(speaker)
        EndIf
        i += 1
    EndWhile
EndFunction

Actor Function GetActorSpokenTo(Actor speaker)
    Actor spokenTo

    If IsPlayerInConversation()                           ; single and multi-NPCs. Either PC or NPC can talk first
        if speaker != playerRef
            spokenTo  = playerRef
        Else
            spokenTo = _lastNpcToSpeak
        EndIf
    Else                                                    ; Radiant conversation w/2 NPCs or new player convo w/ single NPC
        If speaker == Participants.GetAt(0)
            spokenTo = Participants.GetAt(1) as Actor
        Else
            spokenTo = Participants.GetAt(0) as Actor
        EndIf
    Endif

    return spokenTo
EndFunction


; The relay is spawned DISABLED and never loads 3D, so live queries on it
; (GetDisplayName, GetVoiceType, GetRace) return None after the first frame.
; One batch into a call, Python saw a nameless actor, failed to parse it and
; dropped the call's only NPC. The relay's data is KNOWN - send constants
; instead of interrogating a ghost.
int Function BuildRadioRelaySetting(Actor relay)
    int handle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_BASEID, (relay.GetActorBase() as Form).GetFormID())
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_REFID, (relay as Form).GetFormID())
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_NAME, "Mantella Radio")
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISPLAYER, false)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_GENDER, 0)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_RACE, "[Race <HumanRace (00013746)>]")
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_RELATIONSHIPRANK, 0)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_VOICETYPE, "[VoiceType <MantellaVoice00 (00000000)>]")
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_WORN, "")
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_INPOWERARMOR, false)
    F4SE_HTTP.setFloat(handle, mConsts.KEY_ACTOR_DISTANCE, 0.0)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISTEAMMATE, false)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISINCOMBAT, false)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISENEMY, false)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_FACTION, "")
    int customValuesHandle = F4SE_HTTP.createDictionary()
    F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_ACTOR_CUSTOMVALUES, customValuesHandle)
    return handle
EndFunction

int function buildActorSetting(Actor actorToBuild)
    if _isRadioCall && actorToBuild == _radioRelay
        return BuildRadioRelaySetting(actorToBuild)
    endif
    int handle = F4SE_HTTP.createDictionary()
    ; (v68) the fields that never change mid-conversation, read once
    ActorStatic st = ActorStaticFor(actorToBuild)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_BASEID, st.baseId)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_REFID, st.refId)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_NAME, st.actorName)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISPLAYER, actorToBuild == playerRef)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_GENDER, st.sex)
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_RACE, st.raceName)
    F4SE_HTTP.setInt(handle, mConsts.KEY_ACTOR_RELATIONSHIPRANK, actorToBuild.getrelationshiprank(playerRef))
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_VOICETYPE, st.voiceName)
    float t = ProfNow()
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_WORN, WornFor(actorToBuild))
    ProfLog("  actor.worn", t)
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_INPOWERARMOR, InPowerArmourFrame(actorToBuild))
    F4SE_HTTP.setFloat(handle, mConsts.KEY_ACTOR_DISTANCE, playerRef.GetDistance(actorToBuild))
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISTEAMMATE, actorToBuild.IsPlayerTeammate())
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_CANSPEAK, IsMantellaSpeaker(actorToBuild))
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISINCOMBAT, actorToBuild.IsInCombat())
    F4SE_HTTP.setBool(handle, mConsts.KEY_ACTOR_ISENEMY, actorToBuild.getcombattarget() == playerRef)
    ; Determine faction
    string actorFaction = ""
    if actorToBuild != playerRef
        if actorToBuild.IsinFaction(CompanionFaction) && actorToBuild.GetFactionRank(CompanionFaction) >= 0
            actorFaction = "companion"
        elseif actorToBuild.IsinFaction(SettlerFaction) && actorToBuild.IsinFaction(PlayerFaction)
            actorFaction = "settler"
        endif
    endif
    F4SE_HTTP.setString(handle, mConsts.KEY_ACTOR_FACTION, actorFaction)
    t = ProfNow()
    int customValuesHandle = BuildCustomActorValues(actorToBuild)
    ProfLog("  actor.custom", t)
    F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_ACTOR_CUSTOMVALUES, customValuesHandle)
    return handle
endFunction

; (v68) An actor's fixed fields, read on the first build of a conversation.
; Faction, distance, combat, worn items and relationship stay live: a
; companion recruited mid-conversation must show at once.
ActorStatic Function ActorStaticFor(Actor who)
    if !_actorStatic
        _actorStatic = new ActorStatic[0]
    endif
    int i = _actorStatic.FindStruct("who", who)
    if i >= 0
        return _actorStatic[i]
    endif
    ActorStatic st = new ActorStatic
    st.who = who
    st.baseId = (who.getactorbase() as form).getformid()
    st.refId = (who as form).getformid()
    ; In FO4VR, GetDisplayName() returns "Settler" for the player character
    if who == playerRef
        st.actorName = playerRef.GetActorBase().GetName()
    else
        st.actorName = who.GetDisplayName()
    endif
    st.sex = who.getleveledactorbase().getsex()
    st.raceName = who.getrace() as String
    VoiceType voice = who.GetVoiceType()
    if StaysSilent(who)
        ; (v76) the server picks the speaking voice from this name: send the voice they
        ; were born with, not the silent one laid over it
        who.SetOverrideVoiceType(none)
        voice = who.GetVoiceType()
        who.SetOverrideVoiceType(_noTalkingVoice)
    endif
    st.voiceName = voice as String
    if _actorStatic.Length < 64
        _actorStatic.Add(st)
    endif
    return st
EndFunction

; (v106) Actor.IsInPowerArmor() is not a native: Actor.psc returns HasPerk(PowerArmorPerk 0x1F8A9).
; The perk is applied by MGEF PowerArmorPerkEffect, carried by the power armour race's one ability
; (PowerArmorPerkSpell 0x390C0) and by the frames' enchantment. After a frame exit that effect can
; stay on the actor (for an hour or more, even out of any armour): every mod that asks
; the game then treats them as armoured. The effect does nothing else (its script only handles
; landing impacts), so the cure is to take the perk off. One HasPerk per companion per poll.
Actor[] _paRepaired
Function RepairPowerArmourPerk(Actor who)
    Perk paPerk = Game.GetForm(0x0001F8A9) as Perk
    if !paPerk || !who.HasPerk(paPerk)
        return
    endif
    if InPowerArmourFrame(who)
        return
    endif
    Race paRace = Game.GetForm(0x0001D31E) as Race
    if paRace && who.GetRace() == paRace
        return
    endif
    ; (v108) not every poll; (v111) up to three removals per actor per conversation, since one
    ; RemovePerk can leave HasPerk true - the perk may be in the list more than once
    if !_paRepaired
        _paRepaired = new Actor[0]
    endif
    int tries = 0
    int k = 0
    while k < _paRepaired.Length
        if _paRepaired[k] == who
            tries += 1
        endif
        k += 1
    endwhile
    if tries >= 1
        return          ; once a conversation: three tries never removed it, and each held the request half a second
    endif
    _paRepaired.Add(who)
    Spell ability = Game.GetForm(0x000390C0) as Spell
    MagicEffect fx = Game.GetForm(0x000390C1) as MagicEffect
    String name = who.GetDisplayName()
    Debug.Trace("[Mantella][PA] " + name + " has the power armour perk with no frame on: effect active " + who.HasMagicEffect(fx) + ", holds the ability " + who.HasSpell(ability) + ", race " + who.GetRace().GetName())
    bool removedSpell = who.RemoveSpell(ability)
    bool dispelled = who.DispelSpell(ability)
    who.RemovePerk(paPerk)
    Debug.Trace("[Mantella][PA] " + name + " try " + (tries + 1) + ": RemoveSpell " + removedSpell + ", DispelSpell " + dispelled + ", RemovePerk done; now perk " + who.HasPerk(paPerk) + ", effect " + who.HasMagicEffect(fx))
EndFunction

int Function BuildCustomActorValues(Actor actorToBuildCustomValuesFor)
    int handleCustomActorValues = F4SE_HTTP.createDictionary()
    ; (v106) a sitter who got up, a drinker or sleeper stood up by something: told once, released
    WatchUses(actorToBuildCustomValuesFor)
    F4SE_HTTP.setFloat(handleCustomActorValues, mConsts.KEY_ACTOR_CUSTOMVALUES_POSX, actorToBuildCustomValuesFor.getpositionX())
    F4SE_HTTP.setFloat(handleCustomActorValues, mConsts.KEY_ACTOR_CUSTOMVALUES_POSY, actorToBuildCustomValuesFor.getpositionY())
    ; Companions only: what they carry, so "got any stimpaks?" is answered
    ; from the pack and not guessed. The teammate flag covers
    ; any follower mod; HasBeenCompanionFaction (0xA1B85) covers a companion
    ; who is not following right now, so one at home can still be asked
    ; about their pack or to change clothes.
    ; Rescanned at most once a minute per actor - see CachedInventory.
    ; (v179) a trader whose stock lockers a trade has shown: what they have for sale
    if actorToBuildCustomValuesFor != playerRef
        string stock = TraderStock(actorToBuildCustomValuesFor)
        if stock != ""
            F4SE_HTTP.setString(handleCustomActorValues, mConsts.KEY_ACTOR_STOCK, stock)
        endif
    endif
    if actorToBuildCustomValuesFor != playerRef && IsCompanionCharacter(actorToBuildCustomValuesFor)
        float ti = ProfNow()
        F4SE_HTTP.setString(handleCustomActorValues, mConsts.KEY_ACTOR_INVENTORY, CachedInventory(actorToBuildCustomValuesFor))
        ti = ProfLog("    custom.inventory", ti)
        ; (v106) a power armour perk with no frame on: the stuck effect every IsInPowerArmor() reader sees
        RepairPowerArmourPerk(actorToBuildCustomValuesFor)
        ; (v77) under a roof or out in the open: what is fit to wear depends on it
        F4SE_HTTP.setInt(handleCustomActorValues, "mantella_actor_under_cover", UnderCover(actorToBuildCustomValuesFor))
        ProfLog("    custom.under cover", ti)
        ; (v104) a free power armour frame within reach: the prompt offers [enter power armour] only then
        float tf = ProfNow()
        F4SE_HTTP.setInt(handleCustomActorValues, "mantella_actor_frame_near", FrameNear(actorToBuildCustomValuesFor))
        ProfLog("    custom.frame near", tf)
        ; posture as the game sees it (3 = seated): stated in the prompt, so nobody claims to be sitting after
        ; standing up and told the player they were confused
        F4SE_HTTP.setInt(handleCustomActorValues, "mantella_actor_sitting", actorToBuildCustomValuesFor.GetSitState())
        ; (v105) how much they have had, in units by the bottle, and whether they are out cold
        F4SE_HTTP.setFloat(handleCustomActorValues, "mantella_actor_drinks", DrunkUnits(actorToBuildCustomValuesFor))
        F4SE_HTTP.setBool(handleCustomActorValues, "mantella_actor_passed_out", IsOutCold(actorToBuildCustomValuesFor))
    endif
    ; (v120) in the vertibird right now: the pilot whenever the aircraft is up, anyone else by their seat
    bool aboardNow = IsActorAboardVertibird(actorToBuildCustomValuesFor)
    if !aboardNow && actorToBuildCustomValuesFor.GetDisplayName() == "My Pilot"
        aboardNow = IsVertibirdAirborne()
    endif
    F4SE_HTTP.setBool(handleCustomActorValues, "mantella_actor_aboard", aboardNow)
    ; Companion affinity (0-1100+, only for active companions)
    if actorToBuildCustomValuesFor.IsinFaction(CompanionFaction) && actorToBuildCustomValuesFor.GetFactionRank(CompanionFaction) >= 0
        ActorValue CA_Affinity = Game.GetForm(0x0002825D) as ActorValue
        if CA_Affinity
            float affinity = actorToBuildCustomValuesFor.GetValue(CA_Affinity)
            F4SE_HTTP.setFloat(handleCustomActorValues, "mantella_actor_affinity", affinity)
        endif
    endif
    ; Detect settler job assignment
    WorkshopNPCScript npcWS = actorToBuildCustomValuesFor as WorkshopNPCScript
    if npcWS
        ; (v174) The job is kept on the repository until a workshop event changes who works where
        ; (MantellaRepository.WatchWorkshopEvents). Their posts and bed are read each time from what their workshop
        ; says they own (one call), and how far they stand from them measured: the game hands out beds with no
        ; event, a farmer has several crops, and settlers walk about.
        int jobGen = repository.jobCacheGen
        string cachedJob = repository.JobFor(actorToBuildCustomValuesFor)
        bool jobKnown = cachedJob != "?"
        float tj = ProfNow()
        string job = ""
        string postData = ""
        if jobKnown
            job = cachedJob
        endif
        WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
        if jobKnown
            ; from the cache
        elseif npcWS.bIsGuard
            job = "guard"
        elseif npcWS.bIsScavenger
            job = "scavenger"
        elseif npcWS.bIsWorker && wsParent
            ; Check vendor factions (set by SetVendorData when NPC is assigned to a shop)
            int vIdx = 0
            while vIdx < wsParent.WorkshopVendorTypes.Length && job == ""
                if wsParent.WorkshopVendorTypes[vIdx].VendorFaction
                    if actorToBuildCustomValuesFor.IsInFaction(wsParent.WorkshopVendorTypes[vIdx].VendorFaction)
                        if vIdx == 0
                            job = "shopkeeper (general store)"
                        elseif vIdx == 1
                            job = "shopkeeper (armor store)"
                        elseif vIdx == 2
                            job = "shopkeeper (weapons store)"
                        elseif vIdx == 3
                            job = "bartender"
                        elseif vIdx == 4
                            job = "doctor (clinic)"
                        elseif vIdx == 5
                            job = "shopkeeper (clothing store)"
                        elseif vIdx == 6
                            job = "chemist"
                        else
                            job = "shopkeeper"
                        endif
                    endif
                endif
                vIdx += 1
            endwhile
            ; If not a vendor, check resource type
            if job == ""
                if npcWS.assignedMultiResource
                    if npcWS.assignedMultiResource == wsParent.WorkshopRatings[0].resourceValue
                        job = "farmer"
                    elseif npcWS.assignedMultiResource == wsParent.WorkshopRatings[3].resourceValue
                        job = "guard"
                    else
                        job = "worker"
                    endif
                else
                    job = "worker"
                endif
            endif
        endif
        ; Whether they are standing at the job, not just assigned to it. A settler
        ; who walks away from their station is still in the same settlement, so the
        ; location is unchanged and they carry on as though still at work - the
        ; bartender kept serving from the far side of the site.
        ; Where they actually are, not just what they are assigned to.
        ;
        ; There is no actor -> object lookup in the workshop system: the link runs the
        ; other way, object.GetAssignedActor() for a station and bed.GetActorRefOwner()
        ; for a bed. Rather than walk every object in the settlement, ask the question
        ; that actually matters - is there, within a few metres of them, something
        ; assigned to them - which is cheap because the radius is small.
        ; FindAllReferencesWithKeyword is the expensive call here and it runs per
        ; actor, every request. Only settlers who actually hold a post can be at
        ; one, so a settlement full of unassigned residents costs nothing.
        ; (v188) A bed is theirs with or without a job: a companion who is not following lives at a settlement like
        ; any settler, and so does a settler with nothing to do. Neither was ever told they were at home - the bed
        ; was looked up only for those who hold a post.
        ; (v189) One following the player too, when they stand by it: asked "is this your house?" in her own
        ; house, a companion recruited a moment before said she had none. Across the map nothing is said of it.
        bool hasPost = npcWS.bIsWorker || npcWS.bIsGuard || npcWS.bIsScavenger
        bool livesHere = !hasPost && npcWS.GetWorkshopID() >= 0
        bool followsPlayer = actorToBuildCustomValuesFor.IsPlayerTeammate()
        if wsParent && (hasPost || livesHere)
            ObjectReference usedFurniture = actorToBuildCustomValuesFor.GetFurnitureReference()
            ObjectReference nearestWork = None
            float nearestWorkDist = 99999.0
            ObjectReference nearestBed = None
            float nearestBedDist = 99999.0

            ; (v174) what their workshop says they own - their posts and their bed, wherever they are - as the
            ; game's own workshop code reads it; the settlement is theirs, not wherever they happen to stand
            WorkshopScript wsRef = None
            int wsID = npcWS.GetWorkshopID()
            if wsID >= 0
                wsRef = wsParent.GetWorkshop(wsID)
            endif
            ObjectReference[] owned = None
            if wsRef
                owned = wsRef.GetWorkshopOwnedObjects(actorToBuildCustomValuesFor)
            endif
            ObjectReference[] nearby = None
            if owned
                int oi = 0
                while oi < owned.Length
                    WorkshopObjectScript ow = owned[oi] as WorkshopObjectScript
                    if ow
                        float od = actorToBuildCustomValuesFor.GetDistance(owned[oi])
                        if ow.IsBed()
                            if od < nearestBedDist
                                nearestBedDist = od
                                nearestBed = owned[oi]
                            endif
                        elseif od < nearestWorkDist
                            nearestWorkDist = od
                            nearestWork = owned[oi]
                        endif
                    endif
                    oi += 1
                endwhile
                ; at a post means within ~8 m of one, as before
                if nearestWorkDist > 640.0
                    nearestWork = None
                endif
            elseif hasPost
                ; no workshop to ask: the scan around them, as before
                ; ~8 m, wide enough to count as "near it" before we call them away from it.
                nearby = actorToBuildCustomValuesFor.FindAllReferencesWithKeyword(wsParent.WorkshopWorkObject, 640.0)
            endif
            if nearby
                int ni = 0
                while ni < nearby.Length
                    WorkshopObjectScript wo = nearby[ni] as WorkshopObjectScript
                    if wo && wo.GetAssignedActor() == npcWS
                        float dd = actorToBuildCustomValuesFor.GetDistance(nearby[ni])
                        if wo.IsBed()
                            if dd < nearestBedDist
                                nearestBedDist = dd
                                nearestBed = nearby[ni]
                            endif
                        elseif dd < nearestWorkDist
                            nearestWorkDist = dd
                            nearestWork = nearby[ni]
                        endif
                    endif
                    ni += 1
                endwhile
            endif

            if nearestWork
                Form workBase = nearestWork.GetBaseObject()
                if workBase && workBase.GetName() != ""
                    postData = "post:" + SanitiseForWire(workBase.GetName())
                endif
                postData += "|post_dist:" + (nearestWorkDist as int) as String
                ; Occupying the station is not the same as standing beside it - a
                ; shopkeeper in the shop furniture is serving, one a few steps away
                ; is merely near it.
                if usedFurniture && usedFurniture == nearestWork
                    postData += "|using:1"
                else
                    postData += "|using:0"
                endif
            endif

            ; Their OWN bed if AssignedBedFor resolves it, whatever the
            ; distance; the nearby scan only as a fallback. What this adds
            ; over the old nearest-only code is the FAR case: a settler
            ; whose own bed is across the settlement used to be told
            ; nothing, because the proximity scan never saw it. The nearby
            ; scan itself already gated on GetAssignedActor, so both paths
            ; only ever report a bed that is genuinely theirs - which is why
            ; the fallback is owned too.
            ; (v174) from the workshop's list the nearest bed of theirs is their own, wherever it is
            ObjectReference ownBed = None
            if owned
                ownBed = nearestBed
            else
                ownBed = AssignedBedFor(actorToBuildCustomValuesFor)
            endif
            ObjectReference bedToReport = ownBed
            float bedDistToReport = 0.0
            if ownBed
                bedDistToReport = actorToBuildCustomValuesFor.GetDistance(ownBed)
            else
                bedToReport = nearestBed
                bedDistToReport = nearestBedDist
            endif
            Debug.Trace("[Mantella][Home] " + actorToBuildCustomValuesFor.GetDisplayName() + ": workshop " + npcWS.GetWorkshopID() + ", post " + hasPost + ", follows " + followsPlayer + ", bed " + bedToReport + " at " + (bedDistToReport as int))
            if bedToReport && followsPlayer && bedDistToReport > FOLLOWER_HOME_UNITS
                bedToReport = None
            endif
            if bedToReport
                Form bedBase = bedToReport.GetBaseObject()
                if bedBase && bedBase.GetName() != ""
                    if postData != ""
                        postData += "|"
                    endif
                    postData += "home:" + SanitiseForWire(bedBase.GetName())
                endif
                postData += "|home_dist:" + (bedDistToReport as int) as String
                ; Both sources are assignment-gated, so any bed reported
                ; here is theirs.
                postData += "|home_owned:1"
            endif

            ; Nothing of theirs within the scan radius is itself the answer: they are
            ; away from both. Without this the section simply vanishes, which reads as
            ; "no change" rather than "they have walked off".
            if postData == "" && hasPost
                postData = "post_dist:9999|home_dist:9999"
            endif

            if postData != ""
                F4SE_HTTP.setString(handleCustomActorValues, mConsts.KEY_ACTOR_POST, postData)
            endif
        endif
        if job != ""
            F4SE_HTTP.setString(handleCustomActorValues, "mantella_actor_job", job)
        endif
        if jobKnown
            ProfLog("    custom.settlement post+home (job kept)", tj)
        else
            repository.JobStore(actorToBuildCustomValuesFor, job, jobGen)
            ProfLog("    custom.settlement job + post+home (job read)", tj)
        endif
        Debug.Trace("[Mantella] NPC job: " + actorToBuildCustomValuesFor.GetDisplayName() + " | isWorker=" + npcWS.bIsWorker + " isGuard=" + npcWS.bIsGuard + " isScavenger=" + npcWS.bIsScavenger + " job=" + job)
    endif
    return handleCustomActorValues
EndFunction

; Where the player is, as BuildContext names it: a player settlement by its own name, else the map's.
String Function PlaceNameNow()
    Location here = playerRef.GetCurrentLocation()
    WorkshopScript ws = PlayerSettlementWorkshop(here)
    if ws && ws.myLocation && ws.myLocation.GetName() != ""
        return ws.myLocation.GetName()
    endif
    if here
        return here.GetName()
    endif
    return "Boston area"
EndFunction

int function BuildContext()
    float t = ProfNow()
    int handle = F4SE_HTTP.createDictionary()
     String currLoc = ""
    Location currentLocation = playerRef.GetCurrentLocation()
    if currentLocation
        currLoc = currentLocation.getName()
    Else
        currLoc = "Boston area"
    endIf
    F4SE_HTTP.setString(handle, mConsts.KEY_CONTEXT_LOCATION, currLoc)
    F4SE_HTTP.setInt(handle, mConsts.KEY_CONTEXT_TIME, GetCurrentHourOfDay())
    F4SE_HTTP.setFloat(handle, mConsts.KEY_CONTEXT_GAMEDAYS, Utility.GetCurrentGameTime())
    F4SE_HTTP.setStringArray(handle, mConsts.KEY_CONTEXT_INGAMEEVENTS, _ingameEvents)
    ; Weather: send classification + form name for rad storm detection
    Weather currentWeather = Weather.GetCurrentWeather()
    if currentWeather
        int weatherHandle = F4SE_HTTP.createDictionary()
        F4SE_HTTP.setInt(weatherHandle, "mantella_weather_classification", currentWeather.GetClassification())
        F4SE_HTTP.setString(weatherHandle, "mantella_weather_name", currentWeather.GetName())
        F4SE_HTTP.setNestedDictionary(handle, "mantella_weather", weatherHandle)
    endif
    t = ProfLog("  ctx.location+time+weather", t)
    int customValuesHandle = BuildCustomContextValues()
    t = ProfLog("  ctx.custom values", t)
    ; (v77) A player settlement = inside an owned workshop's build area,
    ; whatever the map calls the spot (see PlayerSettlementWorkshop).
    WorkshopScript settlementWs = PlayerSettlementWorkshop(currentLocation)
    bool isSettlement = settlementWs != None
    Location settlementLoc = currentLocation
    if isSettlement && settlementWs.myLocation
        settlementLoc = settlementWs.myLocation
        String settlementName = settlementLoc.GetName()
        if settlementName != ""
            F4SE_HTTP.setString(customValuesHandle, "mantella_settlement_name", settlementName)
            F4SE_HTTP.setString(handle, mConsts.KEY_CONTEXT_LOCATION, settlementName)
        endif
    endif
    _inSettlementNow = isSettlement
    F4SE_HTTP.setBool(customValuesHandle, mConsts.KEY_CONTEXT_CUSTOMVALUES_IS_PLAYER_SETTLEMENT, isSettlement)
    ; (v77) this script takes clothing orders addressed to an actor
    F4SE_HTTP.setBool(customValuesHandle, "mantella_outfit_orders_ok", true)
    F4SE_HTTP.setBool(customValuesHandle, "mantella_item_orders_ok", true)    ; (v97) ApplyOutfitOrders takes use/give
    F4SE_HTTP.setBool(customValuesHandle, "mantella_follow_ok", FollowQuest() != None)    ; (v105) MantellaFollow.esp installed
    t = ProfLog("  ctx.is settlement", t)
    ; If at a player settlement, collect workshop resource data
    if isSettlement
        BuildSettlementData(customValuesHandle, settlementLoc)
        t = ProfLog("  ctx.settlement data", t)
    endif
    F4SE_HTTP.setNestedDictionary(handle, mConsts.KEY_CONTEXT_CUSTOMVALUES, customValuesHandle)
    return handle
endFunction

; True while any full-screen UI is up. A vision screenshot taken now captures the
; interface rather than the world, and the vision model describes the menu as if
; it were the scene - the player asked their companion to look at something and
; got a description of their own Pip-Boy.
;
; UI.IsMenuOpen returns false for a name the game does not know, so listing a
; menu that some load orders lack is harmless.
; FPV's flight flag, bound once. playerRef.IsFlying() reports the PLAYER's own
; flying state, which stays false for the whole flight because the vertibird is
; what flies and the player is seated furniture inside it. Measured false 3218
; times out of 3218 in the log before this changed.
GlobalVariable _fpvFlyingStatus = None
bool _fpvFlyingStatusChecked = false

bool Function IsPlayerFlying()
    if !_fpvFlyingStatusChecked
        _fpvFlyingStatusChecked = true
        _fpvFlyingStatus = Game.GetFormFromFile(0x000008E8, "FPVertibird.esp") as GlobalVariable
        if _fpvFlyingStatus
            Debug.Trace("[Mantella][Flight] bound FPVFlyingStatus")
        else
            Debug.Trace("[Mantella][Flight] FPVertibird.esp absent - using IsFlying()")
        endif
    endif
    ; (v79) The bird's own answer first, as in IsVertibirdAirborne: the menu's
    ; FPVFlyingStatus below stays "flying" after landing, and sitting on any
    ; chair then counted as flying. Loaded bird: it is
    ; flying (GetFlyingState 1-4) and the player rides it - IsBeingRiddenBy is
    ; true for the co-pilot in flight - or sits.
    Actor ownBird = GetPersonalVertibird() as Actor
    if ownBird && ownBird.Is3DLoaded()
        int birdState = ownBird.GetFlyingState()
        ; (v80) aboard = riding it or sitting IN it: "sitting anywhere" counted a bench
        ; while the bird orbited or came to pick the player up
        return birdState >= 1 && birdState <= 4 && (ownBird.IsBeingRiddenBy(playerRef) || IsActorAboardVertibird(playerRef))
    endif
    if _fpvFlyingStatus
        ; Float global, 0 on the ground. The non-zero values are FPV's own
        ; status codes - but the global is about the VERTIBIRD, which flies
        ; WITHOUT the player on follow/orbit/travel. The player is only
        ; flying if also seated (FPV seats are furniture, so any sit state
        ; while the bird is up means aboard).
        return _fpvFlyingStatus.GetValue() > 0 && IsActorAboardVertibird(playerRef)
    endif
    return playerRef.IsFlying()
endFunction

; The personal vertibird's reference, via FPV's linked-ref keywords. Which
; link FPV actually sets is not documented, so the likely ones are tried in
; turn and the trace names the winner - cull the wrong guesses once one
; in-game test has shown which fires.
; The aircraft of a pilot in this conversation, via FPV's crew link. FPV
; supports several aircraft and pilots; whoever is linked to one is a pilot.
ObjectReference Function BirdOfPilotInConversation()
    ObjectReference bird = none
    int i = 0
    While !bird && i < Participants.GetSize()
        Actor tmpActor = Participants.GetAt(i) as Actor
        if tmpActor && tmpActor != playerRef
            bird = BirdPilotedBy(tmpActor)
            if bird
                Debug.Trace("[Mantella][VB] bird via its pilot " + tmpActor.GetDisplayName())
            endif
        endif
        i += 1
    EndWhile
    return bird
EndFunction

; (v68) One lookup per request: four checks each asked for the bird, and each
; lookup is several game calls. Kept a second.
ObjectReference Function GetPersonalVertibird()
    if CacheFresh(_vbMemoAt, VB_MEMO_SECONDS)
        return _vbMemo
    endif
    _vbMemo = FindPersonalVertibird()
    _vbMemoAt = Utility.GetCurrentRealTime()
    return _vbMemo
EndFunction

ObjectReference Function FindPersonalVertibird()
    ; The aircraft carrying the player first - that is the one they are in. Otherwise, talking to a pilot: HER
    ; aircraft, not the one the player last rode - there can be several. Asked of the aircraft, not of a note kept
    ; here (wiped at every conversation start).
    ObjectReference pilotBird = BirdOfPilotInConversation()
    Actor pilotBirdActor = pilotBird as Actor
    if pilotBirdActor && pilotBirdActor.IsBeingRiddenBy(playerRef)
        return pilotBird
    endif
    ObjectReference linked = none
    Keyword k = Game.GetFormFromFile(0x84F, "FPVertibird.esp") as Keyword ; FPVCurrent
    if k
        linked = playerRef.GetLinkedRef(k)
        if linked
            Debug.Trace("[Mantella][VB] bird via FPVCurrent")
        endif
    endif
    if !linked
        k = Game.GetFormFromFile(0x82D, "FPVertibird.esp") as Keyword ; FPVRecallLink
        if k
            linked = playerRef.GetLinkedRef(k)
        endif
    endif
    Actor linkedActor = linked as Actor
    if linkedActor && linkedActor.IsBeingRiddenBy(playerRef)
        return linked
    endif
    if pilotBird
        return pilotBird
    endif
    return linked
EndFunction

bool Function IsVertibirdAirborne()
    if !_fpvFlyingStatusChecked
        IsPlayerFlying()
    endif
    ; (v79) The bird's own answer FIRST. FPVFlyingStatus (below) is written
    ; by FPV's onboard menu and is NOT reset on landing: after a menu flight
    ; it still said "flying" with the player on foot for
    ; minutes, and every settler 20 m away came through the in-ear radio.
    ; GetFlyingState: 0 grounded/docked, 1 taking
    ; off, 2 cruising, 3 hovering, 4 landing - reliable in flight and on the
    ; ground.
    ObjectReference bird = GetPersonalVertibird()
    Actor birdActor = bird as Actor
    if birdActor
        int flying = birdActor.GetFlyingState()
        if flying >= 1 && flying <= 4
            return true
        endif
        ; loaded and grounded: that is the answer - a stale menu value must
        ; not overrule it. Unloaded, the engine's state may not be kept up;
        ; the aircraft's own operation below still reads (AVs persist).
        if birdActor.Is3DLoaded()
            return false
        endif
    endif
    ; No bird found: the menu's manual flying state, as before. FPVFlyingStatus
    ; is the MANUAL flying state only (FPV's own doc string).
    if !bird && _fpvFlyingStatus && _fpvFlyingStatus.GetValue() > 0
        return true
    endif
    ; Unloaded: the aircraft's own operation (AircraftOperation). (v199) It was read from FPV_FlightCmd, which FPV
    ; declares "future replacement" and never writes - 0.0 for whole flights, so an unloaded aircraft was never up.
    if bird
        int op = AircraftOperation(bird)
        Debug.Trace("[Mantella][VB] unloaded aircraft, operation " + op)
        return op != 0 && op != 7 && op != -999
    endif
    return false
endFunction

; FPV keeps the aircraft's current operation in its VertibirdLand actor value (its own doc: 1 go to the destination
; linked via FPVRecallTo, 4 orbit, 5 land, 6 go and land nearby, 7 docked, 8 fly to dock, below 0 go and hover;
; 0 none). Read through the script's own property, so no form id is guessed. -999 when it cannot be read.
int Function AircraftOperation(ObjectReference bird)
    if !bird
        return -999
    endif
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        return -999
    endif
    ActorValue opValue = fpv.GetPropertyValue("VertibirdLand") as ActorValue
    if !opValue
        return -999
    endif
    return bird.GetValue(opValue) as int
EndFunction

; Is the PLAYER actually aboard the vertibird?
;
; Neither existing signal answers this. FPVFlyingStatus is MANUAL flight only
; (FPV's own doc string), so it is false whenever the pilot is flying. And
; IsVertibirdAirborne() reads FPV_FlightCmd off the bird, which in 929 traces
; was 0.000000 EVERY time - while the player was demonstrably
; in the air - because GetLinkedRef(FPVCurrent) never resolves and the
; FPVRecallLink fallback is not the flying aircraft.
;
; FPV writes the seat onto the ACTOR instead, which is the thing we actually
; want to know. Two signals, because the seat numbering is ambiguous from the
; outside: FPV_CopilotHat documents "SeatedPassenger (0) ... Gunner2 (7)"
; while the vertibird script describes 1-8, so a bare "== 0 means not
; aboard" test could miss the ordinary passenger seat. The FPV_Passenger
; keyword is unambiguous when present; the seat value covers the rest.
;
; Both are traced so one flight settles the numbering for good.
; Where a settler sleeps, and how far they are standing from it.
;
; Describing a settlement to an NPC is unbounded; two facts are not. Asked
; about the top bunk he was lying on, a settler denied sleeping in a bunk at
; all - nothing had ever told him where his bed was.
;
; The assignment is the game's own. WorkshopParentScript.ActorOwnsBed walks
; GetBeds() and matches on GetAssignedActor() or faction ownership, which is
; what makes a bed THEIRS rather than a guess from proximity. There is no
; "give me this actor's bed" call, so the same walk is done here and the
; matching bed returned.
ObjectReference Function AssignedBedFor(Actor who)
    if !who
        return none
    endif
    WorkshopNPCScript npcScript = who as WorkshopNPCScript
    if !npcScript
        return none
    endif
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent
        return none
    endif
    Location loc = who.GetCurrentLocation()
    if !loc
        return none
    endif
    WorkshopScript wsRef = wsParent.GetWorkshopFromLocation(loc)
    if !wsRef
        return none
    endif
    ObjectReference[] beds = wsParent.GetBeds(wsRef)
    if !beds
        return none
    endif
    int i = 0
    while i < beds.Length
        WorkshopObjectScript theBed = beds[i] as WorkshopObjectScript
        if theBed
            if theBed.IsActorAssigned() && theBed.GetAssignedActor() == npcScript
                return beds[i]
            endif
        endif
        i += 1
    endWhile
    return none
EndFunction



; A workshop's own name, for naming the far end of a supply route.
; WorkshopParentScript.Workshops is indexed by workshop ID, and each entry
; carries the location whose name the player actually knows.
String Function WorkshopNameForID(int wsID)
    if wsID < 0
        return ""
    endif
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent || !wsParent.Workshops
        return ""
    endif
    if wsID >= wsParent.Workshops.Length
        return ""
    endif
    WorkshopScript far = wsParent.Workshops[wsID]
    if !far
        return ""
    endif
    Location farLoc = far.myLocation
    if !farLoc
        return ""
    endif
    return farLoc.GetName()
EndFunction

; Measured in game over a full round trip, 383 samples:
;
;   seat=2  aboard (right door, copilot seat)
;   seat=0  after climbing out
;
; Two things settled by that. The value RESETS on disembark, so this cannot
; latch on and silently disable culling for the rest of a save. And FPV
; stores 0 = not set, 1 = SeatedPassenger, 2 = CoPilot, 3 = Pilot - the
; 1-based scheme from FPVertibirdscript, not the 0-7 seat IDs listed in
; FPV_CopilotHat - so "> 0" is the correct test for "aboard".
;
; The FPV_Passenger keyword read false on every one of those samples; it is
; applied to NPCs, never to the player, so it is not consulted.

bool Function IsActorAboardVertibird(Actor who)
    ; Ground truth from FPV's decompiled source, replacing two
    ; wrong assumptions:
    ;  - FPV_Seat (0x97B) is NOT occupancy. It is the seat PREFERENCE set by a
    ;    worn item (CoPilot's Hat / seat rings, keyword isFPVSeatRing) and
    ;    stays non-zero for as long as the item is worn, on foot or aboard.
    ;    A player wearing the CoPilot's Hat on the ground meant every
    ;    NPC present was told they were flying.
    ;  - FPVFlyingStatus (0x8E8) is only written inside FPV_OnboardMenu: it is
    ;    the flight MODE chosen in the menu, not a live airborne state.
    ; What FPV actually does: seats are furniture; the player is aboard while
    ; sitting in the vertibird itself, and FPV stamps the keyword
    ; isFPVertibird (0x9A1) on the aircraft. So: sitting, and the furniture
    ; in use is an FPV vertibird. GetFurnitureReference is declared in
    ; Fallout 4 VR's own Actor.psc.
    if !who
        return false
    endif
    if who.GetSitState() == 0
        return false
    endif
    ObjectReference furn = who.GetFurnitureReference()
    if !furn
        ; Fallout 4 VR: the player's furniture reference is None while seated
        ; in FPV's aircraft (on a whole traced flight, aboard
        ; false throughout, ground combat reached the model). The aircraft is asked instead.
        if who == playerRef
            return PlayerRidesAircraft()
        endif
        ; Seated NPC passengers have no furniture reference in Fallout 4 VR, and neither do NPCs on
        ; chairs, ground markers or power armour frames. So near the aircraft counts only while it is in
        ; the air or the player sits in it: on the ground, someone on a chair beside it is not aboard.
        ObjectReference bird = ConversationAircraft()
        Actor birdActor = bird as Actor
        bool playerRides = PlayerRidesAircraft()
        bool birdInUse = playerRides || (birdActor && birdActor.GetFlyingState() != 0)
        if bird && birdInUse && who.GetDistance(bird) < 800.0
            Debug.Trace("[Mantella][VB] aboard? " + who.GetDisplayName() + " seated by the aircraft, no furniture ref: aboard")
            return true
        endif
        if playerRides && who.GetDistance(playerRef) < 800.0
            Debug.Trace("[Mantella][VB] aboard? " + who.GetDisplayName() + " seated by the player in the aircraft: aboard")
            return true
        endif
        Debug.Trace("[Mantella][VB] aboard? sitting but no furniture ref")
        return false
    endif
    bool isBird = false
    Keyword kBird = Game.GetFormFromFile(0x9A1, "FPVertibird.esp") as Keyword   ; isFPVertibird
    if kBird && furn.HasKeyword(kBird)
        isBird = true
    else
        ; belt and braces: the furniture is an actor of the vertibird race
        Actor furnActor = furn as Actor
        if furnActor && furnActor.GetRace() == (Game.GetForm(0x000D77E3) as Race)   ; VertibirdRace
            isBird = true
        endif
    endif
    Debug.Trace("[Mantella][VB] aboard? sitting in " + furn.GetDisplayName() + " bird=" + isBird)
    return isBird
EndFunction

bool Function IsPlayerAboardVertibird()
    return PlayerRidesAircraft()
EndFunction

; (v199) The player is aboard: the aircraft carries them - IsBeingRiddenBy, the test FPV itself uses for its player
; in flight and on the pad. Nothing else counts: "seated near a flying aircraft" took a player on a bench under a
; hovering one for a passenger. (The server holds aboard through a worldspace jump while the aircraft is up.)
bool Function PlayerRidesAircraft()
    Actor birdActor = GetPersonalVertibird() as Actor
    return birdActor && birdActor.IsBeingRiddenBy(playerRef)
EndFunction

; (v199) Who the aircraft carries, by their names in the game, "|"-joined: asked of the aircraft with every request
; (each person's own flag came only with a full rebuild, and a pilot flying it was told nobody here was aboard).
String Function RidersNow()
    Actor birdActor = GetPersonalVertibird() as Actor
    if !birdActor
        return ""
    endif
    String carried = ""
    int i = 0
    While i < Participants.GetSize()
        Actor someone = Participants.GetAt(i) as Actor
        if someone && someone != playerRef && birdActor.IsBeingRiddenBy(someone)
            if carried != ""
                carried += "|"
            endif
            carried += someone.GetDisplayName()
        endif
        i += 1
    EndWhile
    return carried
EndFunction

; Where FPV is flying the aircraft to. FPV's own doc: "Go to Destination
; linked via FPVRecallTo" - the aircraft's linked reference under that
; keyword (0x830) is the destination marker (a vertipad or an xmarker), and
; the marker's location has the name the passengers would use. "" when there
; is no aircraft, no link, or the marker sits in an unnamed location. Without
; this the flight line used the ground underneath as the "destination" and
; changed with every place crossed.
String Function GetVertibirdDestinationName()
    ObjectReference bird = GetPersonalVertibird()
    if !bird
        return ""
    endif
    Keyword kTo = Game.GetFormFromFile(0x830, "FPVertibird.esp") as Keyword   ; FPVRecallTo
    if !kTo
        return ""
    endif
    ObjectReference dest = bird.GetLinkedRef(kTo)
    if !dest
        return ""
    endif
    ; (v199) circling (operation 4) or making for the player: FPV links the player or a marker at the player - the
    ; place below them, "the destination", changed with every place flown over
    if dest == playerRef || AircraftOperation(bird) == 4
        return ""
    endif
    Location loc = dest.GetCurrentLocation()
    if !loc
        return ""
    endif
    return loc.GetName()
EndFunction

; (v77) Metres from the player to where FPV is flying the aircraft (the
; FPVRecallTo link, as above), -1 off the aircraft, with no destination or
; with the destination in another worldspace. The chart is built before
; take-off and never said how far was left: the pilot announced the descent
; a third of the way there.
int Function GetVertibirdRemainingMetres()
    if !IsPlayerAboardVertibird()
        return -1
    endif
    ObjectReference bird = GetPersonalVertibird()
    if !bird
        return -1
    endif
    Keyword kTo = Game.GetFormFromFile(0x830, "FPVertibird.esp") as Keyword   ; FPVRecallTo
    if !kTo
        return -1
    endif
    ObjectReference dest = bird.GetLinkedRef(kTo)
    if !dest || dest.GetWorldSpace() != playerRef.GetWorldSpace()
        return -1
    endif
    if dest == playerRef || AircraftOperation(bird) == 4
        return -1
    endif
    float dx = dest.GetPositionX() - playerRef.GetPositionX()
    float dy = dest.GetPositionY() - playerRef.GetPositionY()
    return (Math.sqrt(dx * dx + dy * dy) / 70.0) as int
EndFunction

; The engine's own flight state for the aircraft (Actor.GetFlyingState:
; 0 grounded, 1 taking off, 2 cruising, 3 hovering, 4 landing), -1 with no
; aircraft. FPV's globals never said "airborne" (FPV_FlightCmd read 0.0 on
; every trace), so the seat stood in for it and the crew were "in the air"
; while parked on the pad.
int Function GetVertibirdFlyingState()
    ObjectReference bird = GetPersonalVertibird()
    if !bird
        return -1
    endif
    Actor birdActor = bird as Actor
    if !birdActor
        return -1
    endif
    return birdActor.GetFlyingState()
EndFunction

; --- The pilot's chart -------------------------------------------------------
; What the pilot knows about the aircraft and where it can set down: fuel, hull,
; the engine's flight state, the home pad, and the player's settlements with
; distance and bearing from the player. FPV flies only to a workshop the
; player owns, so this list IS the answer to "can we fly to X yet".
; Sent only when the pilot is in the conversation or the player is aboard,
; and rebuilt at most every 90 s: the workshop loop is ~40 x 4 native calls.
String _pilotChart = ""
int _lastChartFlyState = -1
Location _chartLocation  ; (v84) where the player stood when _pilotChart was built

; (v175) IsPilotInConversation asked again only when someone has joined or left: a crew-link walk per participant on
; every request otherwise
int _pilotCheckedGen = -1
bool _pilotInConversation = false
bool Function PilotInConversationNow()
    if _pilotCheckedGen != _castGen
        _pilotInConversation = IsPilotInConversation()
        _pilotCheckedGen = _castGen
    endif
    return _pilotInConversation
EndFunction

bool Function IsPilotInConversation()
    int i = 0
    While i < Participants.GetSize()
        Actor tmpActor = Participants.GetAt(i) as Actor
        if tmpActor && tmpActor != playerRef && BirdPilotedBy(tmpActor)
            return true
        endif
        i += 1
    EndWhile
    return false
EndFunction

; Eight-point compass from (fromX, fromY) to (toX, toY). No trig: north is
; +Y in Fallout 4's world, and a 2.414 ratio (tan 67.5 deg) splits the
; cardinal from the diagonal sectors.
String Function CompassFrom(float fromX, float fromY, float toX, float toY)
    float dx = toX - fromX
    float dy = toY - fromY
    float ax = Math.abs(dx)
    float ay = Math.abs(dy)
    if ay > 2.414 * ax
        if dy > 0
            return "N"
        endif
        return "S"
    elseif ax > 2.414 * ay
        if dx > 0
            return "E"
        endif
        return "W"
    elseif dy > 0
        if dx > 0
            return "NE"
        endif
        return "NW"
    elseif dx > 0
        return "SE"
    endif
    return "SW"
EndFunction

String Function BuildPilotChart()
    ; (v95) the conversation pilot's OWN aircraft, not the player's nearest
    ObjectReference bird = ConversationAircraft()
    String chart = ""
    if bird
        ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
        if fpv
            float fuel = fpv.CallFunction("FPV_GetFuelRemaining", new Var[0]) as float
            chart = "fuel:" + (fuel as int) + "|cores:" + SpareCores(bird)       ; (v113)
            ; (v95) FPV refuses orbit/patrol with no front-gun ammo ("has no ammo" message, no
            ; take-off) - the pilot should know and ask for it. -1 = this game's guns need none.
            int gunAmmo = fpv.CallFunction("FPV_CurrFrontGunsAmmo", new Var[0]) as int
            chart += "|gunammo:" + gunAmmo
            if gunAmmo >= 0
                GlobalVariable accurate = fpv.GetPropertyValue("FPVAccurateAmmo") as GlobalVariable
                FormList gunAmmoTypes = fpv.GetPropertyValue("FPV_FrontGunAmmo") as FormList
                if accurate && accurate.GetValue() == 0.0 && gunAmmoTypes && gunAmmoTypes.GetSize() > 0
                    Form ammoType = gunAmmoTypes.GetAt(0)
                    if ammoType
                        chart += "|gunammotype:" + ammoType.GetName()
                    endif
                endif
            endif
        endif
        ; GetValuePercentage is 0..1
        int hull = (bird.GetValuePercentage(Game.GetHealthAV()) * 100.0) as int
        if hull < 0
            hull = 0
        endif
        chart += "|hull:" + hull
    endif
    ; (v199) No flight state and no "home" here: the chart is built once and kept, and both - the pad's - stood for a
    ; whole flight ("parked on the ground" in the air). The state goes with every request (AddAircraftNow).
    ; The player's settlements with distance (metres; 70 units to the metre)
    ; and bearing from the player.
    String dests = ""
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if wsParent && wsParent.Workshops
        float px = playerRef.GetPositionX()
        float py = playerRef.GetPositionY()
        WorldSpace playerWs = playerRef.GetWorldSpace()
        int i = 0
        While i < wsParent.Workshops.Length
            WorkshopScript ws = wsParent.Workshops[i]
            if ws && ws.OwnedByPlayer && ws.myLocation
                String nm = ws.myLocation.GetName()
                if nm != ""
                    ObjectReference wsRef = ws as ObjectReference
                    WorldSpace wsSpace = wsRef.GetWorldSpace()
                    String wsName = ""
                    if wsSpace
                        wsName = wsSpace.GetName()
                    endif
                    int metres = 0
                    String bearing = ""
                    if wsSpace && wsSpace == playerWs
                        float tx = wsRef.GetPositionX()
                        float ty = wsRef.GetPositionY()
                        metres = (Math.sqrt((tx - px) * (tx - px) + (ty - py) * (ty - py)) / 70.0) as int
                        bearing = CompassFrom(px, py, tx, ty)
                    else
                        ; Another worldspace: no meaningful bearing; distance
                        ; marked far so it sorts last.
                        metres = 99000
                        bearing = "FAR"
                    endif
                    if dests != ""
                        dests += ";"
                    endif
                    dests += nm + "@" + wsName + "@" + metres + "@" + bearing
                endif
            endif
            i += 1
        EndWhile
    endif
    chart += "|dest:" + dests
    return chart
EndFunction

String Function GetPilotChart()
    ; The pilot talking to the PLAYER, or the player seated aboard. The pilot
    ; sandboxes around settlements between flights and chats with settlers
    ; on their own; those radiant conversations get no chart.
    bool pilotTalk = PilotInConversationNow() && IsPlayerInConversation()
    if !pilotTalk && !IsPlayerAboardVertibird()
        return ""
    endif
    ; Built once per conversation with the pilot (or per boarding), not on
    ; a timer: the settlement loop is ~160 native calls.
    ; A landing moves the player, so distances and bearings are rebuilt
    ; after one; EndConversation clears it for next time.
    ; (v98) the aircraft the chart describes (BuildPilotChart, v95), not the player's nearest:
    ; with two birds, one pilot's landing rebuilt (or did not rebuild) the other's chart
    int fly = -1
    Actor chartBird = ConversationAircraft() as Actor
    if chartBird
        fly = chartBird.GetFlyingState()
    endif
    if _lastChartFlyState > 0 && fly == 0
        _pilotChart = ""
    endif
    _lastChartFlyState = fly
    ; (v84) That landing can be missed: a flight from one settlement to another
    ; in one conversation left the chart built at the first, and the pilot
    ; placed it "50 m" away with the player at the second. On the ground, a chart built somewhere else is
    ; rebuilt too. Not in flight: the location changes with every settlement
    ; flown over, and the distance left comes from GetVertibirdRemainingMetres.
    Location here = playerRef.GetCurrentLocation()
    if _pilotChart != "" && fly == 0 && here != _chartLocation
        String hereName = "(no location)"
        if here
            hereName = here.GetName()
        endif
        Debug.Trace("[Mantella][VB] chart rebuilt - built elsewhere, now on the ground at " + hereName)
        _pilotChart = ""
    endif
    if _pilotChart == ""
        _pilotChart = BuildPilotChart()
        _chartLocation = here
        Debug.Trace("[Mantella][VB] chart built: " + _pilotChart)
    endif
    return _pilotChart
EndFunction

; The player's settlements, "|"-joined, for a spoken "take us to X". Only
; while seated aboard: on the ground there is nothing to fly, and the list
; would be one more thing in every poll.
String Function GetOwnedSettlementNames()
    if !IsPlayerAboardVertibird()
        return ""
    endif
    ; (v68) every workshop walked on every request while aboard: kept 5 minutes
    if CacheFresh(_ownedNamesAt, OWNED_NAMES_SECONDS)
        return _ownedNamesMemo
    endif
    _ownedNamesMemo = OwnedSettlementNamesNow()
    _ownedNamesAt = Utility.GetCurrentRealTime()
    return _ownedNamesMemo
EndFunction

String Function OwnedSettlementNamesNow()
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent || !wsParent.Workshops
        return ""
    endif
    String names = ""
    int i = 0
    While i < wsParent.Workshops.Length
        WorkshopScript ws = wsParent.Workshops[i]
        if ws && ws.OwnedByPlayer
            Location loc = ws.myLocation
            if loc
                String nm = loc.GetName()
                if nm != ""
                    if names != ""
                        names = names + "|"
                    endif
                    names = names + nm
                endif
            endif
        endif
        i += 1
    EndWhile
    return names
EndFunction

; Fly the personal vertibird to a named settlement. This is FPV's own
; "Fly to settlement" menu item with the picker skipped: that item calls
; Get_LandingRef(location) for the chosen workshop location and then
; FPV_DoCommand(1, ref) (decompile of FPVertibirdscript). Both
; are public functions on the aircraft's script, reached here by name so
; FPV's sources are not needed to compile. FPV's own checks stay in force:
; an interior or disabled landing spot gets its "bad destination" message.
Function FlyVertibirdTo(String settlementName)
    ObjectReference bird = ConversationAircraft()       ; (v92) the talking pilot's own, not the nearest
    if !bird
        Debug.Trace("[Mantella][VB] fly-to '" + settlementName + "': no aircraft")
        return
    endif
    WorkshopParentScript wsParent = (Game.GetForm(0x0002058E) as Quest) as WorkshopParentScript
    if !wsParent || !wsParent.Workshops
        return
    endif
    Location target = None
    int i = 0
    While !target && i < wsParent.Workshops.Length
        WorkshopScript ws = wsParent.Workshops[i]
        if ws && ws.myLocation && ws.myLocation.GetName() == settlementName
            target = ws.myLocation
        endif
        i += 1
    EndWhile
    if !target
        Debug.Trace("[Mantella][VB] fly-to '" + settlementName + "': no such settlement")
        return
    endif
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        Debug.Trace("[Mantella][VB] fly-to: aircraft has no FPV script")
        return
    endif
    ; FPV answers "please wait" and drops the command while the doors are
    ; still cycling. The request usually arrives just after boarding.
    int tries = 0
    While tries < 10 && (fpv.GetState() == "Boarding" || fpv.GetState() == "Disembarking")
        Utility.Wait(1.0)
        tries += 1
    EndWhile
    Var[] locArg = new Var[1]
    locArg[0] = target
    ObjectReference dest = fpv.CallFunction("Get_LandingRef", locArg) as ObjectReference
    if !dest
        Debug.Trace("[Mantella][VB] fly-to '" + settlementName + "': no landing reference")
        AddIngameEvent("The pilot could not find anywhere to set down at " + settlementName + ".")
        return
    endif
    FlyVertibirdToRef(bird, fpv, dest, settlementName)
EndFunction

; (v92) The aircraft of the pilot the player is talking to: the radio caller, or the
; "My Pilot" in the conversation (FPV names every pilot so), by FPV's own link aircraft ->
; pilot (FPVLinkPilot 0x80E, followed backwards) or the crew link (LinkVehicle). With two
; vertibirds the nearest one was used - another pilot's,
; while the player talked to this one. No pilot found: the nearest one, as before.
ObjectReference Function ConversationAircraft()
    Actor pilot = None
    if _isRadioCall
        ; (v97) only a pilot on the line: a call to a companion from the aircraft left the chart
        ; without an aircraft (no fuel, hull or state) - a companion has no aircraft linked
        Actor callee = repository.GetRadioCallee()
        if callee && callee.GetDisplayName() == "My Pilot"
            pilot = callee
        endif
    endif
    int i = 0
    while !pilot && i < Participants.GetSize()
        Actor a = Participants.GetAt(i) as Actor
        if a && a != playerRef && a.GetDisplayName() == "My Pilot"
            pilot = a
        endif
        i += 1
    endwhile
    if pilot
        Keyword pilotLink = Game.GetFormFromFile(0x0000080E, "FPVertibird.esp") as Keyword
        if pilotLink
            ObjectReference[] mine = pilot.GetRefsLinkedToMe(pilotLink)
            if mine && mine.Length > 0 && mine[0]
                return mine[0]
            endif
        endif
        ; a known pilot with no aircraft linked to him: no guess. The crew link (LinkVehicle)
        ; points at FPV's CURRENT bird and the nearest bird may be the other pilot's - either
        ; would send the wrong vertibird.
        Debug.Trace("[Mantella][VB] " + pilot + " has no aircraft linked to him")
        return None
    endif
    return GetPersonalVertibird()
EndFunction

; (v92) An order to the pilot with no destination (src/flight_command.py ORDERS), as FPV's own
; remote menu gives it (FPVertibird_recall_effect: menu choice -> FPV_DoCommand(command, dest)):
;   pickup        1, the player   - the recall item's "come to me"
;   home          1, None         - Fly Home
;   home_unload   2, None         - Fly Home and Unload Cargo
;   unload_return 3, None         - Fly Home, Unload, and Return
;   orbit         4, None         - Follow (Orbit) me
;   patrol        4, the player   - Patrol this Position
;   stop_combat   18, None        - Stop Combat
;   land          5, None         - Land near me (in flight)
Function PilotOrder(String orderKey)
    ObjectReference bird = ConversationAircraft()
    if !bird
        AddIngameEvent("The pilot has no aircraft to send.")
        return
    endif
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        return
    endif
    int cmd = -1
    ObjectReference dest = None
    if orderKey == "pickup"
        cmd = 1
        dest = playerRef
    elseif orderKey == "home"
        cmd = 1
    elseif orderKey == "home_unload"
        cmd = 2
    elseif orderKey == "unload_return"
        cmd = 3
    elseif orderKey == "orbit"
        cmd = 4
    elseif orderKey == "patrol"
        cmd = 4
        dest = playerRef
    elseif orderKey == "stop_combat"
        cmd = 18
    elseif orderKey == "land"
        cmd = 5
    endif
    if cmd < 0
        Debug.Trace("[Mantella][VB] unknown pilot order '" + orderKey + "'")
        return
    endif
    Var[] args = new Var[2]
    args[0] = cmd
    args[1] = dest
    ; (v97) NoWait: FPV_DoCommand can open a message box (cancel the recall already running?)
    ; and wait for the player - with CallFunction the conversation's reply handling waited too
    fpv.CallFunctionNoWait("FPV_DoCommand", args)
    Debug.Trace("[Mantella][VB] pilot order '" + orderKey + "' -> FPV_DoCommand(" + cmd + ") on " + bird + " (state " + fpv.GetState() + ")")
EndFunction

; The flight itself, shared by settlements and map markers. FPV decides
; whether there is somewhere to set down near the reference (its own
; nearest-pad search, 6300 units); a refusal shows FPV's message on the
; HUD and leaves the aircraft's FPVRecallTo link unset, which is how the
; pilot learns to say so.
Function FlyVertibirdToRef(ObjectReference bird, ScriptObject fpv, ObjectReference dest, String label)
    Actor birdActor = bird as Actor
    if birdActor && birdActor.IsBeingRiddenBy(playerRef) && birdActor.GetFlyingState() >= 1 && birdActor.GetFlyingState() <= 3
        Var[] inAir = new Var[3]
        inAir[0] = bird
        inAir[1] = dest
        inAir[2] = label
        CallFunctionNoWait("FlyVertibirdToRefInFlight", inAir)
        return
    endif
    Var[] cmd = new Var[2]
    cmd[0] = 1
    cmd[1] = dest
    fpv.CallFunctionNoWait("FPV_DoCommand", cmd)     ; (v97) see PilotOrder
    Debug.Trace("[Mantella][VB] fly-to '" + label + "' commanded (state " + fpv.GetState() + ")")
    Utility.Wait(1.5)
    Keyword kTo = Game.GetFormFromFile(0x830, "FPVertibird.esp") as Keyword   ; FPVRecallTo
    if kTo && !bird.GetLinkedRef(kTo)
        AddIngameEvent("The pilot could not find anywhere to set down near " + label + ". The aircraft stays put.")
    endif
EndFunction

; (v157) A new destination with the player aboard in the air. FPV refuses one while its autopilot flies
; (FPV_DoCommand: aboard, not landed, autopilot on -> "map flying" message, nothing changes), so the order
; was dropped and the aircraft landed where it was already going. FPV's own menu changes course in two
; steps: a manual-flight choice while cruising on autopilot (FPV_ManualFlight 1 -> VB_Disengage_autopilot)
; brings her to a hover with the autopilot off, then the destination is taken as from the ground.
Function FlyVertibirdToRefInFlight(ObjectReference bird, ObjectReference dest, String label)
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    Actor birdActor = bird as Actor
    if !fpv || !birdActor
        return
    endif
    int waited = 0
    While waited < 20 && birdActor.GetFlyingState() == 1        ; taking off: FPV takes no manual flight yet
        Utility.Wait(1.0)
        waited += 1
    EndWhile
    if birdActor.GetFlyingState() == 2
        Var[] manual = new Var[1]
        manual[0] = 1
        fpv.CallFunction("FPV_ManualFlight", manual)            ; returns once she hovers, autopilot off
    endif
    Var[] cmd = new Var[2]
    cmd[0] = 1
    cmd[1] = dest
    fpv.CallFunction("FPV_DoCommand", cmd)
    Keyword kTo = Game.GetFormFromFile(0x830, "FPVertibird.esp") as Keyword   ; FPVRecallTo
    ObjectReference linked = None
    if kTo
        linked = bird.GetLinkedRef(kTo)
    endif
    if linked && linked.GetDistance(dest) < 6300.0
        Debug.Trace("[Mantella][VB] fly-to '" + label + "' taken in the air (flying " + birdActor.GetFlyingState() + ")")
    else
        Debug.Trace("[Mantella][VB] fly-to '" + label + "' refused in the air (flying " + birdActor.GetFlyingState() + ")")
        AddIngameEvent("The pilot could not change course in the air - the aircraft keeps on to where it was going. " + label + " has to wait until it lands.")
    endif
EndFunction

; "take us to Diamond City": a named map marker from the game's masters,
; sent as plugin:localid:name. It must be on the player's map already -
; a pilot cannot set a course for a place nobody has found.
Function FlyVertibirdToMarker(String spec)
    String pluginName = SUP_F4SEVR.StringRegexReplace(spec, ":.*$", "", 0)
    String rest = SUP_F4SEVR.StringRegexReplace(spec, "^[^:]*:", "", 0)
    String idText = SUP_F4SEVR.StringRegexReplace(rest, ":.*$", "", 0)
    String label = SUP_F4SEVR.StringRegexReplace(rest, "^[^:]*:", "", 0)
    int localId = idText as int
    ObjectReference bird = ConversationAircraft()       ; (v92) the talking pilot's own, not the nearest
    if !bird
        Debug.Trace("[Mantella][VB] fly-marker '" + label + "': no aircraft")
        return
    endif
    ObjectReference marker = Game.GetFormFromFile(localId, pluginName) as ObjectReference
    if !marker
        Debug.Trace("[Mantella][VB] fly-marker '" + label + "': no such reference " + pluginName + ":" + localId)
        AddIngameEvent("The pilot has no fix for " + label + ".")
        return
    endif
    if !marker.IsMapMarkerVisible()
        AddIngameEvent("The pilot has no fix for " + label + " - it is not on the map yet.")
        return
    endif
    ScriptObject fpv = bird.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        return
    endif
    int tries = 0
    While tries < 10 && (fpv.GetState() == "Boarding" || fpv.GetState() == "Disembarking")
        Utility.Wait(1.0)
        tries += 1
    EndWhile
    FlyVertibirdToRef(bird, fpv, marker, label)
EndFunction

; The aircraft is watched for the player's presses (OnActivate): FPV boards the player with SnapIntoInteraction,
; which fires no OnSit, and a press is where a stuck aircraft is freed (FreeStuckVertibird). Whether the player is
; aboard is not kept here: it is asked of the aircraft with every request (PlayerRidesAircraft). A note of the seat
; kept in this script was wiped at every conversation start (the quest restarts), and a player seated before it
; was "not aboard" for the whole flight.
ObjectReference _watchedBird = None

Function EnsureBirdWatch()
    ObjectReference bird = GetPersonalVertibird()
    if bird && bird != _watchedBird
        if _watchedBird
            UnregisterForRemoteEvent(_watchedBird, "OnActivate")
        endif
        RegisterForRemoteEvent(bird, "OnActivate")
        _watchedBird = bird
        Debug.Trace("[Mantella][VB] watching " + bird.GetDisplayName() + " for boarding")
        ; (v136) FPV writes its crew handling (who boards, who is left, why) only to its own user log, which
        ; nothing opened: Logs\Script\User\FPVertibird.0.log from here on
        Debug.OpenUserLog("FPVertibird")
        SilencePilotAtLoad(bird)
    endif
EndFunction

Event ObjectReference.OnActivate(ObjectReference akSender, ObjectReference akActionRef)
    if akActionRef == playerRef
        ReportVertibirdPress(akSender as Actor)
        FreeStuckVertibird(akSender as Actor)
        ; any press used to count as boarding - one FPV ignored, a press to get out - and the player was
        ; "seated in the bird" on the ground; the seat is noted once the aircraft really carries them
        Var[] args = new Var[1]
        args[0] = akSender
        CallFunctionNoWait("NoteSeatAfterPress", args)
    endif
EndEvent

Function NoteSeatAfterPress(ObjectReference bird)
    Actor birdActor = bird as Actor
    if !birdActor
        return
    endif
    Utility.Wait(2.0)
    if birdActor.IsBeingRiddenBy(playerRef)
        NotePlayerSeat(bird, true)
    endif
EndFunction

; (v73) After an exit the vertibird can refuse every re-entry: activations
; never reach FPV's boarding. FPV boards only from its Inactive, AutoPilot
; and Disembarking states. Player_Has_Exited clears bPlayerOnboard first and
; leaves the state change to VB_has_Landed at its very end - and that returns
; early on bLandingInterlock / bAutoOverride. Then the aircraft sits in
; "Active" with nobody aboard: Active's activation handler is "the player
; wants out" -> Player_wants_out -> not ridden -> Player_Has_Exited -> flag
; already false -> return. Every press does nothing, and the hand-off in
; TellFPVPlayerExited logs "active -> active" for the same reason. Only a
; load of an older save cleared it.
; It goes with companions staying aboard after the player gets out: the
; companions leave in VB_has_Landed too, so both are the one skipped step.
; Seen from here: landed, the player standing and not riding, state still
; "Active" (FPV's own exit passes through that combination for a second or
; so, hence the waits). The cure is the step FPV skipped - VB_has_Landed
; (companions out, doors, Disembarking -> Inactive) - and, when that returns
; early again, its last part by hand. Done twice over: a few seconds after
; the exit (FinishVertibirdExit, so the companions get out without the menu),
; and on a press that finds the aircraft still stuck, which is then handed
; back to FPV to board.
bool _vbResetBusy = false

Function FreeStuckVertibird(Actor birdActor)
    ScriptObject fpv = StuckVertibirdScript(birdActor)
    if !fpv
        return
    endif
    Utility.Wait(1.5)
    int held = 0
    while _vbResetBusy && held < 20      ; the exit's own reset is running: let it finish
        Utility.Wait(0.5)
        held += 1
    endwhile
    if fpv.GetState() == "Active" && VertibirdEmptyOnTheGround(birdActor)
        string now = ResetStuckVertibird(fpv)
        Debug.Trace("[Mantella][VB] aircraft was in Active with nobody aboard - reset, now " + now)
    endif
    if !_vbResetBusy && fpv.GetState() != "Active" && VertibirdEmptyOnTheGround(birdActor)
        fpv.CallFunction("Player_Activate_Event", new Var[0])
        Debug.Trace("[Mantella][VB] activation handed back to FPV: " + fpv.GetState())
    endif
EndFunction

; After TellFPVPlayerExited left FPV in "Active": give its own exit a few
; seconds, then finish it.
Function FinishVertibirdExit(Actor birdActor)
    ScriptObject fpv = StuckVertibirdScript(birdActor)
    int waited = 0
    while fpv && waited < 4
        Utility.Wait(1.0)
        if fpv.GetState() != "Active" || !VertibirdEmptyOnTheGround(birdActor)
            return
        endif
        waited += 1
    endwhile
    if !fpv || _vbResetBusy
        return
    endif
    string now = ResetStuckVertibird(fpv)
    Debug.Trace("[Mantella][VB] the exit was left unfinished (Active, nobody aboard) - finished it, now " + now)
EndFunction

; The aircraft's FPV script when it is an FPV aircraft sitting in "Active"
; on the ground with the player out of it; None otherwise.
; (v135) A press on the aircraft that FPV ignores leaves no trace: FPV's OnActivate does nothing at all while
; its bPlayerWarping is set (VB_Jump sets it and clears it only at its very end) or while it is dying or not
; initialised. Each press is logged here, and FPV's own state dump (Dump_PVInfo: state, flying state,
; bPlayerWarping, activation blocked, dying) goes to its user log, Logs\Script\User\FPVertibird.0.log.
Function ReportVertibirdPress(Actor birdActor)
    if !birdActor
        return
    endif
    ScriptObject fpv = birdActor.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        return
    endif
    Debug.Trace("[Mantella][VB] press: state " + fpv.GetState() + ", flying " + birdActor.GetFlyingState() \
                + ", 3D " + birdActor.Is3DLoaded() + ", activation blocked " + birdActor.IsActivationBlocked() \
                + ", ridden " + birdActor.IsBeingRiddenBy(playerRef))
    Debug.OpenUserLog("FPVertibird")
    Var[] args = new Var[1]
    args[0] = "Mantella: the player pressed activate"
    fpv.CallFunctionNoWait("Dump_PVInfo", args)
    ; the crew boards in the seconds after the player: FPV's passenger list again once they are in their seats
    Var[] later = new Var[1]
    later[0] = birdActor
    CallFunctionNoWait("DumpVertibirdCrewLater", later)
EndFunction

; (v136) A companion left behind on take-off: FPV's own record of who it boarded (Passengers array, estimated
; onboard), 15 s after the player's press.
Function DumpVertibirdCrewLater(Actor birdActor)
    Utility.Wait(15.0)
    ScriptObject fpv = None
    if birdActor
        fpv = birdActor.CastAs("fpvertibird:fpvertibirdscript")
    endif
    if fpv
        Var[] args = new Var[1]
        args[0] = "Mantella: 15 s after the player boarded"
        fpv.CallFunctionNoWait("Dump_PVInfo", args)
        Debug.Trace("[Mantella][VB] crew dump 15 s after boarding: see Logs\\Script\\User\\FPVertibird.0.log")
    endif
EndFunction

ScriptObject Function StuckVertibirdScript(Actor birdActor)
    if !birdActor
        return None
    endif
    Keyword kBird = Game.GetFormFromFile(0x9A1, "FPVertibird.esp") as Keyword   ; isFPVertibird
    if !kBird || !birdActor.HasKeyword(kBird)
        return None
    endif
    ScriptObject fpv = birdActor.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv || fpv.GetState() != "Active" || !VertibirdEmptyOnTheGround(birdActor)
        return None
    endif
    return fpv
EndFunction

; VB_has_Landed is FPV's own post-exit routine. When it returns early once
; more, its tail is run the way its CompanionExitTimer does: companions out
; (forced on a second pass), then idle.
string Function ResetStuckVertibird(ScriptObject fpv)
    ; (v81) checked and set with no call in between, so two callers cannot both pass:
    ; their own checks came before calls into FPV, and an activation during the exit wait
    ; ran VB_has_Landed and UnBoard_Companions twice at once
    if _vbResetBusy
        Debug.Trace("[Mantella][VB] reset already running - not run twice")
        return "busy"
    endif
    _vbResetBusy = true
    fpv.CallFunction("VB_has_Landed", new Var[0])
    if fpv.GetState() == "Active"
        bool allOut = fpv.CallFunction("Companions_ExitVertibird", new Var[0]) as bool
        if !allOut
            Utility.Wait(3.0)
            Var[] force = new Var[1]
            force[0] = true
            fpv.CallFunction("UnBoard_Companions", force)
        endif
        fpv.CallFunction("Set_Vertibird_Idle", new Var[0])
    endif
    _vbResetBusy = false
    return fpv.GetState()
EndFunction

; GetFlyingState 0 = on the ground (FPV's pLanded; docked is 5 and left alone).
bool Function VertibirdEmptyOnTheGround(Actor birdActor)
    return birdActor.GetFlyingState() == 0 && playerRef.GetSitState() == 0 && !birdActor.IsBeingRiddenBy(playerRef)
EndFunction

; The VR interact rollover ("[LAND]" for the whole flight)
; is the engine's, not FPV's - but the VR HUD control mod
; owns it as an MCM bool. Off while aboard, on again when standing up.
; Best effort: with the HUD mod absent the MCM call does nothing.
Function SetInteractRollover(bool show)
    MCM.SetModSettingBool("VRHUDControl", "bShowInteractRollover:Scaleform", show)
EndFunction

Function NotePlayerSeat(ObjectReference akFurniture, bool seated)
    if !seated
        ; A worldspace border is not flown across: FPV teleports the player
        ; to a jump platform, moves the aircraft, and snaps the player back
        ; in - and that re-seat fires no sit event. So an OnGetUp from an
        ; aircraft that is still airborne is the jump, not a disembark
        ; (otherwise the flag goes false
        ; for the rest of the flight). GetFlyingState is the engine's own:
        ; 0 grounded, 1 taking off, 2 cruising, 3 hovering, 4 landing.
        Actor birdActor = akFurniture as Actor
        if birdActor
            int flying = birdActor.GetFlyingState()
            if flying >= 1 && flying <= 3
                Debug.Trace("[Mantella][VB] seat event: stood up mid-air (state " + flying + ") - jump, still aboard")
                return
            endif
        endif
        ; (v69) Boarding fires a get-up of its own: two seconds after the
        ; player activated the aircraft the game reported them up, the hand-off
        ; below ran FPV's exit routine on a player who was sitting down, and
        ; the aircraft could not be boarded.
        ; Look again after the seat has settled; still riding = not an exit.
        ; IsBeingRiddenBy is the test FPV itself uses at the end of boarding.
        if birdActor
            Utility.Wait(2.0)
            if birdActor.IsBeingRiddenBy(playerRef)
                Debug.Trace("[Mantella][VB] get-up while boarding - still riding the aircraft, no hand-off")
                SetInteractRollover(false)
                return
            endif
        endif
        SetInteractRollover(true)
        TellFPVPlayerExited(birdActor)
        return
    endif
    bool isBird = false
    if akFurniture
        Keyword kBird = Game.GetFormFromFile(0x9A1, "FPVertibird.esp") as Keyword   ; isFPVertibird
        if kBird && akFurniture.HasKeyword(kBird)
            isBird = true
        else
            Actor furnActor = akFurniture as Actor
            if furnActor && furnActor.GetRace() == (Game.GetForm(0x000D77E3) as Race)   ; VertibirdRace
                isBird = true
            elseif SUP_F4SEVR.StringContains(akFurniture.GetBaseObject().GetName(), "Vertibird")
                isBird = true
            endif
        endif
    endif
    if isBird
        SetInteractRollover(false)
    endif
    Debug.Trace("[Mantella][VB] seat event: seated=" + seated + " bird=" + isBird)
EndFunction

; FPV keeps its own "player aboard" flag and clears it from two hooks armed
; when the player sits: the OnGetUp remote event and the idleChairGetUp
; animation event. In VR the activate-to-exit path disarms the OnGetUp hook
; and the animation event does not fire reliably, so the flag can survive
; the player's exit. Then the companions are never told to disembark (that
; follows the player's exit), and every activation of the landed aircraft
; is read as "the player wants out" - the engine's default activation runs
; against an aircraft the mod calls occupied and prints sFailedActivation,
; "You cannot use this at this time" (only a
; patrol-and-land resets it). This hands the
; event FPV missed to its own exit routine. Player_Has_Exited begins with
; "if !bPlayerOnboard return", so it is a no-op whenever FPV already knew.
; Landed aircraft only: an OnGetUp in the air is the worldspace jump.
Function TellFPVPlayerExited(Actor birdActor)
    if !birdActor
        return
    endif
    Keyword kBird = Game.GetFormFromFile(0x9A1, "FPVertibird.esp") as Keyword   ; isFPVertibird
    if !kBird || !birdActor.HasKeyword(kBird)
        return
    endif
    if birdActor.GetFlyingState() != 0
        return
    endif
    ScriptObject fpv = birdActor.CastAs("fpvertibird:fpvertibirdscript")
    if !fpv
        return
    endif
    ; The mod's state names the case: "Active" before the call means it had
    ; missed the exit (the failure cannot be reproduced on demand, so every
    ; landing records which case it was); "Disembarking" or "Inactive"
    ; after means the hand-off took.
    string before = fpv.GetState()
    fpv.CallFunction("Player_Has_Exited", new Var[0])
    string after = fpv.GetState()
    Debug.Trace("[Mantella][VB] told FPV the player has exited the landed aircraft: state " + before + " -> " + after)
    ; (v73) Still "Active": the exit ran only half way (see FreeStuckVertibird).
    if after == "Active"
        FinishVertibirdExit(birdActor)
    endif
EndFunction

bool Function IsAnyMenuOpen()
    return UI.IsMenuOpen("PipboyMenu") || \
        UI.IsMenuOpen("ContainerMenu") || \
        UI.IsMenuOpen("BarterMenu") || \
        UI.IsMenuOpen("TerminalMenu") || \
        UI.IsMenuOpen("TerminalHolotapeMenu") || \
        UI.IsMenuOpen("PauseMenu") || \
        UI.IsMenuOpen("LoadingMenu") || \
        UI.IsMenuOpen("BookMenu") || \
        UI.IsMenuOpen("SleepWaitMenu") || \
        UI.IsMenuOpen("LooksMenu") || \
        UI.IsMenuOpen("ExamineMenu") || \
        UI.IsMenuOpen("WorkshopMenu") || \
        UI.IsMenuOpen("LockpickingMenu") || \
        UI.IsMenuOpen("SPECIALMenu") || \
        UI.IsMenuOpen("FavoritesMenu")
endFunction

; (v198) The aircraft as it is now - written into every full build, and sent alone with every request that goes
; without one (a start by voice, someone called in, the player's words, a line of the reply): the server's picture
; may be from before it landed, and a pilot standing in front of the player said she was in the air.
; Not for a start by voice: it is sent before anyone is added, and the chart, which asks the conversation for the
; pilot, would go out blank. The request after it carries the aircraft.
Function AddAircraftNow(int handleCustomContextValues)
    float tv = ProfNow()
    ; read on foot too: an aircraft summoned to the player flies with nobody aboard
    bool vbAirborne = AddAircraftStateNow(handleCustomContextValues)
    tv = ProfLog("      vb: state", tv)
    ; (v175) Standing (aboard is a seat), the aircraft on the ground, no pilot in the conversation and no call: none
    ; of the rest can be anything but its on-foot answer, and asking cost a third of a second on every request.
    ; (v200) Seated counts only when the seat is the aircraft's: any chair ran the whole check, over half of all
    ; requests in a session at home.
    bool aboardNow = playerRef.GetSitState() != 0 && PlayerRidesAircraft()
    if vbAirborne || aboardNow || _isRadioCall || PilotInConversationNow()
        String destination = GetVertibirdDestinationName()
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION, destination)
        tv = ProfLog("      vb: destination", tv)
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS, GetOwnedSettlementNames())
        tv = ProfLog("      vb: owned settlements", tv)
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART, GetPilotChart())
        tv = ProfLog("      vb: pilot chart", tv)
        int remaining = GetVertibirdRemainingMetres()
        F4SE_HTTP.setInt(handleCustomContextValues, "mantella_vertibird_remaining", remaining)
        tv = ProfLog("      vb: remaining distance", tv)
        String carried = RidersNow()
        F4SE_HTTP.setString(handleCustomContextValues, "mantella_vb_riders", carried)
        tv = ProfLog("      vb: riders", tv)
        ; one line per request while the aircraft can matter: what it said. "seated near it" is not counted as
        ; aboard (v199) - traced to see whether the aircraft's own word ever misses a seated passenger
        Actor birdNow = GetPersonalVertibird() as Actor
        bool seatedNear = birdNow && playerRef.GetSitState() != 0 && playerRef.GetDistance(birdNow) < 800.0
        Debug.Trace("[Mantella][VB] now: flying " + GetVertibirdFlyingState() + ", carries the player " \
                    + PlayerRidesAircraft() + " (seated near it " + seatedNear + "), carries '" + carried \
                    + "', to '" + destination + "', " + remaining + " m left, operation " + AircraftOperation(birdNow))
    else
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION, "")
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS, "")
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_CHART, "")
        F4SE_HTTP.setInt(handleCustomContextValues, "mantella_vertibird_remaining", -1)
        F4SE_HTTP.setString(handleCustomContextValues, "mantella_vb_riders", "")
        tv = ProfLog("      vb: on foot, aircraft down - the rest skipped", tv)
    endif
EndFunction

; (v199) The aircraft's state as it is now - for every request, and for a start by voice (sent before anyone is added:
; no chart, no places). Whether it is up, the engine's flight state, whether it carries the player, and where the
; player is (a request without a full rebuild kept the place of the last one, and a flight landed where it took off).
; Standing, the player rides nothing: the aircraft is not asked. Returns whether it is up.
bool Function AddAircraftStateNow(int handleCustomContextValues)
    bool vbAirborne = IsVertibirdAirborne()
    bool aboard = playerRef.GetSitState() != 0 && PlayerRidesAircraft()
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE, vbAirborne)
    F4SE_HTTP.setInt(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE, GetVertibirdFlyingState())
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB, aboard)
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_IS_FLYING, vbAirborne && aboard)
    F4SE_HTTP.setString(handleCustomContextValues, "mantella_location_now", PlaceNameNow())
    return vbAirborne
EndFunction

int Function BuildCustomContextValues()
    float t = ProfNow()
    EnsureBirdWatch()
    ; add-on packs hear each poll (what they watch in the game, they watch from here)
    Var[] noArgs = new Var[0]
    repository.TellAddons("OnMantellaPoll", noArgs)
    t = ProfLog("    custom.bird watch+add-ons", t)
    int handleCustomContextValues = F4SE_HTTP.createDictionary()
    ; (v97) read fresh: PlayerRadFactoredHealth is only refreshed with "track player state" on
    ; (often off), so it stayed 0.0 and the hurt notice would call the player badly
    ; hurt at every conversation start. Actual health, as the wound lines use.
    F4SE_HTTP.setFloat(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_PLAYERHEALTH, playerRef.GetValuePercentage(Game.GetHealthAV()))
    F4SE_HTTP.setFloat(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_PLAYERRAD, repository.PlayerRadiationPercent)
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_IS_IN_WORKSHOP_MODE, repository.isInWorkshopMode)
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_IS_IN_MENU, IsAnyMenuOpen())
    t = ProfLog("    custom.health+menus", t)
    ; The big area - Commonwealth, The Island, Nuka-World. Only used for the
    ; vertibird flight line, where the settlement-level location churns as you
    ; pass over settlements. WorldSpace extends Form so GetName() is available.
    WorldSpace playerWorldspace = playerRef.GetWorldSpace()
    if playerWorldspace
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_WORLDSPACE, playerWorldspace.GetName())
    endif
    t = ProfLog("    custom.worldspace", t)
    ; (v174) each step timed on its own: the block cost 350 ms on every request, and none of it has an event to
    ; keep it by - which step is slow decides what can be done about it
    float tv = t
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_PLAYER_IN_PA, playerRef.IsInPowerArmor())
    tv = ProfLog("      vb: player in power armour", tv)
    AddAircraftNow(handleCustomContextValues)
    t = ProfLog("    custom.flight+vertibird", t)
    ; (v84) a settlement under attack (SKK Settlement Attack System): the distress beacon
    F4SE_HTTP.setString(handleCustomContextValues, "mantella_skk_attack", SKKAttackState())
    ; (v86) an answered incoming call: who it is, so the server skips the switchboard
    if _isRadioCall && _incomingAnswered != 0
        F4SE_HTTP.setString(handleCustomContextValues, "mantella_radio_incoming", _incomingAnswered as String)
    endif
    ; (v89) the caller's radio is on: the song, so they can mention it
    if _isRadioCall && _callRadioSong != ""
        F4SE_HTTP.setString(handleCustomContextValues, "mantella_call_radio", _callRadioSong)
    endif
    F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL, _isRadioCall)
    ; Where the person on the far end of the handset actually is - "" off a
    ; call, or until Python has said who was dialled.
    F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE, repository.BuildCalleeState(_isRadioCall))
    t = ProfLog("    custom.radio call state", t)
    ; Death reporting. Nothing ever told the LLM an enemy died - the fight
    ; just went quiet and companions kept talking about live attackers until
    ; the player narrated the corpses manually. Each poll, watch the player's
    ; current combat target; OnDeath fires once when they drop.
    ; Re-registering the same actor every poll is harmless (no-op).
    if playerRef.IsInCombat()
        Actor combatTarget = playerRef.GetCombatTarget()
        if combatTarget && !combatTarget.IsDead()
            RegisterForRemoteEvent(combatTarget, "OnDeath")
            ; Companions were told THAT the player was fighting but never
            ; what: an enemy is named only when one lands a hit, and the hit
            ; spam-blocker stops that after two. A pilot in a fight with
            ; gulpers had nothing to work from and guessed from the player's
            ; speech. The target is already resolved here, so send its name.
            ;
            ; But NOT if it is one of the player's own. GetCombatTarget()
            ; resolves to a companion readily enough - it named a companion
            ; riding in the player's own vertibird, and both they and the
            ; pilot then accused the player of attacking them. Nothing else in the event stream said so.
            if !combatTarget.IsPlayerTeammate() && combatTarget != playerRef
                F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_COMBAT_TARGET, combatTarget.GetDisplayName())
            endif
        endif
    endif
    t = ProfLog("    custom.combat", t)
    bool isVisionReady = repository.checkAndUpdateVisionPipeline()
    if isVisionReady
        F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VISION_READY, isVisionReady)
    F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VISION_RES, repository.visionResolution)
    F4SE_HTTP.setInt(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_VISION_RESIZE, repository.visionResize)
    endif
    if repository.allowVisionHints && repository.ActorsInCellArray!=""
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_ACTOR_CUSTOMVALUES_VISION_HINTSNAMEARRAY, repository.ActorsInCellArray)
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_ACTOR_CUSTOMVALUES_VISION_HINTSDISTANCEARRAY, repository.VisionDistanceArray)
        repository.resetVisionHintsArrays()
    endif
    t = ProfLog("    custom.vision", t)
    if repository.allowFunctionCalling
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_ENABLED, repository.allowFunctionCalling)
        ;F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_STIMPACKCOUNT, GetItemCountOfFirstNPC(StimpackItem))
        actor[] ActorsWithStimpaks = GetArrayofParticipantCarryingItem(StimpackItem)
        string StringOfActorsWithStimpaks = repository.ActorsArrayToString(ActorsWithStimpaks)
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_STIMPAK_ACTOR_LIST, StringOfActorsWithStimpaks)
        actor[] ActorsWithRadaway = GetArrayofParticipantCarryingItem(RadAwayItem)
        string StringOfActorsWithRadaway = repository.ActorsArrayToString(ActorsWithRadaway)
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_RADAWAY_ACTOR_LIST, StringOfActorsWithRadaway)
        ;F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_FOLLOWERS, AreAllParticipantsFollowersCheck())
        ;F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_SETTLERS, AreAllParticipantsSettlersCheck())
        ;F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_GENERICNPCS, AreAllParticipantsGenericNPCsCheck())
        F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_FOLLOWER, IsAtLeastOneParticipantFollowerCheck())
        F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_SETTLER, IsAtLeastOneParticipantSettlerCheck())
        F4SE_HTTP.setBool(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_GENERIC, IsAtLeastOneParticipantGenericCheck())

        if repository.MantellaFunctionInferenceActorNamesList
            F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCDISPLAYNAMES, repository.MantellaFunctionInferenceActorNamesList)
            F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCDISTANCES, repository.MantellaFunctionInferenceActorDistanceList)
            F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCIDS, repository.MantellaFunctionInferenceActorIDsList)
        endif  
    endif

    t = ProfLog("    custom.function calling", t)
    ; Quest awareness: send quest stages back to Python
    if _questIdsToCheck && _questIdsToCheck.Length > 0
        string questData = BuildQuestData()
        if questData != ""
            F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_NPC_QUESTS, questData)
        endif
    endif

    ; Active quest scan result (from GetActiveQuest action)
    if _activeQuestResult != ""
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_ACTIVE_QUEST, _activeQuestResult)
        _activeQuestResult = ""  ; Clear after sending — one-shot
    endif

    ; Milestone completions (world facts) — checked once per conversation
    if !_milestonesSent && _milestoneIds && _milestoneIds.Length > 0
        F4SE_HTTP.setString(handleCustomContextValues, mConsts.KEY_CONTEXT_MILESTONES, ScanCompletedMilestones())
        _milestonesSent = true
    endif
    ProfLog("    custom.missions+milestones", t)

    return handleCustomContextValues
EndFunction

; A base-game id resolves with GetForm; an add-on id only with its plugin,
; because GetForm wants a load-order id and the wiki cannot know the load order.
Quest Function QuestFromIdAndPlugin(int id, String plugin)
    if plugin != "" && plugin != "Fallout4.esm"
        return Game.GetFormFromFile(id, plugin) as Quest
    endif
    return Game.GetForm(id) as Quest
EndFunction

string function BuildQuestData()
    ; Build "QuestName:status[:stage]|..." string for Python
    string result = ""
    int i = 0
    while i < _questIdsToCheck.Length
        String qPlugin = ""
        if _questPluginsToCheck && i < _questPluginsToCheck.Length
            qPlugin = _questPluginsToCheck[i]
        endif
        Quest q = QuestFromIdAndPlugin(_questIdsToCheck[i], qPlugin)
        if q
            string qName = q.GetName()
            if qName != ""
                string activeFlag = ""
                if q.IsActive()
                    activeFlag = ":active"
                endif
                if q.IsCompleted()
                    if result != ""
                        result += "|"
                    endif
                    result += qName + ":completed" + activeFlag
                elseif q.GetStage() > 0
                    if result != ""
                        result += "|"
                    endif
                    result += qName + ":running:" + q.GetStage() + activeFlag
                ; else: not started — skip to avoid noise
                endif
            endif
        endif
        i += 1
    endwhile
    return result
endfunction


string function ScanCompletedMilestones()
    ; Check milestone quests for completion — returns "FormID|FormID|..." (decimal) or "NONE"
    string result = ""
    int i = 0
    while i < _milestoneIds.Length
        Quest q = Game.GetForm(_milestoneIds[i]) as Quest
        ; (v83) its success stage when the server knows it: a FAILED quest is completed too -
        ; the Minutemen ending fails Tactical Thinking, and every NPC heard "the Brotherhood
        ; destroyed the Railroad"
        int successStage = 0
        if _milestoneStages && i < _milestoneStages.Length
            successStage = _milestoneStages[i]
        endif
        bool done = false
        if q
            if successStage > 0
                done = q.IsStageDone(successStage)
            else
                done = q.IsCompleted()
            endif
        endif
        if done
            if result != ""
                result += "|"
            endif
            result += _milestoneIds[i]
        endif
        i += 1
    endwhile
    if result == ""
        return "NONE"
    endif
    return result
endfunction


string function ScanRunningQuests()
    ; Scan all known quest FormIDs — returns all running quests as "FormID:QuestName:stage|..."
    string result = ""
    int i = 0
    while i < _allQuestIds.Length
        ; An add-on id only means something with its plugin: GetForm() takes
        ; a load-order id and the wiki cannot know the load order.
        String plugin = ""
        if _allQuestPlugins && i < _allQuestPlugins.Length
            plugin = _allQuestPlugins[i]
        endif
        Quest q = None
        if plugin != "" && plugin != "Fallout4.esm"
            q = Game.GetFormFromFile(_allQuestIds[i], plugin) as Quest
        else
            q = Game.GetForm(_allQuestIds[i]) as Quest
        endif
        if q && q.IsRunning() && !q.IsCompleted() && q.GetStage() > 0
            string qName = q.GetName()
            if qName != ""
                if result != ""
                    result += "|"
                endif
                String idField = _allQuestIds[i] as String
                if plugin != "" && plugin != "Fallout4.esm"
                    idField += "@" + plugin
                endif
                result += idField + ":" + qName + ":" + q.GetStage()
            endif
        endif
        i += 1
    endwhile
    if result == ""
        return "NONE"
    endif
    return result
endfunction

int function GetCurrentHourOfDay()
	float Time = Utility.GetCurrentGameTime()
	Time -= Math.Floor(Time) ; Remove "previous in-game days passed" bit
	Time *= 24 ; Convert from fraction of a day to number of hours
	int Hour = Math.Floor(Time) ; Get whole hour
	return Hour
endFunction

;Function Calling Functions

function UpdateCurrentFunctionTarget(actor[] SourceWhoAreTargeting, actor ActorToInsert)
    
    ;Clearing the currentFunctionTarget from all factions before putting in a new ref.
    ;Guarded: a slot that has never been filled holds None, and calling
    ;straight through it errors out and abandons the rest of this function.
    if CurrentFunctionTargetArray[CurrentFunctionTargetPointer]
        CurrentFunctionTargetArray[CurrentFunctionTargetPointer].SetFactionRank(MantellaFunctionTargetFaction,-2)
        CurrentFunctionTargetArray[CurrentFunctionTargetPointer].RemoveFromFaction(MantellaFunctionTargetFaction)
    endif
    ;Updating the new ref for the new function target
    int i = 0
    ;Set all sources to the same faction rank so that they're all targeting the same target
    While i < SourceWhoAreTargeting.Length
        if ActorToInsert==playerRef ;if the source is the player we directly use AI package MantellaFunctionWhoIsSourceTargeting # 5 to prevent faction attribution issues
            SourceWhoAreTargeting[i].SetFactionRank(MantellaFunctionWhoIsSourceTargeting,5)
        else
            SourceWhoAreTargeting[i].SetFactionRank(MantellaFunctionWhoIsSourceTargeting,CurrentFunctionTargetPointer)
        endif
        i = i + 1
    EndWhile
    ;Set the new target
    CurrentFunctionTargetArray[CurrentFunctionTargetPointer] = ActorToInsert
    CurrentFunctionTargetArray[CurrentFunctionTargetPointer].AddToFaction(MantellaFunctionTargetFaction)
    CurrentFunctionTargetArray[CurrentFunctionTargetPointer].SetFactionRank(MantellaFunctionTargetFaction, CurrentFunctionTargetPointer)
    ;Length-1, not Length: the array is five slots (0-4), so testing against
    ;Length let the pointer reach 5 and the next call indexed past the end.
    if CurrentFunctionTargetPointer < CurrentFunctionTargetArray.Length - 1
        CurrentFunctionTargetPointer = CurrentFunctionTargetPointer + 1
    else
        CurrentFunctionTargetPointer = 0
    endif
endfunction

actor function getFunctionTargetForActor (actor targetingActor)
    int FactionRank= targetingActor.GetFactionRank(MantellaFunctionWhoIsSourceTargeting)
    ;The rank IS the array index, and it is not always a valid one: an actor
    ;not in the faction reports -1, and the player is deliberately given 5 to
    ;mark the "player is the target" case. Both indexed past the end of a
    ;five slot array and errored out.
    if FactionRank < 0 || FactionRank >= CurrentFunctionTargetArray.Length
        return None
    endif
    if CurrentFunctionTargetArray[FactionRank]
        actor actorToReturn = CurrentFunctionTargetArray[FactionRank]
        return actorToReturn
    else
        return None
    endif
endfunction

actor function ClearAllFunctionTargets()
    int i = 0
    actor currentActor
    While i < CurrentFunctionTargetArray.Length
        currentActor = CurrentFunctionTargetArray[i]
        ; Slots that were never filled hold None. Calling straight through them
        ; logged two errors apiece on every cleanup — harmless, since Papyrus
        ; aborts only that call, but it buried real errors in the log.
        if currentActor
            currentActor.SetFactionRank(MantellaFunctionTargetFaction,(-2))
            currentActor.RemoveFromFaction(MantellaFunctionTargetFaction)
        endif
        i = i+1
    Endwhile
endfunction

int function GetItemCountOfFirstNPC(Form akItem)
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            return currentactor.GetItemCount (akItem)
        endif
        i += 1
    EndWhile
    return 0   
endFunction

Actor[] function GetArrayofParticipantCarryingItem(Form akItem)
	int i = 0
    Actor[] actorList = new Actor[0]
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if currentactor.GetItemCount (akItem)>0
                actorList.add(currentactor)
            endif
        endif
        i += 1
    EndWhile
    return actorList 
endFunction

bool function AreAllParticipantsFollowersCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if !currentactor.IsinFaction(CompanionFaction) || (currentactor.GetFactionRank(CompanionFaction))<0
                return false
            endif
        endif
        i += 1
    EndWhile
    ;debug.notification("All participants are followers")
    return true
endFunction

bool function AreAllParticipantsSettlersCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if !currentactor.IsinFaction(SettlerFaction) || !currentactor.IsinFaction(PlayerFaction)
                return false
            endif
        endif
        i += 1
    EndWhile
    ;debug.notification("All participants are settlers")
    return true
endFunction

bool function AreAllParticipantsGenericNPCsCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if currentactor.IsinFaction(PlayerFaction) || currentactor.IsinFaction(CompanionFaction) 
                return false
            endif
        endif
        i += 1
    EndWhile
    ;debug.notification("All participants are generic NPCs")
    return true
endFunction

bool function IsAtLeastOneParticipantFollowerCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) as Actor != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if currentactor.IsinFaction(CompanionFaction) || (currentactor.GetFactionRank(CompanionFaction))>0
                ;debug.notification("At least one participant is a follower " + currentactor.GetDisplayName())
                return true
            endif
        endif
        i += 1
    EndWhile
    return false
endFunction

bool function IsAtLeastOneParticipantSettlerCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i) as Actor != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if currentactor.IsinFaction(SettlerFaction) && currentactor.IsinFaction(PlayerFaction)
                ;debug.notification("At least one participant is a settler")
                return true
            endif
        endif
        i += 1
    EndWhile
    return false
endFunction

bool function IsAtLeastOneParticipantGenericCheck()
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        if (Participants.GetAt(i)as Actor != playerRef)
            Actor currentactor = Participants.GetAt(i) as Actor
            if !currentactor.IsinFaction(PlayerFaction) && !currentactor.IsinFaction(CompanionFaction) 
                ;debug.notification("At least one paticipant is a generic NPC")
                return true
            endif
        endif
        i += 1
    EndWhile
    return false
endFunction

bool function CheckIfAtLeastOneParticipantHasSpecificFactionRank(Faction aFaction, int aRank)
	int i = 0
    ;Will only return the stimpack count of the first non-player character in conversation
    While i < Participants.GetSize()
        Actor currentactor = Participants.GetAt(i) as Actor
        if currentactor.GetFactionRank(aFaction) == aRank
            return true
        endif
        i += 1
    EndWhile
    return false
endFunction


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   SUP_F4SE & SUP_F4SEVR functions   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;


; Functions to temporarly change some game settings
; to prevent various NPCs from interrupting conversations in progress
; Need to have the plugin save the values, as loading a game resets script variables,
; possibly losing the saved GameSettings
; All Game settings are reset when starting the game

; Save the game's original GameSettings before we modify them at conversation start
Function SaveSettings()
    if !SettingsSaved
;     TopicInfoPatcher.saveFloat("fAISocialTimerForConversationsMax")       ; Time to wait before NPC can trigger another conversation
;     TopicInfoPatcher.saveFloat("fAISocialTimerForConversationsMin")
;     TopicInfoPatcher.saveInt("iAISocialDistanceToTriggerEvent")
        TopicInfoPatcher.saveFloat("fAIGreetingTimer")
        TopicInfoPatcher.saveFloat("fAISocialchanceForConversation")      ; % of how likely a NPC will initiate a dialogue with another NPC
        TopicInfoPatcher.saveFloat("fAIMinGreetingDistance")        ; How close NPC must be to attempt greeting
        TopicInfoPatcher.saveFloat("fAIForceGreetingTimer")         ; How long NPC must wait before greeting again
        SettingsSaved = true;
    Endif
EndFunction

; Apply Mantella settings to stop NPCs talking
Function ApplySettings()
    if !SettingsSaved
        SaveSettings()
    Endif
    if !SettingsApplied
        Game.SetGameSettingFloat("fAIGreetingTimer", 600.0)
        Game.SetGameSettingFloat("fAISocialchanceForConversation", 1.0)        ; % of how likely a NPC will initiate a dialogue with another NPC
        Game.SetGameSettingFloat("fAIMinGreetingDistance", 1.0)        ; How close NPC must be to attempt greeting
        Game.SetGameSettingFloat("fAIForceGreetingTimer", 600.0)         ; How long NPC must wait before greeting again
        SettingsApplied = true
    EndIf
EndFunction

; Restore settings after conversation ends
Function RestoreSettings()
    if !SettingsSaved
        SaveSettings()
    Endif
    if SettingsApplied
        TopicInfoPatcher.restoreFloat("fAIGreetingTimer")
        TopicInfoPatcher.restoreFloat("fAISocialchanceForConversation")      ; % of how likely a NPC will initiate a dialogue with another NPC
        TopicInfoPatcher.restoreFloat("fAIMinGreetingDistance")        ; How close NPC must be to attempt greeting
        TopicInfoPatcher.restoreFloat("fAIForceGreetingTimer")         ; How long NPC must wait before greeting again
        SettingsApplied =  false
    EndIf
EndFunction


