"""Name lookup: when the player names someone or something, each NPC in the conversation
gets back what THEY actually said and heard about it in past conversations.

Why: a companion who had been through a whole mission with someone could fail to recognise
that person's name when the player said it. The raw conversations were all still in the
database, but memory consolidation had squeezed hundreds of game days into one short diary
entry that never named them. The raw lines
are the ground truth; this hands the relevant few to the model for the turn they matter.

Plain SQL over the messages table (no embeddings, no new tables). One note per term per
conversation, so the same recollection is not repeated every turn.
"""
from __future__ import annotations

import re

import src.utils as utils

logger = utils.get_logger()

MAX_TERMS = 2               # names looked up per player line
MAX_LINES = 4               # past lines quoted per NPC and term
MAX_LINE_CHARS = 180
MAX_NOTE_CHARS = 900

# capitalised words that are not names (sentence starts, pronouns, chatter)
_COMMON = frozenset("""
i i'm i'll i've i'd im ill ive id a an the and or but so if then yes no yeah yep nope ok okay oh hey hi hello
what who whom whose which when where why how is are was were be been do does did have has had will would
can could should shall may might must let lets let's we you he she they it this that these those there here
my your his her their our its me him them us mine yours not now just well right sure thanks thank please
good great nice fine come go going get got look see tell said say know think want need like maybe really
about after before again all also any back because being both each even every first from for into just
last many more most much never next only other over same since some still such than through under very way
what's that's there's here's it's don't can't won't didn't isn't aren't wasn't weren't doesn't haven't
morning evening night today tomorrow yesterday sir mister miss
""".split())
_TOKEN = re.compile(r"[A-Za-z][A-Za-z'\-]+|[^A-Za-z\s]+")
_BREAK = set(",.;:!?\"()[]{}/…–—")
_SENTENCE_END = set(".!?…")


def candidate_terms(text: str, exclude: set[str], known_names: set[str] | None = None) -> list[str]:
    """Names in the player's line: runs of capitalised words ("John Smith", "Smith House"),
    plus lower-case words that are known character names (speech-to-text does not always
    capitalise). exclude: lower-case names of the people present and the player.

    Punctuation ends a run ("Jane, John" is two names, not "Jane John"). The first word of a
    sentence is capitalised anyway, so alone it is not a name ("Remember what we did?") unless
    it is a known name or the next word continues the run ("John Smith").

    A spoken command for the game names nobody: speech-to-text capitalises it ("Wait Here"), it
    was looked up as a name, and unrelated old lines with the word came back as memories."""
    from src import addons
    if len((text or "").split()) <= 5 and addons.is_game_command(text):
        return []          # a short line: a sentence that happens to hold the words is still read
    known = {n.lower() for n in (known_names or set())}
    known_parts = {p for n in known for p in n.split() if len(p) >= 3}
    terms: list[str] = []
    run: list[str] = []
    run_starts_sentence = False
    sentence_start = True

    def flush():
        nonlocal run_starts_sentence
        if run:
            phrase = " ".join(run)
            lone_start = run_starts_sentence and len(run) == 1 and phrase.lower() not in known_parts \
                and phrase.lower() not in known
            if phrase.lower() not in exclude and not lone_start:
                terms.append(phrase)
            run.clear()
        run_starts_sentence = False

    for tok in _TOKEN.findall(text or ""):
        if not tok[0].isalpha():
            if any(ch in _BREAK for ch in tok):
                flush()
            if any(ch in _SENTENCE_END for ch in tok):
                sentence_start = True
            continue
        w = tok.strip("'")
        lw = w.lower()
        starts = sentence_start
        sentence_start = False
        capital = w[:1].isupper() and lw not in _COMMON and len(lw) >= 3
        if capital and lw not in exclude:
            if not run:
                run_starts_sentence = starts
            run.append(w)
            continue
        flush()
        if lw in known and lw not in exclude and len(lw) >= 3:
            terms.append(w)
    flush()
    out: list[str] = []
    for t in terms:
        if t.lower() not in {o.lower() for o in out}:
            out.append(t)
    return out


def _trim(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_LINE_CHARS else text[:MAX_LINE_CHARS - 1].rsplit(" ", 1)[0] + "…"


_SPEAKER = re.compile(r"(?:^|(?<=\s))((?:[A-Z][\w.'-]*)(?: [A-Z][\w.'-]*){0,2}):\s")


def own_lines(content: str, npc_name: str) -> str:
    """This NPC's part of a reply. A group reply holds every speaker's line, each after
    "Name: " - quoting all of it under one name put the others' words in their mouth.
    A reply without speaker names is theirs whole."""
    parts = _SPEAKER.split(content)
    if len(parts) < 3 or parts[0].strip():
        return content          # not a group reply (those start with a speaker's name)
    mine = [parts[i + 1].strip() for i in range(1, len(parts) - 1, 2) if parts[i] == npc_name]
    return " ".join(m for m in mine if m)


def lookup(db, world_id: str, npc_name: str, term, exclude_conversation: str | None = None,
           limit: int = MAX_LINES) -> list[dict]:
    """Past lines in this NPC's own conversations that mention term (or any of a list of
    names - all of one person's, from the memory graph): the earliest and the latest, each with
    who said it (role) and the game day of that conversation."""
    conn = db.conn
    names = [t for t in ([term] if isinstance(term, str) else list(term)) if t and t.strip()]
    if not names:
        return []
    like_sql = " OR ".join("m.content LIKE ?" for _ in names)
    # a group reply is saved once, under the first NPC, with "Name:" in
    # front of each speaker's line - the others' own lines are found by that prefix
    sql = ("SELECT m.role, m.content, m.created_at, c.game_days FROM messages m "
           "LEFT JOIN conversations c ON c.id = m.conversation_id "
           "WHERE m.world_id = ? AND (m.npc_name = ? OR (m.role = 'assistant' AND m.content LIKE ?)) "
           f"AND ({like_sql}) "
           "AND COALESCE(m.is_system_generated, 0) = 0 AND m.content NOT LIKE '[SYSTEM%' "
           "AND (? IS NULL OR m.conversation_id != ?) "
           "ORDER BY m.created_at")
    rows = conn.execute(sql, (world_id, npc_name, f"%{npc_name}:%", *[f"%{t}%" for t in names],
                              exclude_conversation, exclude_conversation)).fetchall()
    # a word that starts with the term, not one that merely contains it ("Ray" is not in "gray";
    # "Smith" still finds "Smiths")
    # the word itself or its plural / possessive only: a short name like "Eve" found "everyone"
    # and "everything" hundreds of times, and the model took it for someone the NPC knew
    starts = re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(t) for t in names) + r")(?:'s|s|es)?(?![A-Za-z])",
                        re.IGNORECASE)
    kept = []
    for role, content, created_at, game_days in rows:
        text = own_lines(str(content), npc_name) if role == "assistant" else str(content)
        if text and starts.search(text):
            kept.append((role, text, created_at, game_days))
    rows = kept
    if not rows:
        return []
    # the first mentions say who/what it is; the last say where things stand
    picked = rows if len(rows) <= limit else rows[:limit // 2] + rows[-(limit - limit // 2):]
    seen, out = set(), []
    for role, content, created_at, game_days in picked:
        text = _trim(content)
        if text.lower() in seen:
            continue
        seen.add(text.lower())
        out.append({"role": role, "text": text, "game_days": game_days, "count": len(rows)})
    return out


def _linked(graph, term: str) -> tuple[str, list[str], str]:
    """(label, names to search, key) for a term. With the memory graph and exactly one entity
    for the term: its name, the term plus every name only it goes by ("John" also finds
    "John Smith"), and a short who-is-it from game data. Otherwise the term alone."""
    if graph is None:
        return term, [term], term.lower()
    try:
        ents = graph.entities_for(term)
    except Exception as e:
        logger.debug(f"memory graph lookup skipped: {e}")
        return term, [term], term.lower()
    if len(ents) != 1:
        return term, [term], term.lower()
    e = ents[0]
    names = [term] + [n for n in graph.names_of(e["id"]) if len(n) >= 3]
    seen, uniq = set(), []
    for n in names:
        if n.lower() not in seen:
            seen.add(n.lower())
            uniq.append(n)
    who = e["kind"] if e["kind"] != "person" else ""
    desc = (e.get("description") or "").split(";")[0].strip()
    hint = ", ".join(x for x in (who, desc[:60]) if x)
    label = e["name"] + (f" ({hint})" if hint else "")
    return label, uniq, f"entity:{e['id']}"


def _sounds_like(term: str, known_names: set[str] | None, exclude: set[str]) -> str:
    """The one known character whose name has a word that sounds like term - "Ann" heard for Anne Hargraves.
    Speech-to-text spells a name the way it sounds; the lookup matched letters only, so the NPC was told
    nothing about someone they knew. "" when no known name, or more than one, sounds like it."""
    from src.sound_key import sound_key
    if not term or " " in term.strip() or len(term) < 3:
        return ""
    key = sound_key(term)
    found = set()
    for name in known_names or ():
        if name.lower() in exclude:
            continue
        for part in name.split():
            if len(part) >= 3 and part.lower() != term.lower() and sound_key(part) == key:
                found.add(name)
    return next(iter(found)) if len(found) == 1 else ""


def recollection_note(db, world_id: str, npc_names: list[str], player_name: str, player_text: str,
                      exclude_conversation: str | None = None, already: set | None = None,
                      known_names: set[str] | None = None, graph=None) -> str:
    """The in-game event text for this turn, "" when nothing is found or all was said before.
    already: (npc, term) pairs noted earlier in this conversation; updated in place."""
    if not db or not player_text or not npc_names:
        return ""
    exclude = {n.lower() for n in npc_names} | {(player_name or "").lower()}
    for n in npc_names:                                     # "Jane Doe" also excludes "Jane" alone
        exclude |= {p.lower() for p in n.split()}
    terms = candidate_terms(player_text, exclude, known_names)[:MAX_TERMS]
    if not terms:
        return ""
    already = already if already is not None else set()
    parts: list[str] = []
    linked = {term: _linked(graph, term) for term in terms}
    for npc in npc_names:
        for term in terms:
            label, search, ident = linked[term]
            key = (npc.lower(), ident)
            if key in already:
                continue
            lines = lookup(db, world_id, npc, search, exclude_conversation)
            if not lines and " " in term and len(search) == 1:
                last = term.split()[-1]
                lines = lookup(db, world_id, npc, last, exclude_conversation)
            if not lines:
                meant = _sounds_like(term, known_names, exclude)
                if meant:
                    label, search, _ = _linked(graph, meant)
                    lines = lookup(db, world_id, npc, search, exclude_conversation)
                    if lines:
                        logger.log(23, f"Recollection: '{term}' taken as {meant}, who sounds the same")
            if not lines:
                already.add(key)
                continue
            said = []
            for ln in lines:
                who = player_name if ln["role"] == "user" else npc
                day = f"day {int(ln['game_days'])}: " if isinstance(ln.get("game_days"), (int, float)) and ln["game_days"] > 1 else ""
                said.append(f'{day}{who}: "{ln["text"]}"')
            part = (f"{npc}'s own past conversations mention {label} {lines[0]['count']} time(s) - "
                    f"real memories, use them: " + " | ".join(said))
            # only what fits is marked as given: an NPC's part cut off by another's was marked
            # too and never offered again that conversation
            if parts and len(" ".join(parts + [part])) > MAX_NOTE_CHARS:
                continue
            parts.append(part)
            already.add(key)
    note = " ".join(parts)
    if len(note) > MAX_NOTE_CHARS:
        note = note[:MAX_NOTE_CHARS - 1].rsplit(" ", 1)[0] + "…"
    if note:
        logger.log(23, f"Recollection for {', '.join(npc_names)} on {terms}: {len(note)} chars")
    return note
