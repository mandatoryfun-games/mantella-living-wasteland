"""Goodbyes should be spoken, not drawn from a hat.

The farewell was picked at random from a comma-separated config list, so
across a session the same forty phrases cycle round and it starts to sound
like a menu. A goodbye
is also exactly where context matters - parting mid-quest, after a fight,
or hanging up a radio call should not sound identical.

The LLM writes it instead, with the static list kept as the fallback for
when the model is unreachable or slow - a conversation must always be able
to end.
"""
from src.goodbye import GOODBYE_INSTRUCTION, choose_goodbye


class TestGeneratedGoodbye:

    def test_uses_the_generated_line(self):
        said = choose_goodbye(lambda: "Mind how you go, Nate.",
                              fallback="Safe travels, Watch yourself")
        assert said == "Mind how you go, Nate."

    def test_falls_back_when_the_model_returns_nothing(self):
        said = choose_goodbye(lambda: "", fallback="Safe travels, Watch yourself")
        assert said in ("Safe travels", "Watch yourself")

    def test_falls_back_when_the_model_raises(self):
        def boom():
            raise RuntimeError("no connection")
        said = choose_goodbye(boom, fallback="Safe travels, Watch yourself")
        assert said in ("Safe travels", "Watch yourself")

    def test_a_rambling_reply_is_trimmed_to_one_line(self):
        # It is a parting line, not a speech - and the game waits on its
        # duration before ending the conversation.
        rambling = ("Well now, that's a shame you're off already. " * 6)
        said = choose_goodbye(lambda: rambling, fallback="Safe travels")
        assert len(said) <= 160

    def test_quotes_and_narration_are_stripped(self):
        said = choose_goodbye(lambda: '"Take care out there."', fallback="Safe travels")
        assert said == "Take care out there."

    def test_the_instruction_asks_for_one_short_line(self):
        lowered = GOODBYE_INSTRUCTION.lower()
        assert "goodbye" in lowered or "parting" in lowered or "leaving" in lowered
        assert "one" in lowered or "short" in lowered

    def test_no_fallback_configured_still_returns_something(self):
        assert choose_goodbye(lambda: "", fallback="").strip()
