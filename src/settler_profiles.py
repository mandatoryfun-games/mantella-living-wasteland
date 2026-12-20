"""Richer settler profiles, written once per settler.

A registry settler's bio is three template lines - a trait, a daily activity, a backstory
("Brock Rusk is a human wastelander, hot-headed. He spends most days brewing moonshine on the
side. Brock Rusk fled from a settlement that was overrun by super mutants."). With nothing they
want, fear or think of each other, settlers chatting fell back on the purifier and the walls.

The first time an adult settler is in a conversation, a cheap model writes ~120 words on top of
that bio - wants, worries, a contradiction, a habit of speech, a small secret, what they think
of one or two neighbours - in the background; the template bio serves until it is ready. Stored
in the registry (`profile`) and never rewritten, so they stay the same people.

Never for children or faction NPCs (Gunners, Raiders): settlers only.
"""
from __future__ import annotations

import queue
import threading
import time

import src.utils as utils

logger = utils.get_logger()

MAX_PER_MINUTE = 6
MIN_WORDS, MAX_CHARS = 40, 1200

PROMPT = """You write short character notes for a settler in a Fallout 4 settlement, for an actor who \
will play them in conversation. Build on what is already known - never contradict it - and keep them \
an ordinary person of the Commonwealth: no famous deeds, no secret identities, no links to the main \
story. Children are rare in the Commonwealth and most settlements have none: leave children out \
unless the bio already has them.

Write about 110 words, third person, plain sentences, no headings, no lists. Use exactly these \
ingredients - do not swap them for others, and add no other traits, wants or worries:
- Traits: {traits}
- Wants: {want}
- Worries: {worry}
- Secret: {secret}
- Way of talking: {speech}
- Likes to talk about: {interest}
Also say what they think of one or two of the neighbours listed, by name - a small, everyday feeling \
that fits the traits above.

Name: {name} ({gender}, {race})
Already known: {bio}
Lives at: {settlement}. Job there: {job}.
Neighbours: {neighbours}"""


class ProfileWriter:
    """One background worker; requests are deduplicated and rate-limited."""

    def __init__(self) -> None:
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._pending: set[str] = set()
        self._lock = threading.Lock()
        self._registry = None
        self._db_path: str | None = None
        self._client = None
        self._config = None
        self._thread: threading.Thread | None = None
        self._recent: list[float] = []

    def configure(self, registry=None, client=None, config=None, db_path: str | None = None) -> None:
        if db_path:
            self._db_path = db_path
        if registry is not None:
            self._registry = registry
        if client is not None:
            self._client = client
        if config is not None:
            self._config = config

    def request(self, ref_id: str) -> None:
        """Ask for a profile; returns at once. No-op when one exists or is already queued."""
        if not ref_id or self._registry is None:
            return
        ident = self._registry.lookup(ref_id)
        # queued by the registry key: the texts of a settler belong to the world they were met in,
        # and the world may change before the profile is written
        key = self._registry.key(ref_id)
        if ident is None or self._has_profile(key) or not self._eligible(ident):
            return
        with self._lock:
            if key in self._pending:
                return
            self._pending.add(key)
            self._queue.put(key)
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="settler-profiles", daemon=True)
                self._thread.start()

    def _has_profile(self, ref_id: str) -> bool:
        from src import settler_texts
        return bool(settler_texts.get(self._db_path, ref_id)["profile"])

    @staticmethod
    def _eligible(ident) -> bool:
        from src.generic_npc_registry import is_child_race, faction_of
        if is_child_race(getattr(ident, "race", "")):
            return False
        return not faction_of(getattr(ident, "original_game_name", "") or "")

    IDLE_SECONDS = 60.0

    def _run(self) -> None:
        while True:
            try:
                ref_id = self._queue.get(timeout=self.IDLE_SECONDS)
            except queue.Empty:
                # hand over under the lock: a request put between the
                # timeout and the return saw the thread alive and its settler sat in the queue
                with self._lock:
                    if not self._queue.empty():
                        continue
                    self._thread = None
                return
            try:
                self._throttle()
                self._write_one(ref_id)
            except Exception as e:
                logger.warning(f"Settler profile for {ref_id} not written: {e}")
            finally:
                with self._lock:
                    self._pending.discard(ref_id)

    def _throttle(self) -> None:
        now = time.monotonic()
        self._recent = [t for t in self._recent if now - t < 60]
        if len(self._recent) >= MAX_PER_MINUTE:
            time.sleep(60 - (now - self._recent[0]))
        self._recent.append(time.monotonic())

    def _neighbours(self, ident) -> str:
        place = getattr(ident, "last_seen_settlement", "") or ""
        if not place:
            return "(not known yet)"
        others = [e for e in self._registry.all_entries()
                  if e.ref_id != ident.ref_id and e.last_seen_settlement == place and self._eligible(e)]
        others.sort(key=lambda e: -float(e.last_seen_game_days or 0))
        parts = []
        for e in others[:6]:
            first = (e.bio or "").split(". ")[0]
            parts.append(f"{e.assigned_name} ({first.replace(e.assigned_name + ' is ', '')})")
        return "; ".join(parts) or "(nobody else known yet)"

    def _write_one(self, ref_id: str) -> None:
        """ref_id is the registry key (src/generic_npc_registry.py key())."""
        ident = self._registry.lookup_key(ref_id)
        if (ident is None or self._has_profile(ref_id) or self._client is None or self._config is None
                or not self._db_path):
            return
        from src.llm.message_thread import message_thread
        from src.llm.messages import UserMessage
        from src import model_table
        from src.settler_ingredients import draw
        mix = draw(ref_id)
        prompt = PROMPT.format(
            traits=" and ".join(mix["traits"]), want=mix["want"], worry=mix["worry"], secret=mix["secret"],
            speech=mix["speech"], interest=mix["interest"],
            name=ident.assigned_name, gender="woman" if ident.gender == 1 else "man", race=(ident.race or "human").lower(),
            bio=__import__("src.settler_texts", fromlist=["x"]).get(self._db_path, ref_id)["bio"] or ident.bio,
            settlement=ident.last_seen_settlement or "a settlement in the Commonwealth",
            job=ident.last_seen_job or "odd jobs", neighbours=self._neighbours(ident))
        thread = message_thread(self._config, prompt)
        thread.add_message(UserMessage(self._config, f"Write the notes for {ident.assigned_name}."))
        model, params = model_table.for_task("summary", None, client=self._client)
        with self._client.override_params(max_tokens=400, stop=[]):
            with model_table.with_params(self._client, params, without=("max_tokens", "stop")):
                text = (self._client.request_call(thread, model_override=model) or "").strip()
        text = " ".join(text.replace("*", "").split())
        from src.remember.degenerate import looks_degenerate
        if len(text.split()) < MIN_WORDS or looks_degenerate(text):
            logger.warning(f"Settler profile for {ident.assigned_name} came back unusable - will try again next time")
            return
        if len(text) > MAX_CHARS:
            text = text[:MAX_CHARS].rsplit(". ", 1)[0] + "."
        from src import settler_texts
        settler_texts.set_profile(self._db_path, ref_id, text, by="model", only_if_empty=True)
        logger.info(f"Settler profile written for {ident.assigned_name}: {text[:100]}...")


_writer = ProfileWriter()


def writer() -> ProfileWriter:
    return _writer
