"""The system prompt goes out cached for Anthropic models on OpenRouter.

A long conversation sends several thousand input tokens per request, nearly
all of it the same system prompt re-sent every turn. Marking the prompt
with cache_control lets Anthropic serve the repeat at a tenth of the price.
"""
import copy
import inspect

from src.llm.prompt_caching import apply_cache_control, describe_cache_usage, wants_cache_control

OR = "https://openrouter.ai/api/v1"


def _thread():
    return [
        {"role": "system", "content": "You are Cait. " * 50},
        {"role": "user", "content": "Hello."},
        {"role": "assistant", "content": "Cait: What."},
        {"role": "user", "content": "How are you?"},
        {"role": "assistant", "content": "Cait: Fine."},
        {"role": "user", "content": "What's the plan?"},
    ]


class TestWhoGetsIt:

    def test_anthropic_on_openrouter(self):
        assert wants_cache_control("anthropic/claude-sonnet-5", OR)

    def test_other_models_on_openrouter_do_not(self):
        assert not wants_cache_control("meta-llama/llama-3.3-70b-instruct", OR)

    def test_anthropic_elsewhere_does_not(self):
        assert not wants_cache_control("anthropic/claude-sonnet-5", "http://192.168.1.30:5001/v1")

    def test_missing_values(self):
        assert not wants_cache_control(None, OR)
        assert not wants_cache_control("anthropic/claude-sonnet-5", None)


class TestTheBreakpoints:

    def test_system_prompt_is_marked(self):
        out = apply_cache_control(_thread(), "anthropic/claude-sonnet-5", OR)
        system = out[0]["content"]
        assert isinstance(system, list) and len(system) == 1
        assert system[0]["type"] == "text"
        assert system[0]["text"].startswith("You are Cait.")
        assert system[0]["cache_control"] == {"type": "ephemeral"}

    def test_the_previous_user_turn_is_marked_and_the_current_one_is_not(self):
        out = apply_cache_control(_thread(), "anthropic/claude-sonnet-5", OR)
        assert out[3]["content"][0]["cache_control"] == {"type": "ephemeral"}
        assert out[3]["content"][0]["text"] == "How are you?"
        assert out[5]["content"] == "What's the plan?"
        # nothing else touched
        assert out[1]["content"] == "Hello."
        assert out[2]["content"] == "Cait: What."
        assert out[4]["content"] == "Cait: Fine."

    def test_at_most_two_breakpoints(self):
        out = apply_cache_control(_thread(), "anthropic/claude-sonnet-5", OR)
        marks = sum(1 for m in out if isinstance(m["content"], list)
                    for b in m["content"] if "cache_control" in b)
        assert marks == 2

    def test_first_turn_marks_only_the_system_prompt(self):
        out = apply_cache_control(_thread()[:2], "anthropic/claude-sonnet-5", OR)
        assert isinstance(out[0]["content"], list)
        assert out[1]["content"] == "Hello."

    def test_content_already_in_blocks_keeps_its_blocks(self):
        msgs = [{"role": "system", "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]},
                {"role": "user", "content": "hi"}]
        out = apply_cache_control(msgs, "anthropic/claude-sonnet-5", OR)
        blocks = out[0]["content"]
        assert [b["text"] for b in blocks] == ["a", "b"]
        assert "cache_control" not in blocks[0]
        assert blocks[1]["cache_control"] == {"type": "ephemeral"}

    def test_a_tool_calling_turn_is_left_alone(self):
        msgs = [{"role": "system", "content": "s"},
                {"role": "user", "content": "look", "tool_calls": [{"id": "x"}]},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "x"}]},
                {"role": "user", "content": "now"}]
        out = apply_cache_control(msgs, "anthropic/claude-sonnet-5", OR)
        assert out[1]["content"] == "look"

    def test_the_input_is_not_mutated(self):
        msgs = _thread()
        before = copy.deepcopy(msgs)
        apply_cache_control(msgs, "anthropic/claude-sonnet-5", OR)
        assert msgs == before

    def test_other_models_get_the_same_object_back(self):
        msgs = _thread()
        assert apply_cache_control(msgs, "meta-llama/llama-3.3-70b-instruct", OR) is msgs


class TestUsageLine:

    def test_reports_reads_and_writes(self):
        usage = {"prompt_tokens": 7012,
                 "prompt_tokens_details": {"cached_tokens": 6800, "cache_write_tokens": 0}}
        assert describe_cache_usage(usage) == "Input 7012 tokens: 6800 read from cache, 0 written to it"

    def test_reports_nothing_cached(self):
        usage = {"prompt_tokens": 7012, "prompt_tokens_details": {"cached_tokens": 0}}
        assert describe_cache_usage(usage) == "Input 7012 tokens, none from cache"

    def test_silent_without_details(self):
        assert describe_cache_usage(None) is None
        assert describe_cache_usage({"prompt_tokens": 12}) is None

    def test_works_on_sdk_style_objects(self):
        class D: cached_tokens = 100; cache_write_tokens = 5
        class U: prompt_tokens = 300; prompt_tokens_details = D()
        assert describe_cache_usage(U()) == "Input 300 tokens: 100 read from cache, 5 written to it"


class TestWiring:

    def test_both_request_paths_apply_it(self):
        from src.llm import client_base
        src = inspect.getsource(client_base.ClientBase)
        assert src.count("apply_cache_control(openai_messages,") == 2

    def test_openrouter_is_asked_for_usage(self):
        from src.llm import client_base
        src = inspect.getsource(client_base.ClientBase.__init__)
        assert "'usage', {'include': True}" in src
