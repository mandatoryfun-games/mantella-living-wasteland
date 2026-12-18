"""Whisper hears "rad storm" as "red storm".

Seen in the transcript: the player said it repeatedly, it arrived as "red storm",
and NPCs argued back - until the player had to say "I said Rad Storm, not Red
Storms", which itself came through garbled. Radstorms are common enough in
Fallout 4 that this is worth correcting like a name."""
from src.stt import Transcriber


class TestRadStormCorrection:

    def _corr(self):
        return Transcriber._build_name_corrections("")

    def test_red_storm_maps_to_rad_storm(self):
        c = self._corr()
        assert "red storm" in c
        assert c["red storm"].lower() == "rad storm"

    def test_applied_to_a_sentence(self):
        t = object.__new__(Transcriber)
        t._name_corrections = self._corr()
        assert t._apply_name_corrections("Sounds like another red storm") == \
            "Sounds like another rad storm"

    def test_case_insensitive(self):
        t = object.__new__(Transcriber)
        t._name_corrections = self._corr()
        assert "rad storm" in t._apply_name_corrections("Another damn Red Storm.").lower()

    def test_plural_form_corrected(self):
        t = object.__new__(Transcriber)
        t._name_corrections = self._corr()
        out = t._apply_name_corrections("seeing more red storms").lower()
        assert "rad storm" in out and "red storm" not in out

    def test_unrelated_reds_are_left_alone(self):
        t = object.__new__(Transcriber)
        t._name_corrections = self._corr()
        for phrase in ("the red rocket", "a red dress", "Red Tourette"):
            assert t._apply_name_corrections(phrase) == phrase
