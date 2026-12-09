import http.client
import json
import socket
import threading
import time

from src.http.http_server import http_server
import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, patch
from fastapi import Response
from fastapi import FastAPI

@pytest.fixture
def mock_routes():
    """Create mock routes"""
    class MockRoute(MagicMock):
        def add_route_to_server(self, app):
            @app.get("/test")
            def test_endpoint():
                return {"message": "Test successful"}
    
    return [MockRoute(), MockRoute()]

@pytest.fixture
def mock_client(server: http_server, mock_routes) -> TestClient:
    """Create a TestClient with mock routes configured"""
    server._setup_routes(mock_routes)
    return TestClient(server.app)


def test_app_property(server: http_server):
    """Test that app property returns the FastAPI instance"""
    assert isinstance(server.app, FastAPI)


def test_mock_endpoint(mock_client: TestClient):
    """Test that routes work correctly"""
    response: Response = mock_client.get("/test")
    assert response.status_code == 200
    assert response.json() == {"message": "Test successful"}


def test_ui_endpoint(production_like_client: TestClient):
    """Test the UI endpoint works"""
    response = production_like_client.get("/ui")
    assert response.status_code == 200


@patch('uvicorn.Server.run')
@patch('src.utils.play_mantella_ready_sound')
def test_start_plays_the_ready_sound(mock_sound, mock_run, server: http_server, mock_routes):
    """The ready sound plays when asked (the server itself is not run here)"""
    server.start(port=_free_port(), routes=mock_routes, play_startup_sound=True, show_debug=False)
    mock_sound.assert_called_once()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def running_server(server: http_server, mock_routes):
    """The real server, started as the game finds it, on a spare port; stopped after the test"""
    port = _free_port()
    thread = threading.Thread(target=server.start, kwargs=dict(port=port, routes=mock_routes, play_startup_sound=False),
                              daemon=True)
    thread.start()
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    yield port
    server.stop()
    thread.join(10)


def test_the_games_localhost_is_answered_at_once_on_both_loopback_addresses(running_server: int):
    """The game's HTTP plugin (libcurl) calls http://localhost, which resolves to ::1 first. Windows takes two
    seconds to refuse a loopback connection nobody listens on, so with the server on 127.0.0.1 alone libcurl waited
    out its 200 ms fallback timer on every request before trying IPv4."""
    for host in ("::1", "127.0.0.1"):
        started = time.perf_counter()
        conn = http.client.HTTPConnection(host, running_server, timeout=1)
        conn.request("GET", "/test")
        response = conn.getresponse()
        body = response.read()
        took = time.perf_counter() - started
        conn.close()
        assert response.status == 200, host
        assert json.loads(body) == {"message": "Test successful"}, host
        assert took < 0.15, f"{host} answered after {took * 1000:.0f} ms"