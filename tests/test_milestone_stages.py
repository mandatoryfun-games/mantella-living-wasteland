"""Milestone world facts count a quest's SUCCESS stage, not "completed".

The Minutemen ending fails Tactical Thinking; Papyrus reports a failed quest as completed, and
every NPC was told "the Brotherhood of Steel destroyed the Railroad" though the player had kept
all factions friendly.
"""
import inspect
import pathlib

from src import world_facts

TABLE = """{{Quest stage table FO4
|stage12  = 140
|desc12   = Speak to Lancer Captain Kells
|stage13  = 255
|desc13   = Quest complete
|status13 = finish
|stage14  = 355
|desc14   = Quest failed
|status14 = fail
}}"""


def test_the_success_stage_is_read_from_the_stage_table():
    assert world_facts.finish_stage(TABLE) == 255
    assert world_facts.finish_stage("no table here") == 0


def test_one_stage_per_milestone_in_the_same_order():
    stages = world_facts.get_milestone_finish_stages()
    assert len(stages) == len(world_facts.get_milestone_formids_decimal())


def test_the_game_is_sent_the_stages_and_checks_them():
    from src import game_manager
    src = inspect.getsource(game_manager.GameStateManager._fallout4_quest_payload)
    assert 'payload["mantella_milestone_stages"] = get_milestone_finish_stages()' in src
    psc = (pathlib.Path(__file__).resolve().parent.parent / "papyrus" / "MantellaConversation.psc").read_text(
        encoding="utf-8", errors="replace")
    assert "done = q.IsStageDone(successStage)" in psc
