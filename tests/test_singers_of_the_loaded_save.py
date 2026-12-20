"""A save load reports its singers before it says which playthrough it is: they are matched with that
playthrough's acts and never with another's. Driven through the manager, with the real registry and acts."""
import json
from types import SimpleNamespace

import pytest

from src import bar_singers as bsm
from src.game_manager import GameStateManager
from tests.test_bar_singers import POOL, setup

PALMER, NEWCOMER = 0x03B37F, 0x0A1B2C
OTHER = "48af6cc0"


@pytest.fixture(autouse=True)
def empty_stage():
    bsm._stage.clear()
    yield
    bsm._stage.clear()


def server(reg, bs):
    """A Mantella just started: no playthrough known."""
    gm = object.__new__(GameStateManager)
    reg.set_world("default")
    gm._GameStateManager__config = SimpleNamespace(save_folder="")
    gm._GameStateManager__told_world = None
    gm._GameStateManager__game = SimpleNamespace(
        bar_singers=lambda: bs, set_world=reg.set_world,
        register_generic_for_singer=lambda ref, name, race, gender: reg.register(ref, gender, "Human", name, POOL))
    return gm


@pytest.fixture(autouse=True)
def no_world_list(monkeypatch):
    from src import worlds
    monkeypatch.setattr(worlds, "resolve", lambda *a, **k: None)


@pytest.fixture
def game(tmp_path):
    """The first playthrough has its Elvis."""
    reg, bs = setup(tmp_path, extra_male=True)
    reg.register("03B37F", 0, "Human", "Settler", POOL)
    bs.assigned("03B37F", 0, "Human", "Settler")
    return SimpleNamespace(reg=reg, bs=bs, gm=server(reg, bs), first=acts(bs), state=tmp_path / "singers_state.json")


def acts(bs):
    return {k: v["pack"] for k, v in bs._state.items()}


def on_microphone(ref):
    return {"event": "assigned", "ref_id": ref, "name": "Settler", "race": "Human", "gender": 0}


def roster(*refs):
    return {"event": "roster", "ref_id": 0, "ref_ids": list(refs)}


def first_game(g):
    return {k: v for k, v in acts(g.bs).items() if "@" not in k}


def test_the_first_load_of_another_game_leaves_the_first_games_singers_alone(game):
    game.gm.singer_event(on_microphone(NEWCOMER))
    game.gm.singer_event(roster(NEWCOMER))
    game.gm._tell_game_world(OTHER, load_check=True)
    assert first_game(game) == game.first
    assert f"0A1B2C@{OTHER}" in acts(game.bs)
    assert json.loads(game.state.read_text())["03B37F"]["pack"] == game.first["03B37F"]


def test_the_same_settler_in_another_game_is_another_singer(game):
    """The game's own settlers have one id in every playthrough."""
    game.gm.singer_event(on_microphone(PALMER))
    game.gm.singer_event(roster(PALMER))
    game.gm._tell_game_world(OTHER, load_check=True)
    assert set(acts(game.bs)) == {"03B37F", f"03B37F@{OTHER}"}


def test_another_game_loaded_without_restarting_mantella(game):
    game.gm._tell_game_world("default", load_check=True)
    game.gm.singer_event(roster(PALMER))
    game.gm.singer_event(on_microphone(NEWCOMER))
    game.gm.singer_event(roster(NEWCOMER))
    game.gm._tell_game_world(OTHER, load_check=True)
    assert first_game(game) == game.first
    assert f"0A1B2C@{OTHER}" in acts(game.bs)


def test_the_load_check_may_come_before_the_roster(game):
    game.gm._tell_game_world("default", load_check=True)
    game.gm.singer_event(roster(PALMER))
    game.gm.singer_event(on_microphone(NEWCOMER))
    game.gm._tell_game_world(OTHER, load_check=True)
    assert game.gm.singer_event(roster(NEWCOMER)) == {"ok": True, "released": []}
    assert first_game(game) == game.first
    assert f"0A1B2C@{OTHER}" in acts(game.bs)


def test_a_singer_gone_from_the_loaded_save_still_gives_the_act_back(game):
    game.gm._tell_game_world("default", load_check=True)
    game.gm.singer_event(roster(PALMER))
    game.gm.singer_event(on_microphone(NEWCOMER))
    assert set(acts(game.bs)) == {"03B37F", "0A1B2C"}
    game.gm.singer_event(on_microphone(PALMER))
    game.gm.singer_event(roster(PALMER))
    game.gm._tell_game_world("default", load_check=True)
    assert set(acts(game.bs)) == {"03B37F"}


def test_a_microphone_given_in_the_workshop_is_taken_at_once(game):
    """Show time can be a second away: their first song must be in the folder."""
    game.gm._tell_game_world("default", load_check=True)
    game.gm.singer_event(roster(PALMER))
    assert game.gm.singer_event(on_microphone(NEWCOMER))["singer"] is True
    game.gm._tell_game_world("default")                 # a conversation starts in the same save
    assert "0A1B2C" in acts(game.bs)


def test_a_microphone_given_earlier_stays_when_another_game_is_loaded(game):
    clock = [0.0]
    game.gm._singer_inbox()._clock = lambda: clock[0]
    game.gm._tell_game_world("default", load_check=True)
    game.gm.singer_event(roster(PALMER))
    game.gm.singer_event(on_microphone(NEWCOMER))
    clock[0] = 60.0
    game.gm.singer_event(roster())
    game.gm._tell_game_world(OTHER, load_check=True)
    assert set(acts(game.bs)) == {"03B37F", "0A1B2C"}


def test_songs_are_heard_after_a_restart_in_the_middle_of_a_show(game):
    """No load, so nothing waits: the next song comes as before."""
    game.gm.singer_event({"event": "song_started", "ref_id": PALMER})
    assert game.bs.singing("03B37F")


def test_one_message_that_fails_does_not_lose_the_rest(game):
    game.gm.singer_event({"event": "assigned", "ref_id": NEWCOMER, "name": "Settler", "race": "Human", "gender": "?"})
    game.gm.singer_event(on_microphone(PALMER))
    game.gm.singer_event(roster(PALMER))
    game.gm._tell_game_world(OTHER, load_check=True)
    assert f"03B37F@{OTHER}" in acts(game.bs)
    assert game.reg.key("03B37F") == f"03B37F@{OTHER}"
