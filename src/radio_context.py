"""Workshop-built radios near an NPC.

Papyrus scans for radio receivers around the NPC and reports the nearest one
that is switched on. Both the on/off state and the station come from the base
object: Fallout 4 swaps a radio between paired ON/OFF activators when it is
toggled, so there is nothing else to ask.

Wire format (empty when nothing audible):

    station:<id>[|song:<int>]

The song is the station quest's CurrentSong property - an index, not a title.
Turning one into the other needs a per-station table built from the ESM, so an
index with no mapping is simply dropped rather than shown as a number.
"""
from __future__ import annotations

import re

# Station id -> (display name, short description of what it plays)
STATIONS: dict[str, tuple[str, str]] = {
    "diamondcity": ("Diamond City Radio", "Travis Miles introducing pre-war swing and jazz"),
    "freedom": ("Radio Freedom", "Minutemen dispatches and reports from the Castle"),
    "institute": ("Institute Radio", "uninterrupted classical music, no announcer"),
    "classical": ("Classical Radio", "uninterrupted classical music, no announcer"),
    # The Atomic Radio mod: no music of its own, it plays the Diamond City
    # songbook between its own hosts and spots. The track is not readable
    # (a random-file sound descriptor), so it never carries a song index.
    "atomicradio": ("Atomic Radio", "the Diamond City songbook with its own hosts, Alice and Joshua, plus their own adverts and public service spots"),
    # The Backlot Radio mod: its own 55 songs and its own hostess. Its station
    # quest keeps a CurrentSong like Diamond City's, so the track is known.
    "backlot": ("Backlot Radio", "old Hollywood big band numbers, ballads and film tunes, hosted by Ms. Marquee with studio gossip, adverts and announcements"),
    # WRVR (WRVR.esp, built by this project): Rex Goodman's own station, back on the air after his rescue.
    # Its station quest keeps a CurrentSong like Backlot's, so the record that is on is known.
    "wrvr": ("WRVR", "Rex Goodman, the Shakespearean actor rescued from Trinity Tower, introducing records from the Diamond City, classical and Backlot catalogues in his theatrical way, with station identifications and the news between them"),
}

# Old World Radio's 36 stations, keyed by OWR's own abbreviation lowercased.
# The blurb is deliberately empty: OWR ships no description of any station, its
# terminals hold only volume settings, and every audio file is named by number,
# so anything said about what a station plays would be invented. _describe_radio
# names the station and says outright that the content is unknown - the same
# choice the unmapped-song branch makes, and for the same reason.
from src.owr_stations import STATIONS as _OWR_STATIONS

for _s in _OWR_STATIONS:
    STATIONS.setdefault(_s.code.lower(), (_s.name, ""))

# Station id -> {CurrentSong index: title}, generated from the ESM. A station
# with no table, or an index with no entry, simply gets named without a track -
# a bare index must never reach the LLM.
from src.radio_songs import BACKLOT_SONGS, DIAMOND_CITY_SONGS, WRVR_SONGS

SONG_TITLES: dict[str, dict[int, str]] = {
    "diamondcity": dict(DIAMOND_CITY_SONGS),
    "backlot": dict(BACKLOT_SONGS),
    "wrvr": dict(WRVR_SONGS),
}

# The Institute's station dies with the Institute and never returns. A receiver
# left switched on afterwards is broadcasting silence.
_DIES_WITH_INSTITUTE = {"institute", "classical"}


def _parse(raw: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in raw.split("|"):
        if ":" in part:
            k, _, v = part.partition(":")
            out[k.strip()] = v.strip()
    return out


# The RADIO section is rebuilt into EVERY prompt while a radio is in range, so
# without this the model treats it as a fresh prompt to comment on and brings up
# the station, and whether it is on, over and over. Same restriction the vision
# action needed, for the same reason.
_DONT_RAISE = (" Do not bring the radio up yourself - it is background you have "
               "heard all day. Mention it only if the player asks about it, or if "
               "the track playing happens to be your favourite song, which you may "
               "say a word about.")


# Game units (78.74/metre). How close a radio must be for an NPC to know it
# is playing at all: beyond this there is no section and no event.
#
# Twenty metres (the whole Papyrus sweep) put a set in the prompt across a
# whole settlement, and every walk over the sweep edge read as someone at
# the dial. Two metres was too tight - a radio in the settlement went
# unmentioned for a whole session - so FIVE, which is a room rather than
# arm's reach.
#
# The gap between this and the 20 m sweep is deliberate: it is what lets
# RadioSwitchWatch tell "walked away from the set" (still seen, now distant)
# from "somebody switched it off" (seen, gone silent). Widening this narrows
# that band, so it must stay well inside the sweep.
AUDIBLE_RADIO_DISTANCE = 393.7      # 5 m

# The radio switching on or off is an event worth at most one remark, and
# not another for five minutes whatever the dial does.
RADIO_EVENT_COOLDOWN_SECONDS = 300


class RadioSwitchWatch:
    """Turns successive nearby-radio readings into "switched on/off" events -
    only for a set beside the player, and never for walking about.

    Raw readings produced dozens of such events an hour, all from the player
    crossing the 20 m sweep radius ("station:...|dist:900-1500" <-> ""), and
    NPCs remarked on someone flicking the radio on and off.

      * beside = within AUDIBLE_RADIO_DISTANCE; a reading with no distance
        (older Papyrus builds) counts as beside;
      * off: a set that was beside the player is gone outright ("");
      * on: a set appears beside the player from nothing, or the station
        changes beside them; walking up to one, or away, is not news;
      * one event per RADIO_EVENT_COOLDOWN_SECONDS; a dropped event does
        not restart the clock.
    """

    def __init__(self, cooldown: float = RADIO_EVENT_COOLDOWN_SECONDS):
        self._cooldown = cooldown
        self._last_event_at: float | None = None
        self._baseline_pending = False

    def reset(self) -> None:
        """Treat the next reading as a fresh baseline.

        Aboard the aircraft the stored reading is blanked; without this the
        first ground poll beside a playing set read "" -> station and
        announced a set nobody had touched.
        """
        self._baseline_pending = True

    @staticmethod
    def _reading(raw) -> tuple[str, bool, bool, bool]:
        """(station, beside, silent set beside, from the newer script).

        Three shapes arrive: "station:...|dist:N" (playing), "off:N" (the
        nearest receiver within the sweep is switched OFF, N units away),
        and "none" (no receiver at all within 20 m). Older scripts
        sent "" for both of the last two, which is why walking away
        from a set read as switching it off; "" is kept meaning "old
        script" so that build still gets its events.
        """
        text = (raw or "").strip().lower()
        if not text:
            return "", False, False, False
        if text == "none":
            return "", False, False, True
        fields = _parse(text)
        if "off" in fields and not fields.get("station"):
            try:
                silent_beside = float(fields["off"]) <= AUDIBLE_RADIO_DISTANCE
            except ValueError:
                silent_beside = False
            return "", False, silent_beside, True
        station = fields.get("station", "").strip()
        if not station:
            return "", False, False, False
        dist = fields.get("dist")
        try:
            beside = dist is None or dist == "" or float(dist) <= AUDIBLE_RADIO_DISTANCE
        except ValueError:
            beside = True
        return station, beside, False, dist is not None

    def observe(self, old_raw, new_raw, now: float) -> str | None:
        if self._baseline_pending:
            self._baseline_pending = False
            return None
        if old_raw is None:
            # First reading of the conversation: a baseline, not a change. A
            # set already playing when the talk starts was not switched on.
            return None
        was, was_beside, _, _ = self._reading(old_raw)
        is_, is_beside, silent_beside, newer_script = self._reading(new_raw)
        event = None
        # Off: the set that was beside the player is now reported silent
        # beside them. The newer script says so outright ("off:N"); with
        # the old one, vanishing outright is the only signal there is - and
        # with the new one a bare "none" means the player walked off.
        if was and was_beside and not is_ and (silent_beside or not newer_script):
            event = ('The radio nearby has been switched off. The music has stopped '
                     'and the room is quiet.')
        elif is_ and is_beside and (not was or (was_beside and was != is_)):
            label = STATIONS.get(is_, (is_, ''))[0]
            event = f'The radio nearby has been switched on - it is playing {label}.'
        if event is None:
            return None
        if self._last_event_at is not None and now - self._last_event_at < self._cooldown:
            return None
        self._last_event_at = now
        return event

def prompt_reading(raw) -> str:
    """The part of a reading the PROMPT depends on: station and track, and
    only when the set is within earshot. Everything else - the distance
    ticking with every step, a silent or absent receiver - renders as
    nothing, and nothing does not change.

    Rebuilding the prompt on the raw string made most context-only
    regenerations follow a distance change and nothing else. The two-metre limit had fixed the section, not the trigger.
    """
    station, beside, _, _ = RadioSwitchWatch._reading(raw)
    if not station or not beside:
        return ""
    fields = _parse((raw or "").lower())
    song = fields.get("song", "")
    return f"station:{station}|song:{song}" if song else f"station:{station}"


# Within arm's reach - close enough that ignoring the thing playing beside
# you would be the strange behaviour, so here the NPC may actually remark
# on it.
ADJACENT_RADIO_DISTANCE = 79.0

_OVER_THE_LINE = (" You can hear it through the player's radio - it is playing "
                  "at THEIR end, not yours, so treat it as noise on the line "
                  "rather than something around you.")

# Where the set is, by band: "right beside you" was being said of a radio
# nearly 5 m off, and the NPC told the player to hush so they could hear the
# tune. Whatever the distance, the player's words come first.
_BESIDE_YOU = " It is playing right beside you, close enough to reach."
_IN_THE_ROOM = " It is playing in the room, a few steps from you."
_MAY_REMARK = (" You may remark on the station or the track in passing if it "
               "suits the moment, but only after you have answered what the "
               "player said - the radio is never a reason to hush them, talk "
               "over them, or ignore what they said.")


# Percent chance an NPC may bring the radio up, by how far away it is.
# Read as "up to this many metres -> this chance". NPCs VOLUNTEER it:
# certain within 2 m (a player walking up to a set stops at ~1.5 m) and
# usual within the 5 m earshot. The 5 m cut already keeps a set across the
# settlement from being discussed, so the bands are no longer a second gate
# on the same thing. 60, not more, so a favourite song (70) still lifts it.
_MENTION_BANDS_IN_PERSON = ((2.0, 100), (5.0, 60), (10.0, 15))
# Half the in-person figure at the same distance, and never more: a handset
# is a close-talking microphone built to reject exactly this kind of ambient
# sound, so hearing a radio down the line must always be the harder case.
_MENTION_BANDS_ON_CALL = ((1.0, 100), (3.0, 25))

METRE = 78.74


# Hearing your own favourite song is worth a word from anywhere you can
# hear it - it overrides the distance taper, but is still not a certainty.
FAVOURITE_SONG_CHANCE = 70


def mention_chance(distance_units, radio_call: bool = False,
                   favourite: bool = False) -> int:
    """Percent chance this radio is worth remarking on from that distance."""
    bands = _MENTION_BANDS_ON_CALL if radio_call else _MENTION_BANDS_IN_PERSON
    if distance_units is None:
        # No distance sent (older Papyrus builds): keep the long-standing
        # conservative behaviour - they know what is on, but do not raise it.
        return FAVOURITE_SONG_CHANCE if favourite else 0
    metres = float(distance_units) / METRE
    if not metres >= 0:
        # Negative or NaN. A negative distance used to fall through every
        # band and come out at 100% - the game sends this as text, so it
        # only takes one malformed line.
        return 0
    chance = 0
    for limit, band_chance in bands:
        if metres <= limit:
            chance = band_chance
            break
    if favourite and chance:
        # Only where it is already audible - a favourite song across the
        # settlement is still inaudible.
        chance = max(chance, FAVOURITE_SONG_CHANCE)
    return chance


# (v155) "What's this song?" - answered as that turn's event. The same fact in the RADIO section of the system
# prompt ("if asked what is playing, name that track and no other") was ignored: asked twice in one evening, both
# companions said they were not sure.
_WHATS_PLAYING = re.compile(
    r"\b(?:what(?:'s| is| was)?\s+(?:this|that|the)\s+(?:song|tune|track|music)|(?:song|tune|track)\s+is\s+(?:this|that|called)"
    r"|(?:song|tune|track)'?s?\s+(?:name|called)|who(?:'s| is)\s+(?:singing|playing)(?:\s+this)?|who(?:'s| is)\s+this\s+(?:by|from|singing)"
    r"|what(?:'s| is)\s+(?:playing|on the radio)"
    r"|(?:know|recogni[sz]e)\s+(?:this|that)\s+(?:song|one|tune|track)|name\s+of\s+(?:this|that|the)\s+(?:song|tune|track))",
    re.IGNORECASE)


def asks_whats_playing(player_text: str) -> bool:
    return bool(_WHATS_PLAYING.search(player_text or ""))


def whats_playing_event(raw: str | None) -> str | None:
    """The answer to "what's this song?", as an in-game event; None when no radio is in range."""
    if not raw:
        return None
    fields = _parse(raw)
    station_id = fields.get("station", "").lower()
    station = STATIONS.get(station_id, ("", ""))[0] or "the radio"
    try:
        title = SONG_TITLES.get(station_id, {}).get(int(fields["song"]))
    except (KeyError, ValueError, TypeError):
        title = None
    if not title:
        return (f"Nobody here knows the name of the song playing on {station} - say so rather than guess a title.")
    artist, _, song = title.rpartition(" - ")
    artist = artist.replace(" - ", " and ")
    if song:
        return (f'The song playing on {station} right now is "{song}" by {artist}: that is its name - say so plainly, '
                f'and name no other.')
    return f'The song playing on {station} right now is "{title}": that is its name - say so plainly, and name no other.'


def current_track_title(raw: str | None) -> str | None:
    """The song currently playing, as a person would name it.

    Titles are stored "Artist - Song"; only the song half is ever spoken,
    and only the song half is written into a settler's bio, so that is what
    comes back. None when the station has no table, the index has no entry,
    or the wire format is junk.
    """
    if not raw:
        return None
    fields = _parse(raw)
    station_id = fields.get("station", "").lower()
    try:
        title = SONG_TITLES.get(station_id, {}).get(int(fields["song"]))
    except (KeyError, ValueError):
        return None
    if not title:
        return None
    _, _, song = title.rpartition(" - ")     # "Jo Evans - Maxwell Davis and His Orchestra - Goody Goody Baby"
    return song or title


def favourite_listener(raw: str | None, people) -> str | None:
    """Who among these people counts the current track as their favourite.

    `people` is (name, bio) pairs. The registry records a favourite by
    writing it into the bio and nowhere else, so the bio is what gets
    searched - and the QUOTED form is required: titles like "Maybe" and
    "Personality" are ordinary words, and a bare substring match made every
    bio containing the word "maybe" a fan of the song.

    Returns the first match, or None. The name matters because one RADIO
    section is shared by everyone in the conversation: without it, one
    settler's favourite licensed the whole room to talk about it.
    """
    title = current_track_title(raw)
    if not title:
        return None
    needle = f'"{title}"'.casefold()
    for name, bio in (people or []):
        if needle in (bio or "").casefold():
            return name
    return None


def _rolls_under(fields: dict[str, str], chance: int) -> bool:
    """Decided by station and track, not rolled per poll: the context is
    rebuilt every few seconds, so a fresh roll would flicker the radio in
    and out mid-conversation and fire far more often than intended."""
    import zlib
    if chance >= 100:
        return True
    if chance <= 0:
        return False
    stamp = f"{fields.get('station', '')}:{fields.get('song', '')}".encode()
    return zlib.crc32(stamp) % 100 < chance


def _favourite_note(favourite_of: str | None) -> str:
    """Name whose favourite it is. The RADIO section is shared by everyone
    in the conversation, so an unattributed "your favourite song" invited
    whoever spoke next to claim it."""
    if not favourite_of:
        return ""
    return (f" This track is {favourite_of}'s favourite - only {favourite_of} "
            f"has any particular feeling about it.")


def describe_radio(raw: str | None, institute_destroyed: bool = False,
                   radio_call: bool = False,
                   favourite_of: str | None = None) -> str:
    """One sentence about the radio this NPC can hear, or "" for silence.

    Three outcomes, decided by distance (see mention_chance):
      - close enough, and the roll passes -> they may remark on it
      - in earshot but not worth raising  -> they know, and can answer if
        asked, but will not bring it up
      - out of earshot                    -> nothing at all

    On a call the middle band does not exist: either the microphone picked
    the radio up or it did not, because the NPC is not in the room.
    """
    if not raw:
        return ""
    fields = _parse(raw)
    distance = fields.get("dist")
    try:
        distance_units = float(distance) if distance else None
    except ValueError:
        distance_units = None

    chance = mention_chance(distance_units, radio_call=radio_call,
                            favourite=bool(favourite_of))
    in_earshot = (distance_units is None
                  or distance_units <= AUDIBLE_RADIO_DISTANCE)
    if not in_earshot and not chance:
        return ""

    described = _describe_radio(raw, institute_destroyed)
    if not described:
        return ""

    may_mention = _rolls_under(fields, chance)
    if radio_call:
        # Nothing carries down the line unless the mic actually caught it.
        if not may_mention:
            return ""
        # At arm's reach they can speak up; a faint pickup is not worth
        # interrupting the call over.
        return (described + _OVER_THE_LINE + _favourite_note(favourite_of)
                + ("" if chance >= 100 else _DONT_RAISE))

    if not in_earshot:
        return ""
    beside = distance_units is not None and distance_units <= 2.0 * METRE
    where = _BESIDE_YOU if beside else _IN_THE_ROOM
    return (described + _favourite_note(favourite_of)
            + ((where + _MAY_REMARK) if may_mention else _DONT_RAISE))


def _describe_radio(raw: str | None, institute_destroyed: bool = False) -> str:
    if not raw:
        return ""

    fields = _parse(raw)
    station_id = fields.get("station", "").lower()
    station = STATIONS.get(station_id)
    if not station:
        # An unrecognised station is almost certainly from a radio mod. Say
        # nothing rather than invent a name for it.
        return ""
    if institute_destroyed and station_id in _DIES_WITH_INSTITUTE:
        return ""

    name, blurb = station
    title = None
    try:
        title = SONG_TITLES.get(station_id, {}).get(int(fields["song"]))
    except (KeyError, ValueError):
        pass

    # A station that reports a track but has no title for this index: say so.
    # Left with only the station name the LLM fills the gap from its own
    # knowledge of the era and states a wrong title with total confidence.
    if not title and "song" in fields and station_id in SONG_TITLES:
        return (f'A radio nearby is playing {name}. A song is on that you do not '
                f'recognise by name - if asked, say you are not sure what it is '
                f'called rather than guessing.')

    if title:
        # Titles are stored as "Artist - Song"; split so the sentence reads the
        # way someone would actually say it.
        # the LAST " - ": Backlot credits two artists ("Lloyd Thomas - The Calypso
        # Troubadours - Brown Skin Girl"), and the first split put one in the song name
        artist, _, song = title.rpartition(" - ")
        artist = artist.replace(" - ", " and ")
        # Stated as the authority, not as passing colour. A bare mention loses to
        # the model's own knowledge of the era - told the track was Johnny Mercer's
        # "Personality" it cheerfully answered "It's called Cheek to Cheek".
        if song:
            return (f'A radio nearby is playing {name}. The track on right now is '
                    f'{artist}, "{song}" - if asked what is playing, name that track '
                    f'and no other.')
        return (f'A radio nearby is playing {name}. The track on right now is '
                f'"{title}" - if asked what is playing, name that track and no other.')
    if not blurb:
        # An Old World Radio station. Nothing in either plugin says what it
        # plays, so the only honest line is the name plus a refusal to fill the
        # gap - without that the model answers from its own idea of what a
        # station by that name would broadcast, the same way it answered "Cheek
        # to Cheek" when told the track outright.
        return (f'A radio nearby is playing {name}. You know the station by name '
                f'and nothing more - if asked what is on, say you could not tell '
                f'and do not name a track, a show or a presenter.')
    return f"A radio nearby is playing {name} ({blurb})."


# The Nuclear Option, in each of its faction variants. Any of them means the
# Institute is gone and its station with it. Same FormIDs the world-facts
# milestones use, so nothing new has to be asked of the game.
_INSTITUTE_DESTROYED_QUESTS = ("0010C64A", "0010C64B", "0010C64C")


def institute_is_destroyed(completed_decimal_ids) -> bool:
    """True once any Nuclear Option ending has completed."""
    try:
        completed = {int(i) for i in completed_decimal_ids}
    except (TypeError, ValueError):
        return False
    return any(int(q, 16) in completed for q in _INSTITUTE_DESTROYED_QUESTS)
