"""The news on WRVR: when the Mantella server starts, Rex reads what happened in the playthrough a while ago.

The station (the WRVR mod, tools/wrvr) ships its news slots - dialogue lines Rex speaks between records - with a
filler line each, and a news_slots.json naming them. Here, once per server start and in the background:
  1. the playthrough the game says is loaded (once it has said), and its news window - game days that ended DEFAULT_LAG_HOURS before the
     latest conversation, so the news is old news (src/radio_news/facts.py);
  2. the stories, look-backs and bar adverts of that window, written in Rex's voice - the first item a bulletin
     with the station's opening, the rest single items (src/radio_news/writer.py rules);
  3. each item voiced as Rex and written over a news slot's voice files; slots without news get their filler
     back, so last session's news never lingers.
Nothing is voiced while a conversation runs: the radio waits, so it never competes with the people talking.
Mantella's own stores are only read; the radio's memory is its own database (src/radio_news/store.py).
"""
from __future__ import annotations

import json
import logging
import os
import pathlib
import random
import shutil
import threading
import time
from dataclasses import dataclass
from typing import Callable

from src import voice_folders
from src.radio_news import facts as news_facts
from src.radio_news import rex
from src.radio_news.attack_log import attack_facts
from src.radio_news.facts import NewsFact
from src.radio_news.program import Segment
from src.radio_news.station_log import StationLog
from src.radio_news.writer import bard_offer, clean, system, with_earlier, write_bulletin

# Mantella's own logger: its file and console handlers are on this one, and it does not pass records on
logger = logging.getLogger("Mantella")

MANIFEST = "news_slots.json"
NEWS_DAYS = 3.0
STORIES_PER_ITEM = 3
WRITE_TIMEOUT = 120.0
# the conversation's own token limit is set for short replies (250 cut a bulletin off mid-sentence); a bulletin is
# up to about 300 words
WRITE_MAX_TOKENS = 1200
# Rex Goodman as Mantella's own character data has him (fallout4_characters.csv): the voice a conversation with
# him has, on whatever TTS engine the install uses
REX_VOICE_MODEL, REX_IN_GAME_VOICE = "maleboston", "NPCMRexGoodman"
WAIT_WHILE_TALKING = 5.0       # seconds between looks while a conversation runs
GIVE_UP_AFTER = 3600.0         # an hour without a quiet spell: this session's news waits for the next start
QUIET_SECONDS = 20.0           # no conversation for this long before each line: a conversation is less likely to
                               # start while one is being made (it would wait for that line)

ITEM_TASK = """More from the news desk, between records: tell these stories, most important first, two to four
sentences each, one dry joke at most. Do not open with the station's name - go straight into the news. 60 to 160
words. End by handing back to the music without naming a song."""
HISTORY_TASK = """A look back, between records: {fact} Told as history with its age in words, never a date. 50 to
110 words. End by handing back to the music without naming a song."""
ADVERT_TASK = """Read this advert for a bar act, 30 to 60 words: {fact} The act plays every night; give no hour and
no day of the week. Say where only if a place is given. It is the station's own announcement: never say who told
you or where you heard it."""


@dataclass
class Station:
    """An installed WRVR: where its news slots' voice files are, and their shipped lines. Under Mod Organizer the
    slots are the same files in its overwrite folder (src/voice_folders.py): the mod's own folder is what a list is
    built from, so it is never written to. The fillers are always the mod's own."""
    folder: pathlib.Path
    voice_folder: pathlib.Path
    slots: list[str]
    filler_folder: pathlib.Path

    def files(self, stem: str) -> tuple[pathlib.Path, pathlib.Path]:
        return self.voice_folder / f"{stem}.xwm", self.voice_folder / f"{stem}.fuz"


def find_stations(mantella_mod_folder: str | pathlib.Path) -> list[Station]:
    """Every installed WRVR beside the Mantella mod (a mod manager's mods folder) or in the same folder (one Data
    folder). A mod manager keeps old and disabled versions beside the active one, and which of them the game loads
    is not known here, so the news goes to all of them."""
    base = pathlib.Path(mantella_mod_folder)
    found = []
    for manifest in [base / MANIFEST] + sorted(base.parent.glob(f"*/{MANIFEST}")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            folder = manifest.parent
            shipped = folder / data["voice_folder"]
            station = Station(folder, pathlib.Path(voice_folders.overlay_for(str(shipped))),
                              [str(x) for x in data["slots"]], folder / data["filler_folder"])
        except Exception:
            continue                                    # not readable, or not a WRVR manifest
        if station.slots and shipped.is_dir() and station not in found:
            found.append(station)
    return found


def gather(conversations_dir: pathlib.Path, radio_db: pathlib.Path, world: str, adverts: Callable[[int], list]
           ) -> tuple[list[NewsFact], list[NewsFact], list[NewsFact], float]:
    """The window's news (events, rumours, attacks), its look-backs and the bar adverts, and the window's end."""
    graph, conv = conversations_dir / "memory_graph.db", conversations_dir / "conversations.db"
    latest = news_facts.latest_game_day(conv, world)
    if latest is None:
        return [], [], [], 0.0
    day_from, day_to = news_facts.window(latest, NEWS_DAYS)
    players = news_facts.player_names(graph, world) if graph.exists() else []
    news = ((news_facts.graph_facts(graph, world, day_from, day_to, players) if graph.exists() else [])
            + attack_facts(radio_db, world, day_from, day_to,
                           describe=lambda name: news_facts.place_description(graph, world, name))
            + news_facts.rumours(conv, world, day_from, day_to, players,
                                 news_facts.private_names(graph, world) if graph.exists() else []))
    history = news_facts.archive_facts(graph, world, day_from, players, rotation=int(day_to)) if graph.exists() else []
    return news, history, adverts(int(day_to)), day_to


def write_items(news: list[NewsFact], history: list[NewsFact], adverts: list[NewsFact], slots: int,
                complete: Callable[[list[dict]], str], earlier: list[str],
                rng: random.Random | None = None) -> list[tuple[str, list[NewsFact]]]:
    """Up to `slots` items, each (text, the facts it airs): the bulletin, then more news, look-backs, adverts."""
    rng = rng or random.Random()
    chunks = [news[i:i + STORIES_PER_ITEM] for i in range(0, len(news), STORIES_PER_ITEM)]
    out: list[tuple[str, list[NewsFact]]] = []
    bard = list(rex.BARD_LINES)
    rng.shuffle(bard)

    def said():
        return list(earlier) + [text for text, _ in out]

    def say(task: str, user: str) -> str:
        offer = bard[:rex.BARD_CHOICES] if rng.random() < rex.BARD_SHARE else []
        msgs = [{"role": "system", "content": system(task)},
                {"role": "user", "content": with_earlier(user + "\n\n" + bard_offer(offer), said())}]
        return clean(complete(msgs))

    for i, chunk in enumerate(chunks):
        if len(out) >= slots:
            break
        if i == 0:
            text = write_bulletin(chunk, complete, "\n---\n".join(earlier[-2:]))
        else:
            text = say(ITEM_TASK, "News for this item:\n" + "\n".join(f.line() for f in chunk))
        if text:
            out.append((text, chunk))
    for fact in history:
        if len(out) >= slots:
            break
        text = say(HISTORY_TASK.format(fact=fact.line()), "Look back.")
        if text:
            out.append((text, [fact]))
    for fact in adverts:
        if len(out) >= slots:
            break
        text = say(ADVERT_TASK.format(fact=fact.line()), "Read the advert.")
        if text:
            out.append((text, [fact]))
    return out


def air(station: Station, items: list[str], voice: Callable[[str, pathlib.Path, pathlib.Path], None],
        busy: Callable[[], bool], stop: threading.Event | None = None, wait: float = WAIT_WHILE_TALKING,
        give_up_after: float = GIVE_UP_AFTER, quiet: float = 0.0) -> list[int]:
    """Each item over a news slot, in order; every slot without news gets its filler back - on every way out, so a
    session's news never lingers into the next. Each line waits for `quiet` seconds without a conversation; one
    deadline covers the whole run. A slot whose voicing fails keeps its filler. Returns the indexes of the items
    that went on air."""
    stop = stop or threading.Event()
    deadline = time.monotonic() + give_up_after
    aired: list[int] = []
    made: dict[str, str] = {}                       # an item already voiced into a slot: copied, not made again
    for index, stem in enumerate(station.slots):
        text = items[index] if index < len(items) else ""
        if text in made:
            try:
                copy_pair(station.files(made[text]), station.files(stem))
                aired.append(index)
                continue
            except OSError as e:
                logger.warning(f"Radio news: slot {stem} not copied ({e}) - it keeps its filler")
        elif text and wait_quiet(busy, stop, wait, deadline, quiet):
            targets = station.files(stem)
            fresh = [_beside(t, ".new") for t in targets]
            try:
                station.voice_folder.mkdir(parents=True, exist_ok=True)
                voice(text, *fresh)
                swap_in(list(zip(fresh, targets)))
                made[text] = stem
                aired.append(index)
                continue
            except Exception as e:
                for f in fresh:
                    f.unlink(missing_ok=True)
                logger.warning(f"Radio news: slot {stem} not voiced ({e}) - it keeps its filler")
        restore_filler(station, stem)
    return aired


def wait_quiet(busy: Callable[[], bool], stop: threading.Event, wait: float, deadline: float,
               quiet: float = 0.0) -> bool:
    """True once no conversation has run for `quiet` seconds; False when the server stops or the deadline passes."""
    quiet_since = None
    while not stop.is_set():
        now = time.monotonic()
        if busy():
            quiet_since = None
        elif quiet_since is None:
            quiet_since = now
        if quiet_since is not None and now - quiet_since >= quiet:
            return True
        if now > deadline:
            logger.info("Radio news: no quiet spell in time - the news waits for the next start")
            return False
        stop.wait(min(wait, quiet) if quiet_since is not None and quiet > 0 else wait)
    return False


def wait_for_world(world: Callable[[], str | None], stop: threading.Event, wait: float, deadline: float
                   ) -> str | None:
    """The playthrough the game says is loaded, once it has said; None when the server stops or the deadline passes."""
    while True:
        found = world()
        if found:
            return found
        if time.monotonic() > deadline or stop.wait(wait):
            return None


def _beside(target: pathlib.Path, suffix: str) -> pathlib.Path:
    return target.with_name(target.name + suffix)


def swap_in(pairs: list[tuple[pathlib.Path, pathlib.Path]]) -> None:
    """Each new file over its target, all or none. A slot's .xwm and .fuz were written one after the other: with
    the game holding one of them open, the slot played one line's sound with another's lip file. A target the
    game holds fails the lot (OSError), and the slot keeps the pair it had."""
    for new, _ in pairs:
        if not new.is_file():
            raise FileNotFoundError(f"{new.name} was not made")
    moved: list[tuple[pathlib.Path, pathlib.Path, pathlib.Path]] = []
    try:
        for new, target in pairs:
            old = _beside(target, ".old")
            if target.exists():
                os.replace(target, old)
            moved.append((new, target, old))
        for new, target, _ in moved:
            os.replace(new, target)
    except OSError:
        # the pair it had, back as it was
        for _, target, old in moved:
            if old.exists():
                os.replace(old, target)
        raise
    for _, _, old in moved:
        old.unlink(missing_ok=True)


def copy_pair(sources: tuple[pathlib.Path, ...], targets: tuple[pathlib.Path, ...]) -> None:
    """A slot's two files from another pair, swapped in together (swap_in)."""
    fresh = [_beside(t, ".new") for t in targets]
    try:
        for target in {t.parent for t in targets}:
            target.mkdir(parents=True, exist_ok=True)
        for src, tmp in zip(sources, fresh):
            shutil.copy2(src, tmp)
        swap_in(list(zip(fresh, targets)))
    finally:
        for tmp in fresh:
            tmp.unlink(missing_ok=True)


def restore_filler(station: Station, stem: str) -> None:
    """A slot's shipped line back in place, both files together. A file the game has open leaves the slot as it
    is; the next run tries again."""
    targets = station.files(stem)
    shipped = tuple(station.filler_folder / t.name for t in targets)
    if not all(f.is_file() for f in shipped):
        return
    try:
        copy_pair(shipped, targets)
    except OSError as e:
        logger.warning(f"Radio news: {stem} not put back ({e})")


def clear(stations: list[Station]) -> None:
    """Every news slot of every installed copy back to its filler."""
    for station in stations:
        for stem in station.slots:
            restore_filler(station, stem)


def keep_up(run_for: Callable[[Callable[[], str | None]], int], world_of: Callable[[], str | None],
            stations: list[Station], stop: threading.Event | None = None, wait: float = WAIT_WHILE_TALKING) -> None:
    """A news run for each playthrough the game says is loaded, for as long as the server runs: a save of
    another playthrough loaded mid-session gets its own news, the last one's taken off the air first.
    Until a playthrough is known the slots hold their fillers - not last session's news."""
    stop = stop or threading.Event()
    clear(stations)
    aired_for = None
    while not stop.is_set():
        world = world_of()
        if world and world != aired_for:
            aired_for = world
            try:
                run_for(lambda w=world: w)
            except Exception as e:
                logger.warning(f"Radio news: no news for this playthrough ({e})")
        stop.wait(wait)


def mirror(source: Station, copies: list[Station]) -> None:
    """The other installed copies get the same slot files (same slot names only)."""
    for other in copies:
        if other.voice_folder == source.voice_folder:
            continue                                    # under Mod Organizer every copy plays the one overwrite folder
        for stem in set(source.slots) & set(other.slots):
            try:
                copy_pair(source.files(stem), other.files(stem))
            except OSError as e:
                logger.warning(f"Radio news: {stem} not copied to {other.folder} ({e})")


class _Prompt:
    """Plain role/content messages, in the shape Mantella's LLM client sends (anything with get_openai_messages)."""

    def __init__(self, messages: list[dict]):
        self._messages = messages

    def get_openai_messages(self) -> list[dict]:
        return list(self._messages)


def mantella_complete(client) -> Callable[[list[dict]], str]:
    """The writer's model call with Mantella's own LLM client settings: whatever provider and model this install
    uses. Its own connection, without the client's background lock - that lock orders the conversation's own
    background work (goodbye lines, recall, summaries), which the radio must never hold up - and without any
    temporary per-call settings another caller may have set."""
    def complete(msgs: list[dict]) -> str:
        if not hasattr(client, "generate_sync_client"):
            return client.request_call(_Prompt(msgs), timeout=WRITE_TIMEOUT) or ""
        model = client.model_name
        params = dict(getattr(client, "_request_params", None) or {})
        params.pop("stream", None)
        limit = "max_completion_tokens" if "max_completion_tokens" in params else "max_tokens"
        params[limit] = max(int(params.get(limit) or 0), WRITE_MAX_TOKENS)
        rules = getattr(client, "_provider_rules", None)
        if callable(rules):
            params = rules(params, model)
        sync = client.generate_sync_client(timeout=WRITE_TIMEOUT)
        try:
            r = sync.chat.completions.create(model=model, messages=msgs, **params)
        except Exception as e:
            logger.warning(f"Radio news: the model did not answer ({type(e).__name__})")
            return ""
        finally:
            sync.close()
        return (r.choices[0].message.content or "") if r and r.choices else ""
    return complete


def mantella_voice(tts, tools: pathlib.Path | None) -> Callable[[str, pathlib.Path, pathlib.Path], None]:
    """Rex's voice through Mantella's own TTS engine - the voice a conversation with him has on this install - into a
    slot's .fuz and .xwm. Levelled to the station's loudness when the mod's tools are there; otherwise the engine's
    own file, as made."""
    from src.game_voice_references import fuz_audio
    from src.radio_news import voice as rex_voice
    from src.tts.synthesization_options import SynthesizationOptions

    def speak(text: str, xwm: pathlib.Path, fuz: pathlib.Path) -> None:
        # as a reply's first line: with lazy lip generation the engine makes no lip of its own (encode does)
        wav = pathlib.Path(tts.synthesize(REX_VOICE_MODEL, text, REX_IN_GAME_VOICE, REX_IN_GAME_VOICE, "en",
                                          SynthesizationOptions(False, True)))
        if tools and (tools / "xWMAEncode.exe").is_file():
            import tempfile
            with tempfile.TemporaryDirectory() as tmp:
                pcm = rex_voice.to_pcm(wav.read_bytes(), pathlib.Path(tmp) / "line.wav")
                rex_voice.encode(pcm, text, tools, xwm, fuz)
            return
        made = wav.with_suffix(".fuz")
        if not made.is_file():
            raise RuntimeError("the TTS engine made no .fuz")
        blob = made.read_bytes()
        xwm.write_bytes(fuz_audio(blob))
        fuz.write_bytes(blob)
    return speak


def run(stations: list[Station], conversations_dir: pathlib.Path, radio_db: pathlib.Path,
        complete: Callable[[list[dict]], str], voice: Callable[[str, pathlib.Path, pathlib.Path], None],
        busy: Callable[[], bool], adverts: Callable[[int], list], stop: threading.Event | None = None,
        world_of: Callable[[], str | None] | None = None) -> int:
    """One news run: the items of the loaded playthrough's window, on air in every installed copy of the station.
    world_of names the playthrough the game has said is loaded (None until it has): the news waits for it, so
    one playthrough's news never airs in another. Returns how many items aired."""
    primary, copies = stations[0], stations[1:]
    stop = stop or threading.Event()
    world = None
    # the last run's news off the air first: the slots are loose files that outlive the session, and they
    # used to be replaced only at the end of a run - minutes of another playthrough's news after a load
    clear(stations)
    try:
        deadline = time.monotonic() + GIVE_UP_AFTER
        world = wait_for_world(world_of, stop, WAIT_WHILE_TALKING, deadline) if world_of else None
        items: list[tuple[str, list[NewsFact]]] = []
        if world and not wait_quiet(busy, stop, WAIT_WHILE_TALKING, deadline, QUIET_SECONDS):
            world = None                                # no quiet spell: fillers, and the news waits
        if world:
            log = StationLog(radio_db, world)
            news, history, ads, _ = gather(conversations_dir, radio_db, world, adverts)
            news, history, ads = log.only_fresh(news), log.only_fresh(history), log.only_fresh(ads)
            items = write_items(news, history, ads, len(primary.slots), complete, log.said)
    except Exception as e:
        logger.warning(f"Radio news: no news this time ({e})")
        world, items = None, []
    # the station reads its news slots in order, every other time Rex speaks: with fewer items than slots the items
    # go round again (1 2 3 1 2 3 ...), as a station repeats its bulletin - a filler only when there is no news
    texts = [text for text, _ in items]
    per_slot = [texts[i % len(texts)] for i in range(len(primary.slots))] if texts else []
    aired = air(primary, per_slot, voice, busy, stop, quiet=QUIET_SECONDS)
    mirror(primary, copies)
    if world and aired:
        # only the words are kept, as next start's "do not repeat" reference: a slot may never be heard, so no fact
        # is marked aired - the news window moving on as the game is played retires old stories
        said = sorted({i % len(texts) for i in aired})
        log.record([Segment("news", texts[i]) for i in said], [], log.songs)
    logger.log(23, f"Radio news: {len(aired)} item(s) on WRVR, of {len(items)} written")
    return len(aired)


# Once per server process. The server rebuilds its game manager (and voice engine) when settings change; the news
# run started by the first one carries on, and "is a conversation running" and "which playthrough is loaded"
# always ask the newest one.
_START_LOCK = threading.Lock()
_started = threading.Event()
_busy_source: list[Callable[[], bool]] = [lambda: False]
_world_source: list[Callable[[], str | None]] = [lambda: None]


def set_busy(source: Callable[[], bool]) -> None:
    _busy_source[0] = source


def busy_now() -> bool:
    try:
        return bool(_busy_source[0]())
    except Exception:
        return False


def set_world_source(source: Callable[[], str | None]) -> None:
    _world_source[0] = source


def world_now() -> str | None:
    try:
        return _world_source[0]() or None
    except Exception:
        return None


def start_once(target: Callable[[], None]) -> bool:
    """Starts the run in the background unless this process already did. True when it started now."""
    with _START_LOCK:
        if _started.is_set():
            return False
        _started.set()
    threading.Thread(target=target, daemon=True, name="radio-news").start()
    return True
