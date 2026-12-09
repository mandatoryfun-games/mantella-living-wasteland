"""The game and Python must agree on the wire.

Two hand-maintained tables describe the same JSON contract - Papyrus'
MantellaConstants.psc and Python's communication_constants.py - in two
languages that never see each other. Nothing checks them, and a key that
exists on only one side produces no error anywhere: the game sends a field
nobody reads, or Python looks for a field nobody sends, and the feature
simply does nothing. That is the same silence that hid the combat-target
work for a whole session.

The contract is the WIRE STRING, not the constant name. Ten fields are
already spelled with different constant names on the two sides while
carrying the same string, so comparing identifiers would be comparing the
wrong thing.

These lists are frozen deliberately. Adding a key on one side only is
sometimes right - but it should be a decision, not an accident, so the test
fails until the new key is either matched on the other side or written down
here with a reason.
"""
import pathlib
import re

import pytest

from src.http.communication_constants import communication_constants as cc

REPO = pathlib.Path(__file__).resolve().parent.parent
PAPYRUS_CONSTANTS = REPO / "papyrus" / "MantellaConstants.psc"


def papyrus_keys() -> dict[str, str]:
    """Constant name -> wire string, as Papyrus declares them."""
    text = PAPYRUS_CONSTANTS.read_text(encoding="utf-8", errors="replace")
    return dict(re.findall(r'(KEY_[A-Z0-9_]+)\s*=\s*"([^"]*)"', text))


def python_keys() -> dict[str, str]:
    return {name: getattr(cc, name) for name in dir(cc) if name.startswith("KEY_")}


def by_value(keys: dict[str, str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, value in keys.items():
        out.setdefault(value, set()).add(name)
    return out


# Fields the GAME sends that Python has no constant for. Mostly the
# function/AI-package machinery, which is switched off (actions_enabled is
# False), plus vision plumbing Python reads straight from the raw dict.
SENT_BUT_NEVER_READ = {
    "mantella_actor_pos_x",
    "mantella_actor_pos_y",
    "mantella_actors_all_followers",
    "mantella_actors_all_generic_npcs",
    "mantella_actors_all_settlers",
    "mantella_actors_one_follower",
    "mantella_actors_one_generic",
    "mantella_actors_one_settler",
    "mantella_function_enabled",
    "mantella_function_npc_display_names",
    "mantella_function_npc_distances",
    "mantella_function_npc_ids",
    "mantella_function_npc_radaway_list",
    "mantella_function_npc_stimpackcount",
    "mantella_function_npc_stimpak_list",
    "mantella_player_health_percent",
    "mantella_player_rad_percent",
    "mantella_vision_ready",
}

# Fields Python names that this game's Papyrus never sends. Several are
# Skyrim-side (that Papyrus lives in another repo), the rest are replies
# Python sends back rather than fields it receives.
READ_BUT_NEVER_SENT = {
    "mantella_actions_require_response",
    "mantella_config_settings",
    "mantella_config_settings_npc_anger",
    "mantella_config_settings_npc_follow",
    "mantella_config_settings_npc_inventory",
    "mantella_config_settings_npc_package",
    "mantella_danger_context",
    "mantella_environment_context",
    "mantella_equipment",
    "mantella_location_type",
    "mantella_nearby_actors",
    "mantella_nearby_npcs",
    "mantella_npc_action",
    "mantella_npc_role",
    "mantella_npc_state",
    "mantella_pc_description",
    "mantella_pc_voicemodel",
    "mantella_pc_voiceplayerinput",
    "mantella_player_effects",
    "mantella_player_level",
    "mantella_weather",
    "mantella_worldid",
    # sent as a literal by MantellaConversation (sendTranscriptWithEvents), with no constant of its own
    "mantella_events_only",
    # the server's own: game_manager writes it into the context values itself
    "mantella_flight_line",
    # (scripts v86) incoming calls - written as literals in MantellaConversation.psc, not
    # through MantellaConstants, which is what this test reads
    "mantella_incoming_call",
    "mantella_incoming_check",
    "mantella_incoming_name",
    "mantella_incoming_none",
    "mantella_incoming_ref",
    "mantella_incoming_ringing",
    "mantella_incoming_settler_ref",
    "mantella_radio_incoming",
    # the conversation's number, set in one place (sendHTTPRequest) as a literal
    "mantella_conv_serial",
    # (scripts v204) out of the vault yet: a literal in MantellaConversation's load and incoming-call checks
    "mantella_prologue_over",
}

# Same wire string, different constant name on each side. Harmless, but a
# new one usually means somebody added a duplicate rather than reusing the
# existing field.
KNOWN_NAME_MISMATCHES = {
    "mantella_is_flying",
    "mantella_is_in_menu",
    "mantella_is_in_workshop_mode",
    "mantella_is_player_settlement",
    "mantella_nearby_radio",
    "mantella_nearby_screen",
    "mantella_settlement_context",
    "mantella_vision_hints_distance",
    "mantella_vision_hints_names",
    "mantella_worldspace",
}

_ADVICE = (
    "\n\nEither add the matching constant on the other side, or - if the key "
    "really is one-sided - add it to the list in tests/test_wire_contract.py "
    "with a note saying why."
)


class TestTheTablesAgree:

    def test_papyrus_constants_can_be_read(self):
        assert PAPYRUS_CONSTANTS.is_file()
        assert len(papyrus_keys()) > 50, "the parser found almost nothing"

    def test_a_shared_constant_name_means_the_same_wire_string(self):
        """The killer case: a rename or typo on one side only. Both sides
        keep compiling, and the field silently stops arriving."""
        pap, py = papyrus_keys(), python_keys()
        mismatched = {
            name: (pap[name], py[name])
            for name in set(pap) & set(py) if pap[name] != py[name]
        }
        assert not mismatched, (
            f"the same constant carries different wire strings: {mismatched}")

    def test_no_wire_string_is_reused_for_two_purposes(self):
        # One deliberate exception, symmetric on both sides: ending a
        # conversation is the same token whichever direction it travels -
        # the game asks for it, Python replies with it, and it is also the
        # action name. Anything ELSE sharing a string is an accident.
        allowed = {"mantella_end_conversation"}
        for side, keys in (("papyrus", papyrus_keys()), ("python", python_keys())):
            duplicates = {v: sorted(n) for v, n in by_value(keys).items()
                          if len(n) > 1 and v not in allowed}
            assert not duplicates, f"{side} reuses a wire string: {duplicates}"

    def test_the_shared_end_token_stays_symmetric(self):
        # If one side ever renames half of it, the conversation would end in
        # one direction and not the other.
        pap, py = papyrus_keys(), python_keys()
        for name in ("KEY_REQUESTTYPE_ENDCONVERSATION",
                     "KEY_REPLYTYPE_ENDCONVERSATION"):
            assert pap[name] == py[name] == "mantella_end_conversation"


class TestNothingDriftsUnnoticed:

    def test_no_new_field_is_sent_that_nobody_reads(self):
        sent = set(papyrus_keys().values())
        read = set(python_keys().values())
        unexpected = sorted(sent - read - SENT_BUT_NEVER_READ)
        assert not unexpected, (
            f"the game sends fields Python never reads: {unexpected}" + _ADVICE)

    def test_no_new_field_is_read_that_nobody_sends(self):
        sent = set(papyrus_keys().values())
        read = set(python_keys().values())
        unexpected = sorted(read - sent - READ_BUT_NEVER_SENT)
        assert not unexpected, (
            f"Python expects fields the game never sends: {unexpected}" + _ADVICE)

    def test_the_allowlists_have_not_gone_stale(self):
        """An entry that is now matched on both sides should be removed, or
        the list slowly stops meaning anything."""
        sent = set(papyrus_keys().values())
        read = set(python_keys().values())
        assert not (SENT_BUT_NEVER_READ & read), (
            f"now read after all, remove from SENT_BUT_NEVER_READ: "
            f"{sorted(SENT_BUT_NEVER_READ & read)}")
        assert not (READ_BUT_NEVER_SENT & sent), (
            f"now sent after all, remove from READ_BUT_NEVER_SENT: "
            f"{sorted(READ_BUT_NEVER_SENT & sent)}")

    def test_no_new_name_mismatches(self):
        pap_by_value = by_value(papyrus_keys())
        py_by_value = by_value(python_keys())
        mismatches = {
            value for value in set(pap_by_value) & set(py_by_value)
            if pap_by_value[value] != py_by_value[value]
        }
        assert mismatches <= KNOWN_NAME_MISMATCHES, (
            f"new field named differently on each side: "
            f"{sorted(mismatches - KNOWN_NAME_MISMATCHES)}"
            f"\n\nReuse the existing constant name rather than adding a "
            f"second one for the same field.")


class TestTheRequestTypesLineUp:
    """The five request types are the whole protocol; a mismatch here means
    the game asks for something Python does not recognise at all."""

    @pytest.mark.parametrize("name", [
        "KEY_REQUESTTYPE_INIT",
        "KEY_REQUESTTYPE_STARTCONVERSATION",
        "KEY_REQUESTTYPE_CONTINUECONVERSATION",
        "KEY_REQUESTTYPE_PLAYERINPUT",
        "KEY_REQUESTTYPE_ENDCONVERSATION",
    ])
    def test_both_sides_declare_it_identically(self, name):
        pap, py = papyrus_keys(), python_keys()
        assert name in pap, f"{name} missing from Papyrus"
        assert name in py, f"{name} missing from Python"
        assert pap[name] == py[name]
