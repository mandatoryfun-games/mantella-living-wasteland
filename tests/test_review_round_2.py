"""Fixes from a code review: each test pins one defect."""
from types import SimpleNamespace


class TestRadioPersona:
    def test_incoming_caller_gets_radio_framing_and_keeps_extra_keys(self):
        from src.radio_contacts import radio_persona, _RADIO_FRAMING
        p = radio_persona("Cait", {"name": "Cait", "bio": "Irish brawler.", "voice_model": "",
                                    "settler_ref": "00ABC", "is_companion": True})
        assert p["bio"].endswith(_RADIO_FRAMING)
        assert p["voice_model"]                     # the operator fallback, never ""
        assert p["settler_ref"] == "00ABC" and p["is_companion"] is True

    def test_switchboard_persona_knows_the_pilot(self):
        from src.radio_contacts import _persona_from_contact
        assert _persona_from_contact({"name": "Pilot Kessler", "is_pilot": True})["is_pilot"] is True


class TestPilotCallOnlyFromHisOwnAircraft:
    def test_unknown_pilot_id_calls_nobody(self, tmp_path, monkeypatch):
        from src import incoming_calls as ic
        calls = ic.IncomingCalls(str(tmp_path))
        contacts = {"Pilot Kessler": {"name": "Pilot Kessler", "is_pilot": True, "dial_ref_id": "FF06C2DB"}}
        monkeypatch.setattr(calls, "_reachable", lambda e: True)
        w = {"pilot_last": {}}
        offer = calls._pilot({"mantella_pilot_status": "fuel:1|hull:100|state:0|aboard:0|pilot:123456"},
                             contacts, 669.0, w, now=1000.0)
        assert offer is None


class TestHurtNoticeIgnoresUnmeasured:
    def test_zero_is_not_badly_hurt(self):
        from src.hurt_notice import HurtNotice
        assert HurtNotice().observe(0.0, object()) == ""


class TestPhantomGoodbyeForms:
    def test_forms_after_clean_text(self):
        import src.utils as utils
        from src.stt import PHANTOM_GOODBYES
        for said in ("Bye-bye.", "Good bye!", "Goodbye.", "Bye."):
            assert utils.clean_text(said) in PHANTOM_GOODBYES, said


class TestItemTokensKnowTheirWriter:
    def test_split_token_in_a_group_stays_with_its_writer(self):
        from src.llm.output.sentence_accumulator import sentence_accumulator
        toks = []
        a = sentence_accumulator([".", "!", "?", ":"], on_token=toks.append)
        for chunk in ["Cait: Here you go", ".", " [give", ": Stim", "pak]", "\nNick: Hm. [use: Beer]"]:
            a.accumulate(chunk)
        assert toks == ["[give: Stimpak]", "[use: Beer]"]
        assert a.token_speakers == ["Cait", "Nick"]


class TestSendItemAction:
    def test_ordered_when_the_game_takes_item_orders(self, monkeypatch):
        from src import outfit_orders
        from src.inventory_context import send_item_action
        monkeypatch.setattr(outfit_orders, "_items_supported", True)
        monkeypatch.setattr(outfit_orders, "_supported", True)
        outfit_orders.take_orders()
        speaker = SimpleNamespace(name="Cait", prompt_name="Cait",
                                  get_custom_character_value=lambda k: "0007924A")
        carrier = SimpleNamespace(actions=[])
        assert send_item_action({"identifier": "mantella_npc_use:Beer"}, speaker, carrier) == "ordered"
        assert carrier.actions == []
        assert outfit_orders.take_orders() == [(0x0007924A, "mantella_npc_use:Beer")]

    def test_on_the_line_with_older_scripts(self, monkeypatch):
        from src import outfit_orders
        from src.inventory_context import send_item_action
        monkeypatch.setattr(outfit_orders, "_items_supported", False)
        carrier = SimpleNamespace(actions=[])
        speaker = SimpleNamespace(name="Cait", get_custom_character_value=lambda k: "0007924A")
        assert send_item_action({"identifier": "mantella_npc_use:Beer"}, speaker, carrier) == "on the line"
        assert carrier.actions == [{"identifier": "mantella_npc_use:Beer"}]


class TestRecollectWholeWords:
    """A name must match whole words: "Eve" matched "everyone"/"everything" hundreds of times."""

    def test_eve_is_not_everyone(self):
        import re
        from src.remember import recollect
        src = __import__("inspect").getsource(recollect.lookup)
        assert "(?:'s|s|es)?(?![A-Za-z])" in src
        names = ["Eve"]
        starts = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(t) for t in names) + r")(?:'s|s|es)?(?![A-Za-z])",
                            re.IGNORECASE)
        assert not starts.search("Is everyone alright?")
        assert not starts.search("Steel and everything")
        assert starts.search("Eve's back") and starts.search("I saw Eve.")
        assert re.compile(r"(?<![A-Za-z])Cabot(?:'s|s|es)?(?![A-Za-z])").search("the Cabots")


class TestGoodbyeTags:
    """A goodbye must not be voiced with a tag like "[mood: somber]" read aloud."""

    def test_tags_stripped(self):
        from src.goodbye import choose_goodbye
        assert choose_goodbye(lambda: "[mood: somber] Stay safe out there, Sebastian.", "Bye") == "Stay safe out there, Sebastian."
        assert choose_goodbye(lambda: "Piper: [sigh] See you soon. [use: Stimpak]", "Bye") == "See you soon."
        assert choose_goodbye(lambda: "[mood: happy]", "Bye") == "Bye"


class TestFollowUpFixes:
    def test_spelled_word_is_speech(self):
        from src.stt import Transcriber
        assert not Transcriber.is_noise_transcription(" M-I-R-E-L-U-R-K-S")
        assert Transcriber.is_noise_transcription("Mmmmm")

    def test_carry_on_leaves_out_the_last_speaker(self):
        from src.conversation.conversation import group_carry_on_message
        msg = group_carry_on_message(["Pilot Reyes", "Deacon", "Piper"], "Sebastian", "Pilot Reyes")
        assert "Not Pilot Reyes" in msg and "One of Deacon, Piper" in msg

    def test_reason_goes_into_the_callers_description(self):
        import inspect
        from src import game_manager
        src = inspect.getsource(game_manager.GameStateManager._resolve_ring)
        assert 'persona["bio"] = persona.get("bio", "").rstrip() + " " + offer.reason_text' in src
        assert 'add_ingame_event(f"[Radio] {offer.reason_text}")' not in src

    def test_radiant_goodbye_does_not_join(self):
        import inspect
        from src.conversation import conversation
        src = inspect.getsource(conversation.Conversation.handle_radiant_player_speech)
        assert "if self.__has_conversation_ended(transcription):" in src.replace("_Conversation", "")  or \
            "__has_conversation_ended(transcription)" in src

    def test_only_leavers_summarised_on_leave(self):
        import inspect
        from src.conversation import conversation
        assert "save_chars = list(characters_removed_by_update)" in inspect.getsource(conversation)

    def test_pilot_pickup_once_a_minute(self):
        from src.llm.output import actions_parser
        assert actions_parser.PICKUP_REPEAT_SECONDS == 60.0
