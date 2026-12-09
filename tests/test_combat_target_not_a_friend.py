"""The player is never reported as fighting their own companion.

Papyrus can report the player's combat target as the player's own
companion - even one riding in the player's own vertibird. The prompt then
said "The player is fighting <companion>.", and the NPCs believed it and
accused the player of attacking them.

No in-game event said any such thing - the events showed the companion and
the pilot entering combat with hostiles. The claim came only from GetCombatTarget(), which the engine happily
resolves to a companion.

Whoever is standing with you is not who you are shooting at. If the target
is someone in the conversation, the report is dropped.
"""
import pytest

from src.combat_context import combat_event, reset


@pytest.fixture(autouse=True)
def fresh():
    reset()


class TestAFriendIsNeverTheTarget:

    def test_a_conversation_participant_is_not_reported(self):
        assert combat_event("Piper", now=1000.0, friends=["Piper", "Pilot Kessler"]) == ""

    def test_it_is_case_and_space_insensitive(self):
        assert combat_event("  piper ", now=1000.0, friends=["Piper"]) == ""

    def test_a_real_enemy_is_still_reported(self):
        line = combat_event("Raider Psycho", now=1000.0, friends=["Piper"])
        assert "Raider Psycho" in line

    def test_no_friends_given_behaves_as_before(self):
        assert "Raider Psycho" in combat_event("Raider Psycho", now=1000.0)

    def test_an_empty_friends_list_is_safe(self):
        # Different names: the same one twice would hit the report cooldown.
        assert "Raider Psycho" in combat_event("Raider Psycho", now=1000.0, friends=[])
        assert "Feral Ghoul" in combat_event("Feral Ghoul", now=1000.0, friends=None)

    def test_a_dropped_friend_does_not_burn_the_cooldown(self):
        # Otherwise a bad companion report would silence the real enemy that
        # follows it.
        assert combat_event("Piper", now=1000.0, friends=["Piper"]) == ""
        line = combat_event("Raider Psycho", now=1000.5, friends=["Piper"])
        assert "Raider Psycho" in line


class TestTheCallerPassesTheParty:

    def test_game_manager_supplies_the_conversation_names(self):
        import inspect
        from src.game_manager import GameStateManager
        source = inspect.getsource(GameStateManager)
        idx = source.index("combat_event(")
        assert "friends" in source[idx:idx + 220]
