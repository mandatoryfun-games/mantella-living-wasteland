from src.ui.start_ui import StartUI
from src.ui.settings_ui_constructor import SettingsUIConstructor
from src.config.config_loader import ConfigLoader

def test_start_ui_initialization(default_config: ConfigLoader):
    ui: StartUI = StartUI(default_config)
    assert ui._config == default_config
    assert isinstance(ui._StartUI__constructor, SettingsUIConstructor)


def test_the_settings_page_opens_with_a_value_changed_elsewhere(default_config: ConfigLoader):
    """Set on the Setup page, the voice server address was shown at its old value on the settings page, and
    opening that page stored the old value again."""
    from src import setup_checks
    ui = StartUI(default_config)
    ui.create_main_block()
    boxes = list(ui._StartUI__refreshed_boxes())
    place = next(i for i, setting in enumerate(boxes) if setting.identifier == setup_checks.VOICE_ADDRESS)
    assert setup_checks.set_voice_address(default_config, "http://192.168.1.20:7861") == ""
    assert ui.current_setting_values()[place] == "http://192.168.1.20:7861"

def test_every_shown_setting_has_a_box_on_its_own_tab(tmp_path):
    """A setting that shares its row, with its partner hidden, was never drawn: the Advanced section of
    its tab opened on nothing."""
    import gradio as gr
    from src.ui.fo4vr_ui_filter import apply_fo4vr_filter
    config = ConfigLoader(str(tmp_path))
    apply_fo4vr_filter(config.definitions)
    for group in config.definitions.base_groups:
        if group.is_hidden:
            continue
        constructor = SettingsUIConstructor()
        with gr.Blocks():
            group.accept_visitor(constructor)
        built = {setting.identifier for setting in constructor.config_value_to_ui_element}
        missing = [s.identifier for s in group.value if not s.is_hidden and s.identifier not in built]
        assert missing == [], group.name
