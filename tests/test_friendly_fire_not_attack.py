"""A companion's splash damage on the player is friendly fire, not an attack.

"<companion> hit the player with Missile Launcher." collapsed to
"<companion> is attacking the player." and the companion, reading that,
had to invent a reason for a line that said they were the attacker.

Rule: when the attacker is someone IN THE CONVERSATION (a companion at the
player's side by definition) and the target is the player or another such
ally, the hit is reported as the accident it is. Same cooldown key, so a
burst of splash is still one line.
"""
import pytest

from src import event_cooldown
from src.flight_events import collapse_combat


@pytest.fixture(autouse=True)
def _fresh_cooldowns(monkeypatch):
    # the module-level cooldown table would otherwise bleed between tests
    if hasattr(event_cooldown, "_last_reported"):
        monkeypatch.setattr(event_cooldown, "_last_reported", {})
    elif hasattr(event_cooldown, "reset"):
        event_cooldown.reset()


class TestAnAllyHittingThePlayer:

    def test_is_reported_as_friendly_fire_not_an_attack(self):
        out = collapse_combat(["Cait hit the player with Missile Launcher."], allies=["Cait"])
        assert len(out) == 1
        assert "is attacking" not in out[0]
        assert out[0].startswith("Cait")
        assert "friendly fire" in out[0].lower() or "accident" in out[0].lower()
        assert "not an attack" in out[0].lower()

    def test_is_case_insensitive_on_the_name(self):
        out = collapse_combat(["cait hit the player with Missile Launcher."], allies=["Cait"])
        assert "is attacking" not in out[0]

    def test_a_burst_of_splash_is_one_line(self):
        events = ["Cait hit the player with Missile Launcher."] * 4
        out = collapse_combat(events, allies=["Cait"])
        assert len(out) == 1

    def test_an_ally_hitting_another_ally_is_the_same_accident(self):
        out = collapse_combat(["Cait hit Piper with Missile Launcher."], allies=["Cait", "Piper"])
        assert "is attacking" not in out[0] and "not an attack" in out[0].lower()


class TestRealAttacksAreUntouched:

    def test_a_raider_hitting_the_player_is_still_an_attack(self):
        out = collapse_combat(["raider hit the player with Pipe Pistol."], allies=["Cait"])
        assert out == ["raider is attacking the player."]

    def test_an_ally_hitting_a_raider_is_still_an_attack(self):
        out = collapse_combat(["Cait hit raider with Missile Launcher."], allies=["Cait"])
        assert out == ["Cait is attacking raider."]

    def test_no_allies_given_behaves_as_before(self):
        out = collapse_combat(["Cait hit the player with Missile Launcher."])
        assert out == ["Cait is attacking the player."]


class TestTheGameManagerPassesTheCast:

    def test_collapse_is_called_with_the_conversation_npcs(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager)
        i = src.index("collapse_combat(ingame_events")
        call = src[i:i + 200]
        assert "allies=" in call
