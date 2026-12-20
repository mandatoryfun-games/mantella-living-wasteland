"""Linked memory ships on: a new config writes facts and replies use them. It still needs a "memory" model in
data/model_table.json, which setup writes."""
import types

from src.config.definitions.prompt_definitions import PromptDefinitions
from src.remember.graph_writer import graph_mode


def test_a_new_config_writes_and_uses_linked_memory():
    default = PromptDefinitions.get_memory_graph_config_value().default_value
    assert default == "Write and use"
    assert graph_mode(types.SimpleNamespace(memory_graph=default)) == "use"


def test_turning_it_off_is_still_respected():
    assert graph_mode(types.SimpleNamespace(memory_graph="Off")) == "off"
