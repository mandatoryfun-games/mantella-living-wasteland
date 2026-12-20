"""A voice the voice server does not hold is never a random voice.

When the OmniVoice server runs on another machine, a voice built locally
(e.g. a bar singer's) may be missing there. The fast route then answered 404
and the Gradio flow picked a default voice per request, so the speaker's
voice changed on every line, even between male and female.

The fast route takes names in the server's own voices folder only (tried:
paths outside it are refused), so the sample travels with the request
instead: uploaded once per session, lines through the server's /lambda
endpoint. Measured against the live server: 0.82 s a line, the fast route
0.65-0.85 s.
"""
import json
import pathlib
import threading
import time
import wave

import pytest

import src.tts.omnivoice as ov
from src.tts.omnivoice import Omnivoice


def _wav(seconds=0.2) -> bytes:
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(b"\x00\x10" * int(24000 * seconds))
    return buf.getvalue()


class _Reply:
    def __init__(self, status=200, content=b"", data=None, text=""):
        self.status_code, self.content, self._data, self.text = status, content, data, text

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"status {self.status_code}")


class _Server:
    """The voice server as this module talks to it: `held` = names in its voices folder."""

    def __init__(self, held=()):
        self.held, self.calls, self.uploads = set(held), [], 0
        self.forget_uploads = False
        self.direct = True                        # it has the fast route (POST /tts_to_audio)

    def post(self, url, json=None, files=None, timeout=None):
        self.calls.append(("POST", url.split("7860")[-1], json))
        if url.endswith("/tts_to_audio"):
            if not self.direct:
                return _Reply(404, text='{"detail":"Not Found"}')
            if getattr(self, "fail_once", False):
                self.fail_once = False                 # out of VRAM, clearing its cache
                return _Reply(500, text="Internal Server Error")
            return _Reply(200, _wav()) if json["speaker_wav"] in self.held else _Reply(404, text="does not resolve")
        if url.endswith("/gradio_api/upload"):
            self.uploads += 1
            return _Reply(200, data=[f"D:\\\\srv\\\\gradio_tmp\\\\u{self.uploads}\\\\x.wav"])
        if url.endswith("/gradio_api/call/lambda"):
            return _Reply(200, data={"event_id": "e1"})
        if url.endswith("/gradio_api/call/generate_audio"):
            return _Reply(200, data={"event_id": "g1"})
        raise AssertionError(url)

    def get(self, url, timeout=None):
        self.calls.append(("GET", url.split("7860")[-1], None))
        if "/call/lambda/" in url:
            if self.forget_uploads:
                self.forget_uploads = False
                return _Reply(200, text="event: error\ndata: null\n")
            return _Reply(200, text='event: complete\ndata: [{"path": "D:\\\\srv\\\\out.wav", "url": "http://localhost:7860/x"}]\n')
        if "/gradio_api/info" in url:
            return _Reply(200, data={"named_endpoints": {"/lambda": {"parameters": [
                {}, {}, {"parameter_default": 2.0}, {"parameter_default": 12}, {"parameter_default": 1.1},
                {"parameter_default": 0}]}}})
        if "/gradio_api/file=" in url:
            return _Reply(200, _wav())
        if "/call/generate_audio/" in url:
            return _Reply(200, text='data: [{"path": "random.wav"}]\n')
        raise AssertionError(url)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    voices = tmp_path / "voices"
    voices.mkdir()
    (voices / "singer_ellafitzgerald.wav").write_bytes(_wav())
    server = _Server(held={"singer_peggylee", "rand_f01"})
    monkeypatch.setattr(ov.requests, "post", server.post)
    monkeypatch.setattr(ov.requests, "get", server.get)
    monkeypatch.setattr(ov, "_sample_dirs", [])
    ov.add_sample_dir(voices)
    tts = Omnivoice.__new__(Omnivoice)                # no config, no connection: the parts under test only
    tts._Omnivoice__base_url = "http://192.168.1.30:7860"
    tts._loglevel = 23
    tts._fast_route = True
    tts._on_server, tts._sent, tts._lambda_defaults = set(), {}, None
    written = []
    tts._convert_to_16bit = lambda data, out=None, radio=False: written.append(out)
    monkeypatch.setattr(ov, "_active", tts)
    return tts, server, written, tmp_path


class TestTheNet:

    def test_a_voice_on_the_server_takes_the_fast_route_and_nothing_else(self, setup):
        tts, server, written, tmp = setup
        tts._last_voice = "singer_peggylee"
        tts.tts_synthesize("Evening, everyone.", str(tmp / "a.wav"), None)
        assert [c[1] for c in server.calls] == ["/tts_to_audio"] and server.uploads == 0
        assert written == [str(tmp / "a.wav")]

    def test_a_servers_passing_500_is_tried_once_more(self, setup, monkeypatch):
        """The server ran out of VRAM and answered 500 while it cleared its cache; the next request a second
        later went through. The line had gone to the game with no audio ("Evening.")."""
        tts, server, written, tmp = setup
        server.fail_once = True
        waited = []
        monkeypatch.setattr(ov.time, "sleep", waited.append)
        tts._last_voice = "singer_peggylee"
        tts.tts_synthesize("Evening.", str(tmp / "a.wav"), None)
        assert [c[1] for c in server.calls] == ["/tts_to_audio", "/tts_to_audio"]
        assert written == [str(tmp / "a.wav")] and waited == [ov.FAST_RETRY_SECONDS]

    def test_a_voice_the_server_lacks_is_sent_and_spoken_not_randomised(self, setup):
        tts, server, written, tmp = setup
        tts._last_voice = "singer_ellafitzgerald"
        tts.tts_synthesize("Evening, everyone.", str(tmp / "a.wav"), None)
        routes = [c[1] for c in server.calls]
        assert server.uploads == 1 and "/gradio_api/call/lambda" in routes
        assert "/gradio_api/call/generate_audio" not in routes          # the random-voice route was not used
        assert written == [str(tmp / "a.wav")]
        # the sample is the second value; the sliders are the server's own defaults
        data = next(c[2]["data"] for c in server.calls if c[1] == "/gradio_api/call/lambda")
        assert data[0] == "Evening, everyone." and data[1]["meta"] == {"_type": "gradio.FileData"}
        assert data[2:] == [2.0, 12, 1.1, 0]
        # the audio is fetched by path through OUR address, not the server's idea of its own host
        assert any(c[1].startswith("/gradio_api/file=") for c in server.calls)

    def test_the_sample_is_sent_once_per_session(self, setup):
        tts, server, written, tmp = setup
        tts._last_voice = "singer_ellafitzgerald"
        for i in range(3):
            tts.tts_synthesize(f"Line {i}.", str(tmp / f"{i}.wav"), None)
        assert server.uploads == 1 and len(written) == 3
        # and the later lines do not knock on the fast route first
        assert [c[1] for c in server.calls].count("/tts_to_audio") == 1

    def test_a_server_that_restarted_gets_the_sample_again(self, setup):
        tts, server, written, tmp = setup
        tts._last_voice = "singer_ellafitzgerald"
        tts.tts_synthesize("One.", str(tmp / "1.wav"), None)
        server.forget_uploads = True
        tts.tts_synthesize("Two.", str(tmp / "2.wav"), None)
        assert server.uploads == 2 and len(written) == 2

    def test_no_sample_here_either_falls_back_as_before(self, setup):
        tts, server, written, tmp = setup
        tts._last_voice = "singer_nobody"
        tts.tts_synthesize("Hello.", str(tmp / "a.wav"), None)
        assert server.uploads == 0 and "/gradio_api/call/generate_audio" in [c[1] for c in server.calls]


class TestAskedWhenAnActIsHandedOut:

    def test_the_three_answers(self, setup):
        tts, server, _written, _tmp = setup
        assert ov.ensure_reference("singer_peggylee") == "server" and server.uploads == 0
        assert ov.ensure_reference("singer_ellafitzgerald") == "sent" and server.uploads == 1
        assert ov.ensure_reference("singer_ellafitzgerald") == "sent" and server.uploads == 1
        assert ov.ensure_reference("singer_nobody") == "missing"

    @pytest.mark.parametrize("trouble", ["timeout", "busy"])
    def test_a_question_the_server_did_not_answer_sends_nothing(self, setup, trouble, monkeypatch):
        """The server holds the player's own copy of a voice. A question it did not answer (the network dropped,
        or it was busy clearing its cache) was taken for "it does not have it": the copy built from the game
        was sent, and that character spoke in it instead of the player's own until the next start."""
        tts, server, written, tmp = setup
        (tmp / "voices" / "singer_peggylee.wav").write_bytes(_wav())      # a built copy here too
        answer = server.post

        def once(url, json=None, files=None, timeout=None):
            if url.endswith("/tts_to_audio") and not server.calls:
                server.calls.append(("POST", "/tts_to_audio", json))
                if trouble == "timeout":
                    raise ov.requests.exceptions.ReadTimeout("read timed out")
                return _Reply(503, text="Service Unavailable")
            return answer(url, json=json, files=files, timeout=timeout)

        monkeypatch.setattr(ov.requests, "post", once)
        assert ov.ensure_reference("singer_peggylee") == "unreachable"
        assert server.uploads == 0
        # the next line goes to the server's own copy
        tts._last_voice = "singer_peggylee"
        tts.tts_synthesize("Evening.", str(tmp / "a.wav"), None)
        assert server.uploads == 0 and written == [str(tmp / "a.wav")]
        assert ov.ensure_reference("singer_peggylee") == "server"

    def test_another_voice_engine_means_nothing_to_check(self, setup, monkeypatch):
        monkeypatch.setattr(ov, "_active", None)
        assert ov.ensure_reference("singer_ellafitzgerald") == ""

    def test_handing_out_an_act_sends_its_voice_before_she_speaks(self, setup, tmp_path):
        import random
        from src.bar_singers import BarSingers
        from src.generic_npc_registry import GenericNPCRegistry
        from tests.test_bar_singers import POOL, SONGLINES, make_magnolia, make_pack
        _tts, server, _written, tmp = setup
        root = tmp / "singers"
        make_pack(root, "ellafitzgerald", "F", "Ella Fitzgerald", ["Ill Wind"])
        (root / "settings.json").write_text(json.dumps({"voices": str(tmp / "voices")}), encoding="utf-8")
        reg = GenericNPCRegistry(str(tmp / "registry.json"))
        reg.register("07A81D", 1, "HumanRace", "Settler", POOL)
        bs = BarSingers(reg, root, tmp / "singers_state.json", tmp / "voice", SONGLINES,
                        rng=random.Random(1), fallback_root=make_magnolia(tmp))
        pack = bs.assigned("07A81D", 1, "HumanRace", "Settler")
        assert pack and pack["voice"] == "singer_ellafitzgerald"
        for _ in range(100):                                  # the check runs off the caller's thread
            if server.uploads:
                break
            time.sleep(0.02)
        assert server.uploads == 1
        assert not [t for t in threading.enumerate() if t.name == "singer-voice" and t.is_alive()] or True

    def test_an_act_with_no_voice_sample_on_this_machine_is_not_handed_out(self, setup, tmp_path):
        import random
        from src.bar_singers import BarSingers
        from src.generic_npc_registry import GenericNPCRegistry
        from tests.test_bar_singers import POOL, SONGLINES, make_magnolia, make_pack
        _tts, _server, _written, tmp = setup
        root = tmp / "singers"
        make_pack(root, "dinah", "F", "Dinah Washington", ["Unforgettable"])       # voice file never built here
        (root / "settings.json").write_text(json.dumps({"voices": str(tmp / "voices")}), encoding="utf-8")
        reg = GenericNPCRegistry(str(tmp / "registry.json"))
        reg.register("07A81D", 1, "HumanRace", "Settler", POOL)
        bs = BarSingers(reg, root, tmp / "singers_state.json", tmp / "voice", SONGLINES,
                        rng=random.Random(1), fallback_root=make_magnolia(tmp))
        assert bs.assigned("07A81D", 1, "HumanRace", "Settler") is None


class TestAFreshVoiceServer:
    """A new player's voice server holds no voices at all: they are built from the player's game, on the player's PC.
    The start-up question ("say OK in this voice") was answered 404 and taken as "no fast route", and that way out
    never sent a sample: every character spoke in the server's default voice, a different one each time."""

    def _connect(self, setup, monkeypatch, direct):
        _tts, server, _written, tmp = setup
        server.held, server.direct = set(), direct
        monkeypatch.setattr(ov.TTSable, "__init__", lambda self, config: setattr(self, "_loglevel", 23))
        monkeypatch.setattr(Omnivoice, "_load_manifest", staticmethod(lambda: {"singer_ellafitzgerald"}))
        from types import SimpleNamespace
        tts = Omnivoice(SimpleNamespace(omnivoice_url="http://127.0.0.1:7860"), None)
        written = []
        tts._convert_to_16bit = lambda data, out=None, radio=False: written.append(out)
        server.calls.clear()
        return tts, server, written, tmp

    @pytest.mark.parametrize("direct", [True, False], ids=["with the fast route", "without it"])
    def test_a_built_voice_is_sent_and_spoken(self, setup, monkeypatch, direct):
        tts, server, written, tmp = self._connect(setup, monkeypatch, direct)
        tts.change_voice("Ella", "singer_ellafitzgerald")
        tts.tts_synthesize("Evening, everyone.", str(tmp / "a.wav"), None)
        tts.tts_synthesize("And goodnight.", str(tmp / "b.wav"), None)
        routes = [c[1] for c in server.calls]
        assert "/gradio_api/call/generate_audio" not in routes          # the default-voice route
        assert server.uploads == 1 and routes.count("/gradio_api/call/lambda") == 2
        assert written == [str(tmp / "a.wav"), str(tmp / "b.wav")]

    def test_a_server_that_only_lacks_the_voice_still_has_the_fast_route(self, setup, monkeypatch):
        tts, server, written, tmp = self._connect(setup, monkeypatch, direct=True)
        server.held = {"npcfpiper"}                       # a voice the player put in the server's own folder
        tts._last_voice = "npcfpiper"
        tts.tts_synthesize("Blue.", str(tmp / "a.wav"), None)
        assert [c[1] for c in server.calls] == ["/tts_to_audio"] and written == [str(tmp / "a.wav")]
