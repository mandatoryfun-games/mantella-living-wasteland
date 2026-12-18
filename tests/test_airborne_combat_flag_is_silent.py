"""Aboard the vertibird, an actor's combat flag is not an event.

In flight, the pilot's AI may notice a creature on the ground. Nothing
fires, but the crew received "The player is now in combat!" and "Pilot
<name> is now in combat!" and
narrated hostiles on their tail and a firefight nobody had been in. The
people in the cabin cannot perceive the flag, so nothing is said about it
either way while airborne. On the ground it is reported as before.
"""
from copy import deepcopy


def _combat_events(ctx):
    return [e for e in ctx.get_context_ingame_events() if "combat" in e.lower() or "gun" in e.lower()]


def _npc_in_combat(ctx, in_combat: bool):
    npc = deepcopy([c for c in ctx.npcs_in_conversation.get_all_characters() if not c.is_player_character][0])
    npc.is_in_combat = in_combat
    return npc


class TestAboard:

    def test_entering_combat_says_nothing(self, default_context):
        default_context.update_context(None, None, [], None, None, {}, None, None, airborne=True)
        default_context.add_or_update_characters([_npc_in_combat(default_context, True)])
        assert _combat_events(default_context) == []

    def test_leaving_combat_says_nothing(self, default_context):
        default_context.update_context(None, None, [], None, None, {}, None, None, airborne=True)
        default_context.add_or_update_characters([_npc_in_combat(default_context, True)])
        default_context.add_or_update_characters([_npc_in_combat(default_context, False)])
        assert _combat_events(default_context) == []


class TestOnTheGround:

    def test_combat_on_the_ground_is_reported_as_before(self, default_context):
        default_context.update_context(None, None, [], None, None, {}, None, None, airborne=False)
        default_context.add_or_update_characters([_npc_in_combat(default_context, True)])
        assert any("is now in combat" in e for e in _combat_events(default_context))

    def test_landing_restores_the_reports(self, default_context):
        default_context.update_context(None, None, [], None, None, {}, None, None, airborne=True)
        default_context.add_or_update_characters([_npc_in_combat(default_context, True)])
        default_context.update_context(None, None, [], None, None, {}, None, None, airborne=False)
        default_context.add_or_update_characters([_npc_in_combat(default_context, False)])
        assert any("no longer in combat" in e for e in _combat_events(default_context))
