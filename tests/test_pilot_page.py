"""The /pilot page: what to say to the vertibird pilot.

Every phrase it shows must be one src/flight_command.py takes - the page is
built from the parser's own lists, and these tests say each one to it."""
import pytest
import re
import html

from src import flight_command as fc
from src.ui.pilot_page import build_pilot_html


@pytest.fixture(autouse=True)
def _pilots_in_the_conversation():
    """The server names the pilot(s) from the conversation before reading an order; these lines address them."""
    from src import flight_command
    flight_command.set_pilot_names(["Pilot Reyes", "Pilot Kessler"])
    yield
    flight_command.set_pilot_names([])

SETTLEMENTS = ["Sanctuary Hills", "Spectacle Island", "The Castle", "Goodneighbor"]


def _shown():
    return [html.unescape(s) for s in re.findall(r'<span class="say">(.*?)</span>', build_pilot_html())]


class TestPilotPage:

    def test_every_trigger_is_shown_and_flies(self):
        shown = set(_shown())
        for t in fc.TRIGGERS:
            assert t in shown, t
            d = fc.resolve_destination(f"{t} Spectacle Island", SETTLEMENTS)
            assert d is not None and d.name == "Spectacle Island", t

    def test_every_go_word_is_shown_and_confirms(self):
        shown = set(_shown())
        for p in fc.READY_PHRASES:
            assert p in shown, p
            assert fc.is_ready(p), p

    def test_every_cancel_word_is_shown_and_cancels(self):
        shown = set(_shown())
        for p in fc.CANCEL_PHRASES:
            assert p in shown, p
            assert fc.is_cancel(p), p

    def test_ask_first_then_there(self):
        shown = set(_shown())
        mem = fc.PlaceMemory()
        assert mem.note("How far is Spectacle Island?", SETTLEMENTS).name == "Spectacle Island"
        for t in fc.THERE_TRIGGERS:
            assert t in shown, t
            assert fc.resolve_destination(t, SETTLEMENTS, memory=mem).name == "Spectacle Island", t

    def test_every_hand_over_phrase_is_shown_and_hands_the_choice_over(self):
        shown = set(_shown())
        for p in fc._PICK_PHRASES:
            assert p in shown, p
            assert fc.asks_companion_to_pick(f"Well, {p}."), p
        page = html.unescape(build_pilot_html())
        assert "Let your companions choose" in page and "it is" in page

    def test_the_page_says_an_order_goes_at_once(self):
        page = html.unescape(build_pilot_html())
        orders = page[page.index("Orders - near or far"):page.index("Fly somewhere without you")]
        assert "goes at once" in orders and "no read-back" in orders
        assert "reads the order back" not in orders and "on your 'go'" not in orders

    def test_the_corrections_on_the_page_work(self):
        page = html.unescape(build_pilot_html())
        for said, meant in (("No, Sanctuary Hills.", "Sanctuary Hills"), ("Not Goodneighbor, the Castle.", "The Castle")):
            assert said in page
            d = fc.resolve_destination(said, SETTLEMENTS)
            assert d is not None and d.name == meant, (said, d)

    def test_negated_go_example_does_not_fly(self):
        assert "you don't have to go" in html.unescape(build_pilot_html())
        assert not fc.is_ready("you don't have to go")

    def test_timeouts_come_from_the_code(self):
        page = build_pilot_html()
        assert f"{int(fc.CONFIRM_TIMEOUT_SECONDS)} seconds" in page
        assert f"{int(fc.PLACE_MEMORY_SECONDS // 60)} minutes" in page


class TestOrders:
    """Orders to the pilot without a destination, near or far (scripts v92)."""

    def test_every_order_phrase_on_the_page_gives_that_order(self):
        page = html.unescape(build_pilot_html())
        for key, (_, phrases) in fc.ORDERS.items():
            for p in phrases:
                assert f'<span class="say">{p}</span>' in page, p
                d = fc.resolve_order(p)
                assert d is not None and d.kind == "order" and d.plugin == key, (p, d)
                assert d.action == f"{fc.ORDER_ACTION_PREFIX}{key}"

    def test_orders_with_a_name_or_please(self):
        assert fc.resolve_order("Kessler, come pick me up").plugin == "pickup"
        assert fc.resolve_order("Pick us up please").plugin == "pickup"
        assert fc.resolve_order("Reyes, fly home").plugin == "home"
        assert fc.resolve_order("Circle overhead, Kessler").plugin == "orbit"

    def test_run_together_speech(self):
        # speech-to-text can run "orbit us" together as "Orbitus"
        assert fc.resolve_order("Reyes, Orbitus").plugin == "orbit"
        assert fc.resolve_order("Reyes, orbit us").plugin == "orbit"

    def test_companion_phrases_need_the_pilot_named_with_others_there(self):
        # "Go home." can dismiss a companion, "Stop shooting!" is said in a fight;
        # "Circle us" matched the bare "circle" with "us" as a filler
        for said in ("Go home.", "Stop shooting!", "Cease fire", "Pull out", "Come down", "Keep watch here",
                     "Head home", "Back to base", "Follow me", "Circle us", "Circle us please", "Come get us"):
            assert fc.resolve_order(said, named=False) is None, said
            assert fc.resolve_order(said) is not None, said
        # pilot-only wording still works unnamed, even with companions in the conversation
        for said, key in (("Patrol this area.", "patrol"), ("Fly home", "home"), ("Pick us up", "pickup"),
                          ("Land the bird", "land"), ("Circle overhead", "orbit")):
            assert fc.resolve_order(said, named=False).plugin == key, said

    def test_conversation_is_not_an_order(self):
        for said in ("We should fly home soon I think", "The land here is cursed", "Don't come pick me up",
                     "I wonder whether we can land near the river later today maybe", "home sweet home",
                     "What are you going to do when we get home"):
            assert fc.resolve_order(said) is None, said

    def test_order_wording(self):
        d = fc.resolve_order("come get me")
        assert "Order from the player" in fc.request_event(d) and "Do not do it yet" in fc.request_event(d)
        assert fc.confirmed_event(d).startswith("The player gave the word")
