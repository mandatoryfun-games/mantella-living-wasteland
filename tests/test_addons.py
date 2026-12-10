"""Mantella's core runs on its own; an add-on pack, when there is one, plugs in through src/addons.py.

The core never names what a pack does: it asks whether an add-on activity is running, whether a reaction to it is
waiting, which actions a pack adds and which of them may be offered. With no pack every answer is "nothing", and the
core behaves as it always has.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from src import addons

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def no_pack():
    addons.use(None)
    yield
    addons.use(addons.UNSET)


class TestWithoutAPack:

    def test_every_question_is_answered_with_nothing(self, no_pack):
        assert addons.activity_running() is False
        assert addons.pending_reaction() is None
        assert addons.take_reaction() is None
        events = ["Cait equipped a hat.", "Current location is now Sanctuary."]
        assert addons.describe_events(list(events)) == events
        assert addons.action_folders() == []
        assert addons.filter_actions(["mantella_npc_follow"], None, ()) == ["mantella_npc_follow"]
        assert addons.offerable(["mantella_npc_follow"], ()) == ["mantella_npc_follow"]
        assert addons.cheatsheet_sections(None) == []
        assert addons.event_exempt("anything") is False
        assert addons.player_text_actions("wait here", None, ()) == []
        assert addons.turn_notes([{"name": "Cait", "ref_id": "1"}]) == []
        assert addons.sound_before_line("Cait") is None


class TestAFailingFilterLetsNothingThrough:
    """A pack's action filter can be a safety gate (who may take part in what). If it fails, carrying on as if it had
    said nothing would pass every action it was there to stop: nothing goes through instead, for that reply."""

    @staticmethod
    def _broken(*args):
        raise RuntimeError("broken")

    def test_offered(self):
        from types import SimpleNamespace
        addons.use(SimpleNamespace(__name__="broken_pack", offerable=self._broken))
        try:
            assert addons.offerable(["mantella_npc_follow", "pack_action"], ()) == []
        finally:
            addons.use(addons.UNSET)

    def test_carried_out(self):
        from types import SimpleNamespace
        addons.use(SimpleNamespace(__name__="broken_pack", filter_actions=self._broken))
        try:
            assert addons.filter_actions(["mantella_npc_follow", "pack_action"], None, ()) == []
        finally:
            addons.use(addons.UNSET)

    def test_a_failing_description_leaves_the_events_as_they_were(self):
        from types import SimpleNamespace
        addons.use(SimpleNamespace(__name__="broken_pack", describe_events=self._broken))
        try:
            assert addons.describe_events(["Cait equipped a hat."]) == ["Cait equipped a hat."]
        finally:
            addons.use(addons.UNSET)


class TestTheCoreStandsAlone:

    def test_starting_the_server_modules_loads_no_pack(self):
        # a separate Python, the pack switched off: nothing of it is imported
        code = ("import sys; import src.game_manager, src.output_manager, src.conversation.conversation, "
                "src.conversation.context, src.stt, src.remember.recollect, src.ui.start_ui, src.ui.cheatsheet; "
                "bad = sorted(n for n, m in list(sys.modules.items()) if 'mantella_addons' in str(getattr(m, '__file__', ''))); "
                "print('IMPORTED', bad)")
        env = dict(os.environ, MANTELLA_NO_ADDONS="1", PYTHONPATH=str(ROOT))
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                             timeout=300)
        assert "IMPORTED []" in out.stdout, (out.stdout[-2000:], out.stderr[-3000:])
