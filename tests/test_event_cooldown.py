"""Repeated in-game events arrive as fresh news every time.

The existing filter collapses duplicates within one batch, but a radstorm sends
"The player took damage from radiation exposure" on every poll for minutes, and
sitting down reports the chair again and again. NPCs remark on each one, which is
what makes them feel like they are narrating rather than talking."""
from src.event_cooldown import should_report, reset_event_cooldowns, COOLDOWN_DEFAULT


class TestRepeatSuppression:

    def setup_method(self):
        reset_event_cooldowns()

    def test_first_occurrence_passes(self):
        assert should_report("The player took damage from radiation exposure.", now=0.0)

    def test_immediate_repeat_is_suppressed(self):
        should_report("The player took damage from radiation exposure.", now=0.0)
        assert not should_report("The player took damage from radiation exposure.", now=5.0)

    def test_it_returns_after_the_cooldown(self):
        should_report("The player took damage from radiation exposure.", now=0.0)
        assert should_report("The player took damage from radiation exposure.", now=1000.0)

    def test_different_events_do_not_block_each_other(self):
        assert should_report("The player stood up from a(n) Chair.", now=0.0)
        assert should_report("The player took damage from radiation exposure.", now=1.0)


class TestNoiseGetsALongerLeash:
    """Radiation ticks and furniture fidgeting are the worst offenders."""

    def test_radiation_is_quietened_for_longer_than_default(self):
        should_report("The player took damage from radiation exposure.", now=0.0)
        assert not should_report("The player took damage from radiation exposure.",
                                 now=COOLDOWN_DEFAULT + 1)

    def test_furniture_is_quietened_for_longer_than_default(self):
        should_report("The player rested on / used a(n) Chair.", now=0.0)
        assert not should_report("The player rested on / used a(n) Chair.",
                                 now=COOLDOWN_DEFAULT + 1)

    def test_chair_variants_are_treated_as_the_same_fidget(self):
        should_report("The player rested on / used a(n) Chair.", now=0.0)
        assert not should_report("The player stood up from a(n) Chair.", now=5.0)


class TestThingsWorthHearingTwice:

    def setup_method(self):
        reset_event_cooldowns()

    def test_a_normal_event_uses_the_default_cooldown(self):
        should_report("Piper has joined the conversation.", now=0.0)
        assert should_report("Piper has joined the conversation.", now=COOLDOWN_DEFAULT + 1)

    def test_blank_events_are_dropped(self):
        assert not should_report("", now=0.0)
        assert not should_report("   ", now=0.0)


class TestWiredIntoTheBatchFilter:
    """filter_ingame_events runs on every incoming batch, so the cooldown belongs
    there - otherwise each poll's copy still reaches the prompt."""

    def setup_method(self):
        reset_event_cooldowns()

    def test_repeat_across_batches_is_dropped(self):
        from src.ingame_events import filter_ingame_events
        first = filter_ingame_events(["The player took damage from radiation exposure."])
        second = filter_ingame_events(["The player took damage from radiation exposure."])
        assert first and not second

    def test_genuinely_new_events_still_pass(self):
        from src.ingame_events import filter_ingame_events
        filter_ingame_events(["The player took damage from radiation exposure."])
        out = filter_ingame_events(["Piper has joined the conversation."])
        assert out == ["Piper has joined the conversation."]

    def test_an_addon_marker_is_never_suppressed(self):
        from types import SimpleNamespace
        from src import addons
        from src.ingame_events import filter_ingame_events
        addons.use(SimpleNamespace(__name__="fake_pack", event_exempt=lambda text: text.startswith("addon_marker")))
        try:
            a = filter_ingame_events(["addon_marker:12"])
            b = filter_ingame_events(["addon_marker:12"])
            assert a == ["addon_marker:12"] and b == ["addon_marker:12"]
        finally:
            addons.use(addons.UNSET)


class TestLocationAnnouncementCooldown:
    """'Current location is now The Island.' fired 4x in 11s crossing between
    named spots and the surrounding wilderness - the companion announced the
    island every time. Same-location re-announcements within the window stay silent."""

    def test_repeat_location_within_window_is_suppressed(self):
        from src.event_cooldown import should_report
        assert should_report("location:The Island", now=1000.0, cooldown=600)
        assert not should_report("location:The Island", now=1011.0, cooldown=600)

    def test_different_location_reports_immediately(self):
        from src.event_cooldown import should_report
        assert should_report("location:Vim! Pop Factory", now=1012.0, cooldown=600)

    def test_same_location_reports_again_after_window(self):
        from src.event_cooldown import should_report
        assert should_report("location:The Island", now=1700.0, cooldown=600)
