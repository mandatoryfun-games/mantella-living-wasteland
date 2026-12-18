"""Was that meant for anyone? A sentence said with the eyes on someone is not always said to them.

In game the player, finishing a remark to someone outside the game ("that might be why they can hear it"), had
their head turned to an old woman on a chair: the open microphone took it as said to her, started a conversation
and she answered. A look is enough to start one only when the words could be for them - asked of a model, in
about half a second, and only for a start by look: a name or a hail ("Hey you") needs no asking.

When the words were for nobody, the player hears the short cough the game already uses for "no speech heard":
nothing was sent. The same when people stand near and the words named none of them and were said looking at
none. With nobody near, the player is talking to themselves or the room, and nothing is played.
"""
import logging
import threading
import time
from datetime import datetime, timedelta

import pytest

from src.live_link import LiveLink
from src.said_to_them import SaidToThem, question, verdict

MURPHY, PIPER = "0001A4D7", "00002F1E"
T0 = datetime(2026, 12, 3, 11, 0, 0)


def npc(ref, name, hears=True, distance=2.0):
    return {"ref": ref, "name": name, "distance": distance, "degrees": 5.0, "in_cone": True, "hears": hears,
            "follower": False, "in_convo": False, "dead": False, "speaker": True}


def picture(*npcs, look=None, ids=(), player_in=False):
    return {"v": 12, "look": look, "menus": [], "open_mic_start": True,
            "convo": {"player_in": player_in, "ids": list(ids)}, "npcs": list(npcs)}


class World:
    def __init__(self, answer=None):
        self.t = T0
        self.link = LiveLink(now=lambda: self.t)
        self.asked: list[tuple[str, str]] = []
        self.coughs = 0
        self.answer = answer
        if answer is not None:
            self.link.addressed_check = self.check
        self.link.on_said_to_nobody = self.cough

    def check(self, said, name):
        self.asked.append((said, name))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def cough(self):
        self.coughs += 1

    def hold(self, pic, seconds=1.0):
        for _ in range(int(seconds / 0.25)):
            self.link.take(pic)
            self.t += timedelta(seconds=0.25)

    def say(self, text, idle=True):
        self.link.said(text, start=self.t - timedelta(seconds=1), end=self.t, idle=idle)


@pytest.fixture
def live_lines(caplog):
    caplog.set_level(logging.INFO, logger="Mantella")
    return lambda: [r.getMessage() for r in caplog.records if r.getMessage().startswith("LIVE")]


class TestAStartByLookIsAskedAfter:

    def test_words_that_are_for_them_start_it(self):
        w = World(answer=True)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("Got a minute?")
        assert w.asked == [("Got a minute?", "Mama Murphy")]
        assert w.link.take_order() == {"ref": MURPHY, "said": "Got a minute?"}
        assert w.coughs == 0

    def test_words_for_nobody_start_nothing_and_the_player_hears_the_cough(self, live_lines):
        w = World(answer=False)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("that might be why they can hear it")
        assert w.link.take_order() is None
        assert w.coughs == 1
        assert any("not meant for Mama Murphy" in l for l in live_lines()), live_lines()

    def test_a_name_needs_no_asking(self):
        w = World(answer=False)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), npc(PIPER, "Piper"), look=MURPHY))
        w.say("Hey Piper")
        assert w.asked == [] and w.link.take_order()["ref"] == PIPER

    def test_a_hail_needs_no_asking(self):
        w = World(answer=False)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("Excuse me")
        assert w.asked == [] and w.link.take_order()["ref"] == MURPHY

    def test_with_nobody_to_ask_a_look_starts_it_as_before(self):
        w = World(answer=None)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("that might be why they can hear it")
        assert w.link.take_order()["ref"] == MURPHY

    def test_when_the_asking_fails_it_is_taken_as_meant(self):
        w = World(answer=RuntimeError("model down"))
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("Got a minute?")
        assert w.link.take_order()["ref"] == MURPHY and w.coughs == 0

    def test_a_line_inside_a_conversation_is_never_asked_after(self):
        w = World(answer=False)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY, ids=[MURPHY], player_in=True))
        w.say("that might be why they can hear it", idle=False)
        assert w.asked == [] and w.coughs == 0

    def test_the_game_keeps_being_heard_while_the_question_is_out(self):
        w = World(answer=True)
        asking, release = threading.Event(), threading.Event()

        def slow(said, name):
            asking.set()
            release.wait(5)
            return True
        w.link.addressed_check = slow
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        speaking = threading.Thread(target=lambda: w.say("Got a minute?"), daemon=True)
        speaking.start()
        assert asking.wait(2)
        began = time.time()
        assert w.link.take(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY)) is True
        assert time.time() - began < 0.5, "the game's picture waited for the model"
        release.set()
        speaking.join(2)
        assert w.link.take_order()["ref"] == MURPHY


class TestTheCoughWhenNobodyTookIt:

    def test_people_near_and_the_words_for_none_of_them(self):
        w = World(answer=True)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), npc(PIPER, "Piper"), look=None))
        w.say("Where did I put that")
        assert w.link.take_order() is None and w.coughs == 1

    def test_nobody_near_nothing_is_played(self):
        w = World(answer=True)
        w.hold(picture(npc(MURPHY, "Mama Murphy", hears=False, distance=40.0), look=None))
        w.say("The sound is much louder than the game")
        assert w.coughs == 0

    def test_a_goodbye_after_the_conversation_is_over_is_not_coughed_at(self):
        w = World(answer=True)
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=None))
        w.say("Bye")
        assert w.coughs == 0

    def test_a_fault_in_the_cue_costs_nothing(self):
        w = World(answer=False)
        w.link.on_said_to_nobody = lambda: (_ for _ in ()).throw(RuntimeError("no sound device"))
        w.hold(picture(npc(MURPHY, "Mama Murphy"), look=MURPHY))
        w.say("that might be why they can hear it")            # no exception
        assert w.link.take_order() is None


class TestTheQuestionAndItsAnswer:

    def test_the_question_gives_the_words_and_who_was_looked_at(self):
        q = question("that might be why they can hear it", "Mama Murphy")
        assert '"that might be why they can hear it"' in q and "Mama Murphy" in q and "yes or no" in q.lower()

    @pytest.mark.parametrize("reply, meant", [
        ("No", False), ("no.", False), ("No - the player is talking about someone else.", False), (" NO", False),
        ("Yes", True), ("yes.", True), ("Yes, it is a greeting.", True),
        ("", True), (None, True), ("Maybe", True), ("I cannot tell", True),
    ])
    def test_only_a_plain_no_stops_it(self, reply, meant):
        assert verdict(reply) is meant

    def test_the_model_is_asked_and_its_no_is_a_no(self):
        asked = []
        check = SaidToThem(lambda q: (asked.append(q), "No")[1])
        assert check("that might be why they can hear it", "Mama Murphy") is False
        assert "Mama Murphy" in asked[0]

    def test_a_model_that_takes_too_long_is_not_waited_for(self):
        check = SaidToThem(lambda q: (time.sleep(3), "No")[1])
        check.TIMEOUT_SECONDS = 0.2
        began = time.time()
        assert check("Got a minute?", "Mama Murphy") is True
        assert time.time() - began < 1.0

    def test_a_model_that_fails_is_a_yes(self):
        def broken(q):
            raise RuntimeError("no connection")
        assert SaidToThem(broken)("Got a minute?", "Mama Murphy") is True


class TestTheServerAsksItsModel:

    def test_the_check_is_wired_to_the_live_link_and_asks_the_model(self, default_game_manager, monkeypatch):
        import src.live_link as live_module
        gm = default_game_manager
        assert live_module.live_link.addressed_check is not None
        client = gm._GameStateManager__client
        asked = []
        monkeypatch.setattr(client, "request_call", lambda thread, **k: (asked.append(thread), "No")[1])
        assert gm._said_to_them("that might be why they can hear it", "Mama Murphy") is False
        assert asked
        monkeypatch.setattr(client, "request_call", lambda thread, **k: "Yes")
        assert gm._said_to_them("Got a minute?", "Mama Murphy") is True

    def test_the_cue_is_wired_and_silent_under_the_tests(self, default_game_manager, monkeypatch):
        import src.live_link as live_module
        import src.utils as utils
        played = []
        monkeypatch.setattr(utils, "play_no_mic_input_detected_sound", lambda: played.append(1))
        gm = default_game_manager
        assert live_module.live_link.on_said_to_nobody is not None
        gm._cough_for_nobody()                      # no exception
        assert played == []                         # never a sound while the tests run

    def test_outside_the_tests_it_is_the_games_own_cough_unless_that_is_switched_off(self, default_game_manager,
                                                                                     monkeypatch):
        import src.utils as utils
        played = []
        monkeypatch.setattr(utils, "play_no_mic_input_detected_sound", lambda: played.append(1))
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        gm = default_game_manager
        gm._GameStateManager__config.play_cough_sound = True
        gm._cough_for_nobody()
        assert played == [1]
        gm._GameStateManager__config.play_cough_sound = False
        gm._cough_for_nobody()
        assert played == [1]
