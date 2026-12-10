
class communication_constants: 
    PREFIX: str = "mantella_"    
    KEY_REQUESTTYPE: str = PREFIX + "request_type"
    KEY_REPLYTYPE: str = PREFIX + "reply_type"

    KEY_REQUESTTYPE_INIT: str = PREFIX + "initialize"
    KEY_REQUESTTYPE_STARTCONVERSATION: str = PREFIX + "start_conversation"
    KEY_REQUESTTYPE_CONTINUECONVERSATION: str = PREFIX + "continue_conversation"
    KEY_REQUESTTYPE_PLAYERINPUT: str = PREFIX + "player_input"
    KEY_REQUESTTYPE_ENDCONVERSATION: str = PREFIX + "end_conversation"
    # (scripts v86) the idle game asks whether anyone is calling the player (src/incoming_calls.py)
    KEY_REQUESTTYPE_INCOMINGCHECK: str = PREFIX + "incoming_check"
    KEY_REPLYTYPE_INCOMINGCALL: str = PREFIX + "incoming_call"
    KEY_REPLYTYPE_INCOMINGNONE: str = PREFIX + "incoming_none"
    KEY_REQUESTTYPE_INCOMINGRINGING: str = PREFIX + "incoming_ringing"   # the game found the caller: ring now
    # The conversation's number in the game, sent with its requests and returned on each reply: a reply read
    # after that conversation was closed is then not taken for the next one's.
    KEY_CONV_SERIAL: str = PREFIX + "conv_serial"
    # (scripts v154) a save loaded from before the server's last known moment: how many memories are dated
    # after it, and the player's answer to the two-button message (src/remember/rollback.py)
    KEY_REQUESTTYPE_LOADCHECK: str = PREFIX + "load_check"
    KEY_REQUESTTYPE_ROLLBACK: str = PREFIX + "rollback"
    KEY_REPLYTYPE_LOADCHECK: str = PREFIX + "load_check_result"
    KEY_REPLYTYPE_ROLLBACKDONE: str = PREFIX + "rollback_done"
    KEY_ROLLBACK_COUNT: str = PREFIX + "rollback_count"
    KEY_ROLLBACK_HOURS: str = PREFIX + "rollback_hours"
    KEY_ROLLBACK_CHOICE: str = PREFIX + "rollback_choice"           # "delete" or "keep"
    # (v156) a companion summoned over the radio walked up to a running conversation: they greet at once
    KEY_REQUESTTYPE_ARRIVAL: str = PREFIX + "arrival"
    KEY_REPLYTYPE_ARRIVAL: str = PREFIX + "arrival_seen"
    KEY_ARRIVAL_NAME: str = PREFIX + "arrival_name"
    # (scripts v204) on the load and incoming-call checks: the player is out of the vault
    KEY_PROLOGUE_OVER: str = PREFIX + "prologue_over"
    # (scripts v155) the player-state line ("The player is sneaking") on the bare player-input request, which
    # carries no events: 47 of 65 lines in a session went out bare and the crouch never reached the server
    KEY_PLAYER_STATE_LINE: str = PREFIX + "player_state_line"
    KEY_INCOMING_CALLER_NAME: str = PREFIX + "incoming_name"
    KEY_INCOMING_CALLER_REF: str = PREFIX + "incoming_ref"            # full form id, decimal ("" for a settler)
    KEY_INCOMING_SETTLER_REF: str = PREFIX + "incoming_settler_ref"   # six-digit hex the game resolves
    KEY_CONTEXT_CUSTOMVALUES_RADIO_INCOMING: str = PREFIX + "radio_incoming"   # the answered caller's id, decimal

    KEY_REPLYTTYPE_INITCOMPLETED: str = PREFIX + "init_completed"
    KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED: str = PREFIX + "start_conversation_completed"

    KEY_REQUEST_EXTRA_ACTIONS: str = PREFIX + "extra_actions"
    
    KEY_REPLYTYPE_NPCTALK: str = PREFIX + "npc_talk"
    KEY_REPLYTYPE_NPCACTION: str  = PREFIX + "npc_action"
    KEY_REPLYTYPE_PLAYERTALK: str  = PREFIX + "player_talk"
    KEY_REPLYTYPE_ENDCONVERSATION: str  = PREFIX + "end_conversation"

    KEY_STARTCONVERSATION_WORLDID: str = PREFIX + "worldid"
    KEY_STARTCONVERSATION_USENARRATOR: str = PREFIX + "use_narrator"
    KEY_ENDCONVERSATION_TIMESTAMP: str = PREFIX + "end_timestamp"
    KEY_CONTINUECONVERSATION_TOPICINFOFILE: str = PREFIX + "topicinfofile"
    KEY_INPUTTYPE: str = PREFIX + "input_type"
    KEY_INPUTTYPE_MIC: str = PREFIX + "mic_input"
    KEY_INPUTTYPE_TEXT: str = PREFIX + "text_input"
    KEY_INPUTTYPE_PTT: str = PREFIX + "push_to_talk"

    KEY_REQUESTTYPE_TTS: str = PREFIX + "tts"
    KEY_INPUT_NAMESINCONVERSATION: str = PREFIX + "names_in_conversation"
    KEY_TRANSCRIBE: str = PREFIX + "transcribe"

    #Actors
    KEY_ACTORS: str = PREFIX + "actors"
    KEY_ACTOR_BASEID: str = PREFIX + "actor_baseid"
    KEY_ACTOR_REFID: str = PREFIX + "actor_refid"
    KEY_ACTOR_NAME: str = PREFIX + "actor_name"
    KEY_ACTOR_GENDER: str = PREFIX + "actor_gender"
    KEY_ACTOR_RACE: str = PREFIX + "actor_race"
    KEY_ACTOR_ISPLAYER: str = PREFIX + "actor_is_player"
    KEY_ACTOR_RELATIONSHIPRANK: str = PREFIX + "actor_relationshiprank"
    KEY_ACTOR_VOICETYPE: str = PREFIX + "actor_voicetype"
    KEY_ACTOR_ISINCOMBAT: str = PREFIX + "actor_is_in_combat"
    KEY_ACTOR_ISENEMY: str = PREFIX + "actor_is_enemy"
    KEY_ACTOR_CUSTOMVALUES: str = PREFIX + "actor_custom_values"
    KEY_ACTOR_FACTION: str = PREFIX + "actor_faction"
    KEY_ACTOR_EQUIPMENT: str = PREFIX + "equipment"
    KEY_ACTOR_WORN: str = PREFIX + "actor_worn"
    # Companions only, inside the actor's custom values: what they carry
    # (see src/inventory_context.py for the format).
    KEY_ACTOR_INVENTORY: str = PREFIX + "actor_inventory"
    # (scripts v179) a trader's stock lockers, same format, once a trade has shown which they are
    KEY_ACTOR_STOCK: str = PREFIX + "actor_stock"
    KEY_ACTOR_INPOWERARMOR: str = PREFIX + "actor_in_power_armor"
    KEY_ACTOR_DISTANCE: str = PREFIX + "actor_distance"
    KEY_ACTOR_ISTEAMMATE: str = PREFIX + "actor_is_teammate"
    # the game's word on whether this actor talks at all, from its keywords (scripts v171)
    KEY_ACTOR_CANSPEAK: str = PREFIX + "actor_can_speak"
    KEY_ACTOR_POST: str = PREFIX + "actor_post"

    KEY_ACTOR_SPEAKER: str = PREFIX + "actor_speaker"
    KEY_ACTOR_LINETOSPEAK: str = PREFIX + "actor_line_to_speak"
    KEY_ACTOR_ISNARRATION: str = PREFIX + "is_narration"
    KEY_ACTOR_VOICEFILE: str = PREFIX + "actor_voice_file"
    KEY_ACTOR_DURATION: str = PREFIX + "actor_line_duration"
    KEY_ACTOR_ACTIONS: str = PREFIX + "actor_actions"
    KEY_ACTOR_ACTIONS_REQUIRE_RESPONSE: str = PREFIX + "actions_require_response"

    KEY_ACTOR_PC_DESCRIPTION = PREFIX + "pc_description"
    KEY_ACTOR_PC_VOICEPLAYERINPUT = PREFIX + "pc_voiceplayerinput"
    KEY_ACTOR_PC_VOICEMODEL = PREFIX + "pc_voicemodel"

    #context
    KEY_CONTEXT: str = PREFIX + "context"
    KEY_CONTEXT_LOCATION: str = PREFIX + "location"
    KEY_CONTEXT_WEATHER = PREFIX + "weather"
    KEY_CONTEXT_CUSTOMVALUES_PLAYER_IN_PA = PREFIX + "player_in_power_armor"
    KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE = PREFIX + "vertibird_airborne"
    # where FPV is flying the aircraft to (its FPVRecallTo link's location), "" if unknown
    KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION = PREFIX + "vertibird_destination"
    # "|"-joined names of the player's settlements, sent only while seated
    # aboard - the candidates for a spoken "take us to <settlement>".
    KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS = PREFIX + "vertibird_settlements"
    # Actor.GetFlyingState() of the aircraft: 0 grounded, 1 taking off,
    # 2 cruising, 3 hovering, 4 landing; -1 when there is no aircraft.
    KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE = PREFIX + "vertibird_flying_state"
    # The pilot's chart (fuel, hull, state, home pad, owned settlements with
    # distance and bearing), sent only with the pilot present or the player
    # seated aboard. See src/pilot_chart.py for the format.
    KEY_CONTEXT_CUSTOMVALUES_VB_CHART = PREFIX + "vertibird_chart"
    # Server-side only (game_manager sets it, the game never sends it): the
    # journey line while the player is aboard - "flying from A to B", "landed
    # at B" - as a standing prompt section, not an event. As an event it was
    # deduplicated against the game's cumulative event array and reached the
    # model once per flight at most (a dozen turns in the air with no flight
    # sentence, and the pilot announced touchdown halfway).
    KEY_CONTEXT_CUSTOMVALUES_FLIGHT_LINE = PREFIX + "flight_line"
    KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL = PREFIX + "radio_call"
    # The far end of a handset call, as the game sees it: where the dialled
    # contact actually is, and - once summoned - how far along the road they
    # are. See src/callee_context.py for the format. Sent only during a call,
    # only once Papyrus has been told who was dialled (ACTION_RADIO_CALLEE_PREFIX).
    KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE = PREFIX + "callee_state"
    KEY_CONTEXT_CUSTOMVALUES_COMBAT_TARGET = PREFIX + "combat_target"
    KEY_CONTEXT_TIME: str = PREFIX + "time"
    KEY_CONTEXT_GAMEDAYS: str = PREFIX + "gamedays"
    KEY_CONTEXT_NPCS_NEARBY: str = PREFIX + "nearby_actors"
    KEY_CONTEXT_INGAMEEVENTS: str = PREFIX + "ingame_events"
    # a player line that carries only what happened since the last request: the rest of the
    # context, and the actors, stand as last sent
    KEY_CONTEXT_EVENTS_ONLY: str = PREFIX + "events_only"
    # on an NPC line: more lines of the same reply follow (scripts v175 send their events alone until the last one)
    KEY_REPLY_MORE_LINES: str = PREFIX + "more_lines"
    KEY_CONTEXT_CONFIG_SETTINGS: str = PREFIX + "config_settings"
    KEY_CONTEXT_CONFIG_SETTINGS_NPC_ANGER: str = PREFIX + "config_settings_npc_anger"
    KEY_CONTEXT_CONFIG_SETTINGS_NPC_INVENTORY: str = PREFIX + "config_settings_npc_inventory"
    KEY_CONTEXT_CONFIG_SETTINGS_NPC_PACKAGE: str = PREFIX + "config_settings_npc_package"
    KEY_CONTEXT_CONFIG_SETTINGS_NPC_FOLLOW: str = PREFIX + "config_settings_npc_follow"
    KEY_CONTEXT_CUSTOMVALUES: str = PREFIX + "custom_context_values"
    KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSNAMEARRAY: str = PREFIX + "vision_hints_names"
    KEY_CONTEXT_CUSTOMVALUES_VISION_HINTSDISTANCEARRAY: str = PREFIX + "vision_hints_distance"
    # The mod's own Vision > Resolution / Resize terminal settings, sent every poll.
    KEY_CONTEXT_CUSTOMVALUES_VISION_RES: str = PREFIX + "vision_resolution"
    KEY_CONTEXT_CUSTOMVALUES_VISION_RESIZE: str = PREFIX + "vision_resize"
    # Server -> game, on any reply: take one vision capture now.
    KEY_VISION_CAPTURE: str = PREFIX + "vision_capture"
    # Server -> game, on any reply: the player spoke into a radiant and was added.
    KEY_PLAYER_JOINED: str = PREFIX + "player_joined"

    # Game Context System
    KEY_QUEST_IDS_TO_CHECK: str = PREFIX + "quest_ids_to_check"
    KEY_ALL_QUEST_IDS: str = PREFIX + "all_quest_ids"
    # Parallel to the id lists: the plugin each id belongs to ("Fallout4.esm"
    # or an add-on master). An add-on id is meaningless without it.
    KEY_ALL_QUEST_PLUGINS: str = PREFIX + "all_quest_plugins"
    KEY_QUEST_PLUGINS_TO_CHECK: str = PREFIX + "quest_plugins_to_check"
    KEY_CONTEXT_NPC_QUESTS: str = PREFIX + "npc_quests"
    KEY_CONTEXT_ACTIVE_QUEST: str = PREFIX + "active_quest_data"
    KEY_MILESTONE_IDS: str = PREFIX + "milestone_ids"
    KEY_CONTEXT_MILESTONES: str = PREFIX + "completed_milestones"
    
    # Settlement ownership
    KEY_CONTEXT_IS_PLAYER_SETTLEMENT: str = PREFIX + "is_player_settlement"
    KEY_CONTEXT_IS_IN_WORKSHOP_MODE: str = PREFIX + "is_in_workshop_mode"
    KEY_CONTEXT_IS_FLYING: str = PREFIX + "is_flying"
    # True while the player is sitting in the vertibird, whoever flies it.
    KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB: str = PREFIX + "player_aboard_vertibird"
    # Any full-screen UI open - Pip-Boy, container, terminal, pause, book.
    KEY_CONTEXT_IS_IN_MENU: str = PREFIX + "is_in_menu"
    # The big area (Commonwealth / The Island / Nuka-World), from
    # ObjectReference.GetWorldSpace(). Used only for the vertibird flight
    # line - the ordinary location value is settlement-level and churns.
    KEY_CONTEXT_WORLDSPACE: str = PREFIX + "worldspace"

    # Player state context
    KEY_CONTEXT_PLAYER_STATE: str = PREFIX + "player_level"  # Contains full state string
    
    # Nearby NPCs context  
    KEY_CONTEXT_NEARBY_NPCS: str = PREFIX + "nearby_npcs"
    
    # NPC role context
    KEY_CONTEXT_NPC_ROLE: str = PREFIX + "npc_role"
    
    # Location context
    KEY_CONTEXT_LOCATION_TYPE: str = PREFIX + "location_type"
    
    # Enhanced game context (Phase 1-9)
    KEY_CONTEXT_DANGER: str = PREFIX + "danger_context"
    KEY_CONTEXT_NPC_STATE: str = PREFIX + "npc_state"
    KEY_CONTEXT_PLAYER_EFFECTS: str = PREFIX + "player_effects"
    KEY_CONTEXT_SETTLEMENT: str = PREFIX + "settlement_context"
    KEY_CONTEXT_ENVIRONMENT: str = PREFIX + "environment_context"
    KEY_CONTEXT_NEARBY_RADIO: str = PREFIX + "nearby_radio"
    KEY_CONTEXT_NEARBY_SCREEN: str = PREFIX + "nearby_screen"

    # Actions
    ACTION_RELOADCONVERSATION: str = PREFIX + "reload_conversation"
    ACTION_ENDCONVERSATION: str = PREFIX + "end_conversation"
    ACTION_GET_ACTIVE_QUEST: str = PREFIX + "get_active_quest"
    ACTION_REMOVECHARACTER: str = PREFIX + "remove_character"
    # Handset: tells Papyrus which REAL actor the relay now stands in for.
    # The reference form id rides in the identifier itself, in decimal,
    # because Fallout 4 has no way to pass a parameter with an action.
    ACTION_RADIO_CALLEE_PREFIX: str = PREFIX + "radio_callee_"
    # The dialled contact agreed to come to the player: Papyrus starts the
    # walk (MantellaRepository.StartCompanionTravel).
    ACTION_NPC_SUMMON: str = PREFIX + "npc_summon"
    # The dialled contact was told not to come after all: Papyrus cancels the
    # walk (MantellaRepository.StayPut).
    ACTION_NPC_STAY: str = PREFIX + "npc_stay"
    # Server -> game: the speaker puts on / takes off the item whose name
    # follows the prefix ("[wear: Vault Suit]" in the NPC's line).
    ACTION_NPC_EQUIP_PREFIX: str = PREFIX + "npc_equip:"
    ACTION_NPC_UNEQUIP_PREFIX: str = PREFIX + "npc_unequip:"
    # (scripts v86) "[use: Nuka-Cola]" - consume something carried; "[give: Stimpak]" - hand it to the player
    ACTION_NPC_USE_PREFIX: str = PREFIX + "npc_use:"
    ACTION_NPC_GIVE_PREFIX: str = PREFIX + "npc_give:"
    # (scripts v104) "[enter power armour]" / "[exit power armour]" / "[sit]": the move's name
    # follows the 18-character prefix - enter_power_armor, exit_power_armor, sit
    ACTION_NPC_MOVE_PREFIX: str = PREFIX + "npc_move:"
