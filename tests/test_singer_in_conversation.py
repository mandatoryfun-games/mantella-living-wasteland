"""A singer in a conversation whose song starts: the game refuses a singer's
lines while the song plays, so the prompt must not list them as present and
as someone to respond as, or every line written for them is generated for
nothing."""
import time

import src.bar_singers as bsm
from src.bar_singers import describe_stage, singing_ref_id


def on_stage(ref_id: str, name: str = "Palmer Flagler", singing: bool = True):
    bsm._stage.clear()
    bsm._stage.update({"ref_id": ref_id, "name": name, "stage_name": "Elvis Presley", "gender": "M",
                       "title": "I Want You", "singing": singing, "since": time.monotonic(), "ended_at": None})


def test_who_is_singing_and_that_they_cannot_talk():
    on_stage("03B37F")
    assert singing_ref_id() == "03B37F"
    line = describe_stage()
    assert "never write a line for Palmer Flagler" in line and "cannot talk" in line
    on_stage("03B37F", singing=False)
    assert singing_ref_id() == ""
    bsm._stage.clear()
    assert singing_ref_id() == ""


class TestThePromptLeavesTheSingerOut:

    def test_not_present_and_not_a_speaker_while_singing(self, default_context, another_example_skyrim_npc_character):
        default_context.npcs_in_conversation.add_or_update_character(another_example_skyrim_npc_character)
        npcs = [c for c in default_context.npcs_in_conversation.get_all_characters() if not c.is_player_character]
        singer, other = npcs[0], npcs[1]
        on_stage(singer.ref_id, name=singer.name)
        try:
            assert default_context.singing_names() == {singer.name}
            names = default_context.get_character_names_as_text(False)
            assert other.name in names and singer.name not in names
            situation = default_context.get_game_context()
            present = [l for l in situation.splitlines() if l.startswith("Present:")][0]
            assert other.name in present and singer.name not in present
            # the song ends: back in
            bsm._stage.update({"singing": False, "ended_at": time.monotonic()})
            assert singer.name in default_context.get_character_names_as_text(False)
        finally:
            bsm._stage.clear()

    def test_a_singer_alone_with_the_player_is_still_the_speaker(self, default_context):
        npc = [c for c in default_context.npcs_in_conversation.get_all_characters() if not c.is_player_character][0]
        on_stage(npc.ref_id, name=npc.name)
        try:
            assert npc.name in default_context.get_character_names_as_text(False)
        finally:
            bsm._stage.clear()

    def test_someone_else_singing_changes_nothing(self, default_context):
        npc = [c for c in default_context.npcs_in_conversation.get_all_characters() if not c.is_player_character][0]
        on_stage("FFFFFF", name="Prudence Farr")
        try:
            assert default_context.singing_names() == set()
            assert npc.name in default_context.get_character_names_as_text(False)
        finally:
            bsm._stage.clear()
