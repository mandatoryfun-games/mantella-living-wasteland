"""One memory per playthrough (src/worlds.py): the world is the id the save made for itself, used as sent.
Nothing else - the player's name, the game day, the world used last - decides it."""
import json
import re
from types import SimpleNamespace

from src import worlds


def world(tmp_path, token):
    return worlds.resolve(tmp_path, token)[0]


class TestTheSavesOwnId:

    def test_the_id_is_used_as_sent(self, tmp_path):
        assert world(tmp_path, "3f9a0c1e5b7d42a8916e0b2c4d6f8a10") == "3f9a0c1e5b7d42a8916e0b2c4d6f8a10"

    def test_any_id_is_only_a_label(self, tmp_path):
        # an id from before saves made their own keeps working, whatever it reads like
        assert world(tmp_path, "default") == "default"
        assert world(tmp_path, "sebastian1a2b3c4d") == "sebastian1a2b3c4d"

    def test_the_game_handing_an_id_back_in_another_casing_is_the_same_world(self, tmp_path):
        # Papyrus keeps one casing per string for the whole game: "default" can come back "Default"
        assert world(tmp_path, "Default") == world(tmp_path, "default") == "default"
        assert world(tmp_path, "3F9A0C1E") == "3f9a0c1e"

    def test_two_playthroughs_never_share_a_world(self, tmp_path):
        a, b = world(tmp_path, "aaaa1111"), world(tmp_path, "bbbb2222")
        assert a != b
        assert world(tmp_path, "aaaa1111") == a                    # a later save of the first one

    def test_a_save_without_an_id_gets_a_new_one_every_time(self, tmp_path):
        made = {world(tmp_path, "") for _ in range(5)}
        assert len(made) == 5
        assert all(re.fullmatch(r"[0-9a-f]{32}", w) for w in made)
        assert "default" not in made

    def test_only_letters_and_digits_are_kept(self, tmp_path):
        assert world(tmp_path, "ab-12/cd") == "ab12cd"

    def test_the_register_lists_each_world_once(self, tmp_path):
        for token in ("aaaa1111", "AAAA1111", "bbbb2222"):
            world(tmp_path, token)
        assert set(json.loads((tmp_path / "worlds.json").read_text(encoding="utf-8"))["worlds"]) == {"aaaa1111", "bbbb2222"}


def _gm(tmp_path):
    from src.game_manager import GameStateManager
    gm = object.__new__(GameStateManager)
    gm._GameStateManager__config = SimpleNamespace(save_folder=str(tmp_path))
    return gm


class TestTheServer:

    def test_a_conversation_start_is_filed_under_the_sent_id(self, tmp_path):
        assert _gm(tmp_path)._world_for({"mantella_worldid": "aaaa1111"}) == "aaaa1111"

    def test_a_broken_register_never_changes_the_world(self, tmp_path, monkeypatch):
        def broken(*a):
            raise OSError("disk full")
        monkeypatch.setattr(worlds, "resolve", broken)
        assert _gm(tmp_path)._world_for({"mantella_worldid": "aaaa1111"}) == "aaaa1111"
        assert re.fullmatch(r"[0-9a-f]{32}", _gm(tmp_path)._world_for({"mantella_worldid": ""}))

    def test_the_idle_check_says_which_playthrough_before_any_conversation(self, tmp_path):
        gm = _gm(tmp_path)
        seen = []
        gm._GameStateManager__talk = None
        gm._GameStateManager__last_world_id = "default"
        gm._GameStateManager__world_known = False
        gm._GameStateManager__attack_log = SimpleNamespace(observe=lambda raw, day, w: seen.append(w))
        gm._GameStateManager__radio_contacts = SimpleNamespace(snapshot=lambda: {})
        gm._GameStateManager__game = None
        gm._GameStateManager__incoming_calls = SimpleNamespace(
            decide=lambda *a, **kw: seen.append(a[-1]))
        gm.incoming_check({"mantella_worldid": "aaaa1111", "mantella_skk_attack": "", "mantella_game_days": 5.0})
        assert seen == ["aaaa1111", "aaaa1111"]                     # the attack log, then the call decision

    def test_the_idle_check_never_moves_a_running_conversation_to_another_world(self, tmp_path):
        gm = _gm(tmp_path)
        gm._GameStateManager__talk = object()
        gm._GameStateManager__last_world_id = "aaaa1111"
        gm._GameStateManager__world_known = True
        gm._GameStateManager__attack_log = None
        gm._GameStateManager__radio_contacts = SimpleNamespace(snapshot=lambda: {})
        gm.incoming_check({"mantella_worldid": "bbbb2222", "mantella_skk_attack": ""})
        assert gm._GameStateManager__last_world_id == "aaaa1111"

    def test_the_news_waits_for_the_idle_check_to_name_the_playthrough(self, tmp_path):
        gm = _gm(tmp_path)
        gm._GameStateManager__talk = None
        gm._GameStateManager__last_world_id = "default"
        gm._GameStateManager__world_known = False
        gm._GameStateManager__attack_log = None
        gm._GameStateManager__radio_contacts = SimpleNamespace(snapshot=lambda: {})
        gm._GameStateManager__game = None
        gm._GameStateManager__incoming_calls = SimpleNamespace(decide=lambda *a, **kw: None)
        assert gm.loaded_world() is None
        gm.incoming_check({"mantella_worldid": "AAAA1111"})
        assert gm.loaded_world() == "aaaa1111"

    def test_the_news_asks_the_newest_manager_which_playthrough_is_loaded(self, tmp_path):
        # a settings change rebuilds the manager: the news run, started by the first one, must not keep
        # asking the old one (it would wait an hour, or air the playthrough that was loaded before)
        from src.radio_news import broadcast
        first, second = _gm(tmp_path), _gm(tmp_path)
        for gm in (first, second):
            gm._GameStateManager__last_world_id = "default"
            gm._GameStateManager__world_known = False
        broadcast.set_world_source(first.loaded_world)
        broadcast.set_world_source(second.loaded_world)
        first._GameStateManager__last_world_id, first._GameStateManager__world_known = "aaaa1111", True
        assert broadcast.world_now() is None
        second._GameStateManager__last_world_id, second._GameStateManager__world_known = "bbbb2222", True
        assert broadcast.world_now() == "bbbb2222"
