Scriptname MantellaEffectScript extends activemagiceffect

Topic property MantellaDialogueLine auto
GlobalVariable property MantellaWaitTimeBuffer auto
MantellaRepository property repository auto
MantellaConversation property conversation auto
float localMenuTimer
Float meterUnits = 78.74
Actor property PlayerRef auto
Message property MantellaStartConversationMessage auto
Message property MantellaActorIsInConvoMessage auto
Keyword Property AmmoKeyword Auto Const
Spell Property MantellaIsUsingItem auto ;Used to track if a NPC is using attempting to use spell that is used a signal to signal that the NPC is using an item
Faction Property MantellaFunctionSourceFaction Auto
string _lastNpcEquipEvent = ""

;##############################################################
;#            Magic Effect Start and finish Event managers    #
;##############################################################


event OnEffectStart(Actor target, Actor caster)
    ;RegisterForModEvent("SKSE_HTTP_OnHttpReplyReceived","OnHttpReplyReceived")
    ;Utility.Wait(0.5)
    float tGrip = conversation.ProfNow()        ; (v172) measuring: the grip's own steps
    ; (v171) only those who talk: the grip opened conversations with the vertibird, cats and dogs
    if !conversation.IsMantellaSpeaker(target) || !conversation.IsMantellaSpeaker(caster)
        if caster == playerRef
            Debug.Notification(target.GetDisplayName() + " can't talk.")
        endif
        Debug.Trace("[Mantella] no conversation: " + target.GetDisplayName() + " / " + caster.GetDisplayName() + " - not both speakers")
        self.dispel()
        return
    endif
    ; (v86) every participant's item events, not only the pair that started the
    ; conversation: what the player hands a companion who joined later counts too
    AddInventoryEventFilter(none)
    Actor[] actors = new Actor[2]
    actors[0] = caster
    actors[1] = target
    ; (v193) cast by the conversation itself on someone spoken to by voice: they are in it already. They only
    ; lacked this effect, and with it what it reports - things handed over, a change of clothes, a hit, their
    ; death. Nothing is started and nothing is asked.
    if caster == playerRef && repository.TakeOpenMicEffect(target)
        ActivateEventsFilters()
        return
    endif
    if(!conversation.IsRunning())
        if  caster == playerRef 
            Debug.Notification("Starting conversation with "+target.getdisplayname())
        Else
            Debug.Notification(caster.GetDisplayName() + " is talking to " + target.GetDisplayName())
        endif
        ;Need to test these and move on their own function
        ActivateEventsFilters()
        repository.ResetEventSpamBlockers() ;reset spam blockers to allow the Listener Script to pick up on those again
        repository.hasPendingVisionCheck=false
        repository.resetVisionHintsArrays()
        tGrip = conversation.ProfLog("grip: speaker check + event filters", tGrip)
        conversation.Start()
        tGrip = conversation.ProfLog("grip: quest start", tGrip)
        conversation.StartConversation(actors)
        conversation.ProfLog("grip: start conversation returned", tGrip)
    elseif conversation.conversationIsEnding ==true
        debug.notification("Conversation is currently ending,try again in a few seconds")
        self.dispel() ;remove the Mantella effect form the actor so they don't show up in the event listeners
    elseif conversation.IsActorInConversation(target)
        showAndResolveActorIsInConvoMessage(target)
    Elseif caster == playerRef  ;initiates a menu check
        showAndResolveAddtoConversationMessage(target) 
    else ;will be used when radiant conversation are started
        conversation.AddActorsToConversation(actors)
    endIf
endEvent

;will activate on dispel()
Event OnEffectFinish(Actor target, Actor caster)
    ;debug.notification("Mantella has ended on "+target.getdisplayname())
    ; (v107) the actor may be gone (dead and gone, or unloaded with the cell) by the time the
    ; effect finishes: then the effect's own native object is dead too and asking it for its
    ; actor logs "Unable to call GetTargetActor" errors. The event's own
    ; argument is what the engine still knows.
    if target
        DeactivateEventsFilters(target)
    endif
endEvent

;####################################################
;#         Message Handling Functions               #
;####################################################

function showAndResolveAddtoConversationMessage(Actor target)
    int aButton=MantellaStartConversationMessage.show()
    if aButton==1 ;player chose no
         self.dispel() ;remove the Mantella effect form the actor so they don't show up in the event listeners
    elseif aButton==0 ;player chose yes
        debug.notification("Adding "+target.getdisplayname()+" to conversation")
        ActivateEventsFilters()
        Actor[] actorsToAdd = new Actor[1]
        actorsToAdd[0] = target
        conversation.AddActorsToConversation(actorsToAdd)
    endif 
Endfunction

function showAndResolveActorIsInConvoMessage(Actor target)
    int aButton=MantellaActorIsInConvoMessage.show()
    if aButton==2 ;
        repository.StopConversations()
        debug.notification("Attempting to stop all conversations")
    elseif aButton==1 ;player chose no
        ; (v96) keep them in - but this copy of the effect goes: the one from when they
        ; joined is still running. Each "no" left another copy listening, and every gift
        ; was reported once per copy.
        self.dispel()
    elseif aButton==0 ;player chose yes
        debug.notification("Removing "+target.getdisplayname()+" from the conversation")
        ;Need to test these and move on their own function
        self.dispel() ;remove the Mantella effect form the actor so they don't show up in the event listeners
        Actor[] actorsToRemove = new Actor[1]
        actorsToRemove[0] = target
        conversation.RemoveActorsFromConversation(actorsToRemove)
        int participantsCount = conversation.CountActorsInConversation()
        if participantsCount ==0
            debug.notification("No more participants in the conversation, ending the conversation.")
            repository.StopConversations()
        endif
    endif 
Endfunction

;####################################################
;#                  Game Event filter Functions    #
;####################################################

Function ActivateEventsFilters()
    RemoveAllInventoryEventFilters()
    UnregisterForAllHitEvents(GetTargetActor())
    AddInventoryEventFilter(none) 
    RegisterForHitEvent(GetTargetActor())
EndFunction

Function DeactivateEventsFilters(Actor who)
    RemoveAllInventoryEventFilters()
    UnregisterForAllHitEvents(who)
EndFunction


;####################################################
;#              Game events Listeners               #
;####################################################

; Loot and deposits stay silent - they were noise that derailed conversation.
; (v86) What passes between this NPC and the PLAYER is reported: handed over, or taken
; back. Bundled - a trade-menu session of ten items is one line, 1.5 s after the last.
; What the NPC hands over itself ([give: ...], MantellaConversation.GiveByName) is
; already said and is not reported again as "taken".
String _handed = ""
String _taken = ""
int _handedMore = 0
int _takenMore = 0
int GiftTimerID = 7
int GIFT_ENTRIES_NAMED = 6

Event OnItemAdded(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer)
    if conversation
        conversation.ForgetInventory(GetTargetActor())      ; (v106) the carried list rescans next poll
    endif
    if akBaseItem && akSourceContainer && akSourceContainer == PlayerRef
        if EntryCount(_handed) < GIFT_ENTRIES_NAMED
            _handed = AddEntry(_handed, akBaseItem.GetName(), aiItemCount)
        else
            _handedMore += aiItemCount
        endif
        StartTimer(1.5, GiftTimerID)
    endif
EndEvent

Event OnItemRemoved(Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akDestContainer)
    if conversation
        conversation.ForgetInventory(GetTargetActor())      ; (v106)
    endif
    if akBaseItem && akDestContainer && akDestContainer == PlayerRef && !conversation.IsNpcHandingOver()
        if EntryCount(_taken) < GIFT_ENTRIES_NAMED
            _taken = AddEntry(_taken, akBaseItem.GetName(), aiItemCount)
        else
            _takenMore += aiItemCount
        endif
        StartTimer(1.5, GiftTimerID)
    endif
endEvent

Event OnTimer(int aiTimerID)
    if aiTimerID != GiftTimerID
        return
    endif
    Actor target = GetTargetActor()
    if !target
        return                           ; the effect outlived its actor
    endif
    String who = target.GetDisplayName()
    if _handed != "" && conversation.IsRunning()
        conversation.AddIngameEvent("The player handed " + who + ": " + _handed + MoreText(_handedMore) + ".")
    endif
    if _taken != "" && conversation.IsRunning()
        conversation.AddIngameEvent("The player took from " + who + ": " + _taken + MoreText(_takenMore) + ".")
    endif
    _handed = ""
    _taken = ""
    _handedMore = 0
    _takenMore = 0
EndEvent

String Function AddEntry(String list, String itemName, int count)
    if itemName == ""
        return list
    endif
    String entry = itemName
    if count > 1
        entry += " x" + count
    endif
    if list == ""
        return entry
    endif
    return list + ", " + entry
EndFunction

int Function EntryCount(String list)
    if list == ""
        return 0
    endif
    int n = 1
    int at = SUP_F4SEVR.SUPStringFind(list, ", ", 0, 0)
    while at >= 0
        n += 1
        at = SUP_F4SEVR.SUPStringFind(list, ", ", at + 2, 0)
    endwhile
    return n
EndFunction

String Function MoreText(int more)
    if more > 0
        return " and " + more + " more"
    endif
    return ""
EndFunction


Event OnCombatStateChanged(Actor akTarget, int aeCombatState)
    if repository.targetTrackingOnCombatStateChanged
        Actor me = self.GetTargetActor()
        if !me
            return                       ; (v107) the effect outlived its actor
        endif
        if !conversation.IsActorInConversation(me)
            return                       ; removed from the conversation: their fights are not its news
        endif
        String selfName = me.getdisplayname()
        String targetName
        if akTarget == Game.GetPlayer()
            targetName = "the player"
        elseif !akTarget
            targetName = "an unseen enemy"   ; (v107) searching, or combat with nothing named
        else
            targetName = akTarget.getdisplayname()
        endif

        if (aeCombatState == 0)
            ;Debug.MessageBox(selfName+" is no longer in combat")
            conversation.AddIngameEvent(selfName+" is no longer in combat.") 
        elseif (aeCombatState == 1)
            ;Debug.MessageBox(selfName+" has entered combat with "+targetName)
            conversation.AddIngameEvent(selfName+" has entered combat with "+targetName) 
        elseif (aeCombatState == 2)
            ;Debug.MessageBox(selfName+" is searching for "+targetName)
            conversation.AddIngameEvent(selfName+" is searching for "+targetName) 
        endIf
    endif
endEvent


Event OnItemEquipped(Form akBaseObject, ObjectReference akReference)
    Actor actorUsing =  self.GetTargetActor()
    if !actorUsing
        return                           ; the effect outlived its actor
    endif
    conversation.ForgetWorn(actorUsing)  ; (v174) their outfit changed: built again at the next request

    if akBaseObject == MantellaIsUsingItem && (actorUsing.GetFactionRank(MantellaFunctionSourceFaction)==4)
        ;If MantellaIsUsingItem  gets equipped by an NPC (will happen through the AI package) then the NPC gets shifted to waiting mode and activates the spell (the spell has to be activated through script because it will only get stuck in 'preparing to cast' mode forever if called through the AI package.
        ;Once it's done the spell gets added and removed. It can't be removed directly because the game will consider it a 'temp' value since the NPC never truly gained the spell ingame.
        repository.NPCAIPackageSelector=0
        conversation.CauseReassignmentOfParticipantAlias()
        actorUsing.AddSpell(MantellaIsUsingItem)
        actor functionTargetActor = conversation.getFunctionTargetForActor(actorUsing)
        MantellaIsUsingItem.cast(actorUsing, functionTargetActor)
        actorUsing.UnequipItem(MantellaIsUsingItem, false, false)
        actorUsing.RemoveSpell(MantellaIsUsingItem)
        actorUsing.RemoveItem(MantellaIsUsingItem,-1)
    endif
    if repository.targetTrackingOnObjectEquipped && akBaseObject!=MantellaIsUsingItem && conversation.IsActorInConversation(actorUsing)
        String selfName = actorUsing.getdisplayname()
        string itemEquipped = akBaseObject.getname()
        ; Deduplicate rapid-fire equip events (mod automation)
        string msg = selfName+" equipped " + itemEquipped
        if msg != _lastNpcEquipEvent
            _lastNpcEquipEvent = msg
            conversation.AddIngameEvent(msg)
        endif
    endif
endEvent

Event OnItemUnequipped(Form akBaseObject, ObjectReference akReference)
    ; Disabled: unequip events are almost always noise (mod gear swaps, etc.)
    Actor actorUsing = self.GetTargetActor()
    if actorUsing
        conversation.ForgetWorn(actorUsing)    ; (v174)
    endif
endEvent

Event OnSit(ObjectReference akFurniture)
    Actor actorUsing =  self.GetTargetActor()

    if repository.targetTrackingOnSit && conversation.IsActorInConversation(actorUsing)
        String selfName = actorUsing.getdisplayname()
        ;Debug.MessageBox(selfName+" sat down.")
        String furnitureName = akFurniture.getbaseobject().getname()
        ; only save event if actor is sitting / resting on furniture (and not just, for example, leaning on a bar table)
        if furnitureName != ""
            conversation.AddIngameEvent(selfName+" sat down on a "+furnitureName)
        endIf
    endif
endEvent

Event OnGetUp(ObjectReference akFurniture)
    Actor actorUsing =  self.GetTargetActor()

    if  repository.targetTrackingOnGetUp && conversation.IsActorInConversation(actorUsing)
        String selfName = actorUsing.getdisplayname()
        ;Debug.MessageBox(selfName+" stood up.")
        String furnitureName = akFurniture.getbaseobject().getname()
        ; only save event if actor is sitting / resting on furniture (and not just, for example, leaning on a bar table)
        if furnitureName != ""
            conversation.AddIngameEvent(selfName+" stopped interacting with "+furnitureName) 
        endIf
    endif
EndEvent

Event OnDying(Actor akKiller)
    If (conversation.IsRunning())
        conversation.EndConversation()
    EndIf
EndEvent

Event OnCommandModeGiveCommand(int aeCommandType, ObjectReference akTarget)
    if repository.targetTrackingGiveCommands && aeCommandType!=0
        string commandMessage=""
        string selfName=self.GetTargetActor().getdisplayname()
        bool validrequest=true
        ; Resolved once, and tolerant of there being no target. Several commands
        ; carry none — ordering a companion into power armor is one — and calling
        ; straight through faulted the handler before it could report anything.
        string targetName=""
        if akTarget
            targetName=akTarget.GetDisplayName()
        endIf
        if aeCommandType==1 ;Call - probably want to cut this one if it's too generic
            commandMessage=" was called by the player"
        elseif aeCommandType==2 ;Follow - 
            Int playerGenderID = game.GetPlayer().GetActorBase().GetSex()
            String playerPossessivePronoun="his"
            if (playerGenderID == 1)
                playerPossessivePronoun = "her"
            endIf
            commandMessage=" is following the player at "+playerPossessivePronoun+" request."
        elseif aeCommandType==3 ;Move - probably want to cut this one if it's too generic
            commandMessage=" was asked to move to the designated spot "+targetName+" at the player's request"
        elseif aeCommandType==4 ;Attack
            commandMessage=" attacked "+targetName+" at the player's request"
        elseif aeCommandType==5 ;Inspect
            commandMessage=" was asked to use "+targetName+" (an object) at the player's request"
        elseif aeCommandType==6 ;Retrieve
            if targetName!=""
                commandMessage=" is retrieving "+targetName+" at the player's request"
            Else
                validrequest=false
            endif
        elseif aeCommandType==7 ;Stay
            commandMessage=" was requested to stay in place by the player"
        elseif aeCommandType==8 ;Release - probably want to cut this one if it's too generic
            commandMessage=" was released from following orders by the player" 
        elseif aeCommandType==9 ;Heal 
            commandMessage=" healed "+targetName+" at the player's request"
        elseif aeCommandType==10 ;workshop assign — disabled, noise
            validrequest=false
        elseif aeCommandType==11 ;enter vertibird
            commandMessage=" was asked to enter the vehicle "+targetName+" at the player's request"
        elseif aeCommandType==12 ;enter power armor 
            commandMessage=" was aked to enter "+targetName+" at the player's request"
        endif
        commandMessage=(selfName+commandMessage)
        ;debug.notification(commandMessage)
        if validrequest
            conversation.AddIngameEvent(commandMessage) 
        endif
    endif
endEvent


Event OnCommandModeCompleteCommand(int aeCommandType, ObjectReference akTarget)
    ;debug.notification("Completed command"+aeCommandType)
    if repository.targetTrackingCompleteCommands && aeCommandType!=0
        string commandMessage=""
        string selfName=self.GetTargetActor().getdisplayname()
        ; Same guard as the give-command handler: several commands carry no
        ; target and calling through one faulted the whole handler.
        string targetName=""
        if akTarget
            targetName=akTarget.GetDisplayName()
        endIf
        if aeCommandType==1 ;Call - probably want to cut this one if it's too generic
            commandMessage=" was called by the player"
        elseif aeCommandType==2 ;Follow - 
            Int playerGenderID = game.GetPlayer().GetActorBase().GetSex()
            String playerPossessivePronoun="his"
            if (playerGenderID == 1)
                playerPossessivePronoun = "her"
            endIf
            commandMessage=" is following the player at "+playerPossessivePronoun+" request."
        elseif aeCommandType==3 ;Move - probably want to cut this one if it's too generic
            commandMessage=" moved to the designated spot ("+targetName+") at the player's request"
        elseif aeCommandType==4 ;Attack
            commandMessage=" attacked "+targetName+" at the player's request"
        elseif aeCommandType==5 ;Inspect
            commandMessage=" used "+targetName+" (an object) at the player's request"
        elseif aeCommandType==6 ;Retrieve
            commandMessage=" retrieved items at the player's request"
        elseif aeCommandType==7 ;Stay
            commandMessage=" was requested to stay in place by the player"
        elseif aeCommandType==8 ;Release - probably want to cut this one if it's too generic
            commandMessage=" was released from following orders by the player" 
        elseif aeCommandType==9 ;Heal 
            commandMessage=" healed "+targetName+" at the player's request"
        endif
        conversation.AddIngameEvent(selfName+commandMessage) 
    endif
EndEvent

String lastHitSource = ""
String lastAggressor = ""
Int timesHitSameAggressorSource = 0

; Same rule as the Listener's player-side handler: a friendly actor's
; beneficial area effect (a settler robot's shield cloak, a regeneration
; field, a Stimpak) is not an attack on this NPC. Reported as what it is,
; in Fallout words; "" when it is a real hit.
String Function FriendlyEffectEvent(ObjectReference akAggressor, Form akSource, Actor victim, String victimName)
    Actor who = akAggressor as Actor
    Spell effect = akSource as Spell
    if !who || !effect || !victim || who == victim || who.IsHostileToActor(victim)
        return ""
    endif
    return who.getdisplayname() + "'s " + FieldName(effect.getname()) + " field washed over " + victimName + "."
EndFunction

; "DLC01EnchBot_Cloak_ShieldSpell" -> "Shield" (see the Listener's copy).
String Function FieldName(String raw)
    String s = SUP_F4SEVR.StringRegexReplace(raw, "^.*Cloak_|Spell$", "", 0)
    if s == "" || SUP_F4SEVR.StringContains(s, "_")
        return "protective"
    endif
    return s
EndFunction

Event OnHit(ObjectReference akTarget, ObjectReference akAggressor, Form akSource, Projectile akProjectile, bool abPowerAttack, bool abSneakAttack, bool abBashAttack, bool abHitBlocked, string apMaterial)
    if repository.targetTrackingOnHit && !conversation.IsActorInConversation(self.GetTargetActor())
         ; not in the conversation: nothing reported. The registration is still renewed - the spell is on an
         ; actor before they are added (the add box can be open), and a hit then left them untracked for
         ; the whole conversation. One removed has the spell dispelled, which ends this handler for good.
         RegisterForHitEvent(self.GetTargetActor())
         return
    endif
    if repository.targetTrackingOnHit
         ; Skip player-on-friendly hits (VR produces many false positives from
         ; laser sights, physics bumps, and accidental crosshair triggers)
         if akAggressor == Game.GetPlayer() && !self.GetTargetActor().IsHostileToActor(Game.GetPlayer())
             RegisterForHitEvent(self.GetTargetActor())
             return
         endif
         String aggressor
         if akAggressor == Game.GetPlayer()
             aggressor = "The player"
         elseif !akAggressor
             aggressor = "Something"      ; (v107) a fall, a fire, a trap: no aggressor
         else
             aggressor = akAggressor.getdisplayname()
         endif
         ; A fall or environmental hazard delivers no source form; the
         ; Listener's copy of this handler was already hardened the same way.
         string hitSource = "something"
         if akSource
             hitSource = akSource.getname()
         endif
         String selfName = self.GetTargetActor().getdisplayname()
         ; avoid writing events too often (continuous spells record very frequently)
         ; if the actor and weapon hasn't changed, only record the event every 5 hits
         if ((hitSource != lastHitSource) && (aggressor != lastAggressor)) || (timesHitSameAggressorSource > 5)
             lastHitSource = hitSource
             lastAggressor = aggressor
             timesHitSameAggressorSource = 0

            String friendly = FriendlyEffectEvent(akAggressor, akSource, self.GetTargetActor(), selfName)
            if friendly != ""
                 conversation.AddIngameEvent(friendly)
            elseif (hitSource == "None") || (hitSource == "")
                 ;Debug.MessageBox(aggressor + " punched "+selfName+".")
                 string eventMessage = aggressor + " damaged "+selfName+".\n"
                 conversation.AddIngameEvent(eventMessage) 
            elseif hitSource == "Mantella"
                 ; Do not save event if Mantella itself is used
            elseif akAggressor == self.GetTargetActor()
                if self.GetTargetActor().getleveledactorbase().getsex() == 0
                    string eventMessage = selfName+" hit himself with " + hitSource+".\n"
                    conversation.AddIngameEvent(eventMessage) 
                else
                    string eventMessage = selfName+" hit herself with " + hitSource+".\n"
                    conversation.AddIngameEvent(eventMessage) 
                endIf
            else
                 ;Debug.MessageBox(aggressor + " hit "+selfName+" with a(n) " + hitSource)
                 string eventMessage = aggressor + " hit "+selfName+" with " + hitSource+".\n"
                 conversation.AddIngameEvent(eventMessage) 
            endIf
        else
             timesHitSameAggressorSource += 1
        endIf
     endif
     ;reapply RegisterForHitEvent, necessary for Onhit to work properly
     RegisterForHitEvent(self.GetTargetActor())
 EndEvent

