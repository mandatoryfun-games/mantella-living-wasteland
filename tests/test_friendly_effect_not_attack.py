"""A friendly actor's beneficial area effect is not an attack.

A settler robot's shield cloak (the Automatron DLC's
DLC01EnchBot_Cloak_ShieldSpell) touched the player and the listener's hit
handler reported "Automatron-831 hit the player with
DLC01EnchBot_Cloak_ShieldSpell." several times in a few seconds. An NPC
shouted "Get down!" - and wrote a diary entry about a scare that never
happened.

Rule, in BOTH hit handlers (player side and NPC side): a hit whose aggressor
is not hostile to the victim and whose source is a Spell form is a friendly
effect. It is still worth knowing (the bot went round shielding people), so
it is reported - as what it is, in Fallout words. The word "spell" never
reaches the model: it is not on brand.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
LISTENER = (ROOT / "papyrus" / "MantellaListenerScript.psc").read_text(encoding="utf-8")
EFFECT = (ROOT / "papyrus" / "MantellaEffectScript.psc").read_text(encoding="utf-8")


def _friendly_function(src: str) -> str:
    m = re.search(r"String Function FriendlyEffectEvent\(.*?EndFunction", src, re.S)
    assert m, "FriendlyEffectEvent helper missing"
    return m.group(0)


class TestBothHandlersRecogniseAFriendlyEffect:

    def test_the_helper_exists_in_both_scripts(self):
        for src in (LISTENER, EFFECT):
            _friendly_function(src)

    def test_it_checks_hostility_and_that_the_source_is_a_spell_form(self):
        for src in (LISTENER, EFFECT):
            fn = _friendly_function(src)
            assert "as Spell" in fn
            assert "IsHostileToActor" in fn

    def test_both_hit_handlers_ask_it_before_reporting_a_hit(self):
        for src in (LISTENER, EFFECT):
            handler = src[src.index("Event OnHit("):]
            handler = handler[:handler.index("EndEvent")]
            assert "FriendlyEffectEvent(" in handler
            # the friendly branch comes before the generic "hit ... with" emit
            assert handler.index("FriendlyEffectEvent(") < handler.index('" hit ')


class TestTheWordingIsFallout:

    def test_the_event_is_a_field_not_a_hit(self):
        for src in (LISTENER, EFFECT):
            fn = _friendly_function(src)
            assert "field washed over" in fn

    def test_the_word_spell_never_reaches_the_model(self):
        # every string literal the helper emits is free of "spell"
        for src in (LISTENER, EFFECT):
            fn = _friendly_function(src)
            literals = re.findall(r'"([^"]*)"', fn)
            assert literals
            for lit in literals:
                assert "spell" not in lit.lower(), lit

    def test_the_effect_name_is_cleaned_of_editor_id_noise(self):
        # "DLC01EnchBot_Cloak_ShieldSpell" -> "Shield"
        for src in (LISTENER, EFFECT):
            m = re.search(r"String Function FieldName\(.*?EndFunction", src, re.S)
            assert m, "FieldName helper missing"
            fn = m.group(0)
            assert "Cloak_" in fn and "Spell$" in fn
            assert '"protective"' in fn      # the fallback when nothing readable is left
