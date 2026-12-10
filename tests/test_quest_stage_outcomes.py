"""A [DONE] stage must read as a goal achieved, not a goal assigned.

The stage log is written as an objective ("X has asked me to kill Y"), so
marking it [DONE] only says the objective was issued. An NPC given that text
kept treating men the player had already killed as still out there.
"""
from src.wiki.quest_context import QuestContextBuilder


WIKI = """
|stage1 = 60
|log1 = MacCready has asked me to travel to the Mass Pike Interchange to hunt down and kill the two Gunners.
|stage2 = 80
|log2 = I've arrived at the Mass Pike Interchange.
|stage3 = 110
|log3 = Speak to MacCready
"""


def test_done_stages_are_marked_as_accomplished():
    out = QuestContextBuilder()._extract_stages(WIKI, 110)

    assert "[DONE] Stage 60" in out
    assert "[CURRENT] Stage 110" in out
    assert "accomplished" in out.lower(), (
        "the stage block must state that [DONE] goals were carried out"
    )
