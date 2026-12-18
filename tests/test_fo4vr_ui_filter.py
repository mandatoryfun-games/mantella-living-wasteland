"""The settings web UI for this fork.

The stock UI exposes every setting for every game and every TTS/STT backend.
For FO4VR (with OmniVoice, OpenRouter and Whisper) most of it is noise that
misleads the end user - Skyrim paths, four dead TTS backends,
narrator settings for a feature that is a hard must-not-have. The filter hides
those from the UI only: hidden values are still parsed from and written to
config.ini, so nothing behavioural changes.
"""
from src.config.mantella_config_value_definitions_new import MantellaConfigValueDefinitionsNew
from src.ui.fo4vr_ui_filter import apply_fo4vr_filter, HIDDEN_IDENTIFIERS


def _filtered_values():
    values = MantellaConfigValueDefinitionsNew.get_config_values(False)
    apply_fo4vr_filter(values)
    return values


def _find(values, identifier):
    for group in values.base_groups:
        for cv in group.value:
            if cv.identifier == identifier:
                return cv
    return None


class TestFilter:

    def test_skyrim_settings_are_hidden(self):
        values = _filtered_values()
        for ident in ("skyrim_prompt", "skyrim_mod_folder", "skyrimvr_mod_folder",
                      "stt_prompt_skyrim"):
            assert _find(values, ident).is_hidden, ident

    def test_dead_tts_backends_are_hidden(self):
        # The piper and xVASynth TTS backends are deleted outright; the remaining unused backends
        # and XTTS internals are hidden.
        values = _filtered_values()
        for ident in ("chatterbox_url", "higgs_url",
                      "xtts_device", "xtts_deepspeed"):
            assert _find(values, ident).is_hidden, ident

    def test_removed_backends_are_fully_gone(self):
        values = MantellaConfigValueDefinitionsNew.get_config_values(False)
        for ident in ("piper_folder", "xvasynth_folder", "pace",
                      "use_cleanup", "use_sr", "tts_process_device"):
            assert _find(values, ident) is None, ident

    def test_narrator_settings_are_hidden(self):
        # Narrations are a hard must-not-have on this setup (in-head Say is
        # silent in FO4VR); the settings would only invite re-enabling them.
        values = _filtered_values()
        for ident in ("narration_handling", "narrator_voice",
                      "narration_indicators"):
            assert _find(values, ident).is_hidden, ident

    def test_what_matters_stays_visible(self):
        values = _filtered_values()
        for ident in ("omnivoice_url",
                      "fallout4vr_mod_folder", "fallout4vr_folder",
                      "end_conversation_keyword", "quest_trigger_phrase",
                      "fallout4_prompt", "audio_threshold",
                      "automatic_greeting", "vision_enabled"):
            cv = _find(values, ident)
            assert cv is not None, ident
            assert not cv.is_hidden, ident

    def test_what_does_nothing_on_this_game_is_hidden(self):
        values = _filtered_values()
        for ident in ("game", "tts_service", "xtts_url", "fast_response_mode", "fast_response_mode_volume",
                      "stt_service", "moonshine_folder", "actions_enabled", "remove_mei_folders"):
            assert _find(values, ident).is_hidden, ident

    def test_every_setting_that_applies_to_this_game_is_on_the_page(self):
        """These work on Fallout 4 VR and were hidden as 'fixed for this modlist': they could be changed
        only by editing a file."""
        values = _filtered_values()
        for ident in ("whisper_model_size", "stt_language", "language", "lip_generation", "lipgen_folder",
                      "facefx_folder", "tts_print", "number_words_tts", "external_whisper_service", "whisper_url",
                      "stt_translate", "process_device", "proactive_mic_mode", "min_refresh_secs",
                      "save_mic_input", "resize_method", "use_game_screenshots", "capture_offset", "port",
                      "capture_vanilla_dialogue", "capture_vanilla_dialogue_dry_run",
                      "save_audio_data_to_character_folder", "show_http_debug_messages", "advanced_logs",
                      "enable_telemetry", "telemetry_otlp_endpoint", "telemetry_protocol"):
            cv = _find(values, ident)
            assert cv is not None and not cv.is_hidden, ident

    def test_no_shown_setting_is_titled_for_the_flat_game(self):
        """"Fallout 4 Prompt" on a Fallout 4 VR list read as the wrong game's prompt: it is the one in use."""
        values = _filtered_values()
        for group in values.base_groups:
            for cv in group.value:
                if not cv.is_hidden:
                    assert not cv.name.startswith("Fallout 4"), cv.identifier
                    assert not (cv.description or "").lstrip().startswith("Fallout 4:"), cv.identifier
        assert _find(values, "fallout4_prompt").name == "Conversation Prompt"
        assert _find(values, "radio_checkin_days").description.startswith("How many in-game days")

    def test_a_new_title_does_not_move_the_stored_setting(self, tmp_path):
        from src.config.config_loader import ConfigLoader
        config = ConfigLoader(str(tmp_path))
        apply_fo4vr_filter(config.definitions)
        config.definitions.get_config_value_definition("fallout4_prompt").value = "Speak plainly."
        again = ConfigLoader(str(tmp_path))
        assert again.definitions.get_config_value_definition("fallout4_prompt").value == "Speak plainly."

    def test_a_tab_with_nothing_to_show_is_not_shown(self):
        values = _filtered_values()
        for group in values.base_groups:
            if all(cv.is_hidden for cv in group.value):
                assert group.is_hidden, group.name
        assert any(g.is_hidden for g in values.base_groups)         # the game actions tab
        assert not next(g for g in values.base_groups if any(cv.identifier == "omnivoice_url" for cv in g.value)).is_hidden

    def test_models_and_their_servers_are_no_settings_here(self):
        # set in data/model_table.json alone (src/model_table.py)
        values = MantellaConfigValueDefinitionsNew.get_config_values(False)
        for ident in ("llm_api", "model", "custom_token_count", "llm_params", "summary_model", "summary_llm_api",
                      "summary_llm_key_file", "summary_recall_model", "custom_vision_model",
                      "vision_llm_api", "vision_model", "vision_custom_token_count", "vision_llm_params",
                      "custom_function_model", "function_llm_api", "function_llm",
                      "function_llm_custom_token_count", "function_llm_params"):
            assert _find(values, ident) is None, ident

    def test_every_hidden_identifier_exists(self):
        # A typo in the hide list would silently leave a setting visible;
        # this pins each entry to a real definition.
        values = MantellaConfigValueDefinitionsNew.get_config_values(False)
        for ident in HIDDEN_IDENTIFIERS:
            assert _find(values, ident) is not None, f"unknown identifier: {ident}"

    def test_a_hidden_setting_is_still_stored(self, tmp_path):
        # the filter is for the page only: a hidden setting keeps its value from one start to the next
        from src.config import settings_store
        from src.config.config_loader import ConfigLoader
        config = ConfigLoader(str(tmp_path))
        apply_fo4vr_filter(config.definitions)
        config.definitions.get_config_value_definition("omnivoice_url").value = "http://127.0.0.1:7861"
        stored = settings_store.read_all(tmp_path)
        assert HIDDEN_IDENTIFIERS <= set(stored)
