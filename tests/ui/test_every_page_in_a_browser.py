"""Every page as a person uses it: a real server on a spare port, a real (headless) browser, and what is on
disk afterwards.

Each test is one thing somebody does on a page - Given what is there, When they press or type, Then what
they see and what is stored. Nothing is asked of the page builders directly: a page that draws the right
HTML and whose script then stops the button from working fails here and nowhere else.

Skipped where Playwright or its browser is not installed (see tests/ui/test_pages_in_a_browser.py).
"""
import json
import pathlib
import re
import sqlite3
import threading
import time

import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

from tests.ui.test_pages_in_a_browser import _free_port, browser, page, site  # noqa: E402, F401

expect = playwright_api.expect

WOMAN, MAN = 1, 0


# --- what the pages are given to show ---------------------------------------------------------------------

def _settler(name, settlement="", job="", day=0.0, gender=WOMAN, voice="", bio="", race="Human") -> dict:
    """One entry of the settlers' register, as the game side writes it."""
    return {"ref_id": "", "assigned_name": name, "bio": bio or f"{name} has farmed here since the first harvest.",
            "voice_model": voice, "gender": gender, "race": race, "original_game_name": "Settler",
            "created_at": "2287-10-23T00:00:00", "last_seen_settlement": settlement, "last_seen_job": job,
            "last_seen_game_days": day}


def _registry_path(config) -> pathlib.Path:
    return pathlib.Path(config.save_folder) / "generic_npc_registry.json"


def _write_settlers(config, settlers: dict) -> None:
    _registry_path(config).write_text(json.dumps(settlers), encoding="utf-8")


SETTLERS = {
    "0A11C0": _settler("Betty Hooper", "Greentop Nursery", "farmer", 30.0,
                       bio="Betty Hooper grew up on a brahmin run and never liked the animals."),
    "0A11C1": _settler("Bob Marsh", "Greentop Nursery", "guard", 29.0, gender=MAN),
    "0A11C2": _settler("Wilma Stone", "Oberland Station", "shopkeeper", 20.0),
    "0A11C3": _settler("Gus Tanner", "Tenpines Bluff", "scavenger", 10.0, gender=MAN),
    "0A11C4": _settler("Nora Quill", "Hangman's Alley", "doctor", 5.0),
    "0A11C9": _settler("Unseen Ursula"),
    "0A11D0@abc123": _settler("Nell Elsewhere", "Greentop Nursery", "farmer", 31.0),
}

CONTACTS = {
    "Vera Pike": {"name": "Vera Pike", "is_pilot": True, "last_seen": "Greentop Nursery",
                  "voice_model": "femaleeventoned", "ref_id": "0B22A0"},
    "Old Marge": {"name": "Old Marge", "is_companion": True, "last_seen": "Tenpines Bluff", "unreachable": "dead"},
    "Hank Dorsey": {"name": "Hank Dorsey", "is_companion": True, "last_seen": "Oberland Station"},
}


def _write_contacts(config, book: dict) -> None:
    (pathlib.Path(config.save_folder) / "radio_contacts.json").write_text(json.dumps(book), encoding="utf-8")


def _conversations_folder(config) -> pathlib.Path:
    folder = pathlib.Path(config.save_folder) / "data" / "Fallout4" / "conversations"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


MANY_FACTS = 45


def _write_memory(config) -> dict:
    """A small memory graph where the page looks for it: two people with a memory of their own, a place, and
    one person with more facts than a page shows at once. The ids of the entries by name."""
    from src.remember.graph import MemoryGraph
    folder = _conversations_folder(config)
    graph = MemoryGraph(folder / "memory_graph.db")
    ids = {}
    for kind, name, role, remembers in (("person", "Hank Dorsey", "companion", True),
                                        ("person", "Vera Pike", "named", True),
                                        ("place", "Greentop Nursery", "", False),
                                        ("person", "Wilma Stone", "", False)):
        ids[name] = graph.add_entity(kind, name, world_id="default", role=role, has_memory=remembers, source="test")
    # the graph has no call that writes one fact without a conversation behind it: written as its rows
    c, now = graph._conn, time.time()

    def fact(subject, predicate, obj=None, value=None, day=1.0, feeling=0, known=()):
        fid = c.execute("INSERT INTO fact (world_id, subject_id, predicate, object_id, value, valid_from_day, "
                        "recorded_at, importance, feeling) VALUES (?,?,?,?,?,?,?,?,?)",
                        ("default", ids[subject], predicate, ids.get(obj), value, day, now, 2, feeling)).lastrowid
        for who, how in known:
            c.execute("INSERT INTO known_by VALUES (?,?,?,?)", (fid, ids[who], how, day))
        return fid

    fact("Vera Pike", "lives_at", "Greentop Nursery", day=12.0, known=[("Vera Pike", "witnessed")])
    said = fact("Hank Dorsey", "feels_about", "Vera Pike", "trusts her", day=14.0, feeling=1,
                known=[("Hank Dorsey", "witnessed"), ("Vera Pike", "told")])
    for n in range(MANY_FACTS):
        fact("Wilma Stone", "other", value=f"sold {n + 1} melons at the market", day=20.0 + n,
             known=[("Hank Dorsey", "witnessed")])
    c.execute("INSERT INTO fact_source VALUES (?, 'conv1', 7)", (said,))
    c.execute("INSERT INTO episode (world_id, conversation_id, game_day_from, game_day_to) VALUES ('default', 'conv1', 14, 14)")
    c.commit()
    graph.close()
    lines = sqlite3.connect(folder / "conversations.db")
    lines.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, npc_name TEXT, role TEXT, content TEXT)")
    lines.execute("INSERT INTO messages VALUES (7, 'Hank Dorsey', 'assistant', 'Vera never once left me on the ground.')")
    lines.commit()
    lines.close()
    return ids


def _write_diary(config, entries) -> None:
    """Diary entries in the conversations database: (who, what they wrote)."""
    db = sqlite3.connect(_conversations_folder(config) / "conversations.db")
    db.execute("CREATE TABLE IF NOT EXISTS diary_entries (id INTEGER PRIMARY KEY, world_id TEXT, npc_name TEXT, "
               "npc_ref_id TEXT, content TEXT, game_days_from REAL, game_days_to REAL, created_at REAL, location TEXT)")
    for who, wrote in entries:
        db.execute("INSERT INTO diary_entries (world_id, npc_name, npc_ref_id, content, game_days_from, game_days_to, "
                   "created_at, location) VALUES ('default', ?, '', ?, 10.0, 17.0, 1000.0, 'Greentop Nursery')", (who, wrote))
    db.commit()
    db.close()


SINGER, SINGER_FOLDER = "Dolly Marlow", "dollymarlow"
SONGS = ("Moonlight Mile.wav", "Paper Lantern.wav")


def _make_singer(root, name=SINGER, songs=SONGS) -> str:
    """A singer as the New singer form leaves them: a talking recording and songs that are not built yet."""
    from src import singer_maker
    from tests.test_voice_library import clip
    folder, fault = singer_maker.new_singer(root, name, "F")
    assert not fault, fault
    assert not singer_maker.set_voice(root, folder, clip(seconds=6), "talking.wav")
    for number, song in enumerate(songs):
        assert not singer_maker.add_song(root, folder, clip(seconds=5.5 + number / 2), song)[1]
    return folder


def _build_songs(root, folder, songs=SONGS[:1]) -> pathlib.Path:
    """The list of built songs a finished build leaves in the pack."""
    from src.singer_packs import sha1_of
    built = root / folder / "_built"
    built.mkdir(exist_ok=True)
    listing = built / "songs.json"
    listing.write_text(json.dumps({"id": folder, "voice": folder, "songs": [
        {"source": song, "title": pathlib.Path(song).stem, "duration": 187,
         "sha1": sha1_of(root / folder / "songs" / song)} for song in songs]}), encoding="utf-8")
    return listing


class _SingerStandIns:
    """The Bar Singers page over a singers folder of its own, with nothing built or downloaded for real: a
    build "works" on each song until the test lets it go on, and the tools are installed or not as the test
    says."""

    def __init__(self, config, root, monkeypatch):
        from src import singer_builds, singer_packs, singer_tools
        self.root, self.tools_installed, self.go_on = root, True, threading.Event()
        root.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(singer_packs, "default_root", lambda: root)
        self.builds = singer_builds.Builds(root, build=self._build, start_thread=False)
        monkeypatch.setattr(singer_builds, "builds_for", lambda r: self.builds)
        monkeypatch.setattr(singer_tools, "separator_python",
                            lambda save, r: "python.exe" if self.tools_installed else "")
        installer = singer_tools.Installer(config.save_folder, root, install_fn=lambda *a, **k: "", start_thread=False)
        monkeypatch.setattr(singer_tools, "installer_for", lambda save, r: installer)

    def _build(self, pack, before_song, after_song, log):
        for song in sorted((pack / "songs").iterdir()):
            before_song(song.name)
            if not self.go_on.wait(timeout=20):
                raise RuntimeError("the test never let the build go on")
            after_song(song.name, {"title": song.stem})
        return {"songs": []}

    def start_building(self, folder) -> threading.Thread:
        """The build thread of the server, started by hand; returns once it is working on the first song."""
        thread = threading.Thread(target=self.builds.run_queue, daemon=True)
        thread.start()
        deadline = time.time() + 10
        while not self.builds.status(folder).get("song") and time.time() < deadline:
            time.sleep(0.02)
        assert self.builds.status(folder).get("song"), "the build did not start"
        return thread


# --- 1. Settler Roster ------------------------------------------------------------------------------------

class TestSettlerRoster:
    @pytest.fixture
    def roster(self, site):
        """The roster of a playthrough with five settlers seen at four settlements, one never seen, and one
        settler of another playthrough."""
        from src import settler_voices, voice_library
        address, config = site
        voice_library.use_folder(config.save_folder)
        settler_voices.use_folder(config.save_folder)
        _write_settlers(config, SETTLERS)
        yield address, config
        voice_library.use_folder(None)
        settler_voices.use_folder(None)

    @staticmethod
    def _row(page, name):
        return page.locator("tr", has=page.get_by_role("link", name=name, exact=True))

    def test_the_settlers_of_the_playthrough_are_listed_by_settlement_the_last_visited_first(self, roster, page):
        address, _ = roster
        page.goto(f"{address}/roster")
        places = page.locator("details.place")
        assert [" ".join(t.split()) for t in places.locator("summary h2").all_text_contents()] == [
            "Greentop Nursery", "Oberland Station", "Tenpines Bluff", "Hangman's Alley"]
        greentop = places.nth(0)
        assert greentop.locator("summary .count").inner_text() == "2"
        assert greentop.locator("td.name").all_inner_texts() == ["Betty Hooper", "Bob Marsh"]
        assert self._row(page, "Betty Hooper").locator("td.job").inner_text() == "farmer"
        assert self._row(page, "Betty Hooper").locator("td.day").inner_text() == "day 30"
        assert "5 settlers in 4 settlements." in page.inner_text("#found")
        assert "1 more named settler not yet sighted" in page.inner_text("main")
        body = page.inner_text("body")
        assert "Unseen Ursula" not in body
        assert "Nell Elsewhere" not in body                      # another playthrough's settler

    def test_a_settlement_visited_long_ago_is_a_heading_until_it_is_pressed(self, roster, page):
        address, _ = roster
        page.goto(f"{address}/roster")
        nora = page.get_by_role("link", name="Nora Quill")
        assert page.get_by_role("link", name="Gus Tanner").is_visible() and not nora.is_visible()
        page.locator("details.place summary", has_text="Hangman's Alley").click()
        assert nora.is_visible()

    def test_the_find_box_narrows_the_settlers_to_those_that_match(self, roster, page):
        address, _ = roster
        page.goto(f"{address}/roster")
        shown = page.locator("td.name a:visible")
        before = shown.all_inner_texts()
        assert before == ["Betty Hooper", "Bob Marsh", "Wilma Stone", "Gus Tanner"]
        page.fill("#find", "guard")
        assert shown.all_inner_texts() == ["Bob Marsh"]
        assert page.inner_text("#found") == "1 settler found."
        assert page.locator("details.place:visible summary h2").all_text_contents() == ["Greentop Nursery"]
        # a word of the settlement finds its settlers, and opens a settlement that was shut
        page.fill("#find", "hangman")
        assert shown.all_inner_texts() == ["Nora Quill"]
        # every word typed must be theirs
        page.fill("#find", "greentop farmer")
        assert shown.all_inner_texts() == ["Betty Hooper"]
        page.fill("#find", "zzzz")
        assert shown.count() == 0 and page.inner_text("#found") == "Nobody matches."
        page.fill("#find", "")
        assert shown.all_inner_texts() == before
        assert "5 settlers in 4 settlements." in page.inner_text("#found")

    @pytest.mark.private_files
    def test_a_settlers_voice_is_changed_from_their_row_and_waits_to_be_applied(self, roster, page):
        from src.generic_npc_registry import read_voice_overrides
        from src.ui.settler_roster import PENDING
        address, config = roster
        page.goto(f"{address}/roster")
        row = self._row(page, "Betty Hooper")
        box = row.get_by_role("combobox", name="Voice of Betty Hooper")
        assert box.input_value() == "" and not row.locator(".pending").is_visible()
        box.click()
        options = row.locator("[role=option]")
        assert options.count() > 1
        chosen = options.nth(1).inner_text()
        options.nth(1).click()
        assert box.input_value() == chosen
        assert read_voice_overrides(str(_registry_path(config))) == {}          # nothing until Save is pressed
        page.evaluate("window.stillThisPage = true")
        row.get_by_role("button", name="Save the voice of Betty Hooper").click()
        expect(row.locator(".pending")).to_have_text(PENDING)
        assert read_voice_overrides(str(_registry_path(config))) == {"0A11C0": chosen}
        assert page.evaluate("window.stillThisPage") is True                    # the page did not load again
        # the register itself is the game side's to write: the voice waits beside it
        assert json.loads(_registry_path(config).read_text(encoding="utf-8"))["0A11C0"]["voice_model"] == ""
        # and it is still shown as waiting when the page is opened again
        page.reload()
        row = self._row(page, "Betty Hooper")
        assert row.get_by_role("combobox", name="Voice of Betty Hooper").input_value() == chosen
        assert row.locator(".pending").inner_text() == PENDING
        assert not self._row(page, "Bob Marsh").locator(".pending").is_visible()

    @pytest.mark.private_files
    def test_a_womans_row_offers_other_voices_than_a_mans(self, roster, page):
        address, _ = roster
        page.goto(f"{address}/roster")
        offered = {}
        for name in ("Betty Hooper", "Bob Marsh"):
            row = self._row(page, name)
            row.get_by_role("combobox", name=f"Voice of {name}").click()
            offered[name] = set(row.locator("[role=option]").all_inner_texts())
            page.keyboard.press("Escape")
        assert offered["Betty Hooper"] and offered["Bob Marsh"]
        assert not offered["Betty Hooper"] & offered["Bob Marsh"]

    def test_opening_a_settler_shows_who_they_are_their_background_and_their_profile(self, roster, page):
        from src import settler_texts
        address, config = roster
        settler_texts.set_profile(settler_texts.db_path_for(config.save_folder), "0A11C0",
                                  "Wants a greenhouse of her own. Worries about the well.")
        page.goto(f"{address}/roster")
        with page.expect_navigation():
            page.get_by_role("link", name="Betty Hooper").click()
        assert page.url.endswith("/roster/settler/0A11C0")
        assert page.inner_text("h1") == "Betty Hooper"
        facts = page.inner_text("p.facts")
        assert "woman" in facts and "farmer at Greentop Nursery" in facts and "day 30" in facts
        assert page.get_by_label("Background").input_value() == SETTLERS["0A11C0"]["bio"]
        assert page.get_by_label("Profile").input_value() == "Wants a greenhouse of her own. Worries about the well."
        assert page.get_by_role("button", name="Put the original back").count() == 0     # nothing was rewritten
        # the bar still marks the roster, and there is a way back to it
        assert page.locator("nav.mantella-nav a[aria-current=page]").get_attribute("href") == "/roster"
        with page.expect_navigation():
            page.get_by_role("link", name="Settler Roster").first.click()
        assert page.url.endswith("/roster")

    def test_a_rewritten_background_is_stored_and_the_original_can_be_put_back(self, roster, page):
        from src import settler_texts
        address, config = roster
        db = settler_texts.db_path_for(config.save_folder)
        rewritten = "Betty Hooper ran a caravan before she settled, and still counts everything twice."
        page.goto(f"{address}/roster/settler/0A11C0")
        page.get_by_label("Background").fill(rewritten)
        page.get_by_label("Profile").fill("Hums while she works.")
        with page.expect_navigation():
            page.get_by_role("button", name="Save background and profile").click()
        assert "Saved" in page.inner_text(".banner.saved")
        assert settler_texts.get(db, "0A11C0") == {"profile": "Hums while she works.", "bio": rewritten}
        assert page.get_by_label("Background").input_value() == rewritten
        assert page.locator("h2 .badge").inner_text() == "edited"
        # the original is two presses away, and the profile is left alone by it
        page.get_by_role("button", name="Put the original back").click()
        with page.expect_navigation():
            page.get_by_role("button", name="Press again to put it back").click()
        assert settler_texts.get(db, "0A11C0") == {"profile": "Hums while she works.", "bio": ""}
        assert page.get_by_label("Background").input_value() == SETTLERS["0A11C0"]["bio"]
        assert page.locator("h2 .badge").count() == 0
        assert page.get_by_role("button", name="Put the original back").count() == 0

    def test_putting_the_original_back_asks_to_be_pressed_twice(self, roster, page):
        """The button is under the box being written in, and what it discards cannot be got back."""
        from src import settler_texts
        address, config = roster
        db = settler_texts.db_path_for(config.save_folder)
        settler_texts.set_bio(db, "0A11C0", "A background somebody spent an evening on.")
        page.goto(f"{address}/roster/settler/0A11C0")
        page.get_by_role("button", name="Put the original back").click()
        page.wait_for_timeout(1000)                             # long enough for one press to have done it
        assert settler_texts.get(db, "0A11C0")["bio"] == "A background somebody spent an evening on."

    def test_a_background_saved_as_it_was_is_not_kept_as_a_rewrite(self, roster, page):
        from src import settler_texts
        address, config = roster
        page.goto(f"{address}/roster/settler/0A11C0")
        with page.expect_navigation():
            page.get_by_role("button", name="Save background and profile").click()
        assert settler_texts.get(settler_texts.db_path_for(config.save_folder), "0A11C0")["bio"] == ""
        assert page.locator("h2 .badge").count() == 0

    def test_a_settler_who_is_not_there_is_said_so_with_a_way_back(self, roster, page):
        address, _ = roster
        reply = page.goto(f"{address}/roster/settler/NOBODY")
        assert reply.status == 404 and "No such settler" in page.inner_text("body")
        with page.expect_navigation():
            page.get_by_role("link", name="Back").click()
        assert page.url.endswith("/roster")

    def test_before_anyone_is_met_the_page_says_how_settlers_get_here(self, site, page):
        address, _ = site
        page.goto(f"{address}/roster")
        assert "Nobody sighted yet" in page.inner_text("main")
        assert page.locator("#find").count() == 0


# --- 2. Radio Contacts ------------------------------------------------------------------------------------

class TestRadioContacts:
    @pytest.fixture
    def contacts(self, site):
        address, config = site
        _write_contacts(config, CONTACTS)
        return address, config

    @staticmethod
    def _row(page, name):
        return page.locator("tr", has=page.locator("td .name", has_text=name))

    def test_the_contacts_of_the_book_are_listed_the_pilot_first(self, contacts, page):
        address, _ = contacts
        page.goto(f"{address}/contacts")
        sections = page.locator("main section")
        assert [h.evaluate("h => h.firstChild.textContent") for h in sections.locator("h2").all()] == ["Pilot", "Companions"]
        assert sections.locator("h2 .count").all_inner_texts() == ["1", "2"]
        assert sections.nth(0).locator("td .name").all_inner_texts() == ["Vera Pike"]
        assert sections.nth(1).locator("td .name").all_inner_texts() == ["Hank Dorsey", "Old Marge"]
        vera = self._row(page, "Vera Pike").locator("td")
        assert "voice femaleeventoned" in vera.nth(0).inner_text() and "ref 0B22A0" in vera.nth(0).inner_text()
        assert vera.nth(1).inner_text() == "Greentop Nursery"
        assert vera.nth(2).inner_text() == "reachable"

    def test_a_contact_who_cannot_be_reached_says_why(self, contacts, page):
        address, _ = contacts
        page.goto(f"{address}/contacts")
        assert "unreachable (dead)" in self._row(page, "Old Marge").locator("td").nth(2).inner_text()
        assert "unreachable" not in self._row(page, "Hank Dorsey").inner_text()

    def test_a_blocked_contact_is_marked_and_stored_and_unblock_reverses_it(self, contacts, page):
        from src.incoming_calls import load_blocked
        address, config = contacts
        page.goto(f"{address}/contacts")
        assert "blocked" not in self._row(page, "Hank Dorsey").inner_text()
        with page.expect_navigation():
            page.get_by_role("button", name="Stop Hank Dorsey calling you").click()
        assert page.url.endswith("/contacts")
        row = self._row(page, "Hank Dorsey")
        assert "blocked: never calls you" in row.inner_text()
        assert row.get_by_role("button").inner_text() == "Unblock"
        assert load_blocked(config.save_folder, "default") == {"Hank Dorsey"}
        assert "blocked" not in self._row(page, "Vera Pike").inner_text()          # nobody else
        with page.expect_navigation():
            page.get_by_role("button", name="Let Hank Dorsey call you again").click()
        row = self._row(page, "Hank Dorsey")
        assert "blocked" not in row.inner_text() and row.get_by_role("button").inner_text() == "Block"
        assert load_blocked(config.save_folder, "default") == set()

    def test_an_empty_book_says_how_people_get_into_it(self, site, page):
        address, _ = site
        page.goto(f"{address}/contacts")
        assert "Nobody on file yet" in page.inner_text("main")
        assert page.get_by_role("button", name=re.compile("calling you")).count() == 0


# --- 3. Bar Singers ---------------------------------------------------------------------------------------

class TestBarSingers:
    @pytest.fixture
    def singers(self, site, tmp_path, monkeypatch):
        address, config = site
        stand_ins = _SingerStandIns(config, tmp_path / "singers", monkeypatch)
        yield address, stand_ins
        stand_ins.go_on.set()

    @staticmethod
    def _recordings(tmp_path) -> tuple[str, list[str]]:
        from tests.test_voice_library import clip
        folder = tmp_path / "recordings"
        folder.mkdir()
        (folder / "talking.wav").write_bytes(clip(seconds=6))
        songs = []
        for number, name in enumerate(SONGS):
            (folder / name).write_bytes(clip(seconds=5.5 + number / 2))
            songs.append(str(folder / name))
        return str(folder / "talking.wav"), songs

    @staticmethod
    def _card(page, folder=SINGER_FOLDER):
        return page.locator(f"#singer-{folder}")

    def test_a_singer_is_made_from_the_form_and_their_songs_start_to_build(self, singers, page, tmp_path):
        from src import singer_builds
        address, stand_ins = singers
        talking, songs = self._recordings(tmp_path)
        page.goto(f"{address}/singers")
        assert "No singers yet" in page.inner_text("main")
        form = page.locator("form[action='/singers/new']")
        form.get_by_label(re.compile("Who is it")).fill(SINGER)
        form.get_by_label("Woman").check()
        form.get_by_label(re.compile("A recording of them talking")).set_input_files(talking)
        form.get_by_label(re.compile("Their songs")).set_input_files(songs)
        form.get_by_role("button", name="Make this singer").click()
        page.wait_for_selector("#message", timeout=6000)
        assert f"{SINGER} is made. Their songs are being built now." in page.inner_text("#message")
        card = self._card(page)
        assert card.locator("h2").inner_text().startswith(SINGER)
        assert card.locator("h2 .count").inner_text() == "female"
        assert "Waiting its turn to be built" in card.inner_text()
        assert card.locator("li", has_text="Moonlight Mile.wav").count() == 1
        pack = stand_ins.root / SINGER_FOLDER
        made = json.loads((pack / "singer.json").read_text(encoding="utf-8"))
        assert (made["stage_name"], made["gender"]) == (SINGER, "F")
        assert (pack / "voice.wav").is_file()
        assert sorted(f.name for f in (pack / "songs").iterdir()) == sorted(SONGS)
        assert stand_ins.builds.status(SINGER_FOLDER)["state"] == singer_builds.QUEUED

    def test_the_form_does_not_go_without_a_name(self, singers, page, tmp_path):
        """The browser itself asks for the box: nothing half-filled reaches the server."""
        address, stand_ins = singers
        talking, songs = self._recordings(tmp_path)
        page.goto(f"{address}/singers")
        form = page.locator("form[action='/singers/new']")
        form.get_by_label("Woman").check()
        form.get_by_label(re.compile("A recording of them talking")).set_input_files(talking)
        form.get_by_label(re.compile("Their songs")).set_input_files(songs)
        form.get_by_role("button", name="Make this singer").click()
        assert form.get_by_label(re.compile("Who is it")).evaluate("box => box.validity.valueMissing")
        assert page.locator("#message").count() == 0
        assert [p for p in stand_ins.root.iterdir() if p.is_dir()] == []

    def test_a_build_is_asked_for_shown_as_waiting_and_stopped(self, singers, page):
        from src import singer_builds
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        page.goto(f"{address}/singers")
        card = self._card(page)
        assert "No songs are built yet" in card.inner_text()
        card.get_by_role("button", name="Build 2 new songs").click()
        page.wait_for_selector("#message")
        assert "The build has started." in page.inner_text("#message")
        card = self._card(page)
        assert "Waiting its turn to be built" in card.locator(".build").inner_text()
        assert card.get_by_role("button", name=re.compile("^Build")).count() == 0
        assert stand_ins.builds.status(SINGER_FOLDER)["state"] == singer_builds.QUEUED
        card.get_by_role("button", name="Stop after this song").click()
        page.wait_for_selector("#message")
        card = self._card(page)
        assert "The build was stopped" in card.locator(".build").inner_text()
        assert card.get_by_role("button", name="Build 2 new songs").is_visible()
        assert stand_ins.builds.status(SINGER_FOLDER)["state"] == singer_builds.STOPPED

    def test_a_build_under_way_names_its_song_and_ends_after_it_when_stopped(self, singers, page):
        """The page asks how the build is going by itself: nobody has to load it again to see it end."""
        from src import singer_builds
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        stand_ins.builds.request(SINGER_FOLDER)
        thread = stand_ins.start_building(SINGER_FOLDER)
        page.goto(f"{address}/singers")
        line = self._card(page).locator(".build [role=status]")
        assert line.inner_text() == "Being built: Moonlight Mile.wav"
        self._card(page).get_by_role("button", name="Stop after this song").click()
        page.wait_for_selector("#message")
        assert "stops after the song it is on" in page.inner_text("#message")
        assert self._card(page).locator(".build [role=status]").inner_text() == "Being built: Moonlight Mile.wav"
        stand_ins.go_on.set()                                   # the song it was on is finished
        thread.join(timeout=10)
        assert stand_ins.builds.status(SINGER_FOLDER)["state"] == singer_builds.STOPPED
        expect(self._card(page).locator(".build [role=status]")).to_have_text("The build was stopped", timeout=15000)
        assert self._card(page).get_by_role("button", name="Stop after this song").count() == 0
        assert stand_ins.builds.status(SINGER_FOLDER)["built"] == 1

    def test_a_song_is_taken_out_and_put_back_from_removed(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        song = stand_ins.root / SINGER_FOLDER / "songs" / "Moonlight Mile.wav"
        page.goto(f"{address}/singers")
        assert page.locator("#removed").count() == 0
        self._card(page).get_by_role("button", name="Take Moonlight Mile.wav out").click()
        page.wait_for_selector("#message")
        assert "Moonlight Mile.wav is taken out. It can be put back from Removed." in page.inner_text("#message")
        assert not song.exists()
        card = self._card(page)
        assert card.locator("li", has_text="Moonlight Mile.wav").count() == 0
        assert card.locator("li", has_text="Paper Lantern.wav").count() == 1
        assert card.get_by_role("button", name="Build 1 new song").is_visible()
        removed = page.locator("#removed")
        assert removed.locator("summary .count").inner_text() == "1"
        removed.locator("summary").click()
        entry = removed.locator("li", has_text="Moonlight Mile.wav")
        assert "song of dollymarlow" in entry.inner_text()
        entry.get_by_role("button", name="Put back").click()
        page.wait_for_selector("#message")
        assert "Put back." in page.inner_text("#message")
        assert song.is_file()
        assert self._card(page).locator("li", has_text="Moonlight Mile.wav").count() == 1
        assert page.locator("#removed").count() == 0

    def test_a_singer_is_removed_with_everything_kept_and_put_back(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        pack = stand_ins.root / SINGER_FOLDER
        page.goto(f"{address}/singers")
        remove = self._card(page).get_by_role("button", name="Remove this singer")
        assert not remove.is_visible()                          # behind the line that opens the rarer things
        self._card(page).locator("details.more > summary").click()
        remove.click()
        self._card(page).get_by_role("button", name="Press again to remove").click()
        page.wait_for_selector("#message")
        assert "The singer is removed. They can be put back from Removed." in page.inner_text("#message")
        assert self._card(page).count() == 0 and not pack.exists()
        assert "No singers yet" in page.inner_text("main")
        page.locator("#removed summary").click()
        entry = page.locator("#removed li", has_text="singer of dollymarlow")
        entry.get_by_role("button", name="Put back").click()
        page.wait_for_selector("#message")
        assert self._card(page).locator("h2").inner_text().startswith(SINGER)
        assert (pack / "voice.wav").is_file()
        assert sorted(f.name for f in (pack / "songs").iterdir()) == sorted(SONGS)

    def test_removing_a_singer_asks_to_be_pressed_twice(self, singers, page):
        """A slip of a laser pointer inside the opened part takes a singer off the stage mid-evening."""
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        page.goto(f"{address}/singers")
        self._card(page).locator("details.more > summary").click()
        self._card(page).get_by_role("button", name="Remove this singer").click()
        page.wait_for_timeout(1000)                             # long enough for one press to have done it
        assert (stand_ins.root / SINGER_FOLDER).is_dir()
        assert self._card(page).get_by_role("button", name="Press again to remove").is_visible()

    def test_without_the_tools_the_install_is_offered_first_and_nothing_can_be_built(self, singers, page):
        address, stand_ins = singers
        stand_ins.tools_installed = False
        _make_singer(stand_ins.root)
        page.goto(f"{address}/singers")
        headings = [" ".join(t.split()) for t in page.locator("main > section > h2").all_text_contents()]
        assert headings.index("Singer tools are not installed yet") < headings.index("New singer")
        assert page.get_by_role("button", name="Install the singer tools").is_visible()
        card = self._card(page)
        assert card.get_by_role("button", name=re.compile("^Build")).count() == 0
        assert "Install the singer tools (top of the page) to build songs." in card.inner_text()
        page.get_by_role("button", name="Install the singer tools").click()
        page.wait_for_selector("#message")
        assert "The install has started." in page.inner_text("#message")
        assert "Installing: starting..." in page.inner_text("#tools")
        assert page.get_by_role("button", name="Install the singer tools").count() == 0

    def test_with_the_tools_installed_the_page_does_not_offer_them(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        page.goto(f"{address}/singers")
        assert page.locator("#tools").count() == 0
        assert self._card(page).get_by_role("button", name="Build 2 new songs").is_visible()

    def test_a_stage_name_and_act_line_are_saved_and_the_preview_follows(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        page.goto(f"{address}/singers")
        card = self._card(page)
        before = card.locator(".preview span").inner_text()
        assert SINGER in before
        card.get_by_label("Stage name").fill("Dolly of the Dunes")
        card.get_by_label(re.compile("Act line")).fill("{name} is on tonight as {stage}, and {she} means it.")
        page.evaluate("window.stillThisPage = true")
        card.get_by_role("button", name="Save name and act line").click()
        expect(card.locator("form[action='/singers/act'] .saved")).to_contain_text("Saved")
        preview = card.locator(".preview span").inner_text()
        assert preview != before and "is on tonight as Dolly of the Dunes, and she means it." in preview
        assert card.locator("h2").inner_text().startswith("Dolly of the Dunes")
        assert page.evaluate("window.stillThisPage") is True
        stored = json.loads((stand_ins.root / SINGER_FOLDER / "singer.json").read_text(encoding="utf-8"))
        assert stored["stage_name"] == "Dolly of the Dunes"
        assert stored["act"] == "{name} is on tonight as {stage}, and {she} means it."
        assert stored["gender"] == "F"                           # what the page does not show is kept
        page.reload()
        assert self._card(page).get_by_label("Stage name").input_value() == "Dolly of the Dunes"

    def test_an_act_line_with_a_word_that_is_not_filled_in_is_refused_with_the_reason(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        meta = stand_ins.root / SINGER_FOLDER / "singer.json"
        before = meta.read_text(encoding="utf-8")
        page.goto(f"{address}/singers")
        card = self._card(page)
        card.get_by_label(re.compile("Act line")).fill("{name} sings at {place}.")
        card.get_by_role("button", name="Save name and act line").click()
        expect(card.locator("form[action='/singers/act'] .saved")).to_contain_text("{place}")
        assert meta.read_text(encoding="utf-8") == before

    def test_a_song_title_is_changed_under_the_singers_songs(self, singers, page):
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        listing = _build_songs(stand_ins.root, SINGER_FOLDER)
        page.goto(f"{address}/singers")
        card = self._card(page)
        title = card.get_by_label("Title of Moonlight Mile.wav", exact=True)
        assert not title.is_visible()                           # the songs are a heading with their count
        assert card.locator("details.songs summary .count").inner_text() == "1"
        card.locator("details.songs summary").click()
        assert title.input_value() == "Moonlight Mile"
        title.fill("  A Mile of   Moonlight ")
        card.get_by_role("button", name="Save the title of Moonlight Mile.wav").click()
        expect(card.locator("form.title .saved")).to_have_text("Saved")
        assert title.input_value() == "A Mile of Moonlight"
        assert json.loads(listing.read_text(encoding="utf-8"))["songs"][0]["title"] == "A Mile of Moonlight"
        # a title is said inside quotes: one with quotes of its own is refused, with the reason
        title.fill('The "Mile"')
        card.get_by_role("button", name="Save the title of Moonlight Mile.wav").click()
        expect(card.locator("form.title .saved")).to_contain_text("no double quotes")
        assert json.loads(listing.read_text(encoding="utf-8"))["songs"][0]["title"] == "A Mile of Moonlight"

    def test_more_songs_are_added_to_a_singer_from_their_card(self, singers, page, tmp_path):
        from tests.test_voice_library import clip
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        another = tmp_path / "Harbour Lights.wav"
        another.write_bytes(clip(seconds=7.5))
        page.goto(f"{address}/singers")
        card = self._card(page)
        card.locator("details.more > summary").click()
        card.get_by_label(re.compile("More songs")).set_input_files(str(another))
        card.get_by_role("button", name="Add these songs").click()
        page.wait_for_selector("#message", timeout=6000)
        assert "1 song added" in page.inner_text("#message")
        assert (stand_ins.root / SINGER_FOLDER / "songs" / "Harbour Lights.wav").is_file()
        assert self._card(page).get_by_role("button", name="Build 3 new songs").is_visible()

    def test_the_talking_recording_is_replaced_from_their_card(self, singers, page, tmp_path):
        from src import singer_maker
        from tests.test_voice_library import clip
        address, stand_ins = singers
        _make_singer(stand_ins.root)
        voice = stand_ins.root / SINGER_FOLDER / "voice.wav"
        first = voice.read_bytes()
        another = tmp_path / "interview.wav"
        another.write_bytes(clip(seconds=9))
        page.goto(f"{address}/singers")
        card = self._card(page)
        card.locator("details.more > summary").click()
        card.get_by_label(re.compile("Another recording of them talking")).set_input_files(str(another))
        card.get_by_role("button", name="Use this recording").click()
        page.wait_for_selector("#message", timeout=6000)
        assert "The new recording is in." in page.inner_text("#message")
        assert voice.read_bytes() == another.read_bytes()
        kept = singer_maker.removed_folder(stand_ins.root).rglob("voice.wav")
        assert [f for f in kept if f.read_bytes() == first]     # the old one is kept


# --- 4. Cheatsheet ----------------------------------------------------------------------------------------

class TestCheatsheet:
    @staticmethod
    def _card(page, title):
        return page.locator("main .row", has=page.locator("h3", has_text=title))

    @staticmethod
    def _phrases(card) -> list[str]:
        return card.locator(".say").all_inner_texts()

    def test_the_words_that_end_a_conversation_are_the_ones_in_the_settings(self, site, page):
        address, config = site
        config.end_conversation_keyword = "farewell, so long , see you"
        page.goto(f"{address}/cheatsheet")
        assert self._phrases(self._card(page, "End the conversation")) == ["farewell", "so long", "see you"]
        # and the page follows the setting: it is not what the server started with
        config.end_conversation_keyword = "over and out"
        page.reload()
        assert self._phrases(self._card(page, "End the conversation")) == ["over and out"]

    def test_an_addon_part_comes_and_goes_with_what_the_pack_offers(self, site, page):
        from types import SimpleNamespace
        from src import addons
        address, config = site
        offered = []
        addons.use(SimpleNamespace(__name__="fake_pack", cheatsheet_sections=lambda config: list(offered)))
        try:
            page.goto(f"{address}/cheatsheet")
            assert page.locator("#everyday").count() == 1
            assert page.locator("#extras").count() == 0
            offered.append(("extras", "Extras", [("Wave", "Say it and they wave.", ["wave at me"])]))
            page.reload()
            assert page.locator("#extras h2").inner_text() == "Extras"
            assert self._phrases(self._card(page, "Wave")) == ["wave at me"]
        finally:
            addons.use(addons.UNSET)

    def test_the_mission_rundown_shows_its_phrases_and_goes_when_the_setting_is_emptied(self, site, page):
        address, config = site
        config.quest_trigger_phrase = "what are we doing, any jobs"
        page.goto(f"{address}/cheatsheet")
        assert self._phrases(self._card(page, "Mission rundown")) == ["what are we doing", "any jobs"]
        config.quest_trigger_phrase = ""
        page.reload()
        assert self._card(page, "Mission rundown").count() == 0
        assert self._card(page, "End the conversation").count() == 1

    def test_it_says_who_speaks_first_as_the_setting_has_it(self, site, page):
        address, config = site
        config.automatic_greeting = True
        page.goto(f"{address}/cheatsheet")
        assert "They greet you first." in self._card(page, "Talk to someone").inner_text()
        config.automatic_greeting = False
        page.reload()
        assert "they wait for your first words" in self._card(page, "Talk to someone").inner_text()

    def test_nothing_on_the_sheet_needs_a_mouse(self, site, page):
        """It is read through an overlay in a headset: everything is on the page as it opens."""
        address, _ = site
        page.goto(f"{address}/cheatsheet")
        sheet = page.locator("main")
        assert sheet.locator("a, button, input, select, textarea, summary, [onclick], [tabindex]").count() == 0
        cards = sheet.locator(".row")
        assert cards.count() >= 10
        assert all(card.is_visible() for card in cards.all())
        hidden = sheet.locator("section *").evaluate_all(
            "all => all.filter(e => !e.checkVisibility({visibilityProperty: true})).map(e => e.outerHTML.slice(0, 80))")
        assert hidden == []


# --- 5. Vertibird Pilot -----------------------------------------------------------------------------------

class TestVertibirdPilot:
    @staticmethod
    def _card(page, title):
        return page.locator("main section", has=page.locator("h2", has_text=title))

    def test_the_phrases_are_shown_in_their_groups(self, site, page):
        from src import flight_command
        address, _ = site
        page.goto(f"{address}/pilot")
        titles = page.locator("main section h2").all_text_contents()
        for title in ("The short version", "1. Say where to", "2. Say go", "Or call it off", "Orders - near or far"):
            assert title in titles, title
        assert titles[0] == "The short version"
        where = self._card(page, "1. Say where to").locator(".say").all_inner_texts()
        assert where == list(dict.fromkeys(flight_command.TRIGGERS))
        assert self._card(page, "2. Say go").locator(".say").all_inner_texts() == list(
            dict.fromkeys(flight_command.READY_PHRASES))
        assert self._card(page, "Or call it off").locator(".say").all_inner_texts() == list(
            dict.fromkeys(flight_command.CANCEL_PHRASES))

    def test_each_order_is_named_with_the_phrases_that_give_it(self, site, page):
        from src import flight_command
        from src.ui.pilot_page import ORDER_TITLES
        address, _ = site
        page.goto(f"{address}/pilot")
        orders = self._card(page, "Orders - near or far").locator(".order")
        assert orders.count() == len(flight_command.ORDERS)
        for order, (key, (_, phrases)) in zip(orders.all(), flight_command.ORDERS.items()):
            assert key in ORDER_TITLES, f"the order {key} is shown by its name in the code"
            assert order.locator("b").inner_text() == ORDER_TITLES[key]
            assert order.locator(".say").all_inner_texts() == list(dict.fromkeys(phrases))
            assert all(phrase.is_visible() for phrase in order.locator(".say").all())
        pickup = orders.filter(has_text="Come and pick me up")
        assert "pick me up" in pickup.locator(".say").all_inner_texts()

    def test_nothing_on_the_page_needs_a_mouse(self, site, page):
        address, _ = site
        page.goto(f"{address}/pilot")
        assert page.locator("main").locator("button, input, select, textarea, summary, [onclick]").count() == 0


# --- 6. Memory Links --------------------------------------------------------------------------------------

class TestMemoryLinks:
    @pytest.fixture
    def memory(self, site):
        address, config = site
        return address, _write_memory(config)

    @staticmethod
    def _section(page, title):
        return page.locator("main section", has=page.locator("h2", has_text=title))

    def test_the_people_who_remember_are_listed_with_what_they_know(self, memory, page):
        address, _ = memory
        page.goto(f"{address}/memory")
        assert f"{MANY_FACTS + 2} facts from 1 conversation" in page.inner_text("main")
        who = self._section(page, "Who remembers").locator(".chip")
        assert who.locator("a").all_inner_texts() == ["Hank Dorsey", "Vera Pike"]   # a companion before a named person
        assert who.locator(".n").all_inner_texts() == [str(MANY_FACTS + 1), "2"]
        assert self._section(page, "Places").locator(".chip a").all_inner_texts() == ["Greentop Nursery"]
        talked = self._section(page, "People most talked about").locator(".chip a").all_inner_texts()
        assert talked[0] == "Wilma Stone" and set(talked) == {"Wilma Stone", "Vera Pike", "Hank Dorsey"}

    def test_the_search_box_finds_one_of_them(self, memory, page):
        address, ids = memory
        page.goto(f"{address}/memory")
        page.get_by_label("Find").fill("vera")
        with page.expect_navigation():
            page.get_by_label("Find").press("Enter")
        found = self._section(page, "Found for")
        assert found.locator(".chip a").all_inner_texts() == ["Vera Pike"]
        assert page.get_by_label("Find").input_value() == "vera"                   # what was typed is still there
        with page.expect_navigation():
            found.get_by_role("link", name="Vera Pike").click()
        assert page.url.endswith(f"/memory/e/{ids['Vera Pike']}") and page.inner_text("h1") == "Vera Pike"

    def test_a_search_that_finds_nobody_says_so(self, memory, page):
        address, _ = memory
        page.goto(f"{address}/memory")
        page.get_by_label("Find").fill("zzzz")
        with page.expect_navigation():
            page.get_by_role("button", name="Find").click()
        assert "nothing" in self._section(page, "Found for").inner_text()

    def test_opening_someone_shows_their_facts_who_knows_them_and_what_was_said(self, memory, page):
        address, ids = memory
        page.goto(f"{address}/memory")
        with page.expect_navigation():
            self._section(page, "Who remembers").get_by_role("link", name="Vera Pike").click()
        assert page.inner_text("h1") == "Vera Pike"
        about = self._section(page, "About Vera Pike")
        assert "(2)" in about.locator("h2").inner_text()
        assert about.locator(".fact .day").all_inner_texts() == ["day 12", "day 14"]
        facts = [" ".join(t.split()) for t in about.locator(".fact").all_inner_texts()]
        assert "Vera Pike lives at Greentop Nursery" in facts[0]
        assert "Hank Dorsey feels about Vera Pike (trusts her)" in facts[1]
        assert "liked" in facts[1] and "known by Hank Dorsey, Vera Pike (told)" in facts[1]
        # the line a fact came from is behind its own heading
        line = about.get_by_text("Vera never once left me on the ground.")
        assert not line.is_visible()
        about.locator("summary", has_text="what was said (1 line)").click()
        assert line.is_visible()
        linked = self._section(page, "Linked to").locator(".chip a").all_inner_texts()
        assert sorted(linked) == ["Greentop Nursery", "Hank Dorsey"]
        # every name is a link to its own page, and there is a way back to the list
        with page.expect_navigation():
            self._section(page, "Linked to").get_by_role("link", name="Greentop Nursery").click()
        assert page.inner_text("h1") == "Greentop Nursery" and page.url.endswith(f"/memory/e/{ids['Greentop Nursery']}")
        with page.expect_navigation():
            page.get_by_role("link", name="Memory Links").first.click()
        assert page.url.endswith("/memory")

    def test_what_someone_remembers_about_others_is_under_its_own_heading(self, memory, page):
        address, ids = memory
        page.goto(f"{address}/memory/e/{ids['Hank Dorsey']}")
        remembers = self._section(page, "Hank Dorsey remembers")
        assert f"({MANY_FACTS} more)" in remembers.locator("h2").inner_text()
        assert "Wilma Stone: sold 1 melons at the market" in remembers.locator(".fact").first.inner_text()

    def test_a_long_list_of_facts_is_behind_show_the_other(self, memory, page):
        address, ids = memory
        page.goto(f"{address}/memory/e/{ids['Wilma Stone']}")
        about = self._section(page, "About Wilma Stone")
        assert f"({MANY_FACTS})" in about.locator("h2").inner_text()
        shown = about.locator(".fact:visible")
        assert shown.count() == 40
        more = about.locator("details.more > summary")
        assert more.inner_text() == f"Show the other {MANY_FACTS - 40} facts"
        more.click()
        assert shown.count() == MANY_FACTS
        assert "sold 45 melons at the market" in shown.last.inner_text()

    def test_nothing_about_a_memory_can_be_changed_on_its_page(self, memory, page):
        address, ids = memory
        page.goto(f"{address}/memory/e/{ids['Vera Pike']}")
        assert page.locator("main").locator("input, textarea, select, button").count() == 0

    def test_without_a_memory_graph_the_page_says_how_one_is_made(self, site, page):
        address, _ = site
        page.goto(f"{address}/memory")
        assert "No memory graph yet" in page.inner_text("main")
        assert page.locator("h1:visible").count() == 1


# --- 7. Settlement Board ----------------------------------------------------------------------------------

class TestSettlementBoard:
    @pytest.fixture
    def board(self, site, monkeypatch):
        """The board of a playthrough in which two people have written in their diaries."""
        address, config = site
        # no game is connected to this server: one left over by an earlier test would answer for it
        from src.games import gameable
        monkeypatch.setattr(gameable, "_active_game", None)
        _write_diary(config, [("Piper", "Wrote up the market fire for the paper."),
                              ("Wilma Stone", "Planted the north field before the rain.")])
        return address, config

    @staticmethod
    def _open(page, address):
        page.goto(f"{address}/diary?__theme=dark")
        page.get_by_role("heading", name="Settlement Board", level=1).wait_for()
        page.locator("nav.mantella-nav a[aria-current=page]").wait_for()

    def test_the_page_opens_with_its_title_the_bar_and_the_entries(self, board, page):
        address, _ = board
        self._open(page, address)
        assert page.locator("h1:visible").count() == 1
        assert page.locator("nav.mantella-nav a[aria-current=page]").get_attribute("href") == "/diary?__theme=dark"
        page.get_by_text("Wrote up the market fire for the paper.").wait_for()
        assert page.get_by_text("Planted the north field before the rain.").is_visible()

    def test_an_empty_board_says_when_someone_writes(self, site, page):
        address, config = site
        self._open(page, address)
        page.get_by_text("The board is empty.").wait_for()
        # when the first entry comes, as the settings have it (the page said a week, the setting five days)
        page.get_by_text(f"talked to them {config.diary_min_summaries} times and "
                         f"{config.diary_interval_days} days have passed").wait_for()

    def test_choosing_whose_entries_leaves_only_theirs(self, board, page):
        address, _ = board
        self._open(page, address)
        page.get_by_text("Wrote up the market fire for the paper.").wait_for()
        page.get_by_label("Whose entries").click()
        page.get_by_role("option", name="Wilma Stone").click()
        page.get_by_text("Wrote up the market fire for the paper.").wait_for(state="hidden")
        assert page.get_by_text("Planted the north field before the rain.").is_visible()

    @staticmethod
    def _entries(config) -> dict:
        db = sqlite3.connect(_conversations_folder(config) / "conversations.db")
        try:
            return dict(db.execute("SELECT npc_name, content FROM diary_entries"))
        finally:
            db.close()

    def _pick_entry(self, page, address, who):
        """Opens the part that corrects a memory and picks this person's one entry."""
        self._open(page, address)
        page.get_by_text("Wrote up the market fire for the paper.").wait_for()
        page.get_by_role("button", name="Correct what someone remembers").click()
        page.get_by_label("1. Who").click()
        page.get_by_role("option", name=who).click()
        page.get_by_label("2. Which entry").click()
        page.get_by_role("option", name=re.compile("Diary Entry #")).click()

    def test_an_entry_someone_wrote_is_rewritten_and_the_board_shows_it(self, board, page):
        address, config = board
        self._pick_entry(page, address, "Piper")
        says = page.get_by_label("3. What it says")
        expect(says).to_have_value("Wrote up the market fire for the paper.")
        says.fill("Wrote up the market fire, and who lit it.")
        page.get_by_role("button", name="Save this entry").click()
        page.get_by_text(re.compile(r"^Saved Diary Entry #\d+\.$")).wait_for()
        assert self._entries(config) == {"Piper": "Wrote up the market fire, and who lit it.",
                                         "Wilma Stone": "Planted the north field before the rain."}
        expect(page.locator(".mt-board")).to_contain_text("Wrote up the market fire, and who lit it.")

    def test_an_entry_is_deleted_from_the_board_and_from_what_they_remember(self, board, page):
        address, config = board
        self._pick_entry(page, address, "Piper")
        expect(page.get_by_label("3. What it says")).to_have_value("Wrote up the market fire for the paper.")
        page.get_by_role("button", name="Delete this entry").click()
        page.get_by_role("button", name="Press again to delete").click()
        page.get_by_text(re.compile(r"^Deleted Diary Entry #\d+\.$")).wait_for()
        assert self._entries(config) == {"Wilma Stone": "Planted the north field before the rain."}
        expect(page.locator(".mt-board")).not_to_contain_text("Wrote up the market fire for the paper.")

    def test_the_word_that_it_was_deleted_stays_on_the_page(self, board, page):
        """The emptied entry list counted as a new pick, and a pick clears the line: the message showed for a
        moment and was gone, and nothing on the page said whether the delete had happened."""
        address, config = board
        self._pick_entry(page, address, "Piper")
        expect(page.get_by_label("3. What it says")).to_have_value("Wrote up the market fire for the paper.")
        page.get_by_role("button", name="Delete this entry").click()
        page.get_by_role("button", name="Press again to delete").click()
        page.wait_for_timeout(2500)                             # everything the press set off has finished
        expect(page.get_by_text(re.compile(r"^Deleted Diary Entry #\d+\.$"))).to_be_visible(timeout=1000)

    def test_deleting_an_entry_asks_to_be_pressed_twice(self, board, page):
        address, config = board
        self._pick_entry(page, address, "Piper")
        expect(page.get_by_label("3. What it says")).to_have_value("Wrote up the market fire for the paper.")
        page.get_by_role("button", name="Delete this entry").click()
        page.wait_for_timeout(1500)                             # long enough for one press to have done it
        assert "Piper" in self._entries(config)

    def test_choosing_a_character_shows_their_background_and_saving_it_stores_it(self, board, page):
        from src import character_store
        from src.ui import character_sheet
        address, config = board
        shipped = character_sheet.find("Fallout4", "Piper")[1]
        self._open(page, address)
        page.get_by_text("Wrote up the market fire for the paper.").wait_for()
        page.get_by_role("button", name="Correct what someone remembers").click()
        page.get_by_label("1. Who").click()
        page.get_by_role("option", name="Piper").click()
        page.get_by_role("button", name=re.compile("Their background")).click()
        background = page.get_by_label("Background", exact=True)
        expect(background).to_have_value(re.compile(re.escape(shipped[:60])))
        rewritten = "A reporter who has not slept since the paper got its second press."
        background.fill(rewritten)
        page.get_by_role("button", name="Save background").click()
        page.get_by_text(re.compile(r"^Saved\.")).wait_for()
        assert character_store.load(config.save_folder, "Fallout4") == [{"name": "Piper", "bio": rewritten}]


# --- 8. Characters ----------------------------------------------------------------------------------------

class TestCharacters:
    WHO = "Piper"

    @pytest.fixture
    def characters(self, site):
        from src import voice_library
        from src.ui import character_sheet
        address, config = site
        voice_library.use_folder(config.save_folder)
        yield address, config, character_sheet.find("Fallout4", self.WHO)[1]
        voice_library.use_folder(None)

    @staticmethod
    def _stored(config) -> list:
        from src import character_store
        return character_store.load(config.save_folder, "Fallout4")

    def test_a_character_picked_from_the_list_opens_with_the_background_they_ship_with(self, characters, page):
        address, config, shipped = characters
        page.goto(f"{address}/characters")
        assert "Nobody yet" in page.inner_text("main")
        page.get_by_label("Character").press_sequentially("piper")
        with page.expect_navigation():
            page.locator("#name-list [role=option]").filter(has_text=re.compile(r"^Piper$")).click()
        assert page.inner_text("#edit h2") == self.WHO
        assert len(shipped) > 100 and page.get_by_label("Background").input_value() == shipped
        assert page.get_by_label("Voice").input_value().startswith("Their own voice")
        assert page.get_by_role("button", name="Undo changes").count() == 0        # nothing of theirs is changed
        assert self._stored(config) == []

    def test_a_changed_background_is_stored_and_nothing_else_is(self, characters, page):
        address, config, shipped = characters
        changed = shipped + " She keeps bees on the roof of the office now."
        page.goto(f"{address}/characters?name={self.WHO}")
        page.get_by_label("Background").fill(changed)
        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_selector("#message")
        assert page.inner_text("#message") == f"{self.WHO} saved."
        assert self._stored(config) == [{"name": self.WHO, "bio": changed}]         # no voice, no copy of the rest
        row = page.locator(f"ul.changed li[data-name='{self.WHO}']")
        assert "Voice: their own." in row.inner_text() and "Background: " + shipped[:40] in row.inner_text()
        # the form has gone back to asking who; Change in their row opens them as they are now
        with page.expect_navigation():
            row.get_by_role("link", name=f"Change {self.WHO}").click()
        assert page.inner_text("#edit h2") == self.WHO
        assert page.get_by_label("Background").input_value() == changed

    def test_each_playthrough_has_its_own_changes(self, characters, page):
        """A background rewritten in one game was the character's in every other game too."""
        from src import character_store, worlds
        from src.ui import viewed_world
        address, config, shipped = characters
        viewed_world._chosen.clear()
        for world, player in (("oldgame", "Nora"), ("newgame", "Nate")):
            worlds.resolve(config.save_folder, world)
            worlds.note_player(config.save_folder, world, player)
        page.goto(f"{address}/characters?name={self.WHO}")
        assert "for the playthrough Nate - started" in page.inner_text("#whose")
        page.get_by_label("Background").fill("Met Nate on the road.")
        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_selector("#message")
        page.locator("#mt-world").click()
        with page.expect_navigation():
            page.locator("#mt-world-list [role=option]").filter(has_text="Nora - started").click()
        assert "for the playthrough Nora - started" in page.inner_text("#whose")
        assert "Nobody yet" in page.inner_text("main")
        page.goto(f"{address}/characters?name={self.WHO}")
        assert page.get_by_label("Background").input_value() == shipped
        assert character_store.load(config.save_folder, "Fallout4", "oldgame") == []
        assert character_store.load(config.save_folder, "Fallout4", "newgame") == [
            {"name": self.WHO, "bio": "Met Nate on the road."}]
        viewed_world._chosen.clear()

    def test_saving_a_character_as_they_ship_stores_nothing(self, characters, page):
        address, config, _ = characters
        page.goto(f"{address}/characters?name={self.WHO}")
        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_selector("#message")
        assert "as they ship again" in page.inner_text("#message")
        assert self._stored(config) == []
        assert "Nobody yet" in page.inner_text("main")

    def test_undo_changes_under_the_form_takes_a_second_press_and_gives_the_background_back(self, characters, page):
        address, config, shipped = characters
        page.goto(f"{address}/characters?name={self.WHO}")
        page.get_by_label("Background").fill("Somebody else entirely.")
        page.get_by_role("button", name="Save", exact=True).click()
        page.wait_for_selector("#message")
        with page.expect_navigation():
            page.get_by_role("link", name=f"Change {self.WHO}").click()
        undo = page.locator("form.undo button")
        assert undo.inner_text() == "Undo changes"
        undo.click()
        assert undo.inner_text() == "Press again to undo"
        assert [e["name"] for e in self._stored(config)] == [self.WHO]
        with page.expect_navigation():
            undo.click()
        assert self._stored(config) == []
        assert f"{self.WHO} is as they ship again" in page.inner_text("#message")
        page.goto(f"{address}/characters?name={self.WHO}")
        assert page.get_by_label("Background").input_value() == shipped

    def test_a_name_nobody_has_is_said_and_the_box_is_still_there(self, characters, page):
        address, _, _ = characters
        page.goto(f"{address}/characters")
        page.get_by_label("Character").fill("Zebediah Nobody")
        with page.expect_navigation():
            page.get_by_role("button", name="Open").click()
        assert "There is no character called Zebediah Nobody" in page.inner_text("#fault")
        assert page.get_by_label("Character").is_visible()


# --- 9. Setup ---------------------------------------------------------------------------------------------

class TestSetupPage:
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
    def _answers(monkeypatch) -> list:
        """A voice server that answers; the addresses it was asked at."""
        import requests
        asked = []
        monkeypatch.setattr(requests, "get", lambda url, *a, **kw: asked.append(url))
        return asked

    @staticmethod
    def _line(page, check):
        return page.locator(f"li[data-check='{check}']")

    @staticmethod
    def _save(page, box, value, button):
        page.get_by_label(box, exact=True).fill(value)
        line = page.locator("ol.checks > li", has=page.get_by_label(box, exact=True))
        with page.expect_navigation():
            line.get_by_role("button", name=button).click()

    def test_with_everything_in_place_the_banner_says_ready(self, table, site, page, tmp_path, monkeypatch):
        address, _ = site
        game, mod = tmp_path / "Fallout 4 VR", tmp_path / "mods" / "Mantella"
        game.mkdir()
        (game / "Fallout4VR.exe").write_bytes(b"MZ")
        (mod / "Sound" / "Voice" / "Mantella.esp").mkdir(parents=True)
        monkeypatch.chdir(tmp_path)                             # where the key file is written
        from src import setup_checks
        voices = tmp_path / "voice_list.txt"                    # the voices the voice server has
        voices.write_text("npcfcait\nmaleboston\n", encoding="utf-8")
        monkeypatch.setattr(setup_checks, "MANIFEST", voices)
        page.goto(f"{address}/setup")
        banner = page.locator(".banner.notyet")
        assert "to do before the game is answered properly" in banner.inner_text()
        assert "Fallout 4 VR folder" in banner.locator("a").all_inner_texts()
        self._save(page, "Fallout 4 VR folder", str(game), "Save folder")
        self._save(page, "Mantella mod folder", str(mod), "Save folder")
        self._save(page, "Language model key", "sk-test-0123456789abcdef", "Save key")
        asked = self._answers(monkeypatch)
        self._save(page, "Voice server", "http://127.0.0.1:7860", "Save address")
        assert page.locator(".banner.notyet").count() == 0
        ready = page.locator(".banner.ready")
        assert ready.inner_text().startswith("Ready. Start the game and talk to someone.")
        assert page.locator("ol.checks > li.todo").count() == 0
        for check in ("game", "mod", "key", "models", "voice", "mic"):
            assert "Done" in self._line(page, check).locator(".mark").inner_text(), check
        assert asked[-1].startswith("http://127.0.0.1:7860/")
        # and what to say next is one press away
        with page.expect_navigation():
            ready.get_by_role("link", name="Cheatsheet").click()
        assert page.url.endswith("/cheatsheet")

    def test_the_voices_are_built_from_the_players_game_by_a_button(self, site, page, tmp_path, monkeypatch):
        """A player's voice server starts with none of the game's voices: every character spoke in a random one.
        One button builds them from the game folder set above, and the line counts them when it is done."""
        from src import game_voices, setup_checks
        from tests.test_game_voices import _game
        address, config = site
        monkeypatch.setattr(setup_checks, "MANIFEST", tmp_path / "no_voice_list.txt")
        monkeypatch.setattr(game_voices, "plan", lambda data_dir=None, mod_folder=None: [game_voices.Job("npcfcait", "Fallout4.esm",
                                                                         "Fallout4 - Voices.ba2")])
        game = _game(tmp_path)
        page.goto(f"{address}/setup")
        voices = self._line(page, "voices")
        assert "To do" in voices.locator(".mark").inner_text()
        self._save(page, "Fallout 4 VR folder", str(game), "Save folder")
        with page.expect_navigation():
            self._line(page, "voices").get_by_role("button", name="Build voices from your game").click()
        assert "Building the voices from your game" in page.locator("#message").inner_text()
        deadline = time.time() + 60
        while "1 voice built from your game" not in self._line(page, "voices").inner_text() and time.time() < deadline:
            time.sleep(0.5)
            page.goto(f"{address}/setup")
        assert "Done" in self._line(page, "voices").locator(".mark").inner_text()
        assert (pathlib.Path(config.save_folder) / "voices" / "npcfcait.wav").is_file()

    def test_the_voices_line_follows_the_build_by_itself(self, site, page, tmp_path, monkeypatch):
        """A player pressed the build button and read 'Press Check again' beside the line's own 'Check' mark,
        which is no button. The line follows the build by itself, and what is typed in another box meanwhile
        stays."""
        from src import game_voices, setup_checks
        from tests.test_game_voices import _game
        address, _ = site
        monkeypatch.setattr(setup_checks, "MANIFEST", tmp_path / "no_voice_list.txt")
        monkeypatch.setattr(game_voices, "plan", lambda data_dir=None, mod_folder=None: [game_voices.Job("npcfcait", "Fallout4.esm",
                                                                         "Fallout4 - Voices.ba2")])
        gate, real = threading.Event(), game_voices._build_one

        def held(*args, **kwargs):
            gate.wait(30)
            return real(*args, **kwargs)
        monkeypatch.setattr(game_voices, "_build_one", held)
        page.goto(f"{address}/setup")
        self._save(page, "Fallout 4 VR folder", str(_game(tmp_path)), "Save folder")
        with page.expect_navigation():
            self._line(page, "voices").get_by_role("button", name="Build voices from your game").click()
        try:
            assert "Building the voices from your game" in self._line(page, "voices").inner_text()
            assert "Press Check again" not in page.locator("main").inner_text()
            assert self._line(page, "voices").locator(".mark").inner_text().strip().endswith("Working")
            page.get_by_label("Voice server", exact=True).fill("http://10.0.0.9:7860")
        finally:
            gate.set()
        voices = self._line(page, "voices")
        voices.locator(".mark", has_text="Done").wait_for(timeout=30000)
        assert "1 voice built from your game" in voices.inner_text()
        assert page.get_by_label("Voice server", exact=True).input_value() == "http://10.0.0.9:7860"

    def test_voices_a_new_mod_brings_turn_the_line_back_to_the_button(self, site, page, tmp_path, monkeypatch):
        """A player built the voices, then a list's mods brought characters of their own. The line read "Done" with
        the old count, so the button was not pressed and those characters spoke in stand-in voices."""
        from src import game_voices, setup_checks
        from tests.test_game_voices import _game
        address, config = site
        monkeypatch.setattr(setup_checks, "MANIFEST", tmp_path / "no_voice_list.txt")
        planned = [game_voices.Job("npcfcait", "Fallout4.esm", "Fallout4 - Voices.ba2")]
        monkeypatch.setattr(game_voices, "plan", lambda data_dir=None, mod_folder=None: list(planned))
        page.goto(f"{address}/setup")
        self._save(page, "Fallout 4 VR folder", str(_game(tmp_path)), "Save folder")
        with page.expect_navigation():
            self._line(page, "voices").get_by_role("button", name="Build voices from your game").click()
        self._line(page, "voices").locator(".mark", has_text="Done").wait_for(timeout=60000)
        # a mod with a companion of its own is installed
        planned.append(game_voices.Job("_npc_maple", "CompanionMaple.esm", None, through_mo2=True))
        page.goto(f"{address}/setup")
        voices = self._line(page, "voices")
        assert "Done" not in voices.locator(".mark").inner_text()
        assert "1 voice not built yet" in voices.inner_text()
        assert "_npc_maple" in voices.inner_text()
        assert voices.get_by_role("button", name="Build voices from your game").is_visible()

    def test_the_voice_button_asks_for_the_game_folder_first(self, site, page, tmp_path, monkeypatch):
        from src import setup_checks
        address, _ = site
        monkeypatch.setattr(setup_checks, "MANIFEST", tmp_path / "no_voice_list.txt")
        page.goto(f"{address}/setup")
        with page.expect_navigation():
            self._line(page, "voices").get_by_role("button", name="Build voices from your game").click()
        assert "Fallout 4 VR folder" in page.locator("#fault").inner_text()

    def test_a_saved_key_is_kept_with_the_settings_not_beside_the_server(self, site, page, tmp_path, monkeypatch):
        """The server runs from the modlist's own mod folder: a key written there could be removed by an update
        of the list or taken along by a compile. It goes to Documents\\My Games\\Mantella."""
        from src import setup_checks
        address, config = site
        server = tmp_path / "MantellaServer"
        server.mkdir()
        monkeypatch.chdir(server)
        page.goto(f"{address}/setup")
        assert "My Games\\Mantella" in self._line(page, "key").inner_text()
        self._save(page, "Language model key", "sk-test-0123456789abcdef", "Save key")
        assert "Done" in self._line(page, "key").locator(".mark").inner_text()
        assert (pathlib.Path(config.save_folder) / setup_checks.KEY_FILE).is_file()
        assert not (server / setup_checks.KEY_FILE).exists()

    def test_a_saved_key_fetches_the_model_list_without_a_restart(self, table, site, page, tmp_path, monkeypatch):
        """A first start has no key, so it does not fetch the model list (it beeped and said \"No secret key
        found\" instead). The list gives each model its context length: fetched as the key is saved."""
        from src.llm.client_base import ClientBase
        address, _ = site
        fetched = []
        monkeypatch.setattr(ClientBase, "get_model_list", staticmethod(lambda *a, **k: fetched.append(a)))
        monkeypatch.chdir(tmp_path)
        page.goto(f"{address}/setup")
        self._save(page, "Language model key", "sk-test-0123456789abcdef", "Save key")
        deadline = time.time() + 5
        while not fetched and time.time() < deadline:
            time.sleep(0.1)
        assert fetched and fetched[0][0] == "OpenRouter"

    def test_the_key_line_says_where_a_key_is_made(self, site, page):
        """"Your language model account" named no provider: a new player did not know where to get a key."""
        address, _ = site
        page.goto(f"{address}/setup")
        link = self._line(page, "key").get_by_role("link", name="openrouter.ai/keys")
        assert link.get_attribute("href") == "https://openrouter.ai/keys"
        assert "OpenRouter" in self._line(page, "key").inner_text()

    def test_what_is_left_to_do_is_counted_and_each_is_a_link_to_its_line(self, site, page):
        address, _ = site
        page.goto(f"{address}/setup")
        banner = page.locator(".banner.notyet")
        todo = page.locator("ol.checks > li.todo")
        assert todo.count() >= 2
        assert banner.inner_text().startswith(f"{todo.count()} things to do")
        assert banner.locator("a").count() == todo.count()
        banner.get_by_role("link", name="Fallout 4 VR folder").click()
        assert page.url.endswith("#check-game")
        assert "To do" in self._line(page, "game").locator(".mark").inner_text()

    def test_a_voice_server_address_is_saved_and_its_line_says_whether_it_answers(self, site, page, monkeypatch):
        from src import setup_checks
        address, config = site
        page.goto(f"{address}/setup")
        self._save(page, "Voice server", "http://192.168.1.20:7861/", "Save address")
        assert page.inner_text("#message") == "Voice server address saved."
        assert setup_checks.value_of(config, setup_checks.VOICE_ADDRESS) == "http://192.168.1.20:7861"
        line = self._line(page, "voice")
        assert "To do" in line.locator(".mark").inner_text()
        assert "Nothing answers at http://192.168.1.20:7861." in line.inner_text()
        assert page.get_by_label("Voice server", exact=True).input_value() == "http://192.168.1.20:7861"
        # the server is started: the page checks again when asked
        self._answers(monkeypatch)
        with page.expect_navigation():
            page.get_by_role("button", name="Check again").click()
        line = self._line(page, "voice")
        assert "Done" in line.locator(".mark").inner_text()
        assert "Answering at http://192.168.1.20:7861." in line.inner_text()

    def test_an_address_that_is_not_one_is_refused_and_the_old_one_kept(self, site, page):
        from src import setup_checks
        address, config = site
        before = setup_checks.value_of(config, setup_checks.VOICE_ADDRESS)
        page.goto(f"{address}/setup")
        self._save(page, "Voice server", "the other PC", "Save address")
        assert "Not saved." in page.inner_text("#fault") and "http://" in page.inner_text("#fault")
        assert setup_checks.value_of(config, setup_checks.VOICE_ADDRESS) == before


# --- 10. Every page ---------------------------------------------------------------------------------------

def _one_title(page) -> list:
    titles = page.locator("h1:visible").all_inner_texts()
    return [] if len(titles) == 1 else [f"{len(titles)} page titles: {titles}"]


def _no_sideways_scrolling(page) -> list:
    wide = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    return [] if wide[0] <= wide[1] else [f"the page is {wide[0]} wide in a window of {wide[1]}"]


def _says_mission(page) -> list:
    return sorted(set(re.findall(r"[^.\n]*\bquests?\b[^.\n]*", page.inner_text("body").lower())))


def _every_control_is_named(page) -> list:
    """The boxes and buttons in sight that a screen reader would read out as nothing but their kind."""
    return page.evaluate("""() => {
      const seen = el => el.checkVisibility({ visibilityProperty: true }) && el.getBoundingClientRect().width > 0;
      const text = el => (el ? el.textContent : '').replace(/\\s+/g, ' ').trim();
      const name = el => {
        const by = (el.getAttribute('aria-labelledby') || '').split(/\\s+/).filter(Boolean)
          .map(id => text(document.getElementById(id))).join(' ').trim();
        if (by) { return by; }
        if ((el.getAttribute('aria-label') || '').trim()) { return el.getAttribute('aria-label'); }
        const labels = Array.from(el.labels || []).map(text).join(' ').trim();
        if (labels) { return labels; }
        if (el.tagName === 'BUTTON' && text(el)) { return text(el); }
        if (el.tagName === 'BUTTON' && el.querySelector('img[alt]:not([alt=""]), svg title')) { return 'pictured'; }
        if (el.tagName === 'INPUT' && ['submit', 'button', 'reset'].includes(el.type) && el.value) { return el.value; }
        return (el.getAttribute('title') || '').trim();
      };
      return Array.from(document.querySelectorAll('input:not([type=hidden]), select, textarea, button'))
        .filter(seen).filter(el => !name(el)).map(el => el.outerHTML.replace(/\\s+/g, ' ').slice(0, 200));
    }""")


def _first_tab_is_the_skip_link(page) -> list:
    page.keyboard.press("Tab")
    on = page.evaluate("[document.activeElement.className, document.activeElement.textContent.trim().slice(0, 60), "
                       "document.activeElement.tagName]")
    return [] if on[0] == "mt-skip" else [f"the first Tab lands on <{on[2].lower()}> {on[1]!r}"]


CHECKS = {"one page title": _one_title, "no sideways scrolling at 1280": _no_sideways_scrolling,
          "says mission": _says_mission, "every control has a name": _every_control_is_named,
          "the first Tab is the skip link": _first_tab_is_the_skip_link}

EVERY_PAGE = ["/setup", "/ui?__theme=dark", "/models", "/characters", "/characters?name=Piper", "/voices", "/roster",
              "/roster/settler/0A11C0", "/contacts", "/singers", "/cheatsheet", "/pilot", "/diary?__theme=dark",
              "/memory", "/memory/e/2"]

# what a page does instead of what is asked of every page: (page, check) -> why
KNOWN = {}


def _cases():
    for address in EVERY_PAGE:
        for check in CHECKS:
            why = KNOWN.get((address, check))
            yield pytest.param(address, check, id=f"{address.split('?__theme')[0]} - {check}",
                               marks=[pytest.mark.xfail(strict=True, reason=why)] if why else [])


class TestEveryPage:
    @pytest.fixture(scope="class")
    def lived_in(self, tmp_path_factory):
        """One server for the whole class, over an install that has been played: settlers, contacts, a singer
        with a built song, memories, diary entries and a changed character - so every page has its rows, boxes
        and buttons to be looked at."""
        import requests
        import uvicorn
        from fastapi import FastAPI
        from src import character_store, model_table, settler_voices, setup_checks, voice_library
        from src.config.config_loader import ConfigLoader
        from src.config.definitions.game_definitions import GameEnum
        from src.ui.start_ui import StartUI

        def nothing_there(*a, **kw):
            raise ConnectionError("no voice server in the suite")

        folder = tmp_path_factory.mktemp("lived_in")
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(requests, "get", nothing_there)
            patch.setattr(setup_checks, "_microphones", lambda: 1)
            table = folder / "model_table.json"
            model_table.ensure_exists(table)
            patch.setattr(model_table, "PATH", table)
            model_table.reset_for_tests()
            config = ConfigLoader(str(folder / "Mantella"), game_override=GameEnum.FALLOUT4_VR)
            voice_library.use_folder(config.save_folder)
            settler_voices.use_folder(config.save_folder)
            _write_settlers(config, SETTLERS)
            _write_contacts(config, CONTACTS)
            assert _write_memory(config)["Vera Pike"] == 2            # the entry EVERY_PAGE opens
            _write_diary(config, [("Wilma Stone", "Planted the north field before the rain.")])
            character_store.upsert(config.save_folder, "Fallout4", {"name": "Piper", "bio": "A reporter with a grudge."})
            stand_ins = _SingerStandIns(config, folder / "singers", patch)
            _make_singer(stand_ins.root)
            _build_songs(stand_ins.root, SINGER_FOLDER)
            app = FastAPI()
            StartUI(config).add_route_to_server(app)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=_free_port(), log_level="error"))
            thread = threading.Thread(target=server.run, daemon=True)
            thread.start()
            deadline = time.time() + 30
            while not server.started and time.time() < deadline:
                time.sleep(0.05)
            assert server.started, "the pages did not come up"
            yield f"http://127.0.0.1:{server.config.port}"
            server.should_exit = True
            thread.join(timeout=10)
            voice_library.use_folder(None)
            settler_voices.use_folder(None)
            model_table.reset_for_tests()

    def test_the_check_for_names_sees_a_box_or_button_without_one(self, page):
        page.set_content("<input id='bare'><button id='empty'></button><label>Named <input></label>"
                         "<button aria-label='Named'></button><button>Named</button><input type='hidden'>"
                         "<details><summary>Shut</summary><input id='out-of-sight'></details>")
        found = _every_control_is_named(page)
        assert len(found) == 2 and "id=\"bare\"" in found[0] and "id=\"empty\"" in found[1]

    @pytest.mark.parametrize("address, check", _cases())
    def test_every_page(self, lived_in, page, address, check):
        page.set_viewport_size({"width": 1280, "height": 800})
        assert page.goto(lived_in + address).ok
        # the two pages that are drawn after they load have the bar, and their boxes, a moment later
        page.locator("nav.mantella-nav a[aria-current=page]").wait_for()
        if "__theme" in address:
            page.locator("h1:visible").first.wait_for()
            page.wait_for_timeout(1000)
        problems = CHECKS[check](page)
        assert problems == [], f"{address}: {check}"


class TestCheatsheetLayout:
    @pytest.fixture
    def sheet(self, site, page):
        from types import SimpleNamespace
        from src import addons
        address, config = site
        rows = [("First extra", "One.", ["one"]), ("Second extra", "Two.", ["two"]), ("Third extra", "Three.", ["three"])]
        addons.use(SimpleNamespace(__name__="fake_pack", cheatsheet_sections=lambda config: [("extras", "Extras", rows)]))
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{address}/cheatsheet")
        yield page
        addons.use(addons.UNSET)

    def test_every_line_starts_and_ends_at_the_same_place(self, sheet):
        """Cards of different heights side by side: the eye had nothing to run down."""
        rows = sheet.locator(".sheet .row")
        assert rows.count() >= 8
        boxes = [rows.nth(i).bounding_box() for i in range(rows.count())]
        assert len({round(b["x"]) for b in boxes}) == 1 and len({round(b["width"]) for b in boxes}) == 1
        # one under the other, none beside another
        assert all(later["y"] >= earlier["y"] + earlier["height"] - 1 for earlier, later in zip(boxes, boxes[1:]))
        for part in ("h3", ".words"):
            lefts = {round(rows.nth(i).locator(part).bounding_box()["x"]) for i in range(rows.count())}
            assert len(lefts) == 1, part

    def test_an_addon_part_is_a_part_of_its_own_at_the_end(self, sheet):
        everyday, extras = sheet.locator("#everyday"), sheet.locator("#extras")
        assert extras.locator("h2").inner_text() == "Extras"
        assert extras.bounding_box()["y"] > everyday.bounding_box()["y"] + everyday.bounding_box()["height"] - 1
        assert extras.locator(".row h3").all_inner_texts() == ["First extra", "Second extra", "Third extra"]
        assert "extra" not in " ".join(everyday.locator(".row h3").all_inner_texts()).lower()


class TestThePlaythroughBoxIsOneSize:
    def test_it_is_the_same_size_on_every_page(self, site, page):
        """On the settings page and the Settlement Board it was drawn larger than on the others."""
        from src import worlds
        address, config = site
        worlds.resolve(config.save_folder, "another")            # two playthroughs: the box is shown
        worlds.resolve(config.save_folder, "default")
        page.set_viewport_size({"width": 1280, "height": 900})
        sizes = {}
        for path in ("/setup", "/roster", "/voices", "/ui?__theme=dark", "/diary?__theme=dark"):
            page.goto(f"{address}{path}")
            box = page.locator("nav.mantella-nav [role=combobox]")
            box.wait_for()
            page.wait_for_timeout(600)                           # the Gradio pages set their styles after the bar
            shape = box.bounding_box()
            sizes[path] = (round(shape["height"]), box.evaluate("e => getComputedStyle(e).fontSize"))
        assert len(set(sizes.values())) == 1, sizes
