"""Tests for milestone world facts — pivotal quest completions mapped to
world-state sentences every NPC should know."""
import pytest


class TestMilestoneFormids:

    def test_formids_convert_to_decimal_ints(self):
        from src.world_facts import get_milestone_formids_decimal, MILESTONE_FACTS
        decimals = get_milestone_formids_decimal()
        assert len(decimals) == len(MILESTONE_FACTS)
        assert all(isinstance(d, int) for d in decimals)
        # Shadow of Steel (0002BF21) must be among the tracked milestones
        assert int("0002BF21", 16) in decimals


class TestBuildWorldFacts:

    def test_completed_milestone_yields_its_fact(self):
        from src.world_facts import build_world_facts
        shadow_of_steel = str(int("0002BF21", 16))
        result = build_world_facts({shadow_of_steel})
        assert "Prydwen" in result

    def test_identical_facts_are_deduplicated(self):
        from src.world_facts import build_world_facts
        # Airship Down and Rockets' Red Glare share the same fact sentence
        ids = {str(int("000BACFF", 16)), str(int("00043275", 16))}
        result = build_world_facts(ids)
        assert result.count("The Prydwen was destroyed") == 1

    def test_unknown_ids_ignored_and_empty_input_gives_empty_string(self):
        from src.world_facts import build_world_facts
        assert build_world_facts({"999999999"}) == ""
        assert build_world_facts(set()) == ""

    def test_prydwen_destruction_supersedes_arrival_fact(self):
        from src.world_facts import build_world_facts
        shadow_of_steel = str(int("0002BF21", 16))
        airship_down = str(int("000BACFF", 16))
        result = build_world_facts({shadow_of_steel, airship_down})
        assert "was destroyed" in result
        assert "is stationed" not in result


class TestTheGeneral:
    """Preston offers the rank when The First Step ends. Told after When Freedom Calls, every character called a
    player General who had only just met him."""

    def test_the_player_is_not_general_after_when_freedom_calls(self):
        from src.world_facts import build_world_facts
        out = build_world_facts([int("001A001C", 16)])
        assert "General" not in out and "Preston Garvey" in out and "Sanctuary" in out

    def test_the_player_is_general_after_the_first_step(self):
        from src.world_facts import build_world_facts
        assert "the player is their General" in build_world_facts([int("001A001C", 16), int("0011B36E", 16)])

    def test_the_game_is_asked_about_the_first_step(self):
        from src.world_facts import get_milestone_formids_decimal
        assert 0x11B36E in get_milestone_formids_decimal()


class TestRadiantWorldFacts:
    """Radiant conversations happen between NPCs with the player standing
    there. Facts phrased around the player's own deeds invite exactly the
    talking-about-you-in-third-person chatter the radiant prompt forbids."""

    def test_player_centric_facts_excluded_for_radiant(self):
        from src.world_facts import build_world_facts
        reunions = str(int("000229E7", 16))  # "The player tracked down and killed Kellogg..."
        assert "Kellogg" in build_world_facts({reunions})
        assert build_world_facts({reunions}, exclude_player=True) == ""

    def test_impersonal_facts_survive_for_radiant(self):
        from src.world_facts import build_world_facts
        airship_down = str(int("000BACFF", 16))  # "The Prydwen was destroyed..."
        result = build_world_facts({airship_down}, exclude_player=True)
        assert "The Prydwen was destroyed" in result

    def test_no_surviving_radiant_fact_mentions_the_player(self):
        from src.world_facts import build_world_facts, MILESTONE_FACTS
        every = {str(int(f, 16)) for f in MILESTONE_FACTS}
        assert "player" not in build_world_facts(every, exclude_player=True).lower()


class TestTheSonIsNamed:
    """After the main quest is resolved, an NPC must not ask about 'your
    missing son': the facts say Shaun was found (or is dead)."""

    def test_institutionalized_names_shaun_as_father(self):
        from src.world_facts import build_world_facts
        out = build_world_facts([int("000229EC", 16)])
        assert "been inside the Institute" in out and "Shaun" in out and "Father" in out

    def test_the_nuclear_option_says_he_is_dead_once(self):
        from src.world_facts import build_world_facts
        out = build_world_facts([int(x, 16) for x in ("000229EC", "0010C64A", "0010C64B")])
        assert out.count("is dead") == 1 and out.index("inside the Institute") < out.index("is dead")

    def test_radiant_chatter_does_not_get_them(self):
        from src.world_facts import build_world_facts
        out = build_world_facts([int("000229EC", 16), int("0010C64A", 16)], exclude_player=True)
        assert "Shaun" not in out
