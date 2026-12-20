"""The radio contact book page at /contacts.

The book is written by the game process (radio_contacts.json beside the
save); the UI process renders it fresh on every request, grouped into the
pilot and the companions, in the same VR-sized type as the roster.
"""
import json

from src.ui.radio_contacts_page import build_contacts_html


def _entry(name, pilot=False, companion=True, last_seen="", csv_voice="",
           voice_model="rand_m01", ref_id="000001"):
    return {"name": name, "is_pilot": pilot, "is_companion": companion,
            "voice_model": voice_model, "gender": 0, "ref_id": ref_id,
            "bio": "", "in_game_voice": "", "csv_voice": csv_voice,
            "advanced_voice": "", "last_seen": last_seen}


class TestTheBuilder:

    def test_pilot_and_companions_are_separate_sections(self):
        html = build_contacts_html({
            "Pilot Kessler": _entry("Pilot Kessler", pilot=True, companion=False,
                                  last_seen="Egret Tours Marina"),
            "Cait": _entry("Cait", csv_voice="NPCFCait", last_seen="Sanctuary"),
        })
        assert "<h2>Pilot" in html and "<h2>Companions" in html
        assert html.index("Pilot Kessler") < html.index("Cait")
        assert "Egret Tours Marina" in html and "Sanctuary" in html
        # The voice the TTS actually resolves, not the CSV display name.
        assert "NPCFCait" in html

    def test_companions_are_listed_alphabetically(self):
        html = build_contacts_html({
            "Piper": _entry("Piper"), "Cait": _entry("Cait"),
            "MacCready": _entry("MacCready"),
        })
        assert html.index("Cait") < html.index("MacCready") < html.index("Piper")

    def test_an_empty_book_explains_itself(self):
        html = build_contacts_html({})
        assert "Nobody on file yet" in html
        assert "<table>" not in html

    def test_names_are_escaped(self):
        html = build_contacts_html({"<b>": _entry("<b>")})
        assert "<b>" not in html
        assert "&lt;b&gt;" in html

    def test_the_switchboard_lines_are_shown(self):
        html = build_contacts_html({}, greeting="Operator. Say the name.",
                                   max_attempts=3)
        assert "Operator. Say the name." in html
        assert "3 tries" in html

    def test_vr_sized_type(self):
        assert "font-size" in build_contacts_html({})

    def test_a_malformed_entry_does_not_break_the_page(self):
        html = build_contacts_html({"junk": "not a dict", "Cait": _entry("Cait")})
        assert "Cait" in html


class TestTheRoute:

    def test_is_served_and_reads_the_book_beside_the_save(
            self, production_like_client, default_config):
        book = {"Cait": _entry("Cait", last_seen="Sanctuary")}
        import os
        with open(os.path.join(default_config.save_folder, "radio_contacts.json"),
                  "w", encoding="utf-8") as f:
            json.dump(book, f)
        response = production_like_client.get("/contacts")
        assert response.status_code == 200
        assert "Cait" in response.text and "Sanctuary" in response.text

    def test_a_missing_book_is_an_empty_page_not_an_error(
            self, production_like_client):
        response = production_like_client.get("/contacts")
        assert response.status_code == 200
        assert "Nobody on file yet" in response.text

    def test_the_settings_page_links_to_it(self, production_like_client):
        # the link is in the shared header every page carries, built by src/ui/nav.py
        from src.ui.nav import nav_html
        from src.ui.start_ui import StartUI
        import inspect
        assert 'href="/contacts"' in nav_html("/ui")
        assert 'nav_block("/ui")' in inspect.getsource(StartUI.create_main_block)


class TestBlocking:
    """The player can block a contact from calling them; the button sits on each row."""

    def test_each_row_has_a_block_button(self):
        html = build_contacts_html({"Strong": _entry("Strong")})
        assert "action='/contacts/block'" in html and ">Block</button>" in html
        assert "value='Strong'" in html

    def test_a_blocked_contact_shows_unblock_and_says_so(self):
        html = build_contacts_html({"Strong": _entry("Strong"), "Cait": _entry("Cait")}, blocked={"Strong"})
        assert html.count(">Unblock</button>") == 1 and html.count(">Block</button>") == 1
        assert "never calls you" in html

    def test_a_name_with_quotes_cannot_break_the_form(self):
        html = build_contacts_html({"O'Neil": _entry("O'Neil")})
        assert "value='O&#x27;Neil'" in html

    def test_blocking_and_unblocking_through_the_page(self, production_like_client, default_config):
        from src.incoming_calls import load_blocked
        import os
        with open(os.path.join(default_config.save_folder, "radio_contacts.json"), "w", encoding="utf-8") as f:
            json.dump({"Strong": _entry("Strong")}, f)
        r = production_like_client.post("/contacts/block", data={"name": "Strong", "blocked": "1"})
        assert r.status_code == 200 and ">Unblock</button>" in r.text      # followed the redirect back
        assert load_blocked(default_config.save_folder) == {"Strong"}
        r = production_like_client.post("/contacts/block", data={"name": "Strong", "blocked": "0"})
        assert ">Block</button>" in r.text
        assert load_blocked(default_config.save_folder) == set()
