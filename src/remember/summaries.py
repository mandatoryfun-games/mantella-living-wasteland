import re
import time
from threading import Thread
from src.config.config_loader import ConfigLoader
from src.games.gameable import Gameable
from src.llm.llm_client import LLMClient
from src.llm.message_thread import message_thread
from src.llm.messages import UserMessage
from src.characters_manager import Characters
from src.remember.remembering import Remembering
from src.remember.arc import ArcConsolidator
from src.remember.diary import DiaryConsolidator
from src.remember.relevance import score_memories
from src.remember.rumors import RumorGenerator
from src import utils

logger = utils.get_logger()


def without_outfit_tokens(transcript: str) -> str:
    """The [wear: X] / [remove: X] tokens are rendered back into the
    assistant history for the dialogue model's sake (messages.py). The
    memory prompt reads text in brackets as in-game events, so to the
    summariser they would be seven wardrobe events per line; a change of
    clothes is not a memory."""
    from src.llm.output.sentence_accumulator import sentence_accumulator
    text = sentence_accumulator.TOKEN_IN_LIST.sub(" ", transcript)
    return re.sub(r"[ 	]{2,}", " ", text)


import threading as _threading
_consolidating: set = set()
_consolidating_lock = _threading.Lock()


def _is_switchboard(character) -> bool:
    """The radio switchboard is a machine, not a person: it must never be
    given memories. Before this guard it accumulated its own summaries and
    "remembered" patching the player through to the Prydwen - a fiction it
    had invented in the first place.

    Matched on the display name ONLY. A contact reached by radio keeps the
    relay's game_name so Papyrus can still address it, so testing that
    instead denied memories to every real person called on the handset -
    the opposite of the intent, which is that call memories join the same
    stream as face-to-face ones.
    """
    from src.radio_operator import OPERATOR_NAME
    return utils.remove_trailing_number(
        getattr(character, "name", "") or "") == OPERATOR_NAME


class Summaries(Remembering):
    """Stores and loads conversation summaries via SQLite."""
    def __init__(self, game: Gameable, config: ConfigLoader, client: LLMClient, language_name: str, summary_limit_pct: float = 0.3) -> None:
        super().__init__()
        self.loglevel = 28
        self.__config = config
        self.__game: Gameable = game
        self.__summary_limit_pct: float = summary_limit_pct
        self.__client: LLMClient = client
        self.__language_name: str = language_name
        self.__memory_prompt: str = config.memory_prompt
        self.__resummarize_prompt:str = config.resummarize_prompt
        self.__summary_model: str | None = config.summary_model
        # Summaries may go to their own endpoint - typically a local box, so
        # the most sensitive text this produces never leaves the network.
        # Unset is the default and means "use the dialogue client".
        from src.remember.summary_endpoint import (build_summary_client,
                                                   summary_client_for)
        wanted = bool((getattr(config, "summary_llm_api", "") or "").strip())
        dedicated = build_summary_client(config, getattr(config, "secret_key_file", ""))
        self.__summary_client = summary_client_for(client, dedicated,
                                                   was_configured=wanted)
        self.__db = getattr(game, 'conversation_db', None)
        # Diary entries, arcs and rumours are distilled from stored
        # conversation text and persist just like summaries do, so they go
        # to the same place - and are disabled with it. Keeping summaries
        # local while three other paths posted the same material to the
        # cloud would be no privacy guarantee at all.
        _memory_ready = bool(self.__db) and self.__summary_client is not None
        self.__diary = DiaryConsolidator(self.__db, self.__summary_client, config, language_name, game.game_name_in_filepath) if _memory_ready else None
        self.__arc = ArcConsolidator(self.__db, self.__summary_client, config, language_name, game.game_name_in_filepath) if _memory_ready else None
        self.__rumors = RumorGenerator(self.__db, self.__summary_client, config, language_name) if _memory_ready else None

    # Max memories per tier when relevance filtering is active.
    # Arcs are successive REWRITES of the same identity ("I was a reporter...
    # now I stand with him"), not chapters: five per companion put five
    # near-identical paragraphs in every prompt (tens of thousands of
    # characters in a group). The latest two carry the whole story.
    MAX_ARCS = 2
    MAX_DIARIES = 3
    MAX_SUMMARIES = 10
    MAX_RUMORS = 3
    RECENT_GUARANTEED = 2  # Most recent memories always included per tier

    def run_consolidation_async(self, npcs_in_conversation: Characters, world_id: str, current_game_days: float | None = None, location: str = ""):
        """Kick off memory consolidation (diary, arc, rumors) in a background thread.

        This avoids blocking conversation startup with slow LLM calls.
        If consolidation finishes before the first prompt generation, new
        diaries/arcs will be available. Otherwise the prompt uses whatever
        is already in the DB (stale by at most one conversation).
        """
        if not isinstance(current_game_days, (int, float)) or current_game_days <= 1:
            return
        if not self.__db:
            return
        Thread(target=self._run_consolidation, args=(npcs_in_conversation, world_id, current_game_days, location), daemon=True).start()

    @utils.time_it
    def _run_consolidation(self, npcs_in_conversation: Characters, world_id: str, current_game_days: float, location: str = ""):
        """Run diary → rumor → arc consolidation for all NPCs. Called from background thread."""
        player_character = npcs_in_conversation.get_player_character()
        player_name = player_character.name if player_character else "the player"

        for character in npcs_in_conversation.get_all_characters():
            if character.is_player_character or _is_switchboard(character):
                continue
            base_name = utils.remove_trailing_number(character.name)
            # one consolidation per companion at a time: a backlog is now
            # one LLM call per chunk, and a second conversation start meanwhile wrote diaries
            # for the same summaries
            key = (world_id, base_name, character.ref_id)
            with _consolidating_lock:
                if key in _consolidating:
                    logger.info(f"Memory consolidation for {base_name} already running - skipped")
                    continue
                _consolidating.add(key)
            try:
                self._consolidate_one(character, base_name, world_id, current_game_days, player_name, location)
            finally:
                with _consolidating_lock:
                    _consolidating.discard(key)
        if self.__summary_client is not None and self.__db:
            self._write_graph_facts(world_id, player_name)

    def _write_graph_facts(self, world_id: str, player_name: str):
        """The memory graph's facts from conversations that ended (src/remember/graph_writer.py):
        batched, so most runs send nothing. Needs the graph seeded and a "memory" entry in the
        model table."""
        try:
            from src.remember.graph import open_graph
            from src.remember.graph_writer import GraphWriter, graph_mode
            if graph_mode(self.__config) == "off":
                return                      # config.ini: memory_graph = Off
            g = open_graph(self.__db.db_path)
            if g is None or not g.seeded():
                return
            GraphWriter(self.__db, g, self.__summary_client, self.__config).maybe_extract(world_id, player_name)
        except Exception as e:
            logger.warning(f"Memory graph facts not written: {e}")

    def _consolidate_one(self, character, base_name: str, world_id: str, current_game_days: float,
                         player_name: str, location: str):
        try:
            diary_created = False
            if self.__diary:
                diary_created = self.__diary.maybe_consolidate(world_id, base_name, character.ref_id, current_game_days, player_name, location)

            if diary_created and self.__rumors:
                latest_diary = self.__db.get_all_diary_entries(world_id, base_name, character.ref_id)
                if latest_diary:
                    self.__rumors.maybe_generate(
                        world_id, base_name, character.ref_id,
                        latest_diary[-1]["content"], current_game_days,
                    )

            if self.__arc:
                self.__arc.maybe_consolidate(world_id, base_name, character.ref_id, current_game_days, player_name)
        except Exception as e:
            logger.warning(f"Background memory consolidation failed for {base_name}: {e}")

    @staticmethod
    def _without_covered_arcs(arcs: list[dict]) -> list[dict]:
        """Arcs whose day range a later arc covers are left out: an arc is now
        written from the previous one plus the diaries since, so that previous arc is inside
        it (otherwise two near-identical arcs go into every prompt). Arcs from older versions
        cover only their own days and all stay."""
        def rng(a):
            f, t = a.get("game_days_from"), a.get("game_days_to")
            return (f, t) if isinstance(f, (int, float)) and isinstance(t, (int, float)) else None
        out = []
        for i, a in enumerate(arcs):
            r = rng(a)
            covered = r is not None and any(
                (o := rng(b)) is not None and o[0] <= r[0] and o[1] >= r[1] and o != r
                for b in arcs[i + 1:])
            if not covered:
                out.append(a)
        return out

    @staticmethod
    def _is_future_memory(memory_game_days, current_game_days: float | None) -> bool:
        """True if a memory was recorded at a later in-game time than the present —
        i.e. it belongs to a rolled-back save the player has since abandoned.
        Small grace window avoids flapping on same-day timestamps."""
        return (current_game_days is not None and current_game_days > 1
                and memory_game_days is not None and memory_game_days > current_game_days + 0.25)

    @utils.time_it
    def get_prompt_text(self, npcs_in_conversation: Characters, world_id: str, current_game_days: float | None = None, context_hint: str = "") -> str:
        """Load character arcs + diary entries + recent summaries for all NPCs.

        Uses relevance scoring to select the most contextually appropriate memories
        when an NPC has more memories than the per-tier limits. Recent memories are
        always included regardless of relevance score.

        Returns combined text: arcs (broadest) → diaries (compressed) → summaries (detailed).
        """
        arc_paragraphs = []
        diary_paragraphs = []
        summary_paragraphs = []

        for character in npcs_in_conversation.get_all_characters():
            if not character.is_player_character:
                base_name = utils.remove_trailing_number(character.name)

                if self.__db:
                    # Load character arcs (oldest, broadest memories)
                    db_arcs = self.__db.get_all_character_arcs(world_id, base_name, character.ref_id)
                    db_arcs = [a for a in db_arcs if not self._is_future_memory(a.get("game_days_from"), current_game_days)]
                    db_arcs = self._without_covered_arcs(db_arcs)
                    db_arcs = score_memories(db_arcs, context_hint, max_results=self.MAX_ARCS, recent_guaranteed=self.RECENT_GUARANTEED)
                    for a in db_arcs:
                        content = a["content"].strip()
                        if content and content not in arc_paragraphs:
                            arc_paragraphs.append(content)

                    # Load diary entries (older, consolidated memories)
                    db_diary = self.__db.get_all_diary_entries(world_id, base_name, character.ref_id)
                    db_diary = [d for d in db_diary if not self._is_future_memory(d.get("game_days_from"), current_game_days)]
                    db_diary = score_memories(db_diary, context_hint, max_results=self.MAX_DIARIES, recent_guaranteed=self.RECENT_GUARANTEED)
                    for d in db_diary:
                        content = d["content"].strip()
                        if content and content not in diary_paragraphs:
                            diary_paragraphs.append(content)

                    # Load remaining summaries (recent, detailed memories)
                    all_summaries = self.__db.get_all_summaries(world_id, base_name, character.ref_id)
                    all_summaries = [s for s in all_summaries if not self._is_future_memory(s.get("game_days"), current_game_days)]
                    db_summaries = score_memories(all_summaries, context_hint, max_results=self.MAX_SUMMARIES, recent_guaranteed=self.RECENT_GUARANTEED)
                    if len(all_summaries) > len(db_summaries):
                        logger.info(f"Memory relevance filter for {base_name}: {len(db_summaries)}/{len(all_summaries)} summaries selected")
                    for s in db_summaries:
                        content = s["content"].strip()
                        if content:
                            for line in content.split("\n"):
                                line = line.strip()
                                if line and line not in summary_paragraphs:
                                    summary_paragraphs.append(line)

        # Load faction rumors for each NPC (what they've heard from faction peers)
        rumor_paragraphs = []
        rumor_faction = None
        if self.__db:
            for character in npcs_in_conversation.get_all_characters():
                if not character.is_player_character:
                    char_record = self.__db.get_character(world_id, character.ref_id)
                    if char_record and char_record.get("faction"):
                        rumor_faction = char_record["faction"]
                        db_rumors = self.__db.get_faction_rumors(
                            world_id, rumor_faction, exclude_ref_id=character.ref_id,
                        )
                        db_rumors = [r for r in db_rumors if not self._is_future_memory(r.get("game_days"), current_game_days)]
                        db_rumors = score_memories(db_rumors, context_hint, max_results=self.MAX_RUMORS, recent_guaranteed=1)
                        for r in db_rumors:
                            content = r["content"].strip()
                            if content and content not in rumor_paragraphs:
                                rumor_paragraphs.append(content)

        if not arc_paragraphs and not diary_paragraphs and not summary_paragraphs and not rumor_paragraphs:
            return ""

        parts = ["Below are your memories of PAST conversations. They may be outdated or contain your own mistaken impressions from the time. Your current location, time, and situation are stated above and always take precedence over anything here. Do not read these back verbatim — paraphrase naturally in your own voice if asked:"]
        if arc_paragraphs:
            parts.append("\n".join(arc_paragraphs))
        if diary_paragraphs:
            parts.append("\n".join(diary_paragraphs))
        if summary_paragraphs:
            parts.append("\n".join(summary_paragraphs))
        if rumor_paragraphs:
            faction_label = rumor_faction.title() if rumor_faction else "your group"
            parts.append(f"You've also heard the following from other {faction_label} members:")
            parts.append("\n".join(rumor_paragraphs))
        return "\n".join(parts)

    @utils.time_it
    def save_conversation_state(self, messages: message_thread, npcs_in_conversation: Characters, world_id: str, is_reload=False, pending_shares: list[tuple[str, str, str]] | None = None, end_timestamp: float | None = None, joined_at: dict[str, int] | None = None):
        # Get player name for use in summaries
        player_character = npcs_in_conversation.get_player_character()
        player_name = player_character.name if player_character else "the player"

        # Generate a separate summary for each NPC from their own perspective
        first_summary = ''
        for npc in npcs_in_conversation.get_all_characters():
            if not npc.is_player_character:
                if _is_switchboard(npc):
                    # A call that never connected: there is no person here
                    # to remember anything.
                    logger.log(23, "Skipping summary for the radio switchboard")
                    continue
                others = [c.name for c in npcs_in_conversation.get_all_characters()
                          if not c.is_player_character and c.name != npc.name]
                summary = self.__create_new_conversation_summary(messages, npc.name, end_timestamp, player_name,
                                                                 player_present=player_character is not None,
                                                                 others=others,
                                                                 start=int((joined_at or {}).get(npc.name, 0) or 0))
                if not first_summary and summary:
                    first_summary = summary
                if len(summary) > 0:
                    base_name = utils.remove_trailing_number(npc.name)
                    from_ts = self.__db.get_latest_summary_to_ts(world_id, base_name, npc.ref_id) or 0.0
                    to_ts = time.time()
                    self.__db.save_summary(world_id, base_name, npc.ref_id, summary, from_ts, to_ts, game_days=end_timestamp)
                    self.__check_db_summary_overflow(world_id, base_name, npc.ref_id, npc.name, player_name)

        # Handle pending shares (use first NPC's summary as the shared version)
        if pending_shares and len(first_summary) > 0:
            for sharer_name, recipient_name, recipient_ref_id in pending_shares:
                participant_names = []
                for npc in npcs_in_conversation.get_all_characters():
                    if npc.name == sharer_name:
                        continue
                    if npc.is_player_character:
                        participant_names.append(f"{npc.name} (the player)")
                    else:
                        participant_names.append(npc.name)

                participants_text = ", ".join(participant_names) if participant_names else "others"
                prefixed_summary = (
                    f"[SECONDHAND — {recipient_name} was NOT present for this. "
                    f"{sharer_name} told {recipient_name} about a conversation with {participants_text}.]\n"
                    f"{first_summary}"
                )

                base_recipient = utils.remove_trailing_number(recipient_name)
                from_ts = self.__db.get_latest_summary_to_ts(world_id, base_recipient, recipient_ref_id) or 0.0
                self.__db.save_summary(world_id, base_recipient, recipient_ref_id, prefixed_summary, from_ts, time.time(), game_days=end_timestamp)
                logger.info(f"Shared conversation summary with {recipient_name}")

    @utils.time_it
    def __create_new_conversation_summary(self, messages: message_thread, npc_name: str, end_timestamp: float | None = None,
                                          player_name: str = "the player", player_present: bool = True,
                                          others: list[str] | None = None, start: int = 0) -> str:
        prompt = self.__memory_prompt.format(
                    name=npc_name,
                    language=self.__language_name,
                    game=self.__game.game_name_in_filepath,
                    player_name=player_name,
                )
        if not player_present:
            # radiant chatter: the player was not there, yet the summaries said "I was at the
            # settlement with the player" and put the player into what the others discussed
            with_whom = ", ".join(others or []) or "someone else"
            prompt += (f"\n\nThis conversation was between {npc_name} and {with_whom} only. "
                       f"{player_name} was NOT there and did not take part - do not mention {player_name} or "
                       f"'the player' unless the others talked about them.")
        # a character who joined partway (by radio, say, hours into a conversation) remembers from their arrival; what was said before is not theirs
        talk = messages.get_talk_only()
        if start > 0:
            talk = talk[start:]
            prompt += (f"\n\n{npc_name} joined this conversation partway through: this transcript starts when "
                       f"they arrived. Nothing before it happened in {npc_name}'s presence - they know only what "
                       f"was said to them or in front of them, from the first line here on.")
        max_retries = 3
        for attempt in range(max_retries):
            try:
                if len(talk) >= 4:        # as before: the thread counted its system message too
                    transcript = without_outfit_tokens(
                        messages.transform_to_dict_representation(talk))
                    summary = self.summarize_conversation(transcript, prompt, npc_name, player_name)
                    # Prepend timestamp to summary if available
                    if summary and end_timestamp is not None and self.__config.memory_prompt_datetime_prefix:
                        timestamp_prefix = self.__format_timestamp(end_timestamp)
                        summary = f"{timestamp_prefix}\n{summary}"
                    return summary
                else:
                    logger.info(f"Conversation summary not saved. Not enough dialogue spoken.")
                break
            except Exception as e:
                logger.error(f'Failed to summarize conversation (attempt {attempt + 1}/{max_retries}): {e}')
                if attempt < max_retries - 1:
                    time.sleep(5)
        return ""

    def __check_db_summary_overflow(self, world_id: str, base_name: str, ref_id: str, npc_name: str, player_name: str = "the player"):
        """If total DB summaries exceed token limit, condense them."""
        if not self.__db:
            return
        all_summaries = self.__db.get_all_summaries(world_id, base_name, ref_id)
        if not all_summaries:
            return
        combined = "\n".join(s["content"] for s in all_summaries)
        summary_limit = round(self.__client.token_limit * self.__summary_limit_pct, 0)
        count_tokens = self.__client.get_count_tokens(combined)
        if count_tokens > summary_limit:
            logger.info(f'DB summary token limit reached ({count_tokens} / {summary_limit}). Condensing summaries for {base_name}...')
            prompt = self.__resummarize_prompt.format(
                name=npc_name,
                language=self.__language_name,
                game=self.__game.game_name_in_filepath,
                player_name=player_name,
            )
            condensed = self.summarize_conversation(combined, prompt, npc_name, player_name)
            if condensed:
                self.__db.replace_summaries(world_id, base_name, ref_id, condensed)

    def recover_orphaned_conversations(self, npcs_in_conversation: Characters, world_id: str,
                                       live_conversation_id: str | None = None):
        """Recover and summarize messages from crashed conversations (orphans).

        A group's lines are stored once, under its first NPC, with the speakers' names in the text.
        Recovered per NPC, the first NPC was summarised with everyone's words as their own, and the
        conversation was then marked done - nobody else in it got a summary. Now each conversation is
        read whole, every NPC in it is summarised from the same transcript, and only then is it marked."""
        if not self.__db:
            return

        player_character = npcs_in_conversation.get_player_character()
        player_name = player_character.name if player_character else "the player"

        orphan_ids: list[str] = []
        for character in npcs_in_conversation.get_all_characters():
            if character.is_player_character or _is_switchboard(character):
                continue
            base_name = utils.remove_trailing_number(character.name)
            for cid in self.__db.get_orphaned_conversation_ids(world_id, base_name, character.ref_id):
                # the conversation running now is not ended either: never recovered (and closed) under it
                if cid == live_conversation_id:
                    continue
                if cid not in orphan_ids:
                    orphan_ids.append(cid)
        if not orphan_ids:
            return

        from src.radio_operator import OPERATOR_NAME
        rows = self.__db.get_conversation_messages(orphan_ids, world_id)
        participants: list[tuple[str, str]] = []
        were_in: dict[tuple[str, str], set[str]] = {}       # who -> the conversations they were in
        for row in rows:
            who = (row["npc_name"], row["npc_ref_id"])
            # the switchboard, stored under its display name: never given memories (_is_switchboard)
            if utils.remove_trailing_number(row["npc_name"] or "") == OPERATOR_NAME:
                continue
            if who not in participants:
                participants.append(who)
            were_in.setdefault(who, set()).add(row["conversation_id"])
        names = {name for name, _ in participants}

        # one line per thing said: a player line was stored once per NPC present
        lines: list[tuple[float, str, str]] = []           # (when, conversation, line)
        last_user: tuple[str, str, float] | None = None
        for row in rows:
            content = (row["content"] or "").strip()
            if not content:
                continue
            if row["role"] == "user":
                key = (row["conversation_id"], content)
                if last_user and last_user[:2] == key and row["created_at"] - last_user[2] < 2.0:
                    continue
                last_user = (*key, row["created_at"])
                lines.append((row["created_at"], row["conversation_id"], f"{player_name}: {content}"))
            else:
                labelled = any(content.startswith(f"{n}:") for n in names)
                lines.append((row["created_at"], row["conversation_id"],
                              content if labelled else f"{row['npc_name']}: {content}"))

        # the day it happened, as near as is known: a summary without one survives loading any earlier save
        day = self.__db.day_of_conversations(orphan_ids, world_id)
        for name, ref_id in participants:
            since = self.__db.get_latest_summary_to_ts(world_id, name, ref_id) or 0.0
            # only the conversations they were in: two NPCs who each crashed alone, met later in one
            # conversation, were each given the other's crashed talk as their own memory
            theirs = [text for at, cid, text in lines if at > since and cid in were_in[(name, ref_id)]]
            if len(theirs) < 5:
                continue            # not enough said to remember
            prompt = self.__memory_prompt.format(
                name=name,
                language=self.__language_name,
                game=self.__game.game_name_in_filepath,
                player_name=player_name,
            )
            summary = self.summarize_conversation("\n".join(theirs), prompt, name, player_name)
            if summary:
                self.__db.save_summary(world_id, name, ref_id, summary, since, time.time(), game_days=day)
                logger.info(f"Recovered orphaned conversation for {name} ({len(theirs)} lines)")

        self.__db.mark_conversations_summarized(orphan_ids)

    @utils.time_it
    def __format_timestamp(self, game_days: float) -> str:
        """Formats a game timestamp into readable format: [Day X, Y in the evening]

        Args:
            game_days: Game time as days passed (eg 42.75 = Day 42, 6pm)

        Returns:
            str: Formatted timestamp like "[Day 42, 6 in the evening]"
        """
        days = int(game_days)
        hours = int((game_days - days) * 24)
        if hours == 0:
            in_game_time_twelve_hour = 12
        elif hours > 12:
            in_game_time_twelve_hour = hours - 12
        else:
            in_game_time_twelve_hour = hours

        return f"[Day {days}, {in_game_time_twelve_hour} {utils.get_time_group(hours)}]"

    @utils.time_it
    def summarize_conversation(self, text_to_summarize: str, prompt: str, npc_name: str, player_name: str = "the player") -> str:
        summary = ''
        if self.__summary_client is None:
            # A dedicated endpoint was configured and is not reachable.
            # Skipped on purpose rather than sent to the dialogue model.
            logger.warning("No summary endpoint available - skipping this "
                           "summary rather than sending it to the main model.")
            return ""
        if len(text_to_summarize) > 5:
            messages = message_thread(self.__config, prompt)
            messages.add_message(UserMessage(self.__config, text_to_summarize))
            from src import model_table as _model_table
            model, params = _model_table.for_task("summary", self.__summary_model, client=self.__summary_client)
            with self.__summary_client.override_params(**{"max_tokens": 1000, "stop": [], **params}):
                summary = self.__summary_client.request_call(
                    messages, model_override=model)
            if not summary:
                logger.error(f"Summarizing conversation failed.")
                return ""
            from src.remember.degenerate import looks_degenerate
            if looks_degenerate(summary):
                # A summary can come back as hundreds of backslashes of token
                # salad. Raised, not returned: the caller's retry loop asks again.
                raise ValueError(f"summary came back as token salad: {summary[:120]!r}")

            summary = summary.replace('The assistant', npc_name)
            summary = summary.replace('the assistant', npc_name)
            summary = summary.replace('an assistant', npc_name)
            summary = summary.replace('an AI assistant', npc_name)
            summary = summary.replace('The user', player_name)
            summary = summary.replace('the user', player_name)
            summary += '\n\n'

            logger.log(self.loglevel, f'Conversation summary: {summary.strip()}')
            logger.info(f"Conversation summary saved")
        else:
            logger.info(f"Conversation summary not saved. Not enough dialogue spoken.")

        return summary
