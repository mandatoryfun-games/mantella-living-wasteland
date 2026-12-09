import pytest
from src.llm.function_client import FunctionClient
from src.llm.message_thread import message_thread
from src.conversation.context import Context
from src.config.config_loader import ConfigLoader
from src.actions.function_manager import FunctionManager
from src.llm.messages import UserMessage
from src.llm.message_thread import message_thread

def test_check_for_actions_no_function_needed(default_function_client: FunctionClient, sample_message_thread_no_function_needed: message_thread, default_context: Context):
    """
    Tests that check_for_actions returns None when no function should be called
    """
    tools = FunctionManager.generate_context_aware_tools(default_context)
    result = default_function_client.check_for_actions(sample_message_thread_no_function_needed, tools)
    
    # No functions should be called when not prompted
    assert result is None


def test_function_client_initialization(default_config: ConfigLoader):
    """
    Tests that FunctionClient initializes correctly with proper config values
    """    
    FunctionManager.load_all_actions()
    client = FunctionClient(default_config, "GPT_SECRET_KEY.txt", "FUNCTION_SECRET_KEY.txt")
    
    assert client is not None


def test_function_client_uses_separate_config(default_config: ConfigLoader):
    """
    Tests that FunctionClient uses its own config values, not the main LLM config
    """
    # Set different values for main LLM and function LLM
    default_config.llm_api = 'https://main-api.example.com/v1'
    default_config.llm = 'main-model'
    default_config.function_llm_api = 'https://function-api.example.com/v1'
    default_config.function_llm = 'function-model'
    default_config.function_llm_params = {"temperature": 0.3}
    
    FunctionManager.load_all_actions()
    client = FunctionClient(default_config, "GPT_SECRET_KEY.txt", "FUNCTION_SECRET_KEY.txt")
    
    # Verify function client uses function-specific config
    assert client.model_name == default_config.function_llm
    assert client.model_name != default_config.llm


def test_check_for_actions_with_empty_tools(default_function_client: FunctionClient, sample_message_thread_no_function_needed: message_thread):
    """
    Tests that check_for_actions handles empty tools list gracefully
    """
    result = default_function_client.check_for_actions(sample_message_thread_no_function_needed, [])
    
    assert result is None


