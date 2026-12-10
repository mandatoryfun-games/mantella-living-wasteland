"""The distress beacon: SKK Settlement Attack System's attacks, told
to whoever is in the conversation - one line per step, per conversation."""
import inspect

from src.distress_beacon import DistressBeacon, parse, who, KEY


class Talk:
    pass


class TestParse:

    def test_steps(self):
        assert parse(None) is None                                  # scripts before v84
        assert parse("") == ("", "", [], 0)
        assert parse("warning|Sanctuary Hills") == ("warning", "Sanctuary Hills", [], 0)
        assert parse("attack|Sanctuary Hills|Raider Psycho,Raider Scum|6") == \
            ("attack", "Sanctuary Hills", ["Raider Psycho", "Raider Scum"], 6)

    def test_who(self):
        assert who(["Raider Psycho", "Raider Scum"]) == "raiders"
        assert who(["Gunner Conscript", "Vertibird"]) == "Gunners and a vertibird"
        assert who(["Super Mutant Brute", "Mongrel"]) == "super mutants and Mongrels"
        assert who([]) == "hostiles"


class TestBeacon:

    def test_a_whole_attack_in_one_conversation(self):
        b, t = DistressBeacon(), Talk()
        assert b.observe("", t) == ""
        w = b.observe("warning|Sanctuary Hills", t)
        assert w.startswith("Distress beacon from Sanctuary Hills") and "coming soon" in w
        assert b.observe("warning|Sanctuary Hills", t) == ""         # said once
        a = b.observe("attack|Sanctuary Hills|Raider Psycho,Raider|6", t)
        assert "under attack right now by raiders - about six of them" in a
        assert b.observe("attack|Sanctuary Hills|Raider|3", t) == ""  # fewer left: no new line
        c = b.observe("", t)
        assert c.startswith("Sanctuary Hills calls the all-clear")
        assert b.observe("", t) == ""

    def test_a_new_conversation_mid_attack_hears_where_it_stands(self):
        b = DistressBeacon()
        b.observe("attack|Starlight Drive-In|Gunner|4", Talk())
        line = b.observe("attack|Starlight Drive-In|Gunner|4", Talk())
        assert "Starlight Drive-In" in line and "under attack" in line

    def test_a_new_conversation_after_the_attack_hears_nothing(self):
        b = DistressBeacon()
        t1 = Talk()
        b.observe("attack|Starlight Drive-In|Gunner|4", t1)
        b.observe("", t1)
        assert b.observe("", Talk()) == ""

    def test_old_scripts_change_nothing(self):
        b, t = DistressBeacon(), Talk()
        b.observe("warning|Abernathy Farm", t)
        assert b.observe(None, t) == ""
        assert b.observe("warning|Abernathy Farm", t) == ""

    def test_attack_without_warning_and_unnamed_place(self):
        b, t = DistressBeacon(), Talk()
        assert "one of the player's settlements" in b.observe("attack||Deathclaw|1", t)
        assert "just one left standing" in b.observe("attack||Deathclaw|1", Talk())


class TestWiring:

    def test_game_manager_reads_the_key_the_script_sends(self):
        from src import game_manager
        src = inspect.getsource(game_manager)
        assert "self.__distress_beacon.observe(" in src
        psc = open("papyrus/MantellaConversation.psc", encoding="utf-8").read()
        assert f'"{KEY}", SKKAttackState()' in psc
        assert 'GetFormFromFile(0x000800, "SKKSettlementAttackSystem.esp")' in psc
