"""The settings page shows what applies to Fallout 4 VR, and nothing else.

The stock page lists every setting of every supported game and voice engine. Hidden here are only the ones
that do nothing on this game or this modlist: another game's, a voice or speech engine that is not installed,
narration (unheard in the headset), game actions (their game side does not ship) and one switch for the
packaged build. Every other setting is on the page.

Page only: a hidden setting is still stored with the rest (src/config/settings_store.py).
"""
import src.utils as utils

logger = utils.get_logger()

HIDDEN_IDENTIFIERS: frozenset[str] = frozenset({
    # -- another game's
    "game", "skyrim_mod_folder", "skyrimvr_mod_folder", "fallout4_mod_folder", "fallout4_folder",
    "skyrim_prompt", "skyrim_multi_npc_prompt", "skyrim_radiant_prompt", "stt_prompt_skyrim",
    "fast_response_mode", "fast_response_mode_volume",          # read by the Skyrim game code only
    # -- narration: spoken in the player's head, which the headset game never plays
    "narration_handling", "narrator_voice", "narration_start_indicators", "narration_end_indicators",
    "speech_start_indicators", "speech_end_indicators", "narration_indicators",
    # -- voice engines that are not installed: one engine here, so no choice of engine either
    "tts_service", "xtts_url", "xtts_server_folder", "xtts_default_model", "xtts_device", "xtts_deepspeed",
    "xtts_lowvram", "xtts_data", "xtts_accent", "chatterbox_url", "higgs_url",
    # -- the speech engine that is not installed, and the choice between the two
    "stt_service", "moonshine_model_size", "moonshine_folder",
    # -- game actions: their game side does not ship with this modlist
    "actions_enabled", "advanced_actions_enabled", "function_llm_prompt",
    # -- for the packaged build only
    "remove_mei_folders",
})


# The stock titles name the game, because the stock page lists two games' settings side by side. Here there is
# one game, and "Fallout 4 Prompt" read as if it were for the flat game and not the headset one: Fallout 4 VR
# has no prompts of its own, these are the ones it uses.
TITLES: dict[str, str] = {
    "fallout4_prompt": "Conversation Prompt",
    "fallout4_multi_npc_prompt": "Group Conversation Prompt",
    "fallout4_radiant_prompt": "Radiant Conversation Prompt",
    "stt_prompt_fallout4": "Speech Recognition Vocabulary",
    "fallout4vr_mod_folder": "Mantella Mod Folder",
    "fallout4vr_folder": "Game Folder",
}
GAME_PREFIX = "Fallout 4: "         # at the start of a help text: said of every setting here


def apply_fo4vr_filter(config_values) -> int:
    """Hides every setting in the list, and a tab left with nothing to show; returns how many settings were
    hidden. An identifier that no longer exists is logged, never an error: a renamed setting must not take the
    page down."""
    found = 0
    seen: set[str] = set()
    for group in config_values.base_groups:
        for cv in group.value:
            if cv.identifier in HIDDEN_IDENTIFIERS:
                cv.hide()
                seen.add(cv.identifier)
                found += 1
                continue
            if cv.identifier in TITLES:
                cv.retitle(name=TITLES[cv.identifier])
            help_text = (cv.description or "").lstrip()
            if help_text.startswith(GAME_PREFIX):
                rest = help_text[len(GAME_PREFIX):]
                cv.retitle(description=rest[:1].upper() + rest[1:])
        if group.value and all(cv.is_hidden for cv in group.value):
            group.hide()
    missing = HIDDEN_IDENTIFIERS - seen
    if missing:
        logger.warning(f"UI filter: unknown identifiers ignored: {sorted(missing)}")
    return found
