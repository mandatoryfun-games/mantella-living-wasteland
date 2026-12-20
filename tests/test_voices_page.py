"""The Voices page: hear any voice, add your own, choose what new settlers are given."""
import pytest

from src import settler_voices, voice_library
from src.settler_voices import SETTLER_VOICES
from src.ui.voices_page import build_voices_html, where_recordings_go
from tests.test_voice_library import clip

OWN = [{"stem": "own_bob", "name": "Bob <b>", "gender": "male", "seconds": 12.5, "new_settlers": True}]
POOL = {"female": [("femaleeventoned", True), ("femalerough", False)], "male": [("maleboston", True)]}


def _row(page: str, voice: str) -> str:
    """One voice's row of the page: the list item that carries its name."""
    return page.split(f"<li data-voice='{voice}'")[1].split("</li>")[0]


class TestThePage:
    def test_every_voice_has_a_play_button(self):
        page = build_voices_html(OWN, POOL, ["npcfpiper", "singer_one"])
        for voice in ("own_bob", "femaleeventoned", "femalerough", "maleboston", "npcfpiper", "singer_one"):
            assert f"class='play' data-voice='{voice}'" in page, voice

    def test_your_voices_show_who_you_gave_them_to_and_how_many_settlers_have_them(self):
        page = build_voices_html(OWN, POOL, [], used={"own_bob": 2}, given={"own_bob": ["A Companion <b>"]})
        assert "Bob &lt;b&gt;" in page and "Bob <b>" not in page and "male, 12.5 s" in page
        row = _row(page, "own_bob")
        assert "Given to A Companion &lt;b&gt;. 2 settlers with it." in row
        # and one nobody has yet says so, with no count of settlers
        fresh = _row(build_voices_html(OWN, POOL, []), "own_bob")
        assert "Not given to a character yet." in fresh and "settler" not in fresh.split("class='acts'")[0]

    def test_the_count_beside_a_voice_is_of_settlers_and_says_so(self):
        """Headed "Who has it", the column said "nobody" beside a named character's own voice, and was blank
        or "nobody" down the whole list for a player whose settlers have other voices."""
        page = build_voices_html([], POOL, ["npcfpiper"], used={"femaleeventoned": 3})
        assert "Who has it" not in page and ">nobody<" not in page
        assert "<span class='hint note used'>3 settlers</span>" in _row(page, "femaleeventoned")
        # a voice no settler has carries no count at all: 56 rows reading "none" said nothing
        assert "note used" not in _row(page, "femalerough") and ">none<" not in page
        piper = _row(page, "npcfpiper")
        assert "none" not in piper and "settler" not in piper                # nothing is claimed about her voice

    def test_settlers_with_a_voice_that_is_not_given_out_are_accounted_for(self):
        """Every settler of the playthrough had such a voice: the page listed 56 settler voices nobody had."""
        page = build_voices_html([], POOL, ["npcfpiper", "rand_f02", "rand_m01"],
                                 used={"rand_f02": 22, "rand_m01": 3, "femaleeventoned": 1})
        assert "You have met 26 settlers in this playthrough: 1 with one of the voices below, " \
               "25 with a voice that is no longer given out" in page
        earlier = page.split("id='earlier'")[1].split("</details>")[0]
        assert "2 voices, 25 settlers" in earlier
        assert earlier.index("rand_f02") < earlier.index("rand_m01")
        assert "<span class='hint note used'>22 settlers</span>" in _row(earlier, "rand_f02")
        # shut until asked for: with every settler on such a voice it is a long list
        assert "<details class='group' id='earlier'>" in page
        rest = page.split("id='others'")[1]
        assert "rand_f02" not in rest and "npcfpiper" in rest

    def test_with_every_settler_on_a_given_out_voice_there_is_no_such_list(self):
        page = build_voices_html([], POOL, ["npcfpiper"], used={"femaleeventoned": 4})
        assert "id='earlier'" not in page
        assert "You have met 4 settlers in this playthrough: 4 with one of the voices below.</p>" in page
        assert "You have not met a settler" in build_voices_html([], POOL, [])

    def test_a_game_voice_you_gave_to_someone_says_so(self):
        page = build_voices_html([], POOL, ["npcfpiper"], given={"npcfpiper": ["A Companion"]})
        assert "you gave it to A Companion" in _row(page, "npcfpiper")

    def test_the_page_says_what_making_a_voice_does_and_what_to_do_next(self):
        """"Add a voice" with a file box said nothing of what the file becomes or where the voice is then used."""
        section = build_voices_html(OWN, POOL, []).split("id='add'")[1].split("</section>")[0]
        assert "Make a voice from a recording" in section
        assert "speaks every line sounding like the recording" in section
        assert "Give to a character" in section and "New settlers may get it" in section

    def test_a_voice_of_your_own_is_given_to_a_character_from_its_row(self):
        """Its name had to be typed into a box on another page."""
        row = _row(build_voices_html(OWN, POOL, []), "own_bob")
        assert "href='/characters?voice=own_bob#edit'" in row and "Give to a character" in row

    def test_it_says_where_a_recording_goes_for_the_voice_server_that_is_set(self):
        """The page said the recording \"is sent only to your own voice server\": untrue of a rented machine."""
        here = where_recordings_go("http://127.0.0.1:7860")
        assert "goes no further" in here and "runs on this PC" in here
        assert "goes no further" in where_recordings_go("http://localhost:7860/")
        network = where_recordings_go("http://192.168.1.20:7860")
        assert "192.168.1.20" in network and "your own network" in network and "goes no further" not in network
        away = where_recordings_go("https://gpu-7.example.com:8443/voice")
        assert "gpu-7.example.com" in away and "someone else's computer" in away and "goes no further" not in away
        assert "someone else's computer" in where_recordings_go("http://8.8.4.4:7860")
        assert "no voice server address is set" in where_recordings_go("")
        page = build_voices_html([], POOL, [], server="https://gpu-7.example.com:8443")
        assert "someone else&#x27;s computer" in page.split("id='where'")[1].split("</p>")[0]
        assert "only to your own voice server" not in page

    def test_nothing_added_says_so(self):
        assert "None yet." in build_voices_html([], POOL, [])

    def test_a_tick_says_who_gets_a_voice(self):
        """Buttons reading \"Switch on\" and \"Switch off\" said neither what was switched nor which way it was."""
        page = build_voices_html(OWN, POOL, [])
        assert "Switch on" not in page and "Switch off" not in page
        off_row, on_row, own_row = _row(page, "femalerough"), _row(page, "femaleeventoned"), _row(page, "own_bob")
        assert "type='checkbox' name='on' value='1' aria-label='New settlers may be given femalerough'" in off_row
        assert "type='checkbox' name='on' value='1' checked" in on_row and "action='/voices/pool'" in on_row
        assert "type='checkbox' name='on' value='1' checked" in own_row and "action='/voices/settlers'" in own_row
        assert "New settlers may get it</label>" in own_row
        # what an unticked box sends, and the button that sends it where no script runs
        assert "<input type='hidden' name='on' value='0'>" in off_row and "<noscript><button type='submit'>" in off_row
        # ticked or not is said in words too, and counted in the group's heading
        assert "class='off'" in page.split("<li data-voice='femalerough'")[1].split(">")[0]
        assert "<span class='hint note offnote'>off</span>" in off_row
        assert "<span class='hint note offnote' hidden>off</span>" in on_row
        assert "1 of 2 given out" in page

    def test_the_characters_voices_have_a_box_that_finds_one(self):
        """With 560 voices the page was 34,000 pixels high (what the box does is in tests/ui)."""
        game = build_voices_html([], POOL, ["npcfpiper", "npcmnick"]).split("id='game'")[1]
        assert "<label for='find'>Find a voice</label>" in game and "<input type='search' id='find'" in game
        # every voice is in the page itself: a browser without script shows the whole list
        assert "<li data-voice='npcfpiper'" in game and "<li data-voice='npcmnick'" in game

    def test_a_refused_upload_keeps_what_was_typed(self):
        page = build_voices_html([], POOL, [], fault="That clip is 2 seconds.",
                                 typed={"name": "Bob", "gender": "male", "new_settlers": True})
        assert "id='fault'" in page and "value='Bob'" in page
        assert "value='male' checked" in page and "name='new_settlers' value='1' checked" in page

    def test_names_cannot_break_the_page(self):
        page = build_voices_html([], {"female": [("x'><script>alert(1)</script>", True)], "male": []}, ["a\"b<c"])
        assert "<script>alert(1)" not in page and "a&quot;b&lt;c" in page


class TestTheRoutes:
    @pytest.fixture
    def client(self, default_config, monkeypatch, tmp_path):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from src.tts.omnivoice import Omnivoice
        from src.ui.start_ui import StartUI
        monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(
            lambda: {"femaleeventoned", "maleboston", "npcfpiper", "singer_one", "rand_f01"}))
        voice_library.use_folder(default_config.save_folder)
        settler_voices.use_folder(default_config.save_folder)
        app = FastAPI()
        StartUI(default_config).add_route_to_server(app)
        yield TestClient(app)
        voice_library.use_folder(None)
        settler_voices.use_folder(None)

    def test_the_page_lists_the_three_kinds_of_voice(self, client):
        page = client.get("/voices")
        assert page.status_code == 200 and 'href="/voices"' in page.text
        pool = page.text.split("id='pool'")[1].split("</section>")[0]
        rest = page.text.split("id='others'")[1]
        assert "data-voice='femaleeventoned'" in pool and "data-voice='femaleeventoned'" not in rest
        assert "data-voice='npcfpiper'" in rest and "data-voice='singer_one'" in rest

    def test_an_uploaded_clip_is_listed_and_can_be_removed(self, client, default_config):
        reply = client.post("/voices/add", data={"name": "Bob", "gender": "male", "new_settlers": "1"},
                            files={"clip": ("bob.wav", clip(), "audio/wav")})
        assert reply.status_code == 200 and "Bob is ready." in reply.text and "data-voice='own_bob'" in reply.text
        assert voice_library.for_new_settlers("male") == ["own_bob"]
        client.post("/voices/settlers", data={"voice": "own_bob", "on": "0"})
        assert voice_library.for_new_settlers("male") == []
        gone = client.post("/voices/remove", data={"voice": "own_bob"})
        assert "None yet." in gone.text and voice_library.listing() == []

    def test_a_clip_that_is_too_short_comes_back_with_the_reason(self, client):
        reply = client.post("/voices/add", data={"name": "Bob", "gender": "male"},
                            files={"clip": ("bob.wav", clip(seconds=2), "audio/wav")})
        assert reply.status_code == 400 and "at least 5 seconds" in reply.text and "value='Bob'" in reply.text
        assert voice_library.listing() == []

    def test_a_settler_voice_is_switched_off_and_on(self, client):
        voice = SETTLER_VOICES["female"][1]
        client.post("/voices/pool", data={"voice": voice, "on": "0"})
        assert settler_voices.switched_off() == frozenset({voice})
        client.post("/voices/pool", data={"voice": voice, "on": "1"})
        assert settler_voices.switched_off() == frozenset()

    def test_play_gives_the_sound_the_voice_server_made(self, client, monkeypatch):
        from src import voice_preview
        asked = {}

        def speak(base, stem, text="", sample=None):
            asked.update(base=base, stem=stem, text=text, sample=sample)
            return b"RIFF" + b"\0" * 40, ""

        monkeypatch.setattr(voice_preview, "speak", speak)
        reply = client.get("/voices/say", params={"voice": "femaleeventoned", "text": "Hello."})
        assert reply.status_code == 200 and reply.headers["content-type"].startswith("audio/wav")
        assert reply.content[:4] == b"RIFF" and asked["stem"] == "femaleeventoned" and asked["sample"] is None

    def test_play_sends_the_clip_of_a_voice_of_your_own(self, client, monkeypatch, default_config):
        from src import voice_preview
        client.post("/voices/add", data={"name": "Bob", "gender": "male"}, files={"clip": ("bob.wav", clip(), "audio/wav")})
        asked = {}
        monkeypatch.setattr(voice_preview, "speak",
                            lambda base, stem, text="", sample=None: (asked.update(sample=sample) or (b"RIFF" + b"\0" * 40, "")))
        client.get("/voices/say", params={"voice": "own_bob"})
        assert asked["sample"] is not None and asked["sample"].name == "own_bob.wav" and asked["sample"].is_file()

    def test_play_says_why_there_is_no_sound(self, client, monkeypatch):
        from src import voice_preview
        monkeypatch.setattr(voice_preview, "speak", lambda *a, **k: (None, "The voice server did not answer."))
        reply = client.get("/voices/say", params={"voice": "femaleeventoned"})
        assert reply.status_code == 502 and reply.json() == {"fault": "The voice server did not answer."}
