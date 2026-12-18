"""WRVR's news on air (src/radio_news/broadcast.py): the installed station is found, its news slots get the news
in order, slots without news get their filler back, nothing is voiced while a conversation runs, and the server
hook is silent without the station."""
import json
import threading

import pytest

from src.radio_news import broadcast
from src.radio_news.facts import NewsFact
from src.radio_news.writer import NEWS_OPENING

SLOTS = ["00000901_1", "00000902_1", "00000903_1"]


def make_station(mods, slots=SLOTS, name="WRVR_v"):
    folder = mods / name
    voice = folder / "Sound/Voice/WRVR.esp/NPCMRexGoodman"
    filler = folder / "WRVR_filler"
    voice.mkdir(parents=True)
    filler.mkdir()
    for stem in slots:
        for ext in ("xwm", "fuz"):
            (filler / f"{stem}.{ext}").write_bytes(f"filler {stem}".encode())
            (voice / f"{stem}.{ext}").write_bytes(f"filler {stem}".encode())
    (folder / broadcast.MANIFEST).write_text(json.dumps({
        "plugin": "WRVR.esp", "voice_folder": "Sound/Voice/WRVR.esp/NPCMRexGoodman", "slots": slots,
        "filler_folder": "WRVR_filler"}), encoding="utf-8")
    return folder


@pytest.fixture
def station(tmp_path):
    mods = tmp_path / "mods"
    (mods / "MantellaMod").mkdir(parents=True)
    make_station(mods)
    [found] = broadcast.find_stations(mods / "MantellaMod")
    return found


@pytest.fixture(autouse=True)
def fresh_process(monkeypatch):
    """Each test is a fresh server process for the once-per-process start."""
    monkeypatch.setattr(broadcast, "_started", threading.Event())
    monkeypatch.setattr(broadcast, "_busy_source", [lambda: False])
    monkeypatch.setattr(broadcast, "QUIET_SECONDS", 0.0)


def spoken_into(calls):
    def voice(text, xwm, fuz):
        calls.append(text)
        xwm.write_bytes(f"news {text}".encode())
        fuz.write_bytes(f"news {text}".encode())
    return voice


def slot_text(station, stem):
    return station.files(stem)[1].read_bytes().decode()


class TestFindingTheStation:

    def test_beside_the_mantella_mod(self, station):
        assert station is not None and station.slots == SLOTS
        assert station.voice_folder.is_dir() and station.filler_folder.name == "WRVR_filler"

    def test_in_the_same_data_folder(self, tmp_path):
        data = tmp_path / "Data"
        data.mkdir()
        folder = make_station(tmp_path, name="Data2")
        for item in folder.iterdir():
            item.rename(data / item.name)
        assert len(broadcast.find_stations(data)) == 1

    def test_not_installed(self, tmp_path):
        (tmp_path / "mods" / "MantellaMod").mkdir(parents=True)
        assert broadcast.find_stations(tmp_path / "mods" / "MantellaMod") == []

    def test_a_broken_manifest_is_no_station(self, tmp_path):
        mods = tmp_path / "mods"
        (mods / "MantellaMod").mkdir(parents=True)
        (mods / "Other").mkdir()
        (mods / "Other" / broadcast.MANIFEST).write_text("{not json", encoding="utf-8")
        assert broadcast.find_stations(mods / "MantellaMod") == []

    def test_another_mods_file_of_the_same_name_does_not_hide_the_station(self, tmp_path):
        mods = tmp_path / "mods"
        (mods / "MantellaMod").mkdir(parents=True)
        (mods / "AAA").mkdir()
        (mods / "AAA" / broadcast.MANIFEST).write_text('{"something": "else"}', encoding="utf-8")
        make_station(mods)
        assert [s.folder.name for s in broadcast.find_stations(mods / "MantellaMod")] == ["WRVR_v"]

    def test_every_installed_copy_is_found(self, tmp_path):
        mods = tmp_path / "mods"
        (mods / "MantellaMod").mkdir(parents=True)
        make_station(mods, name="WRVR_v")
        make_station(mods, name="WRVR_v_old")
        assert len(broadcast.find_stations(mods / "MantellaMod")) == 2


class TestOnAir:

    def test_items_fill_the_slots_in_order_and_the_rest_get_their_filler_back(self, station):
        for stem in SLOTS:                                  # last session's news still in every slot
            station.files(stem)[1].write_bytes(b"news from last time")
        calls = []
        aired = broadcast.air(station, ["first", "second"], spoken_into(calls), busy=lambda: False)
        assert aired == [0, 1] and calls == ["first", "second"]
        assert slot_text(station, SLOTS[0]) == "news first" and slot_text(station, SLOTS[1]) == "news second"
        assert slot_text(station, SLOTS[2]) == f"filler {SLOTS[2]}"

    def test_a_slot_whose_voicing_fails_keeps_its_filler(self, station):
        def voice(text, xwm, fuz):
            raise RuntimeError("OmniVoice is down")
        assert broadcast.air(station, ["first"], voice, busy=lambda: False) == []
        assert slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"

    def test_only_what_went_on_air_is_reported(self, station):
        def voice(text, xwm, fuz):
            if text == "the bulletin":
                raise RuntimeError("the engine choked")
            spoken_into([])(text, xwm, fuz)
        assert broadcast.air(station, ["the bulletin", "second", "third"], voice, busy=lambda: False) == [1, 2]

    def test_a_filler_the_game_holds_open_does_not_stop_the_rest(self, station, monkeypatch):
        for stem in SLOTS:
            station.files(stem)[1].write_bytes(b"news from last time")
        real_copy = broadcast.shutil.copy2

        def copy(src, dst):
            if SLOTS[0] in str(dst):
                raise PermissionError("in use")
            return real_copy(src, dst)
        monkeypatch.setattr(broadcast.shutil, "copy2", copy)
        broadcast.air(station, [], spoken_into([]), busy=lambda: False)
        assert slot_text(station, SLOTS[2]) == f"filler {SLOTS[2]}"

    def test_nothing_is_voiced_while_a_conversation_runs(self, station):
        talking = {"now": True}
        calls = []

        def voice(text, xwm, fuz):
            assert not talking["now"], "voiced during a conversation"
            spoken_into(calls)(text, xwm, fuz)

        looks = {"n": 0}

        def busy():
            looks["n"] += 1
            if looks["n"] >= 3:
                talking["now"] = False                       # the conversation ends
            return talking["now"]
        assert broadcast.air(station, ["first"], voice, busy, wait=0.0) == [0] and calls == ["first"]

    def test_conversations_all_session_long_leave_the_news_for_next_time(self, station):
        for stem in SLOTS:
            station.files(stem)[1].write_bytes(b"news from last time")
        calls = []
        assert broadcast.air(station, ["first", "second"], spoken_into(calls), busy=lambda: True, wait=0.0,
                             give_up_after=0.0) == []
        assert calls == []
        assert all(slot_text(station, stem) == f"filler {stem}" for stem in SLOTS)   # no stale news left

    def test_a_server_shutting_down_stops_it(self, station):
        stop = threading.Event()
        stop.set()
        calls = []
        assert broadcast.air(station, ["first"], spoken_into(calls), busy=lambda: True, stop=stop) == []
        assert calls == []


def fact(i, kind="event"):
    return NewsFact(kind, f"story {i}", 100.0 + i)


class TestWritingTheItems:

    def complete(self, prompts):
        def complete(msgs):
            prompts.append(msgs)
            return f"item {len(prompts)}"
        return complete

    def test_the_first_item_is_the_bulletin_then_more_news_look_backs_and_adverts(self):
        prompts = []
        items = broadcast.write_items([fact(i) for i in range(5)], [fact(9, "on this day")], [fact(8, "advert")],
                                      slots=8, complete=self.complete(prompts), earlier=[])
        assert [t for t, _ in items] == ["item 1", "item 2", "item 3", "item 4"]
        assert NEWS_OPENING in prompts[0][0]["content"]             # the bulletin opens the station's way
        assert NEWS_OPENING not in prompts[1][0]["content"]
        assert [len(fs) for _, fs in items] == [broadcast.STORIES_PER_ITEM, 2, 1, 1]

    def test_never_more_items_than_slots(self):
        items = broadcast.write_items([fact(i) for i in range(30)], [], [], slots=3, complete=self.complete([]),
                                      earlier=[])
        assert len(items) == 3

    def test_nothing_to_report_is_no_items(self):
        assert broadcast.write_items([], [], [], slots=8, complete=self.complete([]), earlier=[]) == []

    def test_last_sessions_words_are_shown_as_not_to_repeat(self):
        prompts = []
        broadcast.write_items([fact(i) for i in range(4)], [], [], slots=8, complete=self.complete(prompts),
                              earlier=["what Rex said last time"])
        assert all("what Rex said last time" in m[-1]["content"] for m in prompts)


class TestARun:

    def test_without_any_playthrough_only_the_fillers_are_put_back(self, station, tmp_path):
        station.files(SLOTS[0])[1].write_bytes(b"news from last time")
        calls = []
        aired = broadcast.run([station], tmp_path / "no conversations", tmp_path / "wrvr.db",
                              complete=lambda m: "never", voice=spoken_into(calls), busy=lambda: False,
                              adverts=lambda rotation: [])
        assert aired == 0 and calls == []
        assert slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"

    def test_unreadable_data_still_puts_the_fillers_back(self, station, tmp_path, monkeypatch):
        station.files(SLOTS[0])[1].write_bytes(b"news from last time")
        conv = tmp_path / "conversations"
        conv.mkdir()
        (conv / "conversations.db").write_bytes(b"not a database")
        aired = broadcast.run([station], conv, tmp_path / "wrvr.db", complete=lambda m: "x",
                              voice=spoken_into([]), busy=lambda: False, adverts=lambda rotation: [],
                              world_of=lambda: "w1")
        assert aired == 0 and slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"

    def test_every_installed_copy_gets_the_same_slots(self, station, tmp_path, monkeypatch):
        other_folder = make_station(tmp_path / "mods", name="WRVR_v_old")
        [other] = [s for s in broadcast.find_stations(tmp_path / "mods" / "MantellaMod") if s.folder == other_folder]
        monkeypatch.setattr(broadcast, "gather", lambda *a: ([fact(1)], [], [], 100.0))
        conv = tmp_path / "conversations"
        conv.mkdir()
        (conv / "conversations.db").write_bytes(b"")
        broadcast.run([station, other], conv, tmp_path / "wrvr.db", complete=lambda m: "the news",
                      voice=spoken_into([]), busy=lambda: False, adverts=lambda rotation: [], world_of=lambda: "w1")
        assert slot_text(other, SLOTS[0]) == "news the news" == slot_text(station, SLOTS[0])
        assert slot_text(other, SLOTS[1]) == "news the news"          # one item: it fills every slot

    def test_fewer_items_than_slots_go_round_again(self, station, tmp_path, monkeypatch):
        monkeypatch.setattr(broadcast, "gather", lambda *a: ([fact(i) for i in range(4)], [], [], 100.0))
        conv = tmp_path / "conversations"
        conv.mkdir()
        (conv / "conversations.db").write_bytes(b"")
        answers = iter(["bulletin", "more news"])
        calls = []
        broadcast.run([station], conv, tmp_path / "wrvr.db", complete=lambda m: next(answers),
                      voice=spoken_into(calls), busy=lambda: False, adverts=lambda rotation: [], world_of=lambda: "w1")
        assert calls == ["bulletin", "more news"]             # 3 slots, 2 items: the repeat is a copy
        assert [slot_text(station, s) for s in SLOTS] == ["news bulletin", "news more news", "news bulletin"]


class TestWhichPlaythrough:

    def test_the_news_waits_for_the_game_to_say_which_playthrough(self, station, tmp_path, monkeypatch):
        monkeypatch.setattr(broadcast, "WAIT_WHILE_TALKING", 0.01)
        asked = []
        monkeypatch.setattr(broadcast, "gather", lambda conv, db, world, ads: (asked.append(world), ([fact(1)], [], [], 100.0))[1])
        said = iter([None, None, "new1"])
        broadcast.run([station], tmp_path, tmp_path / "wrvr.db", complete=lambda m: "the news",
                      voice=spoken_into([]), busy=lambda: False, adverts=lambda rotation: [],
                      world_of=lambda: next(said, "new1"))
        assert asked == ["new1"]

    def test_no_word_from_the_game_airs_no_playthroughs_news(self, station, tmp_path, monkeypatch):
        monkeypatch.setattr(broadcast, "WAIT_WHILE_TALKING", 0.01)
        monkeypatch.setattr(broadcast, "GIVE_UP_AFTER", 0.05)
        asked = []
        monkeypatch.setattr(broadcast, "gather", lambda *a: (asked.append(a), ([fact(1)], [], [], 100.0))[1])
        aired = broadcast.run([station], tmp_path, tmp_path / "wrvr.db", complete=lambda m: "the news",
                              voice=spoken_into([]), busy=lambda: False, adverts=lambda rotation: [],
                              world_of=lambda: None)
        assert asked == [] and aired == 0
        assert slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"


class TestBothFilesOfASlotTogether:
    """A slot's .xwm and .fuz went in one after the other: with the game holding one open, the slot played one
    line's sound with another's lip file (or the filler's)."""

    def test_a_held_file_leaves_the_slot_with_the_pair_it_had(self, station, monkeypatch):
        real = broadcast.os.replace
        xwm, fuz = station.files(SLOTS[0])

        def replace(src, dst):
            if str(dst) == str(fuz) or str(src) == str(fuz):
                raise PermissionError("the game has it open")
            return real(src, dst)
        monkeypatch.setattr(broadcast.os, "replace", replace)
        broadcast.air(station, ["the bulletin"], spoken_into([]), busy=lambda: False)
        assert xwm.read_bytes() == fuz.read_bytes() == f"filler {SLOTS[0]}".encode()
        assert not list(station.voice_folder.glob("*.new")) and not list(station.voice_folder.glob("*.old"))

    def test_a_voice_that_made_nothing_is_not_on_air(self, station):
        assert broadcast.air(station, ["the bulletin"], lambda text, xwm, fuz: None, busy=lambda: False) == []
        assert slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"


class TestLastSessionsNewsOffTheAir:
    """The slots are loose files that outlive the session, and they were replaced only at the end of a run -
    after the quiet spell and the writing, minutes in - so another playthrough's news aired after a load."""

    def test_the_fillers_are_back_before_the_run_waits(self, station, tmp_path, monkeypatch):
        station.files(SLOTS[0])[1].write_bytes(b"news from another playthrough")
        monkeypatch.setattr(broadcast, "gather", lambda *a: ([fact(1)], [], [], 100.0))
        heard_while_waiting = []
        broadcast.run([station], tmp_path, tmp_path / "wrvr.db", complete=lambda m: "the news",
                      voice=spoken_into([]),
                      busy=lambda: (heard_while_waiting.append(slot_text(station, SLOTS[0])), False)[1],
                      adverts=lambda rotation: [], world_of=lambda: "w1")
        assert heard_while_waiting[0] == f"filler {SLOTS[0]}", heard_while_waiting

    def test_before_any_playthrough_is_known_the_fillers_are_on(self, station):
        station.files(SLOTS[0])[1].write_bytes(b"news from last session")
        stop = threading.Event()
        stop.set()                                   # the server stops at once: nothing but the start-up clear
        broadcast.keep_up(lambda world_of: None, lambda: None, [station], stop=stop)
        assert slot_text(station, SLOTS[0]) == f"filler {SLOTS[0]}"

    def test_another_playthrough_loaded_mid_session_gets_its_own_run(self, station):
        stop = threading.Event()
        loaded = iter(["worldA", "worldA", "worldA", "worldB"])
        ran_for = []

        def run_for(world_of):
            ran_for.append(world_of())
            if len(ran_for) == 2:
                stop.set()
        broadcast.keep_up(run_for, lambda: next(loaded, "worldB"), [station], stop=stop, wait=0.001)
        assert ran_for == ["worldA", "worldB"]


class TestTheServerHook:

    def gm(self, mod_folder):
        from src.config.definitions.game_definitions import GameEnum
        from src.game_manager import GameStateManager

        class Game:
            base_game = GameEnum.FALLOUT4

        class Config:
            game = Game()
            mod_path_base = str(mod_folder)
        gm = object.__new__(GameStateManager)
        gm._GameStateManager__config = Config()
        return gm

    def test_without_the_station_nothing_starts(self, tmp_path, monkeypatch):
        started = []
        monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self.name))
        (tmp_path / "MantellaMod").mkdir()
        self.gm(tmp_path / "MantellaMod")._start_radio_news()
        assert started == []

    def test_with_the_station_it_starts_in_the_background(self, station, monkeypatch):
        started = []
        monkeypatch.setattr(threading.Thread, "start", lambda self: started.append((self.name, self.daemon)))
        self.gm(station.folder.parent / "MantellaMod")._start_radio_news()
        assert started == [("radio-news", True)]

    def test_once_per_server_process_though_settings_rebuild_the_manager(self, station, monkeypatch):
        started = []
        monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self.name))
        first, rebuilt = self.gm(station.folder.parent / "MantellaMod"), self.gm(station.folder.parent / "MantellaMod")
        first._GameStateManager__talk = None
        rebuilt._GameStateManager__talk = "a conversation"
        first._start_radio_news()
        rebuilt._start_radio_news()
        assert started == ["radio-news"]
        assert broadcast.busy_now() is True              # the newest manager is the one asked

    def test_a_failure_never_reaches_the_server(self, monkeypatch):
        monkeypatch.setattr(broadcast, "find_stations", lambda folder: (_ for _ in ()).throw(OSError("disk")))
        self.gm("anywhere")._start_radio_news()


class TestMantellasOwnEngines:
    """The news is written and voiced with whatever this install's Mantella uses - no engine of its own."""

    def test_the_writer_goes_through_mantellas_llm_client(self):
        sent = []

        class Client:
            def request_call(self, messages, timeout=None):
                sent.append(messages.get_openai_messages())
                return "Rex reads the news."
        complete = broadcast.mantella_complete(Client())
        assert complete([{"role": "user", "content": "News for this bulletin"}]) == "Rex reads the news."
        assert sent == [[{"role": "user", "content": "News for this bulletin"}]]

    def test_a_failed_model_call_is_no_text(self):
        class Client:
            def request_call(self, messages, timeout=None):
                return None
        assert broadcast.mantella_complete(Client())([{"role": "user", "content": "x"}]) == ""

    def test_rex_speaks_with_his_own_voice_type_and_the_engines_file_is_used_without_ffmpeg(self, tmp_path,
                                                                                         monkeypatch):
        import struct
        asked = []
        audio = b"RIFF....XWMA"
        made_fuz = b"FUZE" + struct.pack("<II", 1, 3) + b"lip" + audio

        class Tts:
            def synthesize(self, voice, line, in_game, csv_in_game, accent, options, *rest):
                asked.append((voice, in_game, line))
                wav = tmp_path / "Rex line.wav"
                wav.write_bytes(b"RIFF")
                wav.with_suffix(".fuz").write_bytes(made_fuz)
                return str(wav)
        monkeypatch.setattr(broadcast.shutil, "which", lambda name: None)
        xwm, fuz = tmp_path / "slot.xwm", tmp_path / "slot.fuz"
        broadcast.mantella_voice(Tts(), None)("The news, such as it is.", xwm, fuz)
        assert asked == [(broadcast.REX_VOICE_MODEL, broadcast.REX_IN_GAME_VOICE, "The news, such as it is.")]
        assert fuz.read_bytes() == made_fuz and xwm.read_bytes() == audio


class TestOneLineAtATime:

    def test_the_voice_engine_never_makes_two_lines_at_once(self):
        import time as _time
        from src.tts.ttsable import TTSable
        inside, most = [0], [0]

        class Engine(TTSable):
            def __init__(self):
                pass

            def change_voice(self, *args, **kwargs):
                pass

            def tts_synthesize(self, *args, **kwargs):
                pass

            def _synthesize(self, *args):
                inside[0] += 1
                most[0] = max(most[0], inside[0])
                _time.sleep(0.05)
                inside[0] -= 1
                return "line.wav"
        engine = Engine()
        threads = [threading.Thread(target=engine.synthesize, args=("v", "line", "v", "v", "en", None))
                   for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert most[0] == 1


class TestNeverInTheConversationsWay:

    def test_a_conversation_starting_restarts_the_quiet_spell(self):
        import time as _time
        looks = iter([False, True, False, False, False, False, False, False])
        seen = []

        def busy():
            seen.append(_time.monotonic())
            return next(looks, False)
        assert broadcast.wait_quiet(busy, threading.Event(), 0.01, _time.monotonic() + 5, quiet=0.03)
        assert len(seen) >= 4                          # the busy look in the middle started the spell again

    def test_no_quiet_spell_before_the_deadline_gives_up(self):
        import time as _time
        assert not broadcast.wait_quiet(lambda: True, threading.Event(), 0.0, _time.monotonic() - 1, quiet=0.0)

    def test_the_model_call_never_takes_the_clients_background_lock(self):
        calls = []

        class Completions:
            def create(self, model, messages, **params):
                calls.append((model, params))

                class R:
                    class C:
                        class M:
                            content = "the news"
                        message = M()
                    choices = [C()]
                return R()

        class Sync:
            chat = type("Chat", (), {"completions": Completions()})()

            def close(self):
                calls.append("closed")

        class Client:
            model_name = "some/model"
            _request_params = {"max_tokens": 900, "stream": True}

            def generate_sync_client(self, timeout=None):
                return Sync()

            def _pending_override(self):
                raise AssertionError("another caller's temporary settings")

            def request_call(self, *a, **k):
                raise AssertionError("request_call holds the background lock")
        assert broadcast.mantella_complete(Client())([{"role": "user", "content": "x"}]) == "the news"
        assert calls == [("some/model", {"max_tokens": broadcast.WRITE_MAX_TOKENS}), "closed"]    # never cut short


class TestTheRegistryWhileSomeoneReadsIt:

    def test_a_reader_holding_the_file_for_a_moment_does_not_lose_the_save(self, tmp_path, monkeypatch):
        from src import generic_npc_registry as reg
        real = reg.os.replace
        tries = []

        def replace(src, dst):
            tries.append(dst)
            if len(tries) < 3:
                raise PermissionError(5, "Access is denied")
            return real(src, dst)
        monkeypatch.setattr(reg.os, "replace", replace)
        monkeypatch.setattr(reg, "REPLACE_WAIT_SECONDS", 0.0)
        registry = object.__new__(reg.GenericNPCRegistry)
        registry._path = str(tmp_path / "generic_npc_registry.json")
        registry._entries = {}
        registry._save_locked()
        assert len(tries) == 3 and (tmp_path / "generic_npc_registry.json").exists()


class TestRexIsVoicedWithNoFfmpegInstalled:
    """A player has no ffmpeg: Rex's lines are still levelled to the station and encoded with the mod's tools."""

    @staticmethod
    def _tone(path, rate=24000, seconds=2.0, level=2000):
        import math
        import struct
        import wave
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", int(level * math.sin(2 * math.pi * 220 * n / rate)))
                                   for n in range(int(rate * seconds))))
        return path

    def test_a_line_becomes_the_songs_format(self, tmp_path, monkeypatch):
        import av  # noqa: F401  loaded before the PATH is emptied, as the server has it loaded
        import wave
        from src.radio_news import voice as rex_voice
        made = self._tone(tmp_path / "engine.wav").read_bytes()
        monkeypatch.setenv("PATH", str(tmp_path))
        out = rex_voice.to_pcm(made, tmp_path / "out" / "line.wav")
        with wave.open(str(out), "rb") as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (44100, 1, 2)
            assert w.getnframes() / 44100 > 1.5

    def test_with_the_mods_tools_the_line_is_levelled_and_encoded(self, tmp_path, monkeypatch):
        import av  # noqa: F401
        import wave
        from src.radio_news import voice as rex_voice
        tools = tmp_path / "tools"
        tools.mkdir()
        (tools / "xWMAEncode.exe").write_bytes(b"MZ")
        encoded = []

        def encode(wav, text, tools_dir, xwm, fuz):
            with wave.open(str(wav), "rb") as w:
                encoded.append((w.getframerate(), w.getnchannels(), text))
            xwm.write_bytes(b"xwm"); fuz.write_bytes(b"fuz")
        monkeypatch.setattr(rex_voice, "encode", encode)

        class Tts:
            def synthesize(self, voice, line, in_game, csv_in_game, accent, options, *rest):
                return str(TestRexIsVoicedWithNoFfmpegInstalled._tone(tmp_path / "Rex line.wav"))
        monkeypatch.setenv("PATH", str(tmp_path))
        xwm, fuz = tmp_path / "slot.xwm", tmp_path / "slot.fuz"
        broadcast.mantella_voice(Tts(), tools)("The news, such as it is.", xwm, fuz)
        assert encoded == [(44100, 1, "The news, such as it is.")]


class TestInsideAModManager:
    """A list's station sits in Mod Organizer's mods folder, and the list is built from that folder: the news Rex
    read in one player's game went into the station mod. It goes to Mod Organizer's overwrite folder instead."""

    def _list(self, tmp_path, *names):
        root = tmp_path / "list"
        (root / "overwrite").mkdir(parents=True)
        (root / "ModOrganizer.ini").write_text("[General]\n", encoding="utf-8")
        mods = root / "mods"
        (mods / "MantellaMod").mkdir(parents=True)
        for name in names or ("WRVR_v",):
            make_station(mods, name=name)
        overlay = root / "overwrite" / "Sound/Voice/WRVR.esp/NPCMRexGoodman"
        return broadcast.find_stations(mods / "MantellaMod"), mods, overlay

    @staticmethod
    def _shipped(mods, name="WRVR_v"):
        voice = mods / name / "Sound/Voice/WRVR.esp/NPCMRexGoodman"
        return {f.name: f.read_bytes() for f in voice.iterdir()}

    def test_the_news_goes_to_the_overwrite_folder_and_the_mod_is_left_alone(self, tmp_path):
        [station], mods, overlay = self._list(tmp_path)
        before = self._shipped(mods)
        broadcast.clear([station])
        assert broadcast.air(station, ["first"], spoken_into([]), busy=lambda: False) == [0]
        assert self._shipped(mods) == before
        assert (overlay / f"{SLOTS[0]}.fuz").read_bytes() == b"news first"
        assert (overlay / f"{SLOTS[1]}.fuz").read_bytes() == f"filler {SLOTS[1]}".encode()

    def test_every_slot_is_in_the_overwrite_folder_once_the_fillers_go_in(self, tmp_path):
        """Mod Organizer shows the game only the files there when it launches; the server puts the fillers in at
        its start, before the game."""
        [station], mods, overlay = self._list(tmp_path)
        broadcast.clear([station])
        assert sorted(p.name for p in overlay.iterdir()) == sorted(self._shipped(mods))

    def test_two_installed_copies_share_the_one_overwrite_folder(self, tmp_path):
        stations, mods, overlay = self._list(tmp_path, "WRVR_v", "WRVR_v_old")
        before = self._shipped(mods), self._shipped(mods, "WRVR_v_old")
        broadcast.clear(stations)
        broadcast.air(stations[0], ["first"], spoken_into([]), busy=lambda: False)
        broadcast.mirror(stations[0], stations[1:])
        assert (self._shipped(mods), self._shipped(mods, "WRVR_v_old")) == before
        assert (overlay / f"{SLOTS[0]}.fuz").read_bytes() == b"news first"
        assert not [p for p in overlay.iterdir() if p.suffix in (".new", ".old")]
