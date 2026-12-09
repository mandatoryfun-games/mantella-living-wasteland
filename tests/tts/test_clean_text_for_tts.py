"""XTTS reads stray punctuation aloud - "..." comes out as "dot dot dot".

The ASCII form was already handled. The LLM also emits the single-character
unicode ellipsis and em dashes, which the existing patterns do not match, so
those still reached the synthesiser intact.
"""
from src.tts.xtts import XTTS


clean = XTTS._clean_text_for_tts


def test_ascii_ellipsis_still_becomes_a_pause():
    assert "..." not in clean("Speaking of... anyone need fertilizer?")


def test_unicode_ellipsis_is_removed():
    # Observed in game: "But the tarberries... they're strong this season."
    out = clean("But the tarberries… they're strong this season.")
    assert "…" not in out
    assert "tarberries" in out and "strong" in out


def test_unicode_ellipsis_at_the_start_of_a_line():
    out = clean("… Thanks.")
    assert "…" not in out
    assert out.strip().startswith("Thanks") or out.strip().startswith(",")


def test_em_and_en_dashes_are_removed():
    for dash in ("—", "–"):
        out = clean(f"I know{dash}just give me a minute.")
        assert dash not in out
        assert "minute" in out


def test_ordinary_speech_is_left_alone():
    line = "Turrets did their job. But holding ain't the same as winning."
    assert clean(line) == line
