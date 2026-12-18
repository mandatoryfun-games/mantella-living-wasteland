"""The pages as a browser shows them: a real server on a spare port, a real (headless) browser.

What the other page tests cannot see is here: what a page does when it opens, and what is on screen. Both faults
these were written for were of that kind - the settings page storing its old value over a newer one as it opened,
and a section that opened on nothing.

Skipped where Playwright or its browser is not installed (pip install -r requirements-test.txt, then
python -m playwright install chromium).
"""
import socket
import pathlib
import threading
import time

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

from src import setup_checks  # noqa: E402
from src.config.config_loader import ConfigLoader  # noqa: E402
from src.config.definitions.game_definitions import GameEnum  # noqa: E402

NEW_ADDRESS = "http://192.168.1.20:7861"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def browser():
    with playwright_api.sync_playwright() as p:
        try:
            chromium = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"no browser for Playwright: {str(e).splitlines()[0]}")
        yield chromium
        chromium.close()


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The pages of a new Fallout 4 VR install, served for real. Yields (address, config)."""
    import requests
    import uvicorn
    from fastapi import FastAPI
    from src.ui.start_ui import StartUI

    def nothing_there(*a, **kw):
        raise ConnectionError("no voice server in the suite")

    monkeypatch.setattr(requests, "get", nothing_there)
    monkeypatch.setattr(setup_checks, "_microphones", lambda: 1)
    # a saved key fetches the model list: never from the suite
    from src.llm.client_base import ClientBase
    monkeypatch.setattr(ClientBase, "get_model_list", staticmethod(lambda *a, **k: None))
    config = ConfigLoader(str(tmp_path / "Mantella"), game_override=GameEnum.FALLOUT4_VR)
    app = FastAPI()
    StartUI(config).add_route_to_server(app)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started, "the pages did not come up"
    yield f"http://127.0.0.1:{port}", config
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def page(browser):
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(20000)
    yield page
    context.close()


def _open_settings(page, address):
    page.goto(f"{address}/ui?__theme=dark")
    page.get_by_role("tab").first.wait_for()
    # not "network idle": the page keeps a connection open to the server for as long as it is shown
    page.wait_for_timeout(1500)


def _name(config, identifier) -> str:
    return config.definitions.get_config_value_definition(identifier).name


class TestSetup:
    def test_a_wrong_folder_is_refused_on_the_page(self, site, page, tmp_path):
        address, config = site
        before = setup_checks.value_of(config, setup_checks.GAME_FOLDER)
        page.goto(f"{address}/setup")
        page.fill("#setup-game", str(tmp_path / "not there"))
        page.click("form[action='/setup/game'] button")
        page.wait_for_selector("#fault")
        assert "There is no folder" in page.inner_text("#fault")
        assert setup_checks.value_of(config, setup_checks.GAME_FOLDER) == before

    def test_a_right_folder_ticks_its_line(self, site, page, tmp_path):
        address, config = site
        game = tmp_path / "Fallout 4 VR"
        game.mkdir()
        (game / "Fallout4VR.exe").write_bytes(b"MZ")
        page.goto(f"{address}/setup")
        assert page.locator("li[data-check='game']").get_attribute("class") == "todo"
        page.fill("#setup-game", str(game))
        page.click("form[action='/setup/game'] button")
        page.wait_for_selector("#message")
        assert page.locator("li[data-check='game']").get_attribute("class") == "ok"
        assert page.input_value("#setup-game") == str(game)

    def test_inside_a_list_its_own_folders_are_shown_and_not_offered_for_change(self, site, page, tmp_path,
                                                                                 monkeypatch):
        """A server in a list's mods\\MantellaServer uses the list's Stock Game and Mantella mod: the page says
        so and has no box for them (a box would change the setting another install on the PC uses)."""
        from src import voice_folders
        address, config = site
        root = tmp_path / "list"
        (root / "Stock Game").mkdir(parents=True)
        (root / "Stock Game" / "Fallout4VR.exe").write_bytes(b"MZ")
        (root / "mods" / "MantellaMod" / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
        (root / "mods" / "MantellaServer").mkdir()
        monkeypatch.setattr(voice_folders, "server_folder", lambda: str(root / "mods" / "MantellaServer"))
        page.goto(f"{address}/setup")
        for key, folder in (("game", root / "Stock Game"), ("mod", root / "mods" / "MantellaMod")):
            line = page.locator(f"li[data-check='{key}']")
            assert line.get_attribute("class") == "ok"
            assert str(folder) in line.inner_text()
            assert "this list" in line.inner_text()
            assert line.locator("form").count() == 0
        # MANTELLA_SHOT_DIR keeps a picture of it for a look by eye
        import os
        if os.environ.get("MANTELLA_SHOT_DIR"):
            page.screenshot(path=os.path.join(os.environ["MANTELLA_SHOT_DIR"], "setup_in_a_list.png"), full_page=True)

    def test_the_key_never_comes_back_to_the_page(self, site, page, tmp_path, monkeypatch):
        address, config = site
        monkeypatch.chdir(tmp_path)
        page.goto(f"{address}/setup")
        page.fill("#setup-key", "sk-test-0123456789abcdef")
        page.click("form[action='/setup/key'] button")
        page.wait_for_selector("#message")
        assert page.input_value("#setup-key") == ""
        assert "sk-test-0123456789abcdef" not in page.content() and "sk-test" not in page.url
        saved = pathlib.Path(config.save_folder) / setup_checks.KEY_FILE      # with the settings
        assert saved.read_text(encoding="utf-8").strip() == "sk-test-0123456789abcdef"

    def test_every_page_of_the_bar_opens_from_setup(self, site, page):
        address, _ = site
        page.goto(f"{address}/setup")
        links = page.locator("nav.mantella-nav a")
        assert links.count() >= 8
        assert links.first.get_attribute("href") == "/setup"
        assert links.first.get_attribute("aria-current") == "page"


class TestSettingsPage:
    def test_an_address_set_on_setup_is_shown_and_stays(self, site, page):
        """The settings page showed the address from server start and, opening, stored it over the new one."""
        address, config = site
        _open_settings(page, address)                   # the page has been open once: its boxes hold the old value
        page.goto(f"{address}/setup")
        page.fill("#setup-voice", NEW_ADDRESS)
        page.click("form[action='/setup/voice'] button")
        page.wait_for_selector("#message")
        assert setup_checks.value_of(config, setup_checks.VOICE_ADDRESS) == NEW_ADDRESS

        _open_settings(page, address)
        page.get_by_role("tab", name="Text-to-Speech").click()
        page.wait_for_function(
            "wanted => [...document.querySelectorAll('input, textarea')].some(box => box.value === wanted)", arg=NEW_ADDRESS)
        page.wait_for_timeout(1500)                     # anything the opening page stores, it has stored by now
        assert setup_checks.value_of(config, setup_checks.VOICE_ADDRESS) == NEW_ADDRESS

    def test_advanced_is_a_section_with_its_settings_in_it(self, site, page):
        """A drop-down that, on this tab, opened on nothing: its one setting was never drawn."""
        address, config = site
        _open_settings(page, address)
        page.get_by_role("tab", name="Large Language Model").click()
        panel = page.locator("[role=tabpanel]:visible")
        heading = panel.locator(".advanced-heading h2")
        heading.wait_for()
        assert heading.text_content().strip() == "Advanced"         # its own text, in whatever case the look shows it
        setting = panel.get_by_text(_name(config, "wait_time_buffer"), exact=True).first
        assert setting.is_visible()
        assert setting.bounding_box()["y"] > heading.bounding_box()["y"]
        assert panel.locator("button:has-text('Advanced')").count() == 0        # no drop-down to open

    def test_a_tab_without_such_settings_has_no_advanced_heading(self, site, page):
        address, _ = site
        _open_settings(page, address)
        page.get_by_role("tab", name="Prompts").click()
        panel = page.locator("[role=tabpanel]:visible")
        panel.locator("textarea").first.wait_for()
        assert panel.locator(".advanced-heading").count() == 0


class TestModelsPage:
    @pytest.fixture
    def table(self, tmp_path, monkeypatch):
        """The model table of a new install, in a folder of its own."""
        from src import model_table
        path = tmp_path / "model_table.json"
        model_table.ensure_exists(path)
        monkeypatch.setattr(model_table, "PATH", path)
        model_table.reset_for_tests()
        yield path
        model_table.reset_for_tests()

    @staticmethod
    def _open(page, task: str) -> None:
        """Opens one kind of call, if it is shut."""
        if not page.locator(f"details[data-task='{task}']").evaluate("part => part.open"):
            page.click(f"details[data-task='{task}'] summary")

    def test_a_model_changed_on_the_page_is_stored(self, table, site, page):
        import json
        address, _ = site
        page.goto(f"{address}/models")
        # a kind of call with nothing set is a heading, shut until it is pressed
        assert not page.locator("[id='combat.model']").is_visible()
        assert "blank" in page.inner_text("details[data-task='combat'] summary")
        self._open(page, "combat")
        self._open(page, "npc")
        page.fill("[id='combat.model']", "maker/fast-model")
        page.fill("[id='npc.0.name']", "A Companion")
        page.fill("[id='npc.0.temperature']", "1.1")
        page.click("div.save button")
        page.wait_for_selector("#saved")
        stored = json.loads(table.read_text(encoding="utf-8"))
        assert stored["combat"] == {"model": "maker/fast-model"}
        assert stored["npc"] == {"A Companion": {"temperature": 1.1}}
        # what was set is open when the page comes back, and its heading says which model it has
        assert page.locator("[id='combat.model']").is_visible()
        assert page.input_value("[id='combat.model']") == "maker/fast-model"
        assert "maker/fast-model" in page.inner_text("details[data-task='combat'] summary")
        assert "1 character" in page.inner_text("details[data-task='npc'] summary")

    def test_a_wrong_entry_is_shown_again_with_the_reason(self, table, site, page):
        address, _ = site
        before = table.read_text(encoding="utf-8")
        page.goto(f"{address}/models")
        self._open(page, "group")
        page.fill("[id='group.temperature']", "warm")
        page.click("div.save button")
        page.wait_for_selector("#problems")
        assert "group.temperature" in page.inner_text("#problems")
        # the box that was refused is in sight, marked, and tied to what is wrong with it
        box = page.locator("[id='group.temperature']")
        assert box.is_visible() and box.input_value() == "warm"
        assert box.get_attribute("aria-invalid") == "true" and box.get_attribute("aria-describedby") == "problems"
        assert "has a problem" in page.inner_text("details[data-task='group'] summary")
        assert table.read_text(encoding="utf-8") == before


class TestVoicesPage:
    @pytest.fixture
    def voices(self, site, monkeypatch):
        """The Voices page of the new install, with a voice server that answers every line with a short sound."""
        from src import settler_voices, voice_library, voice_preview
        from tests.test_voice_library import clip
        address, config = site
        voice_library.use_folder(config.save_folder)
        settler_voices.use_folder(config.save_folder)
        asked = []

        def speak(base, stem, text="", sample=None):
            asked.append((stem, text, sample))
            return clip(seconds=0.3), ""

        monkeypatch.setattr(voice_preview, "speak", speak)
        yield address, asked
        voice_library.use_folder(None)
        settler_voices.use_folder(None)

    def test_a_clip_is_uploaded_listed_and_played(self, voices, page, tmp_path):
        from tests.test_voice_library import clip
        address, asked = voices
        recording = tmp_path / "bob.wav"
        recording.write_bytes(clip())
        page.goto(f"{address}/voices")
        page.set_input_files("#clip", str(recording))
        page.fill("#name", "Bob")
        page.check("input[name='gender'][value='male']")
        page.click("form[action='/voices/add'] button")
        page.wait_for_selector("#message")
        assert "Bob is ready." in page.inner_text("#message")
        row = page.locator("#own li[data-voice='own_bob']")
        assert row.count() == 1
        page.fill("#line", "Testing, one two.")
        row.locator("button.play").click()
        # said by the name the player gave it, in the box that stays in sight and is read out
        page.wait_for_function("document.getElementById('heard').textContent.indexOf('Playing Bob.') === 0")
        assert page.get_attribute("#heard", "aria-live") == "polite"
        assert asked[-1][0] == "own_bob" and asked[-1][1] == "Testing, one two." and asked[-1][2].name == "own_bob.wav"

    def test_a_clip_that_is_too_short_is_refused_on_the_page(self, voices, page, tmp_path):
        from tests.test_voice_library import clip
        address, _ = voices
        recording = tmp_path / "short.wav"
        recording.write_bytes(clip(seconds=2))
        page.goto(f"{address}/voices")
        page.set_input_files("#clip", str(recording))
        page.fill("#name", "Short")
        page.check("input[name='gender'][value='female']")
        page.click("form[action='/voices/add'] button")
        page.wait_for_selector("#fault")
        assert "at least 5 seconds" in page.inner_text("#fault") and page.input_value("#name") == "Short"
        assert page.locator("#own li[data-voice]").count() == 0

    def test_unticking_a_settler_voice_stops_it_being_given_out(self, voices, page):
        from src import settler_voices
        address, _ = voices
        voice = settler_voices.SETTLER_VOICES["female"][0]
        page.goto(f"{address}/voices")
        row = page.locator(f"#pool li[data-voice='{voice}']")
        assert row.get_attribute("class") == ""
        box = row.locator("form[action='/voices/pool'] input[type=checkbox]")
        assert box.is_checked() and not row.locator(".offnote").is_visible()
        group = page.locator("#pool details.group", has=page.locator(f"li[data-voice='{voice}']"))
        given_out = len(settler_voices.SETTLER_VOICES["female"])
        assert group.locator(".count").inner_text() == f"{given_out} of {given_out} given out"
        page.evaluate("window.stillThisPage = true")
        box.uncheck()
        # saved as it is ticked, and said: the row, the count of its group and the box that is read out
        page.wait_for_function("document.getElementById('heard').textContent.indexOf('Saved') === 0")
        assert row.get_attribute("class") == "off" and row.locator(".offnote").is_visible()
        assert group.locator(".count").inner_text() == f"{given_out - 1} of {given_out} given out"
        assert settler_voices.switched_off() == frozenset({voice})
        assert page.evaluate("window.stillThisPage") is True                  # the page did not load again
        # and it is what the page shows when it is opened again
        page.reload()
        row = page.locator(f"#pool li[data-voice='{voice}']")
        assert row.get_attribute("class") == "off"
        assert not row.locator("input[type=checkbox]").is_checked()

    def test_a_voice_server_that_is_off_is_said_on_the_page(self, voices, page, monkeypatch):
        from src import voice_preview
        address, _ = voices
        monkeypatch.setattr(voice_preview, "speak", lambda *a, **k: (None, "The voice server did not answer. Is it running?"))
        page.goto(f"{address}/voices")
        page.locator("#pool button.play").first.click()
        page.wait_for_selector("#heard.wrong")
        assert "did not answer" in page.inner_text("#heard")

    @pytest.mark.private_files
    def test_the_characters_voices_are_behind_their_search_box(self, voices, page):
        """Five hundred voices made the page 34,000 pixels high."""
        address, _ = voices
        page.goto(f"{address}/voices")
        every = page.locator("#others li[data-voice]").count()
        assert every > 100 and page.locator("#others li[data-voice]:visible").count() == 0
        page.fill("#find", "piper")
        shown = page.locator("#others li[data-voice]:visible")
        assert 0 < shown.count() < 20
        assert all("piper" in name for name in shown.evaluate_all("rows => rows.map(r => r.dataset.voice)"))
        assert "match" in page.inner_text("#found")
        page.fill("#find", "")
        assert page.locator("#others li[data-voice]:visible").count() == 0
        page.click("#showall")
        assert page.locator("#others li[data-voice]:visible").count() == every

    def test_no_voice_name_is_broken_over_lines(self, voices, page):
        """Two tables side by side squeezed the names until they wrapped letter by letter."""
        address, _ = voices
        for width in (1280, 900):
            page.set_viewport_size({"width": width, "height": 800})
            page.goto(f"{address}/voices")
            page.click("#showall")
            broken = page.evaluate("""() => Array.from(document.querySelectorAll('ul.voices .name')).filter(name => {
                const lines = name.getBoundingClientRect().height / parseFloat(getComputedStyle(name).lineHeight);
                return lines > 1.5 || name.scrollWidth > name.clientWidth + 1;
            }).map(name => name.textContent)""")
            assert broken == [], (width, broken[:5])
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width


class TestTheDropDown:
    """The pages' own drop-down (src/ui/picker.py), on the page that has both kinds: the box that finds a
    character among every name, and the voice picker of the character's form."""

    @pytest.fixture
    def people(self, site, monkeypatch):
        """The Characters page, with a voice server that answers every line with a short sound."""
        from src import voice_library, voice_preview
        from tests.test_voice_library import clip
        address, config = site
        voice_library.use_folder(config.save_folder)
        asked = []

        def speak(base, stem, text="", sample=None):
            asked.append(stem)
            return clip(seconds=0.3), ""

        monkeypatch.setattr(voice_preview, "speak", speak)
        yield address, config, asked
        voice_library.use_folder(None)

    @staticmethod
    def _options(page, box: str):
        return page.locator(f"#{box}-list [role=option]")

    def test_it_is_a_combobox_with_a_listbox_the_page_draws(self, people, page):
        address, _, _ = people
        page.goto(f"{address}/characters")
        assert page.locator("select").count() == 0 and page.locator("datalist").count() == 0
        box = page.locator("#name")
        assert box.get_attribute("role") == "combobox" and box.get_attribute("aria-expanded") == "false"
        assert box.get_attribute("aria-autocomplete") == "list"
        listbox = page.locator("#" + box.get_attribute("aria-controls"))
        assert listbox.get_attribute("role") == "listbox" and not listbox.is_visible()
        assert page.locator("label[for='name']").inner_text().startswith("Character")
        box.click()
        assert box.get_attribute("aria-expanded") == "true" and listbox.is_visible()
        first = self._options(page, "name").first
        assert first.get_attribute("aria-selected") == "false"
        assert first.bounding_box()["height"] >= 44                       # a row a laser pointer can hit

    def test_typing_narrows_the_list(self, people, page):
        address, _, _ = people
        page.goto(f"{address}/characters")
        page.click("#name")
        whole = self._options(page, "name").count()
        assert whole == 200 and "more: type a few letters" in page.inner_text("#name-list")      # the first of some 2,000
        page.locator("#name").press_sequentially("nick val")
        names = self._options(page, "name").all_inner_texts()
        assert 0 < len(names) < 10 and all("nick" in n.lower() and "val" in n.lower() for n in names)
        assert "Nick Valentine" in names
        page.locator("#name").fill("zzzzqq")
        assert self._options(page, "name").count() == 0 and "Nothing matches" in page.inner_text("#name-list")

    def test_a_click_picks_and_opens_the_character(self, people, page):
        address, _, _ = people
        page.goto(f"{address}/characters")
        page.locator("#name").press_sequentially("nick val")
        with page.expect_navigation():
            self._options(page, "name").filter(has_text="Nick Valentine").first.click()
        assert "name=Nick+Valentine" in page.url or "name=Nick%20Valentine" in page.url
        assert page.inner_text("#edit h2") == "Nick Valentine"

    def test_the_keyboard_picks_and_opens_the_character(self, people, page):
        address, _, _ = people
        page.goto(f"{address}/characters")
        box = page.locator("#name")
        box.focus()
        box.press_sequentially("piper")
        options = self._options(page, "name")
        assert options.count() >= 1

        def marked() -> str:
            active = box.get_attribute("aria-activedescendant")
            assert active and page.locator(f"[id='{active}']").get_attribute("role") == "option"
            return page.locator(f"[id='{active}']").inner_text()

        first, last = options.first.inner_text(), options.last.inner_text()
        assert marked() == first                                         # typing marks the first match
        box.press("End")
        assert marked() == last
        box.press("Home")
        assert marked() == first
        box.press("ArrowDown")
        box.press("ArrowUp")
        assert marked() == first
        with page.expect_navigation():
            box.press("Enter")
        assert page.inner_text("#edit h2") == first

    def test_escape_leaves_the_choice_as_it_was(self, people, page):
        address, _, _ = people
        page.goto(f"{address}/characters?name=Piper")
        box = page.locator("#voice-box")
        before = box.input_value()
        assert before.startswith("Their own voice") and page.input_value("#advanced_voice_model") == ""
        box.click()
        box.press_sequentially("femaleb")
        assert self._options(page, "voice-box").count() >= 1
        box.press("Escape")
        assert not page.locator("#voice-box-list").is_visible() and box.get_attribute("aria-expanded") == "false"
        assert box.input_value() == before and page.input_value("#advanced_voice_model") == ""

    @pytest.mark.private_files
    def test_the_voice_picked_is_played_and_is_what_the_form_sends(self, people, page):
        from src import character_store
        address, config, asked = people
        page.goto(f"{address}/characters?name=Piper")
        box = page.locator("#voice-box")
        box.click()
        # the whole list, in its groups, with the voice they have marked as the one picked
        assert self._options(page, "voice-box").count() > 100
        assert page.locator("#voice-box-list [role=group]").evaluate_all(
            "groups => groups.map(g => g.getAttribute('aria-label'))") == ["Settler voices", "Other characters' voices"]
        assert page.locator("#voice-box-list [role=option][aria-selected=true]").inner_text().startswith("Their own voice")
        # Play with the first choice picked: the voice they come with
        box.press("Escape")
        own = page.get_attribute("#advanced_voice_model", "data-own")
        assert own
        page.click("#hear")
        page.wait_for_function("document.getElementById('heard').textContent.indexOf('Playing') === 0")
        assert asked[-1] == own
        # pick another by keyboard: it is what Play plays and what Save stores
        box.click()
        box.press_sequentially("femaleboston")
        box.press("Enter")
        assert box.input_value() == "femaleboston" and page.input_value("#advanced_voice_model") == "femaleboston"
        assert not page.locator("#voice-box-list").is_visible()
        page.click("#hear")
        page.wait_for_function("document.getElementById('heard').textContent.indexOf('Playing femaleboston') === 0")
        assert asked[-1] == "femaleboston"
        page.click("#change button[type=submit]")
        page.wait_for_selector("#message")
        stored = character_store.load(config.save_folder, "Fallout4")
        assert [(e["name"], e[character_store.VOICE]) for e in stored] == [("Piper", "femaleboston")]
        # and it is the one picked when they are opened again
        page.goto(f"{address}/characters?name=Piper")
        assert page.input_value("#voice-box") == "femaleboston"
        assert page.input_value("#advanced_voice_model") == "femaleboston"

    def test_undo_asks_to_be_pressed_twice(self, people, page):
        """One slip of a laser pointer on the button beside Change threw a rewritten background away."""
        from src import character_store
        address, config, _ = people
        character_store.upsert(config.save_folder, "Fallout4", {"name": "Piper", "bio": "A reporter with a grudge."})
        page.goto(f"{address}/characters")
        undo = page.locator("ul.changed li[data-name='Piper'] button.remove")
        undo.click()
        assert undo.inner_text() == "Press again to undo"
        assert [e["name"] for e in character_store.load(config.save_folder, "Fallout4")] == ["Piper"]
        with page.expect_navigation():
            undo.click()
        assert character_store.load(config.save_folder, "Fallout4") == []


class TestTheBar:
    def test_every_page_is_reached_from_the_bar_and_marked_there(self, site, page):
        import re
        from urllib.parse import urlparse
        from src.ui.nav import GROUPS, PAGES
        address, _ = site
        page.goto(f"{address}/setup")
        assert page.locator("nav.mantella-nav .mt-nav-label").all_inner_texts() == [title for title, _ in GROUPS]
        assert page.locator("nav.mantella-nav a").count() == len(PAGES)
        for href, *_ in PAGES:
            page.click(f"nav.mantella-nav a[href='{href}']")
            # the Gradio pages draw the bar once they have loaded
            current = page.locator("nav.mantella-nav a[aria-current=page]")
            current.wait_for()
            assert current.count() == 1 and current.get_attribute("href") == href, href
            assert urlparse(page.url).path.rstrip("/") == href.split("?")[0], href      # Gradio serves /ui as /ui/
            assert page.locator("nav.mantella-nav a").count() == len(PAGES), href
            # one page title, and no page says "quest"
            assert page.locator("h1:visible").count() == 1, href
            assert not re.search(r"\bquests?\b", page.inner_text("body").lower()), href

    def test_the_bar_fits_a_1280_window(self, site, page):
        address, _ = site
        page.set_viewport_size({"width": 1280, "height": 800})
        page.goto(f"{address}/voices")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        boxes = page.locator("nav.mantella-nav a").evaluate_all(
            "links => links.map(a => { const r = a.getBoundingClientRect(); return [r.left, r.right, r.height, r.top]; })")
        assert all(left >= 0 and right <= 1280 and height >= 44 for left, right, height, _ in boxes)
        assert len({top for *_, top in boxes}) <= 2                       # two lines of links at most
        # a group is never broken in two: its links are on one line
        for group in page.locator("nav.mantella-nav .mt-nav-links").all():
            tops = group.locator("a").evaluate_all("links => links.map(a => a.getBoundingClientRect().top)")
            assert len(set(tops)) == 1

    def test_the_keyboard_jumps_over_the_bar(self, site, page):
        address, _ = site
        page.goto(f"{address}/voices")
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.className") == "mt-skip"
        assert page.locator(".mt-skip").bounding_box()["y"] >= 0             # in sight once it has the keyboard
        page.keyboard.press("Enter")
        assert page.evaluate("document.activeElement.id") == "mt-content"
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.id") == "line"          # the first box of the page itself

    def test_the_playthrough_is_switched_from_the_bar(self, site, page):
        import json
        import pathlib
        from src.ui import viewed_world
        from src.ui.viewed_world import viewed
        address, config = site
        viewed_world._chosen.clear()
        (pathlib.Path(config.save_folder) / "worlds.json").write_text(json.dumps({"worlds": {
            "default": {"player": "Nora", "created": 1000.0, "last_used": 200.0},
            "abc123": {"player": "Nate", "created": 2000.0, "last_used": 100.0}}}), encoding="utf-8")
        page.goto(f"{address}/contacts")
        box = page.locator("#mt-world")
        assert box.input_value().startswith("Nora - started")
        assert page.locator("label[for='mt-world']").inner_text() == "Playthrough"
        box.click()
        options = page.locator("#mt-world-list [role=option]")
        assert options.count() == 2
        with page.expect_navigation():
            options.filter(has_text="Nate - started").click()
        assert page.url.endswith("/contacts") and viewed(config.save_folder) == "abc123"
        assert page.locator("#mt-world").input_value().startswith("Nate - started")
        viewed_world._chosen.clear()


class TestNewSingerForm:
    def test_woman_or_man_can_be_chosen(self, site, page):
        """The two round buttons were drawn a pixel wide: there was a question and nothing to answer it with."""
        address, _ = site
        page.goto(f"{address}/singers")
        for value in ("F", "M"):
            button = page.locator(f"form[action='/singers/new'] input[name='gender'][value='{value}']")
            box = button.bounding_box()
            assert box["width"] >= 20 and box["height"] >= 20, box
            button.check()
            assert button.is_checked()
        assert not page.locator("form[action='/singers/new'] input[name='gender'][value='F']").is_checked()

    def test_every_box_of_the_form_is_there_to_fill(self, site, page):
        address, _ = site
        page.goto(f"{address}/singers")
        form = page.locator("form[action='/singers/new']")
        for control in ("input[name='stage_name']", "input[name='voice']", "input[name='songs']", "button[type='submit']"):
            box = form.locator(control).bounding_box()
            assert box and box["width"] >= 40 and box["height"] >= 24, control
