"""There is one list of who counts as a companion, not two that disagree.

Found by code review. game_manager carried its own copy with
'macready' and 'robert macready' - ONE c - while the in-game display name
is "MacCready", which casefolds to 'maccready'. So the check at
game_manager.py:1486 has never matched him, silently, for as long as the
list has existed. The radio contact book then grew a second copy with the
correct spelling, which is what exposed the first.

Two lists of the same thing drift. There is now one.
"""
from src.radio_contacts import _COMPANIONS, is_known_companion


class TestTheListIsShared:

    def test_game_manager_uses_the_same_object(self):
        from src.game_manager import GameStateManager
        assert GameStateManager._COMPANIONS is _COMPANIONS

    def test_there_is_no_second_literal_list(self):
        import pathlib
        repo = pathlib.Path(__file__).resolve().parent.parent
        source = (repo / "src/game_manager.py").read_text(encoding="utf-8")
        assert "'cait', 'codsworth'" not in source
        assert '"cait", "codsworth"' not in source


class TestTheSpellingThatWasWrong:

    def test_maccready_is_recognised(self):
        # The in-game display name, casefolded. The old list had one c.
        assert is_known_companion("MacCready")
        assert is_known_companion("maccready")

    def test_his_full_names_too(self):
        assert is_known_companion("Robert MacCready")
        assert is_known_companion("Robert Joseph MacCready")

    def test_the_check_in_game_manager_now_matches_him(self):
        from src.game_manager import GameStateManager
        assert "maccready" in GameStateManager._COMPANIONS


class TestNobodyWasLostInTheMerge:

    def test_every_name_the_old_list_had_still_matches(self):
        for name in ("cait", "codsworth", "curie", "danse", "paladin danse",
                     "deacon", "dogmeat", "hancock", "john hancock",
                     "nick valentine", "piper", "piper wright",
                     "preston garvey", "strong", "x6-88", "ada",
                     "longfellow", "old longfellow", "gage", "porter gage"):
            assert is_known_companion(name), name

    def test_a_non_companion_is_still_rejected(self):
        for name in ("DiMA", "Carmen York", "Kellogg", "", None):
            assert not is_known_companion(name)
