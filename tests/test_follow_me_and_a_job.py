"""Someone with a job is not pulled off it by "follow me": they stay, and say they have to be at work.

Both ways an order to come along reaches the game are covered - the player's own words (the order is sent
from them whatever the model writes) and a [follow] the model writes itself - through the real reply and
player-input paths. A companion left at a settlement and given a job there is held by it like anyone else;
only someone already following is not.
"""
import pytest

from src import outfit_orders
from src.game_manager import GameStateManager
from src.http.communication_constants import communication_constants as cc
from src.radio_contacts import FULL_REF_ID_KEY
from src.work_context import JOB_KEY, job_that_keeps, stays_at_work_event
from tests.test_conversation_flows import _collect_npc_responses, _dump, _make_player_input
from tests.test_flight_from_the_players_line import scripted_game_manager  # noqa: F401  (fixture)
from tests.test_game_manager import setup_conversation
from tests.test_reply_behaviour import DEACON_REF, PIPER_REF, chunkings, companion, party, pipeline  # noqa: F401

FOLLOW = cc.ACTION_NPC_MOVE_PREFIX + "follow"
STAY = cc.ACTION_NPC_MOVE_PREFIX + "stay"
SETTLER_REF = "FF00A2B4"


def settler(job: str = "", teammate: bool = False, name: str = "Marcy Long"):
    c = companion(name, SETTLER_REF, "body:Dirty Flannel Shirt and Jeans", "apparel:Dirty Flannel Shirt and Jeans", "0x9")
    if job:
        c.set_custom_character_value(JOB_KEY, job)
    c.set_custom_character_value(cc.KEY_ACTOR_ISTEAMMATE, teammate)
    return c


class TestWhoAJobKeeps:

    @pytest.mark.parametrize("job", ["farmer", "guard", "bartender", "shopkeeper (general store)", "scavenger",
                                     "worker", "provisioner"])
    def test_a_settler_with_a_job(self, job):
        assert job_that_keeps(settler(job)) == job

    def test_a_settler_with_nothing_to_do_is_free_to_come(self):
        assert job_that_keeps(settler("")) == ""

    def test_one_already_following_is_not_stopped(self):
        # told to wait and then to follow again, or recruited before: the job does not hold them now
        assert job_that_keeps(settler("farmer", teammate=True)) == ""

    def test_a_companion_left_at_a_settlement_with_a_job_is_kept_by_it_too(self):
        # a casual "follow me" made her the companion again and took her off the clinic she ran
        assert job_that_keeps(settler("doctor (clinic)", name="Curie")) == "doctor (clinic)"

    def test_a_companion_travelling_with_the_player_is_not(self):
        assert job_that_keeps(settler("doctor (clinic)", teammate=True, name="Curie")) == ""

    def test_what_they_are_told(self):
        said = stays_at_work_event("Marcy Long", "farmer")
        assert "Marcy Long" in said and "farmer" in said
        assert "have to be at work" in said and "[follow]" in said
        assert "no order" in said.lower()


def by_ref(orders):
    out = {}
    for ref, action in orders:
        out.setdefault(ref, []).append(action)
    return out


class TestAFollowTheModelWrites:
    """The model agrees and writes [follow] all the same: the order does not go, and the conversation is told."""

    @pytest.mark.parametrize("how", list(chunkings("x")))
    def test_it_does_not_reach_the_game(self, pipeline, party, how):
        party.add_or_update_character(settler("farmer"))
        reply = "Sure, I could use a walk. [follow] Lead on."
        out = pipeline(chunkings(reply)[how], party, "Marcy Long")
        assert out["orders"] == [], (how, out["orders"])
        assert all("[" not in s[1] for s in out["spoken"]), out["spoken"]
        assert any("Marcy Long" in n and "farmer" in n for n in out["notes"]), out["notes"]

    def test_without_a_job_it_does(self, pipeline, party):
        party.add_or_update_character(settler(""))
        out = pipeline(["Sure, I could use a walk. [follow] Lead on."], party, "Marcy Long")
        assert [a for _, a in out["orders"]] == [FOLLOW], out["orders"]
        assert out["notes"] == []

    def test_staying_is_never_held_back(self, pipeline, party):
        party.add_or_update_character(settler("farmer"))
        out = pipeline(["I'll stay right here. [stay]"], party, "Marcy Long")
        assert [a for _, a in out["orders"]] == [STAY], out["orders"]

    def test_in_a_group_only_the_one_with_the_job_stays(self, pipeline, party):
        party.add_or_update_character(settler("guard"))
        reply = "Deacon: Right behind you. [follow] Marcy Long: Fine, I'm coming. [follow]"
        out = pipeline([reply], party, "Deacon")
        assert [a for _, a in out["orders"]] == [FOLLOW], out["orders"]
        assert outfit_orders.signed_ref(DEACON_REF) in by_ref(out["orders"]), out["orders"]


class Talk:
    """A running conversation with one person, and a record of what goes to the game and what they are told."""

    def __init__(self, gm: GameStateManager, start_req: dict, cont_req: dict, job: str):
        self.gm, self.cont = gm, cont_req
        setup_conversation(gm, start_req, cont_req)
        self.talk = gm._GameStateManager__talk
        self.npc = next(c for c in self.talk.context.npcs_in_conversation.get_all_characters()
                        if not c.is_player_character)
        self.npc.set_custom_character_value(FULL_REF_ID_KEY, SETTLER_REF)
        if job:
            self.npc.set_custom_character_value(JOB_KEY, job)
        self.events: list[str] = []
        real = self.talk.context.add_ingame_event
        self.talk.context.add_ingame_event = lambda text: (self.events.append(text), real(text))

    def say(self, text: str) -> list[str]:
        """The player's line; the orders the game gets for it."""
        first = self.gm.player_input(_make_player_input(text))
        replies = [first] + _collect_npc_responses(self.gm, self.cont)
        sent = [a for r in replies for a in r.get(outfit_orders.KEY_REPLY_ACTIONS, [])]
        return sent + [a for _, a in outfit_orders.take_orders()]


@pytest.fixture
def orders_taken():
    outfit_orders.reset_for_tests()
    outfit_orders.set_supported(True)
    outfit_orders.set_items_supported(True)
    yield
    outfit_orders.reset_for_tests()


class TestThePlayersOwnFollowMe:

    def test_one_with_a_job_stays_and_is_told_why(self, scripted_game_manager, orders_taken,
                                                  example_start_conversation_request,
                                                  example_continue_conversation_request):
        talk = Talk(scripted_game_manager, _dump(example_start_conversation_request),
                    _dump(example_continue_conversation_request), "bartender")
        sent = talk.say("Follow me.")
        assert FOLLOW not in sent, sent
        assert any("have to be at work" in e and "bartender" in e for e in talk.events), talk.events
        assert not any("follows the player now" in e for e in talk.events), talk.events

    def test_one_without_a_job_comes(self, scripted_game_manager, orders_taken,
                                     example_start_conversation_request, example_continue_conversation_request):
        talk = Talk(scripted_game_manager, _dump(example_start_conversation_request),
                    _dump(example_continue_conversation_request), "")
        sent = talk.say("Follow me.")
        assert FOLLOW in sent, sent
        assert any("follows the player now" in e for e in talk.events), talk.events

    def test_wait_here_still_goes_to_one_with_a_job(self, scripted_game_manager, orders_taken,
                                                    example_start_conversation_request,
                                                    example_continue_conversation_request):
        talk = Talk(scripted_game_manager, _dump(example_start_conversation_request),
                    _dump(example_continue_conversation_request), "bartender")
        assert STAY in talk.say("Wait here.")


class TestWhatThePromptSays:

    @pytest.fixture(autouse=True)
    def _scripts_take_orders(self):
        outfit_orders.set_items_supported(True)
        yield
        outfit_orders.set_items_supported(False)

    def _coming_along(self, context) -> str:
        out = context.get_game_context()
        assert "=== COMING ALONG ===" in out
        return out.split("=== COMING ALONG ===")[1].split("===")[0]

    def test_one_with_a_job_is_not_offered_the_way_to_come_along(self, default_context):
        default_context.update_context(None, None, None, None, None, {"mantella_follow_ok": True}, None)
        npc = default_context.get_characters_excluding_player().get_all_characters()[0]
        npc.set_custom_character_value(JOB_KEY, "guard")
        section = self._coming_along(default_context)
        assert npc.prompt_name in section and "have to be at work" in section
        assert "write [follow] inside your line" not in section

    def test_one_without_a_job_is_offered_it_as_before(self, default_context):
        default_context.update_context(None, None, None, None, None, {"mantella_follow_ok": True}, None)
        section = self._coming_along(default_context)
        assert "write [follow] inside your line" in section and "have to be at work" not in section
