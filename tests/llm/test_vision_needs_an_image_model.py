"""A look is never sent to a model that takes no images.

With a text-only model configured, a vision keyword made OpenRouter answer 404 "No endpoints found that support image input" and
the turn had to retry with an empty reply first. The catalogue says which
models accept images; the client remembers it and drops the look instead.
"""
import inspect

from src.llm.client_base import ClientBase


class TestTheCatalogueDecides:

    def setup_method(self):
        self._known = set(ClientBase.known_models)
        self._vision = set(ClientBase.vision_capable_models)
        ClientBase.known_models.clear()
        ClientBase.vision_capable_models.clear()

    def teardown_method(self):
        ClientBase.known_models.clear(); ClientBase.known_models.update(self._known)
        ClientBase.vision_capable_models.clear(); ClientBase.vision_capable_models.update(self._vision)

    def test_a_listed_text_only_model_is_refused(self):
        ClientBase.known_models.update({"meta-llama/llama-3.3-70b-instruct", "anthropic/claude-sonnet-5"})
        ClientBase.vision_capable_models.add("anthropic/claude-sonnet-5")
        assert ClientBase.model_takes_images("meta-llama/llama-3.3-70b-instruct") is False
        assert ClientBase.model_takes_images("anthropic/claude-sonnet-5") is True

    def test_an_unlisted_model_is_not_refused(self):
        # A custom endpoint fetches no catalogue; nothing is known, nothing is blocked.
        assert ClientBase.model_takes_images("local/whatever") is True
        assert ClientBase.model_takes_images(None) is True

    def test_the_streaming_call_drops_the_look_before_attaching(self):
        src = inspect.getsource(ClientBase.streaming_call)
        i_gate = src.index("not self.model_takes_images(")
        i_attach = src.index("add_image_to_messages(")
        assert i_gate < i_attach
        assert "self._enable_vision_next_call = False" in src[i_gate:i_attach]

    def test_the_catalogue_loop_records_it(self):
        # Read as text: another test module patches get_model_list on the class.
        import pathlib
        src = (pathlib.Path(__file__).resolve().parents[2] / "src" / "llm" / "client_base.py").read_text(encoding="utf-8")
        src = src[src.index("def get_model_list("):]
        assert "ClientBase.known_models.add(model.id)" in src
        assert "ClientBase.vision_capable_models.add(model.id)" in src


class TestASeparateVisionModelIsNotGated:

    def test_the_gate_only_applies_when_the_picture_goes_to_the_main_model(self):
        # With a separate vision model configured, the gate must not fire
        # against the main model, which only ever receives text.
        src = inspect.getsource(ClientBase.streaming_call)
        assert "describes_separately" in src
        i_flag = src.index("picture_to_main_model = not (")
        i_gate = src.index("not self.model_takes_images(")
        assert i_flag < i_gate
        assert "picture_to_main_model" in src[i_gate - 200:i_gate]

    def test_the_image_client_says_which_mode_it_is_in(self):
        from src.llm.image_client import ImageClient
        assert isinstance(ImageClient.__dict__["describes_separately"], property)
