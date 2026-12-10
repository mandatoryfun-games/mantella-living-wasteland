"""A caller cannot see where you are standing.

Vision and overheard dialogue were already suppressed during radio calls,
but the general in-game event stream was not - so a firefight at the
player's location was narrated to the person on the phone, who then gave
tactical advice about a fight they could not possibly see.

Events describe the PLAYER's surroundings. On a call the callee learns
about them only if the player says so.
"""
from src.radio_isolation import events_for_radio_call


class TestLocalEventsAreWithheld:

    def test_combat_detail_is_dropped(self):
        # The tactical readout goes; whether an audible line replaces it is
        # covered by TestCombatIsAudibleButNotVisible.
        events = ["A settler is attacking MacCready.",
                  "Turret hit the player with Laser."]
        out = events_for_radio_call(events, radio_call=True, now=10_000.0)
        assert not any("MacCready" in e or "Turret" in e for e in out)

    def test_everything_local_is_dropped_not_just_combat(self):
        events = ["The player rested on / used a(n) Chair.",
                  "Current location is now Longfellow's Cabin.",
                  "Overheard nearby: someone said something."]
        assert events_for_radio_call(events, radio_call=True) == []

    def test_normal_conversations_are_untouched(self):
        events = ["A settler is attacking MacCready.", "Piper has joined the conversation."]
        assert events_for_radio_call(events, radio_call=False) == events

    def test_no_events_is_harmless(self):
        assert events_for_radio_call(None, radio_call=True) is None
        assert events_for_radio_call([], radio_call=True) == []


class TestWhatTheCalleeMayStillHear:

    def test_the_callees_own_flight_still_reaches_them(self):
        # The pilot is IN the vertibird - its takeoff and landing are events
        # happening to them, not to the player, and they are the one thing a
        # caller can legitimately report from their own end.
        events = ["The vertibird has landed at its destination.",
                  "A settler is attacking MacCready."]
        out = events_for_radio_call(events, radio_call=True, now=20_000.0)
        assert "The vertibird has landed at its destination." in out
        assert not any("MacCready" in e for e in out)

    def test_takeoff_too(self):
        events = ["The vertibird has taken off on its mission."]
        assert events_for_radio_call(events, radio_call=True) == events


class TestInternallyGeneratedEventsAreAlsoWithheld:
    """Context generates its own events - combat state, interruptions,
    location, weather - and those were reaching the caller even after the
    incoming list was filtered. Filtering happens where events are READ so
    every generator is covered, including ones added later.
    """

    def test_combat_state_does_not_reach_a_caller(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        default_context.update_context(
            None, None, ["The player is now in combat!"], None, None,
            {cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True}, None, None)
        assert not any("combat" in e.lower()
                       for e in default_context.get_context_ingame_events())

    def test_the_same_events_reach_someone_in_the_room(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        default_context.update_context(
            None, None, ["The player is now in combat!"], None, None,
            {cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: False}, None, None)
        assert any("combat" in e.lower()
                   for e in default_context.get_context_ingame_events())


class TestCombatIsAudibleButNotVisible:
    """A radio carries sound, not pictures.

    Total suppression was too blunt: hearing gunfire down the line is
    realistic as long as it is not spammy. Someone
    on the line would hear gunfire and shouting - what they could not
    possibly know is WHO is shooting at WHOM, or that there is a turret to
    the left. So combat collapses to a single audible line and the tactical
    detail is dropped.
    """

    def test_combat_becomes_one_audible_line(self):
        events = ["A settler is attacking MacCready.",
                  "Turret hit the player with Laser.",
                  "The player is now in combat!"]
        out = events_for_radio_call(events, radio_call=True)
        assert len(out) == 1
        assert "hear" in out[0].lower()

    def test_the_names_are_not_leaked(self):
        out = events_for_radio_call(["A settler is attacking MacCready."], radio_call=True)
        assert "MacCready" not in out[0] and "settler" not in out[0].lower()

    def test_quiet_local_events_are_still_withheld(self):
        events = ["The player rested on / used a(n) Chair.",
                  "Current location is now Longfellow's Cabin."]
        assert events_for_radio_call(events, radio_call=True) == []

    def test_the_callees_own_flight_survives_alongside_combat(self):
        events = ["The vertibird has landed at its destination.",
                  "The player is now in combat!"]
        out = events_for_radio_call(events, radio_call=True)
        assert "The vertibird has landed at its destination." in out
        assert any("hear" in e.lower() for e in out)


class TestAudibleCombatIsRateLimited:
    """Fighting emits an event per hit. Reporting each one turns the caller
    into a commentator on a battle they cannot see, so the audible line is
    gated to about once a minute."""

    def test_only_once_a_minute(self):
        fight = ["The player is now in combat!"]
        first = events_for_radio_call(fight, radio_call=True, now=50_000.0)
        assert any("hear" in e.lower() for e in first)
        for t in (50_001.0, 50_010.0, 50_059.0):
            assert events_for_radio_call(fight, radio_call=True, now=t) == []

    def test_it_returns_after_the_minute(self):
        fight = ["The player is now in combat!"]
        events_for_radio_call(fight, radio_call=True, now=60_000.0)
        later = events_for_radio_call(fight, radio_call=True, now=60_061.0)
        assert any("hear" in e.lower() for e in later)


class TestTheEnemyNameNeverReachesACaller:
    """Naming the enemy is for people who can SEE it.

    v13 tells companions what the player is fighting. Someone on the radio
    hears the fight but cannot identify it, so the named line must collapse
    into the generic audible one.
    """

    def test_the_species_is_stripped_on_a_call(self):
        out = events_for_radio_call(["The player is fighting a Gulper."],
                                    radio_call=True, now=70_000.0)
        assert not any("Gulper" in e for e in out)
        assert any("hear" in e.lower() for e in out)

    def test_a_named_enemy_is_stripped_too(self):
        out = events_for_radio_call(["The player is fighting Swan."],
                                    radio_call=True, now=80_000.0)
        assert not any("Swan" in e for e in out)

    def test_face_to_face_companions_still_get_the_name(self):
        events = ["The player is fighting a Gulper."]
        assert events_for_radio_call(events, radio_call=False) == events


class TestLocalSurroundingsSectionsAreWithheld:
    """Events were filtered for calls, but the prompt SECTIONS describing the
    player's surroundings were not - so a caller far away heard about the
    radio playing next to the player and asked them to turn it off."""

    def _ctx(self, context, radio_call):
        from src.http.communication_constants import communication_constants as cc
        context.update_context(
            None, None, [], None, None,
            {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:26|dist:100",
             cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: radio_call}, None, None)
        return context.get_custom_context_values_as_text() if hasattr(
            context, "get_custom_context_values_as_text") else None

    def test_a_caller_is_not_told_about_a_radio_out_of_mic_range(self, default_context):
        # Superseded: a radio does now carry down the line, but
        # only from within the microphone's pickup (3 m). This originally
        # asserted total silence at 1.27 m and passed only because that one
        # track's crc32 happened to roll high; the design it tested has been
        # replaced by the distance table in test_radio_mention_chance.py.
        from src.http.communication_constants import communication_constants as cc
        default_context.update_context(
            None, None, [], None, None,
            {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:26|dist:800",
             cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True}, None, None)
        prompt = default_context.generate_system_message("{game_context}", [])
        assert "=== RADIO ===" not in prompt

    def test_what_does_carry_is_framed_as_noise_on_the_line(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        default_context.update_context(
            None, None, [], None, None,
            {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:26|dist:100",
             cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: True}, None, None)
        prompt = default_context.generate_system_message("{game_context}", [])
        if "=== RADIO ===" in prompt:
            assert "at THEIR end, not yours" in prompt

    def test_someone_in_the_room_still_is(self, default_context):
        from src.http.communication_constants import communication_constants as cc
        default_context.update_context(
            None, None, [], None, None,
            {cc.KEY_CONTEXT_NEARBY_RADIO: "station:diamondcity|song:26|dist:100",
             cc.KEY_CONTEXT_CUSTOMVALUES_RADIO_CALL: False}, None, None)
        prompt = default_context.generate_system_message("{game_context}", [])
        assert "=== RADIO ===" in prompt
