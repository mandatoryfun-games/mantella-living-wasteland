"""The server serves the playthrough loaded last.

Every save of a playthrough carries the same world id, so reloading one is untouched. Loading another (a new
game, another character) moves the server to it: what it held in memory for the one before (the running
conversation, the game's own dialogue capture, companion affinity, the player's last character) is let go, so
nothing is carried from one playthrough into the next, and the newly loaded one works at once: a second new game
in one session opens the open mic at its vault exit like the first would have.
"""
from unittest.mock import MagicMock, patch

import pytest

from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as comm_consts
from src.config.definitions.game_definitions import GameEnum

KEY_WORLD = comm_consts.KEY_STARTCONVERSATION_WORLDID
COMPLETED = comm_consts.KEY_REPLYTTYPE_STARTCONVERSATIONCOMPLETED


def _actor(base_id, is_player):
    return {
        comm_consts.KEY_ACTOR_BASEID: base_id, comm_consts.KEY_ACTOR_REFID: base_id,
        comm_consts.KEY_ACTOR_NAME: f"Actor{base_id}", comm_consts.KEY_ACTOR_GENDER: 0,
        comm_consts.KEY_ACTOR_RACE: "[Race <HumanRace (00013746)>]", comm_consts.KEY_ACTOR_ISPLAYER: is_player,
        comm_consts.KEY_ACTOR_ISENEMY: False, comm_consts.KEY_ACTOR_ISINCOMBAT: False,
        comm_consts.KEY_ACTOR_RELATIONSHIPRANK: 0,
        comm_consts.KEY_ACTOR_VOICETYPE: "[VoiceType <MaleEvenToned (00013AD2)>]",
    }


def _start(world, *npcs, player=True):
    actors = ([_actor(0, True)] if player else []) + [_actor(n, False) for n in npcs]
    return {
        comm_consts.KEY_REQUESTTYPE: comm_consts.KEY_REQUESTTYPE_STARTCONVERSATION,
        comm_consts.KEY_ACTORS: actors,
        comm_consts.KEY_CONTEXT: {comm_consts.KEY_CONTEXT_LOCATION: "Sanctuary", comm_consts.KEY_CONTEXT_TIME: 12,
                                  comm_consts.KEY_CONTEXT_INGAMEEVENTS: []},
        comm_consts.KEY_INPUTTYPE: comm_consts.KEY_INPUTTYPE_TEXT,
        KEY_WORLD: world,
    }


def _make(tmp_path, game=GameEnum.FALLOUT4):
    config = MagicMock()
    config.game.base_game = game
    config.save_folder = str(tmp_path)
    config.automatic_greeting = True
    config.narration_handling = "use_narrator"
    return GameStateManager(MagicMock(), MagicMock(), config, {"alpha2": "en", "language": "English", "hello": "Hello"},
                            MagicMock(), "STT_SECRET_KEY.txt", "GPT_SECRET_KEY.txt")


@pytest.fixture
def conversations():
    with patch("src.game_manager.Conversation") as made:
        made.side_effect = lambda *a, **kw: MagicMock()
        yield made


@pytest.fixture
def server(tmp_path):
    return _make(tmp_path)


def _running(gm):
    return gm._GameStateManager__talk


def _finish(gm):
    gm._GameStateManager__talk = None


class TestConversations:
    def test_every_save_of_the_playthrough_keeps_working(self, server, conversations):
        assert server.start_conversation(_start("aaaa", 100))[comm_consts.KEY_REPLYTYPE] == COMPLETED
        _finish(server)
        assert server.start_conversation(_start("aaaa", 200))[comm_consts.KEY_REPLYTYPE] == COMPLETED

    def test_a_new_playthrough_is_served_at_once(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        assert server.start_conversation(_start("bbbb", 200))[comm_consts.KEY_REPLYTYPE] == COMPLETED
        assert server.loaded_world() == "bbbb"

    def test_the_same_npc_does_not_continue_the_old_playthroughs_conversation(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        old = _running(server)
        assert server.start_conversation(_start("bbbb", 100))[comm_consts.KEY_REPLYTYPE] == COMPLETED
        old.end.assert_called_once()
        assert _running(server) is not old

    def test_a_radiant_start_in_the_new_playthrough_runs(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        assert server.start_conversation(_start("bbbb", 200, 300, player=False))[comm_consts.KEY_REPLYTYPE] == COMPLETED

    def test_going_back_to_the_first_playthrough_works(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        server.start_conversation(_start("bbbb", 200))
        _finish(server)
        assert server.start_conversation(_start("aaaa", 100))[comm_consts.KEY_REPLYTYPE] == COMPLETED
        assert server.loaded_world() == "aaaa"

    def test_the_first_save_with_no_id_owns_the_id_it_was_given(self, server, conversations):
        reply = server.start_conversation(_start("", 100))
        given = reply[KEY_WORLD]
        assert given
        _finish(server)
        assert server.start_conversation(_start(given, 100))[comm_consts.KEY_REPLYTYPE] == COMPLETED

    def test_other_games_keep_their_own_worlds(self, tmp_path, conversations):
        gm = _make(tmp_path, game="Skyrim")
        gm.start_conversation(_start("aaaa", 100))
        _finish(gm)
        assert gm.start_conversation(_start("bbbb", 200))[comm_consts.KEY_REPLYTYPE] == COMPLETED


class TestWhatIsLetGo:
    def test_the_player_character_of_the_old_playthrough_is_not_handed_on(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        server._GameStateManager__last_player_character = MagicMock(name="the old player")
        server.incoming_check({KEY_WORLD: "bbbb"})
        assert server._GameStateManager__last_player_character is None

    def test_a_reload_keeps_the_player_character(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        kept = server._GameStateManager__last_player_character = MagicMock(name="the player")
        server.incoming_check({KEY_WORLD: "aaaa"})
        assert server._GameStateManager__last_player_character is kept

    def test_companion_scores_start_over(self, server, conversations):
        """The old game's approval scores against the new game's would read as companions reacting."""
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        tracker = server._GameStateManager__affinity_tracker
        tracker.observe("Piper", "0001", 500, now=0.0)
        server.incoming_check({KEY_WORLD: "bbbb"})
        assert server._GameStateManager__affinity_tracker.observe("Piper", "0001", 100, now=999.0) == ""

    def test_the_old_dialogue_capture_is_closed_and_none_is_filed_under_it(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        capture = server._GameStateManager__subtitle_capture = MagicMock()
        capture.ingest.return_value = 1
        server.incoming_check({KEY_WORLD: "bbbb"})
        capture.stop.assert_called_once()
        assert server.ingest_subtitles([{"text": "a line"}]) == 0
        capture.ingest.assert_not_called()

    def test_a_reload_keeps_the_dialogue_capture(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        capture = server._GameStateManager__subtitle_capture = MagicMock()
        capture.ingest.return_value = 1
        server.incoming_check({KEY_WORLD: "aaaa"})
        capture.stop.assert_not_called()
        assert server.ingest_subtitles([{"text": "a line"}]) == 1


class TestIdleRequests:
    def test_the_vault_exit_of_a_second_new_game_opens_the_mic(self, server, conversations):
        """Two new games in one session: the second one's vault exit is heard."""
        from src.live_link import live_link
        server.load_check({KEY_WORLD: "aaaa", "mantella_game_days": 0.45, comm_consts.KEY_PROLOGUE_OVER: False})
        server.load_check({KEY_WORLD: "bbbb", "mantella_game_days": 0.45, comm_consts.KEY_PROLOGUE_OVER: False})
        assert live_link.prologue_over is False
        server.incoming_check({KEY_WORLD: "bbbb", comm_consts.KEY_PROLOGUE_OVER: True})
        assert live_link.prologue_over is True

    def test_an_idle_check_from_a_new_playthrough_ends_the_running_conversation(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        old = _running(server)
        server.incoming_check({KEY_WORLD: "bbbb"})
        assert _running(server) is None
        old.end.assert_called_once()

    def test_an_idle_check_from_a_new_playthrough_is_filed_under_it(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        calls = server._GameStateManager__incoming_calls = MagicMock()
        calls.decide.return_value = None
        server.incoming_check({KEY_WORLD: "bbbb", "mantella_dead_caller": "Someone", "mantella_game_days": 3.0})
        calls.withdraw.assert_called_once()
        assert server.loaded_world() == "bbbb"

    def test_a_load_of_a_new_playthrough_is_checked_against_its_own_memories(self, server, conversations):
        server.start_conversation(_start("aaaa", 100))
        _finish(server)
        with patch("src.remember.rollback.latest_day", return_value=None) as latest:
            server.load_check({KEY_WORLD: "bbbb", "mantella_game_days": 5.0})
        assert latest.called
        assert server.loaded_world() == "bbbb"
