"""A pack's own pages: web_pages() in an add-on pack (docs/addons.md).

A pack names a page (address, label, which group of the bar) and one function that answers its requests. The
server serves it under the address and everything below it, puts its link in the bar, and turns the answer into
a page, a JSON answer, a download or a move to another address.
"""
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src import addons
from src.config.config_loader import ConfigLoader
from src.config.definitions.game_definitions import GameEnum

SEEN = []


def _handle(request):
    SEEN.append(request)
    where = request["path"]
    if where == "/tally/data":
        return {"json": {"count": 3}}
    if where == "/tally/file":
        return {"download": ("tally.json", b'{"count": 3}', "application/json")}
    if where == "/tally/broken":
        raise RuntimeError("the pack broke")
    if request["method"] == "POST":
        return {"html": f"<html><body><main>got {request['form'].get('n')} "
                        f"{len((request.get('files') or {}).get('upload') or b'')} bytes</main></body></html>"}
    return {"html": "<html><body><main>The tally</main></body></html>"}


PACK = types.SimpleNamespace(
    __name__="tally_pack",
    web_pages=lambda: [{"path": "/tally", "label": "&#128202; Tally", "group": "In game", "handle": _handle}])


@pytest.fixture
def client(tmp_path, monkeypatch):
    from src.ui.start_ui import StartUI
    from src.ui import nav
    monkeypatch.setattr(nav, "PAGES", list(nav.PAGES))
    monkeypatch.setattr(nav, "GROUPS", [(title, list(pages)) for title, pages in nav.GROUPS])
    addons.use(PACK)
    SEEN.clear()
    config = ConfigLoader(str(tmp_path / "Mantella"), game_override=GameEnum.FALLOUT4_VR)
    app = FastAPI()
    StartUI(config).add_route_to_server(app)
    yield TestClient(app), config
    addons.use(addons.UNSET)


class TestAPacksPage:

    def test_the_page_is_served_with_the_bar(self, client):
        c, _ = client
        r = c.get("/tally")
        assert r.status_code == 200 and "The tally" in r.text
        assert 'href="/tally"' in r.text and 'href="/cheatsheet"' in r.text

    def test_its_link_is_in_the_bar_of_the_other_pages(self, client):
        c, _ = client
        assert 'href="/tally"' in c.get("/pilot").text

    def test_the_handler_gets_the_request(self, client):
        c, config = client
        c.get("/tally?stage=25")
        req = SEEN[-1]
        assert req["method"] == "GET" and req["path"] == "/tally" and req["query"] == {"stage": "25"}
        assert req["config"] is config

    def test_a_form_and_a_file_reach_it(self, client):
        c, _ = client
        r = c.post("/tally/save", data={"n": "7"}, files={"upload": ("a.json", b"12345", "application/json")})
        assert "got 7 5 bytes" in r.text
        assert SEEN[-1]["path"] == "/tally/save"

    def test_a_json_answer(self, client):
        c, _ = client
        assert c.get("/tally/data").json() == {"count": 3}

    def test_a_download(self, client):
        c, _ = client
        r = c.get("/tally/file")
        assert r.content == b'{"count": 3}'
        assert 'filename="tally.json"' in r.headers["content-disposition"]

    def test_a_pack_that_fails_gives_an_error_page_not_a_dead_server(self, client):
        c, _ = client
        r = c.get("/tally/broken")
        assert r.status_code == 500 and "tally_pack" in r.text
        assert c.get("/tally").status_code == 200

    def test_a_page_cannot_take_an_address_the_server_has(self, tmp_path, monkeypatch):
        from src.ui.start_ui import StartUI
        from src.ui import nav
        monkeypatch.setattr(nav, "PAGES", list(nav.PAGES))
        monkeypatch.setattr(nav, "GROUPS", [(title, list(pages)) for title, pages in nav.GROUPS])
        addons.use(types.SimpleNamespace(__name__="greedy", web_pages=lambda: [
            {"path": "/pilot", "label": "x", "group": "In game", "handle": lambda r: {"html": "PACK-TOOK-IT"}}]))
        try:
            app = FastAPI()
            StartUI(ConfigLoader(str(tmp_path / "Mantella"), game_override=GameEnum.FALLOUT4_VR)).add_route_to_server(app)
            assert "PACK-TOOK-IT" not in TestClient(app).get("/pilot").text
        finally:
            addons.use(addons.UNSET)
