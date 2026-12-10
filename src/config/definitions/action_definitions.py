from src.config.types.config_value import ConfigValue
from src.config.types.config_value_bool import ConfigValueBool

class ActionDefinitions:
    @staticmethod
    def get_actions_enabled_config_value() -> ConfigValue:
        description = """Whether NPCs are offered the in-game (Papyrus) actions such as Follow, Loot and Inventory.
                        That set was written for Skyrim; on Fallout 4 each handler sits behind an MCM flag that defaults to off and the mod ships no MCM config, so the NPC emits the keyword and the game does nothing.
                        Disabling this drops them from the prompt and stops NPCs prefixing dialogue with dead keywords. Mantella's own actions (ending a conversation, vision, listen) are unaffected."""
        return ConfigValueBool("actions_enabled", "Enable Game Actions", description, True)

    @staticmethod
    def get_advanced_actions_enabled_config_value() -> ConfigValue:
        description = """If enabled, LLMs with tool calling capabilities can trigger advanced in-game actions.
                        If disabled, only basic actions can be triggered by the LLM using an '[action_name]: [NPC response]' format (eg 'Follow: Lead the way')."""
        return ConfigValueBool("advanced_actions_enabled", "Advanced Actions", description, True)

