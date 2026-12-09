"""A reply that is only 'Vision:' must not be spoken as "Vision." with the look lost.
Only the vision keyword: "Wait." / "Listen." are replies, "EndConversation:" an action."""
from types import SimpleNamespace

from src.output_manager import ChatManager


def _check(text):
    cm = ChatManager.__new__(ChatManager)
    cm._ChatManager__config = SimpleNamespace(actions=[
        SimpleNamespace(identifier="mantella_npc_vision", keyword="Vision"),
        SimpleNamespace(identifier="mantella_npc_follow", keyword="Follow"),
        SimpleNamespace(identifier="mantella_npc_wait", keyword="Wait"),
        SimpleNamespace(identifier="mantella_end_conversation", keyword="EndConversation")])
    return cm._bare_action_keyword(text)


def test_bare_vision_is_caught():
    assert _check("Vision:") and _check("Vision") and _check("vision.")


def test_other_keywords_reach_the_parsers():
    assert not _check("Wait.") and not _check("Listen.") and not _check("Follow:")
    assert not _check("EndConversation:")


def test_real_lines_are_not():
    assert not _check("Vision is a funny thing.") and not _check("Okay.") and not _check("")


def test_the_look_says_it_is_happening_now():
    from src.llm.image_client import ImageClient
    assert "looking right now" in ImageClient.SEEING_NOW and "Vision:" in ImageClient.SEEING_NOW
