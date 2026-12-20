"""Whisper's prompt: who is here, where, and the words of the game's world."""
from src.conversation.conversation import FALLOUT4_STT_WORDS, mic_prompt


class TestTheWhisperPrompt:

    def test_names_and_the_place_first_then_the_games_words(self):
        """"I've been eating mirelurk" was heard as "Myelux": nothing told Whisper the word exists."""
        p = mic_prompt(["Pilot Oakes", "Curie"], "Kingsport Lighthouse", "Vault-Tec, Nuka-Cola", True, 900)
        assert p.startswith("Pilot Oakes, Curie, Kingsport Lighthouse. mirelurk, deathclaw")
        assert "Vault-Tec" in p and p.count("Nuka-Cola") == 1
        assert all(word in p for word in ("power armor", "vertibird", "stimpak", "super mutant"))

    def test_a_name_in_the_vocabulary_is_not_repeated(self):
        assert mic_prompt(["Curie"], "Sanctuary", "Curie, Piper", True, 900).count("Curie") == 1

    def test_skyrim_gets_none_of_them(self):
        p = mic_prompt(["Lydia"], "Whiterun", "Skyrim, Jarl", False, 900)
        assert p == "Lydia, Whiterun. Skyrim, Jarl"

    def test_the_cut_falls_on_a_term(self):
        p = mic_prompt(["Curie"], "Sanctuary", ", ".join(f"word{i}" for i in range(200)), True, 300)
        assert len(p) <= 300 and not p.endswith(",") and p.startswith("Curie, Sanctuary. mirelurk")
