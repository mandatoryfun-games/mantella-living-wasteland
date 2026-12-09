"""Sitting and standing are furniture churn, not news, and are not sent to NPCs:
Bar Night seats a whole audience and the sandbox re-rolls chairs all evening."""
from types import SimpleNamespace

from src.conversation.conversation import Conversation


def filtered(events):
    fake = SimpleNamespace(_Conversation__last_location_name="", _Conversation__last_location_event_time=0.0)
    return Conversation._Conversation__filter_and_merge_events(fake, events)


def test_sit_and_stand_never_reach_the_prompt():
    events = ["Settler sat down on a Chair", "Settler stopped interacting with Chair",
              "The player rested on / used a(n) Couch.", "The player stood up from a(n) Couch.",
              "Settler sat down on a Singer's Microphone", "Settler sat down on a Stool"]
    assert filtered(events) == []


def test_real_news_still_passes():
    assert filtered(["Deacon has entered combat with Raider", "Cait sat down on a Chair", "Raider died"]) == \
        ["Deacon has entered combat with Raider", "Raider died"]


def test_the_vertibird_seat_line_is_not_a_chair():
    # game_manager rewrites boarding before this filter; the rewritten line survives
    assert filtered(["Cait took their seat in the vertibird."]) == ["Cait took their seat in the vertibird."]
