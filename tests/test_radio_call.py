"""Radio handset phase 1: the Python side of a radio call.

The game now sends mantella_actor_is_teammate per actor (hired guns and
followers that are not in CompanionFaction) and mantella_radio_call in the
context when the handset opened the conversation.
"""
from src.character_manager import Character
from src.games.equipment import Equipment
from src.http.communication_constants import communication_constants as comm_consts


def _character(custom_values):
    return Character(
        base_id="0", ref_id="0", name="Guard", gender=0,
        race="[Race <HumanRace (00013746)>]", is_player_character=False,
        bio="", is_in_combat=False, is_enemy=False, relationship_rank=0,
        is_generic_npc=False, ingame_voice_model="", tts_voice_model="",
        csv_in_game_voice_model="", advanced_voice_model="",
        voice_accent="", voice_language="",
        equipment=Equipment({}), custom_character_values=custom_values)


class TestContactCapture:
    """observe_character maps a live conversation Character onto the contact
    book: companions by role (the game's companions, CompanionFaction members) are callable companions,
    registry-named pilots ("Pilot <surname>") are callable pilots, and the
    bio rides along so a call can rebuild the persona with nobody loaded."""

    def _actor(self, name, teammate=False, bio=""):
        c = _character({comm_consts.KEY_ACTOR_ISTEAMMATE: teammate})
        c.name = name
        c.bio = bio
        return c

    def test_teammate_is_captured_with_bio(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        observe_character(contacts, self._actor("Cait", teammate=True,
                                                bio="Pit fighter."), faction=None)
        assert contacts.get("Cait")["bio"] == "Pit fighter."

    def test_companion_faction_counts_without_teammate_flag(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        observe_character(contacts, self._actor("Piper"), faction="companion")
        assert contacts.get("Piper") is not None

    def test_pilot_detected_by_registry_name_prefix(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        observe_character(contacts, self._actor("Pilot Kessler"), faction=None)
        assert contacts.get("Pilot Kessler")["is_pilot"] is True

    def test_bystander_is_not_captured(self, tmp_path):
        # A Gunner is a generic NPC and hostile - both reasons to stay out.
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        gunner = self._actor("Gunner")
        gunner.is_generic_npc = True
        gunner.is_enemy = True
        observe_character(contacts, gunner, faction=None)
        assert contacts.get("Gunner") is None

    def test_a_hostile_named_character_is_not_captured(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        kellogg = self._actor("Kellogg")
        kellogg.is_enemy = True
        observe_character(contacts, kellogg, faction=None)
        assert contacts.get("Kellogg") is None

    def test_player_is_never_a_contact(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        actor = self._actor("Nate", teammate=True)
        actor.is_player_character = True
        observe_character(contacts, actor, faction=None)
        assert contacts.get("Nate") is None

    def test_the_relay_never_overwrites_the_real_contact(self, tmp_path):
        # During a call the relay actor WEARS the pilot's name (persona
        # substitution) but carries the relay's own ref_id and a bio with the
        # radio framing appended. Re-observing it would corrupt the real
        # entry - and grow the framing once per call.
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m07", gender=0, ref_id="FF001234",
                         bio="Flies the bird.")
        relay = self._actor("Pilot Kessler", bio="Flies the bird. OVER THE RADIO...")
        relay.game_name = "Mantella Radio"
        observe_character(contacts, relay, faction=None)
        entry = contacts.get("Pilot Kessler")
        assert entry["ref_id"] == "FF001234"
        assert entry["bio"] == "Flies the bird."


class TestPilotPersona:
    """When the handset opens a call, the game-side participant is the relay
    actor "Mantella Radio". Python swaps in the pilot's identity from the
    contact book - the pilot themselves is unloaded, which is the point."""

    def test_persona_comes_from_the_pilot_contact(self, tmp_path):
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m07", gender=0, ref_id="FF001234",
                         bio="Flies the bird.")
        persona = pilot_persona(contacts)
        assert persona["name"] == "Pilot Kessler"
        assert persona["voice_model"] == "rand_m07"
        assert "Flies the bird." in persona["bio"]

    def test_persona_bio_carries_the_radio_framing(self, tmp_path):
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m07", gender=0, ref_id="FF001234")
        assert "radio" in pilot_persona(contacts)["bio"].lower()

    def test_framing_treats_recent_talk_as_continuation(self, tmp_path):
        # "Goodbye, then call, then hello again" read oddly - the callee
        # re-introduced themselves seconds after an in-person chat.
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m07", gender=0, ref_id="FF001234")
        assert "continuation" in pilot_persona(contacts)["bio"].lower()

    def test_persona_can_be_located(self, tmp_path):
        # The roster knows where a contact was last seen - the callee should
        # speak from there ("right context").
        from src.radio_contacts import RadioContacts, pilot_persona, locate_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m07", gender=0, ref_id="FF001234")
        persona = locate_persona(pilot_persona(contacts), "Dalton Farm")
        assert "Dalton Farm" in persona["bio"]
        assert locate_persona(persona, "")["bio"] == persona["bio"]  # no-op when unknown

    def test_no_known_pilot_gives_a_fallback_operator(self, tmp_path):
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        persona = pilot_persona(contacts)
        assert persona["name"]
        assert persona["voice_model"]
        assert "radio" in persona["bio"].lower()


class TestVoiceIdentityIsCarried:
    """A contact's voice needs ALL its identity fields, not just
    tts_voice_model.

    Dialling a companion produced neither their voice nor the pilot's: a
    companion's tts_voice_model is their CSV name, while the reference
    library is keyed by voice TYPE (e.g. npcfcait), so the TTS could not
    resolve it and silently fell back to a default voice. The pilot only
    worked because the pilot's registry voice ("rand_m12") happens to BE a reference name.
    """

    def test_all_voice_fields_are_stored_and_returned(self, tmp_path):
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m12", gender=0, ref_id="06EBC7",
                         in_game_voice="MaleEvenToned", csv_voice="rand_m12",
                         advanced_voice="adv")
        p = pilot_persona(contacts)
        assert p["in_game_voice"] == "MaleEvenToned"
        assert p["csv_voice"] == "rand_m12"
        assert p["advanced_voice"] == "adv"

    def test_observe_character_captures_the_voice_type(self, tmp_path):
        from src.radio_contacts import RadioContacts, observe_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        actor = _character({comm_consts.KEY_ACTOR_ISTEAMMATE: True})
        actor.name = "Cait"
        actor.tts_voice_model = "Cait"          # CSV name - not resolvable
        actor.in_game_voice_model = "NPCFCait"  # what the library is keyed by
        actor.csv_in_game_voice_model = "npcfcait"
        observe_character(contacts, actor, faction=None)
        entry = contacts.get("Cait")
        assert entry["in_game_voice"] == "NPCFCait"
        assert entry["csv_voice"] == "npcfcait"

    def test_dialling_restores_every_voice_field(self, tmp_path):
        from src.radio_contacts import RadioContacts, dial_persona, apply_dial_to_character
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Cait", is_companion=True, is_pilot=False,
                         voice_model="Cait", gender=1, ref_id="0002F20",
                         in_game_voice="NPCFCait", csv_voice="npcfcait")
        relay = _character({})
        relay.game_name = "Mantella Radio"
        apply_dial_to_character(relay, dial_persona(contacts, "Cait, come in"))
        assert relay.tts_voice_model == "Cait"
        assert relay.in_game_voice_model == "NPCFCait"
        assert relay.csv_in_game_voice_model == "npcfcait"

    def test_old_contact_books_without_voice_fields_still_load(self, tmp_path):
        from src.radio_contacts import RadioContacts, pilot_persona
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m12", gender=0, ref_id="06EBC7")
        p = pilot_persona(contacts)
        assert p["in_game_voice"] == "" and p["csv_voice"] == ""


class TestNameDialing:
    """Phase 2: the call opens silent and the player's FIRST line is the hail
    ("<name>, you there?"). The name is matched against the contact book and
    that follower answers - with their real ref_id, so phone conversations
    land in the same memory stream as face-to-face ones. No name in the hail
    means the pilot picks up, as in phase 1."""

    def _book(self, tmp_path):
        from src.radio_contacts import RadioContacts
        contacts = RadioContacts(path=tmp_path / "c.json")
        contacts.observe(name="Cait", is_companion=True, is_pilot=False,
                         voice_model="npcfcait", gender=1, ref_id="0002F20",
                         bio="Pit fighter from the Combat Zone.")
        contacts.observe(name="Pilot Kessler", is_companion=False, is_pilot=True,
                         voice_model="rand_m12", gender=0, ref_id="06EBC7")
        return contacts

    def test_hail_with_follower_name_connects_to_them(self, tmp_path):
        from src.radio_contacts import dial_persona
        persona = dial_persona(self._book(tmp_path), "Cait, you there? Come in.")
        assert persona["name"] == "Cait"
        assert persona["voice_model"] == "npcfcait"
        assert persona["ref_id"] == "0002F20"
        assert "radio" in persona["bio"].lower()

    def test_hail_with_pilot_name_connects_to_pilot(self, tmp_path):
        from src.radio_contacts import dial_persona
        assert dial_persona(self._book(tmp_path), "Kessler, come in")["name"] == "Pilot Kessler"

    def test_nameless_hail_matches_nobody(self, tmp_path):
        from src.radio_contacts import dial_persona
        assert dial_persona(self._book(tmp_path), "hello? anyone?") is None

    def test_apply_dial_rewires_the_live_character(self, tmp_path):
        from src.radio_contacts import dial_persona, apply_dial_to_character
        relay = _character({})
        relay.name = "Pilot Kessler"          # pre-dial default persona
        relay.game_name = "Mantella Radio"
        persona = dial_persona(self._book(tmp_path), "Cait?")
        apply_dial_to_character(relay, persona)
        assert relay.name == "Cait"
        assert relay.prompt_name == "Cait"
        assert relay.ref_id == "0002F20"    # memories land on the real companion
        assert relay.tts_voice_model == "npcfcait"
        assert relay.gender == 1
        assert relay.game_name == "Mantella Radio"   # Papyrus identity kept


class TestDialDoesNotDuplicateTheCaller:
    """Dialling renames the relay in place, and the participant collection is
    keyed by NAME - so the old key is orphaned and the next batch adds the
    dialled contact a second time. The prompt then listed the player, the
    pilot and the contact on a two-person call, and the contact greeted the
    pilot as if they were on the line."""

    def _book(self, tmp_path):
        from src.radio_contacts import RadioContacts
        c = RadioContacts(path=tmp_path / "c.json")
        c.observe(name="Cait", is_companion=True, is_pilot=False,
                  voice_model="Cait", gender=1, ref_id="0002F20")
        return c

    def _relay(self):
        relay = _character({})
        relay.name = "Pilot Kessler"        # the channel's default persona
        relay.game_name = "Mantella Radio"
        return relay

    def test_swapping_leaves_exactly_one_participant(self, tmp_path):
        from src.characters_manager import Characters
        from src.radio_contacts import dial_persona, apply_dial_to_character
        chars = Characters()
        relay = self._relay()
        chars.add_or_update_character(relay)
        apply_dial_to_character(relay, dial_persona(self._book(tmp_path), "Cait"),
                                characters=chars)
        # The next context batch re-adds the (now renamed) relay.
        chars.add_or_update_character(relay)
        npcs = [c for c in chars.get_all_characters() if not c.is_player_character]
        assert [n.name for n in npcs] == ["Cait"]

    def test_without_the_collection_it_still_swaps(self, tmp_path):
        from src.radio_contacts import dial_persona, apply_dial_to_character
        relay = self._relay()
        apply_dial_to_character(relay, dial_persona(self._book(tmp_path), "Cait"))
        assert relay.name == "Cait" and relay.game_name == "Mantella Radio"


class TestRelayChurnIsSilent:
    """Swapping the relay's identity must not be narrated to the callee.

    The relay is one actor that changes identity (pilot default -> operator
    -> the dialled contact), and each change produced "X has joined the
    conversation" / "Y has left the conversation" events. Fed to the LLM,
    those read as people barging in and out, and the contact complained about
    interruptions on a two-person call. The relay's plumbing is not an in-game event.
    """

    def _relay(self, name):
        relay = _character({})
        relay.name = name
        relay.prompt_name = name
        relay.game_name = "Mantella Radio"
        return relay

    def test_relay_joining_is_not_announced(self, default_context):
        before = list(default_context.get_context_ingame_events())
        default_context.add_or_update_characters([self._relay("Radio Operator")])
        added = [e for e in default_context.get_context_ingame_events() if e not in before]
        assert not any("joined the conversation" in e for e in added), added

    def test_relay_leaving_is_not_announced(self, default_context):
        relay = self._relay("Pilot Kessler")
        default_context.add_or_update_characters([relay])
        before = list(default_context.get_context_ingame_events())
        default_context.remove_character(relay)
        added = [e for e in default_context.get_context_ingame_events() if e not in before]
        assert not any("left the conversation" in e for e in added), added

    def test_ordinary_npcs_are_still_announced(self, default_context,
                                               another_example_skyrim_npc_character):
        before = list(default_context.get_context_ingame_events())
        default_context.add_or_update_characters([another_example_skyrim_npc_character])
        added = [e for e in default_context.get_context_ingame_events() if e not in before]
        assert any("joined the conversation" in e for e in added), added


class TestDeliveryFlag:
    """During a radio call every NPC line goes out with the wire-level
    is_narration flag: Papyrus then uses in-head Say (silent in VR, correct
    for a remote caller) and paces on the sent duration, while Mantella
    plays the audible line in-ear. Genuine narration filtering happened long
    before this - the flag here is purely the delivery channel."""

    def test_radio_call_forces_the_flag_for_npc_lines(self):
        from src.radio_contacts import deliver_in_head
        assert deliver_in_head(sentence_is_narration=False,
                               radio_call_active=True,
                               speaker_is_player=False) is True

    def test_normal_conversation_leaves_the_flag_alone(self):
        from src.radio_contacts import deliver_in_head
        assert deliver_in_head(sentence_is_narration=False,
                               radio_call_active=False,
                               speaker_is_player=False) is False

    def test_player_lines_are_never_flagged_by_the_call(self):
        from src.radio_contacts import deliver_in_head
        assert deliver_in_head(sentence_is_narration=False,
                               radio_call_active=True,
                               speaker_is_player=True) is False


class TestIsTeammate:

    def test_true_when_flag_sent(self):
        c = _character({comm_consts.KEY_ACTOR_ISTEAMMATE: True})
        assert c.is_teammate is True

    def test_false_when_flag_sent_false(self):
        c = _character({comm_consts.KEY_ACTOR_ISTEAMMATE: False})
        assert c.is_teammate is False

    def test_missing_flag_reads_as_not_teammate(self):
        # Older Papyrus builds never send it - that must not make anyone
        # a teammate (or dialable).
        c = _character({})
        assert c.is_teammate is False


class TestANamedCharacterYouHaveMetIsReachable:
    """A companion who had a full Mantella conversation never appeared on
    the handset.

    The capture rule was `is_teammate or faction == "companion"`, and
    faction_of() never returns "companion" - it maps GENERIC npc names
    ("Gunner Conscript", "Raider Scum") onto naming pools. So the rule was
    really "is following me right now", and a companion left working at a
    settlement - exactly the person you would want to radio - was never
    written down.

    Contacts are still earned by meeting someone in person. What changed is
    that a NAMED character counts, rather than only one currently at your
    heel. Generic settlers stay out, or the switchboard becomes a phone book.
    """

    def _actor(self, name, teammate=False, generic=False):
        import types
        return types.SimpleNamespace(
            name=name, is_player_character=False, is_teammate=teammate,
            is_generic_npc=generic, tts_voice_model="v", gender=1,
            ref_id="001234", bio="A bio.", game_name=name,
            in_game_voice_model="", csv_in_game_voice_model="",
            advanced_voice_model="")

    def _book(self, tmp_path):
        from src.radio_contacts import RadioContacts
        return RadioContacts(path=tmp_path / "c.json")

    def test_a_named_companion_not_currently_following_is_captured(self, tmp_path):
        from src.radio_contacts import observe_character
        book = self._book(tmp_path)
        observe_character(book, self._actor("Curie", teammate=False), None)
        assert "Curie" in book.names()

    def test_an_active_teammate_is_still_captured(self, tmp_path):
        from src.radio_contacts import observe_character
        book = self._book(tmp_path)
        observe_character(book, self._actor("Cait", teammate=True), None)
        assert "Cait" in book.names()

    def test_a_generic_settler_is_not_captured(self, tmp_path):
        # Otherwise the switchboard reads out a phone book.
        from src.radio_contacts import observe_character
        book = self._book(tmp_path)
        observe_character(book, self._actor("Phil Crane", generic=True), None)
        assert book.names() == []

    def test_a_generic_npc_who_IS_a_teammate_is_still_captured(self, tmp_path):
        # A hired settler following you is worth calling.
        from src.radio_contacts import observe_character
        book = self._book(tmp_path)
        observe_character(book, self._actor("Dogmeat", teammate=True, generic=True), None)
        assert "Dogmeat" in book.names()

    def test_a_pilot_is_still_captured(self, tmp_path):
        from src.radio_contacts import observe_character
        book = self._book(tmp_path)
        observe_character(book, self._actor("Pilot Kessler", generic=True), None)
        assert "Pilot Kessler" in book.names()
