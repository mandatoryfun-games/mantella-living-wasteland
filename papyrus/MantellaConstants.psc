Scriptname MantellaConstants extends Quest hidden

int property HTTP_PORT = 4999 auto
string property HTTP_ROUTE_MAIN = "mantella" auto
string property HTTP_ROUTE_STT = "stt" auto

string property HTTP_ERROR = "SKSE_HTTP_error" auto

string property EVENT_ACTIONS = "MantellaConversation_Action_" auto

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
; JSON keys for communication ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

string property PREFIX = "mantella_" auto
string property KEY_REQUESTTYPE = "mantella_request_type" auto
string property KEY_REPLYTYPE = "mantella_reply_type" auto
string property KEY_INPUTTYPE = "mantella_input_type" auto

string property KEY_REQUEST_EXTRA_ACTIONS = "mantella_extra_actions" auto

;Conversation
string property KEY_REQUESTTYPE_INIT = "mantella_initialize" auto
string property KEY_REQUESTTYPE_STARTCONVERSATION = "mantella_start_conversation" auto
string property KEY_REQUESTTYPE_CONTINUECONVERSATION = "mantella_continue_conversation" auto
string property KEY_REQUESTTYPE_PLAYERINPUT = "mantella_player_input" auto
string property KEY_REQUESTTYPE_ENDCONVERSATION = "mantella_end_conversation" auto
; (v154) a save loaded from before the server's last known moment: the memories dated after it, and the
; player's answer to the two-button message (src/remember/rollback.py)
string property KEY_REQUESTTYPE_LOADCHECK = "mantella_load_check" auto
string property KEY_REQUESTTYPE_ROLLBACK = "mantella_rollback" auto
string property KEY_REPLYTYPE_LOADCHECK = "mantella_load_check_result" auto
string property KEY_REPLYTYPE_ROLLBACKDONE = "mantella_rollback_done" auto
string property KEY_ROLLBACK_COUNT = "mantella_rollback_count" auto
string property KEY_ROLLBACK_HOURS = "mantella_rollback_hours" auto
string property KEY_ROLLBACK_CHOICE = "mantella_rollback_choice" auto
; (v156) a companion summoned over the radio walked up to a running conversation: the server lets them greet at once
string property KEY_REQUESTTYPE_ARRIVAL = "mantella_arrival" auto
string property KEY_REPLYTYPE_ARRIVAL = "mantella_arrival_seen" auto
string property KEY_ARRIVAL_NAME = "mantella_arrival_name" auto
; (v155) the player-state line on the bare player-input request, which carries no events
string property KEY_PLAYER_STATE_LINE = "mantella_player_state_line" auto
string property KEY_ENDCONVERSATION_TIMESTAMP = "mantella_end_timestamp" auto

string property KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED = "mantella_start_conversation_completed" auto

string property KEY_REPLYTTYPE_INITCOMPLETED = "mantella_init_completed" auto
string property KEY_REPLYTYPE_NPCTALK = "mantella_npc_talk" auto
string property KEY_REPLY_MORE_LINES = "mantella_more_lines" auto
string property KEY_REPLYTYPE_PLAYERTALK = "mantella_player_talk" auto
string property KEY_REPLYTYPE_ENDCONVERSATION = "mantella_end_conversation" auto

string property KEY_STARTCONVERSATION_USENARRATOR = "mantella_use_narrator" auto
string property KEY_CONTINUECONVERSATION_TOPICINFOFILE = "mantella_topicinfofile" auto

;Actors
string property KEY_ACTORS = "mantella_actors" auto
string property KEY_ACTOR_BASEID = "mantella_actor_baseid" auto
string property KEY_ACTOR_REFID = "mantella_actor_refid" auto
string property KEY_ACTOR_NAME = "mantella_actor_name" auto
string property KEY_ACTOR_GENDER = "mantella_actor_gender" auto
string property KEY_ACTOR_RACE = "mantella_actor_race" auto
string property KEY_ACTOR_ISPLAYER = "mantella_actor_is_player" auto
string property KEY_ACTOR_RELATIONSHIPRANK = "mantella_actor_relationshiprank" auto
string property KEY_ACTOR_VOICETYPE = "mantella_actor_voicetype" auto
string property KEY_ACTOR_ISINCOMBAT = "mantella_actor_is_in_combat" auto
string property KEY_ACTOR_ISENEMY = "mantella_actor_is_enemy" auto
string property KEY_ACTOR_CUSTOMVALUES = "mantella_actor_custom_values" auto
string property KEY_ACTOR_FACTION = "mantella_actor_faction" auto

;sentence
string property KEY_ACTOR_SPEAKER = "mantella_actor_speaker" auto
string property KEY_ACTOR_LINETOSPEAK = "mantella_actor_line_to_speak" auto
string property KEY_ACTOR_ISNARRATION = "mantella_is_narration" auto
string property KEY_ACTOR_VOICEFILE= "mantella_actor_voice_file" auto
string property KEY_ACTOR_DURATION = "mantella_actor_line_duration" auto
string property KEY_ACTOR_ACTIONS = "mantella_actor_actions" auto

;context
string property KEY_CONTEXT = "mantella_context" auto
string property KEY_CONTEXT_LOCATION = "mantella_location" auto
string property KEY_CONTEXT_TIME = "mantella_time" auto
string property KEY_CONTEXT_GAMEDAYS = "mantella_gamedays" auto
string property KEY_CONTEXT_INGAMEEVENTS = "mantella_ingame_events" auto
string property KEY_CONTEXT_CUSTOMVALUES = "mantella_custom_context_values" auto

;player input
string property KEY_REQUESTTYPE_TTS = "mantella_tts" auto
string property KEY_INPUT_NAMESINCONVERSATION = "mantella_names_in_conversation" auto
string property KEY_TRANSCRIBE = "mantella_transcribe" auto
string property KEY_INPUTTYPE_TEXT = "mantella_text_input" auto
string property KEY_INPUTTYPE_MIC = "mantella_mic_input" auto
string property KEY_INPUTTYPE_PTT = "mantella_push_to_talk" auto

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       Possible actions      ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

string property ACTION_RELOADCONVERSATION = "mantella_reload_conversation" auto
string property ACTION_ENDCONVERSATION = "mantella_end_conversation" auto
string property ACTION_REMOVECHARACTER = "mantella_remove_character" auto
string property ACTION_GET_ACTIVE_QUEST = "mantella_get_active_quest" auto

string property ACTION_NPC_OFFENDED = "mantella_npc_offended" auto
string property ACTION_NPC_FORGIVEN = "mantella_npc_forgiven" auto
string property ACTION_NPC_FOLLOW = "mantella_npc_follow" auto
string property ACTION_NPC_INVENTORY = "mantella_npc_inventory" auto
string property ACTION_NPC_MOVETO_NPC = "mantella_move_character_near_npc" auto
string property ACTION_MULTI_MOVETO_NPC = "mantella_move_characters_near_npc" auto
string property ACTION_MAKE_NPC_WAIT = "mantella_make_npc_wait" auto
string property ACTION_MULTI_MAKE_NPC_WAIT = "mantella_multi_make_npc_wait" auto
string property ACTION_NPC_ATTACK_OTHER_NPC = "mantella_npc_attack_other_npc" auto
string property ACTION_MULTI_NPC_ATTACK_OTHER_NPC = "mantella_multi_npc_attack_other_npc" auto
string property ACTION_NPC_LOOT_ITEMS = "mantella_npc_loot_items" auto
string property ACTION_MULTI_NPC_LOOT_ITEMS ="mantella_multi_npc_loot_items" auto
string property ACTION_NPC_HEAL_PLAYER = "mantella_heal_me" auto
string property ACTION_NPC_USE_ITEM = "mantella_npc_use_item_on_target" auto
string property ACTION_MULTI_NPC_USE_ITEM = "mantella_multi_use_item_on_target" auto


;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;   Special Fallout4 values   ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

string property KEY_CONTEXT_CUSTOMVALUES_PLAYERHEALTH = "mantella_player_health_percent" auto
string property KEY_CONTEXT_CUSTOMVALUES_PLAYERRAD = "mantella_player_rad_percent" auto
string property KEY_CONTEXT_CUSTOMVALUES_VISION_READY = "mantella_vision_ready" auto
string property KEY_CONTEXT_CUSTOMVALUES_VISION_RES = "mantella_vision_resolution" auto
string property KEY_CONTEXT_CUSTOMVALUES_VISION_RESIZE = "mantella_vision_resize" auto
string property KEY_ACTOR_CUSTOMVALUES_VISION_HINTSNAMEARRAY = "mantella_vision_hints_names" auto
string property KEY_ACTOR_CUSTOMVALUES_VISION_HINTSDISTANCEARRAY = "mantella_vision_hints_distance" auto
string property KEY_ACTOR_CUSTOMVALUES_POSX = "mantella_actor_pos_x" auto
string property KEY_ACTOR_CUSTOMVALUES_POSY = "mantella_actor_pos_y" auto
string property KEY_CONTEXT_CUSTOMVALUES_IS_PLAYER_SETTLEMENT = "mantella_is_player_settlement" auto
string property KEY_CONTEXT_CUSTOMVALUES_IS_IN_WORKSHOP_MODE = "mantella_is_in_workshop_mode" auto
string property KEY_CONTEXT_CUSTOMVALUES_IS_IN_MENU = "mantella_is_in_menu" auto
string property KEY_CONTEXT_CUSTOMVALUES_WORLDSPACE = "mantella_worldspace" auto
string property KEY_CONTEXT_CUSTOMVALUES_IS_FLYING = "mantella_is_flying" auto
; True while the player is sitting in the vertibird, whoever is flying it.
string property KEY_CONTEXT_CUSTOMVALUES_PLAYER_ABOARD_VB = "mantella_player_aboard_vertibird" auto
; where FPV is flying the aircraft to (its FPVRecallTo link's location), "" if unknown
string property KEY_CONTEXT_CUSTOMVALUES_VB_DESTINATION = "mantella_vertibird_destination" auto
string property KEY_CONTEXT_CUSTOMVALUES_VB_SETTLEMENTS = "mantella_vertibird_settlements" auto
string property KEY_CONTEXT_CUSTOMVALUES_VB_FLYING_STATE = "mantella_vertibird_flying_state" auto
string property KEY_CONTEXT_CUSTOMVALUES_VB_CHART = "mantella_vertibird_chart" auto
string property KEY_CONTEXT_CUSTOMVALUES_PLAYER_IN_PA = "mantella_player_in_power_armor" auto
string property KEY_CONTEXT_CUSTOMVALUES_VERTIBIRD_AIRBORNE = "mantella_vertibird_airborne" auto
string property KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL = "mantella_radio_call" auto
; The far end of a handset call: where the dialled contact is, or how far
; along the road after a summons (MantellaRepository.BuildCalleeState).
string property KEY_CONTEXT_CUSTOMVALUES_CALLEE_STATE = "mantella_callee_state" auto
; Python -> game, attached to the switchboard's "Connecting." line: which
; REAL actor the relay stands in for. The reference form id (decimal) rides
; in the identifier after this 22-character prefix.
string property ACTION_RADIO_CALLEE_PREFIX = "mantella_radio_callee_" auto
; The dialled contact agreed to come to the player ("OnMyWay:").
string property ACTION_NPC_SUMMON = "mantella_npc_summon" auto
; The dialled contact was told not to come after all ("StayPut:").
string property ACTION_NPC_STAY = "mantella_npc_stay" auto
; Server -> game, on any reply: the player spoke into a radiant and was added.
string property KEY_PLAYER_JOINED = "mantella_player_joined" auto
; Server -> game, on any reply: take one vision capture now.
string property KEY_VISION_CAPTURE = "mantella_vision_capture" auto
string property KEY_CONTEXT_CUSTOMVALUES_COMBAT_TARGET = "mantella_combat_target" auto
string property KEY_CONTEXT_CUSTOMVALUES_SETTLEMENT = "mantella_settlement_context" auto
string property KEY_CONTEXT_CUSTOMVALUES_NEARBY_RADIO = "mantella_nearby_radio" auto
string property KEY_CONTEXT_CUSTOMVALUES_NEARBY_SCREEN = "mantella_nearby_screen" auto
string property KEY_ACTOR_WORN = "mantella_actor_worn" auto
; Companions only, in the actor's custom values: what they carry
; (MantellaConversation.InventorySummary; format in src/inventory_context.py).
string property KEY_ACTOR_INVENTORY = "mantella_actor_inventory" auto
; (v179) a trader's stock lockers, same format, once a trade has shown which they are
string property KEY_ACTOR_STOCK = "mantella_actor_stock" auto
; Server -> game: the speaker puts on / takes off the item named after the
; prefix (19 and 21 characters). Matched against the speaker's inventory.
string property ACTION_NPC_EQUIP_PREFIX = "mantella_npc_equip:" auto
string property ACTION_NPC_UNEQUIP_PREFIX = "mantella_npc_unequip:" auto
string property KEY_ACTOR_INPOWERARMOR = "mantella_actor_in_power_armor" auto
string property KEY_ACTOR_DISTANCE = "mantella_actor_distance" auto
string property KEY_ACTOR_ISTEAMMATE = "mantella_actor_is_teammate" auto
string property KEY_ACTOR_CANSPEAK = "mantella_actor_can_speak" auto
string property KEY_ACTOR_POST = "mantella_actor_post" auto
;string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_FOLLOWERS = "mantella_actors_all_followers" auto
;string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_SETTLERS = "mantella_actors_all_settlers" auto
;string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_ALL_GENERICNPCS = "mantella_actors_all_generic_npcs" auto
string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_FOLLOWER = "mantella_actors_one_follower" auto
string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_SETTLER = "mantella_actors_one_settler" auto
string property KEY_CONTEXT_CUSTOMVALUES_ACTORS_AT_LEAST_ONE_GENERIC = "mantella_actors_one_generic" auto

;Quest awareness (Python <-> Papyrus two-way communication)
string property KEY_QUEST_IDS_TO_CHECK = "mantella_quest_ids_to_check" auto
string property KEY_QUEST_PLUGINS_TO_CHECK = "mantella_quest_plugins_to_check" auto
string property KEY_ALL_QUEST_IDS = "mantella_all_quest_ids" auto
string property KEY_ALL_QUEST_PLUGINS = "mantella_all_quest_plugins" auto
string property KEY_CONTEXT_NPC_QUESTS = "mantella_npc_quests" auto
string property KEY_CONTEXT_ACTIVE_QUEST = "mantella_active_quest_data" auto
string property KEY_MILESTONE_IDS = "mantella_milestone_ids" auto
string property KEY_CONTEXT_MILESTONES = "mantella_completed_milestones" auto

;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;
;       Functions Inference Value (MantellaMod -> Mantella Software)      ;
;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;;

;;;;;;;;;;; OUPUT ('Mantella Mod -> Mantella Software') ;;;;;;;;;;;;;
string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_ENABLED = "mantella_function_enabled" auto

string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCDISPLAYNAMES = "mantella_function_npc_display_names" auto
string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCDISTANCES = "mantella_function_npc_distances" auto
string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_NPCIDS = "mantella_function_npc_ids" auto
;string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_STIMPACKCOUNT = "mantella_function_npc_stimpackcount" auto
string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_STIMPAK_ACTOR_LIST = "mantella_function_npc_stimpak_list" auto
string property KEY_CONTEXT_CUSTOMVALUES_FUNCTIONS_RADAWAY_ACTOR_LIST = "mantella_function_npc_radaway_list" auto

;;;;;;;;;;; INPUT ('Mantella Mod <- Mantella Software') ;;;;;;;;;;;;;

string property FUNCTION_DATA_TARGET_IDS = "mantella_function_data_target_ids" auto
string property FUNCTION_DATA_TARGET_NAMES = "mantella_function_data_target_names"auto
string property FUNCTION_DATA_SOURCE_IDS = "mantella_function_data_source_ids"auto
string property FUNCTION_DATA_MODES = "mantella_function_data_modes" auto