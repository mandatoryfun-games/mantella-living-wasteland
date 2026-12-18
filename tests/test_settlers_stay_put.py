"""Settlers do not plan trips they can never take.

A settler's only framing was "X works as a farmer at this settlement", so
the model reached for the most natural conversational move - a plan:
run drills at the old warehouse, make a run to Starlight, ride shotgun
on the next supply trip. The game will never make any of it happen.

Rule: when a settler is in the conversation, the prompt says why they
stay - the wasteland is dangerous and they are content here - and that
nothing they plan happens outside the settlement. Companions and the
pilot travel with the player and are untouched; a provisioner walks the
routes and is excluded too.
"""
from src.http.communication_constants import communication_constants as cc

STAY = "never leave the settlement"


def _npc(ctx):
    return next(c for c in ctx.npcs_in_conversation.get_all_characters() if not c.is_player_character)


class TestSettlersAreRooted:

    def test_a_settler_with_a_job_gets_the_worldview(self, default_context):
        _npc(default_context).set_custom_character_value("mantella_actor_job", "farmer")
        out = default_context.get_game_context()
        assert STAY in out
        low = out.lower()
        assert "dangerous" in low and ("content" in low or "happy" in low)
        assert "never offer to come along" in low or "never offer to go along" in low

    def test_plans_are_confined_to_the_settlement(self, default_context):
        _npc(default_context).set_custom_character_value("mantella_actor_job", "guard")
        out = default_context.get_game_context()
        assert "inside this settlement" in out.lower()

    def test_a_companion_with_a_job_is_not_rooted(self, default_context):
        npc = _npc(default_context)
        npc.set_custom_character_value("mantella_actor_job", "guard")
        npc.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, True)
        assert STAY not in default_context.get_game_context()

    def test_a_provisioner_walks_the_routes(self, default_context):
        _npc(default_context).set_custom_character_value("mantella_actor_job", "provisioner")
        assert STAY not in default_context.get_game_context()

    def test_no_settler_no_line(self, default_context):
        assert STAY not in default_context.get_game_context()
