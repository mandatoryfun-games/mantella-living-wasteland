"""The station's record library: every song of the radio stations in the list, read from their own archives.

Nothing is copied. A song is its archive path plus the title and artist its file name carries:
  - Diamond City Radio (Atomic Radio plays the same songs): Sound\\FX\\MUS\\Radio\\DiamondCity\\
    MUS_Radio_Diamond_<Artist>_<Title>.xwm
  - Classical Radio (the Institute's): Sound\\FX\\MUS\\Radio\\Institute\\MUS_Institute_<Composer>_<Piece>.xwm
  - Backlot Radio: Sound\\fx\\mus\\radio\\BacklotRadio\\<n>. <Title> - <Artist>.wav (some without an artist)
"""
from __future__ import annotations

import io
import random
import re
from dataclasses import dataclass
from pathlib import Path

DIAMOND_CITY = "Diamond City Radio"
CLASSICAL = "Classical Radio"
BACKLOT = "Backlot Radio"

# The archives hold .xwm; the game's sound records name the same files as .wav - both are the song.
_DIAMOND = re.compile(r"(?i)^MUS_Radio_Diamond_([A-Za-z0-9]+)_([A-Za-z0-9]+)\.(?:xwm|wav)$")
_INSTITUTE = re.compile(r"(?i)^MUS_Institute_([A-Za-z0-9]+)_([A-Za-z0-9]+)\.(?:xwm|wav)$")
_MAGNOLIA = re.compile(r"(?i)^MUS_Magnolia_([A-Za-z0-9]+)_RADIO\.(?:xwm|wav)$")   # Goodneighbor's singer, on DCR
_BACKLOT = re.compile(r"^\d+\.\s*(.+?)(?:\s+-\s+(.+?))?\.(?:wav|xwm)$", re.IGNORECASE)
# Contractions the file names lost their apostrophes in.
_APOSTROPHES = {"Hes": "He's", "Its": "It's", "Dont": "Don't", "Im": "I'm", "Youre": "You're", "Cant": "Can't",
                "Aint": "Ain't", "Ive": "I've", "Ill": "I'll", "Shes": "She's", "Thats": "That's", "Whos": "Who's",
                "Wont": "Won't", "Didnt": "Didn't", "Isnt": "Isn't", "Theres": "There's", "Lets": "Let's",
                "Shakin": "Shakin'", "Packin": "Packin'", "Goin": "Goin'", "Rockin": "Rockin'",
                # classical shorthand
                "Maj": "Major", "Min": "Minor", "Op": "Op.", "No": "No."}


# File names that cut a title short or squeeze it past reading: the record's proper billing.
TITLE_FIXES = {
    "mus_radio_diamond_theinkspots_idontwanttoset.xwm": ("I Don't Want to Set the World on Fire", None),
    "mus_radio_diamond_louisjordan_keepaknockin.xwm": ("Keep A-Knockin'", None),
    "mus_radio_diamond_texbenekeawonderfulguy.xwm": ("A Wonderful Guy", "Tex Beneke"),   # no artist/title break
    "mus_institute_bach_suiteineminorbwv996.xwm": ("Suite in E Minor, BWV 996", None),
    "mus_institute_camillesaintsaens_carnivalcuckoos.xwm": ("The Carnival of the Animals: The Cuckoo in the Depths of the Woods", "Camille Saint-Saens"),
    "mus_institute_camillesaintsaens_carnivalelephants.xwm": ("The Carnival of the Animals: The Elephant", "Camille Saint-Saens"),
    "mus_institute_camillesaintsaens_carnivalswan.xwm": ("The Carnival of the Animals: The Swan", "Camille Saint-Saens"),
    "mus_institute_chechova_troipolkasdessalonop7.xwm": ("Trois Polkas de Salon, Op. 7", None),
    "mus_institute_chopin_introductionpolonaisebrillantincmaj.xwm": ("Introduction and Polonaise Brillante in C Major", None),
    "mus_institute_chopin_nocturneeflatmajor.xwm": ("Nocturne in E-flat Major", None),
    "mus_institute_debussy_nocturnes1nuages.xwm": ("Nocturnes: Nuages", None),
    "mus_institute_elgar_salutdamor.xwm": ("Salut d'Amour", None),
    "mus_institute_grieg_peergyntmorningmood.xwm": ("Peer Gynt: Morning Mood", None),
    "mus_institute_grieg_peergyntmountainking.xwm": ("Peer Gynt: In the Hall of the Mountain King", None),
    "mus_institute_holst_mars.xwm": ("The Planets: Mars, the Bringer of War", None),
    "mus_institute_moravec_balladingminorop23.xwm": ("Ballad in G Minor, Op. 23", None),
    "mus_institute_rimskykorsakov_scheherezade.xwm": ("Scheherazade", "Rimsky-Korsakov"),
    "mus_institute_scarlatti_sonatainfminor.xwm": ("Sonata in F Minor", None),
    "mus_institute_smetana_strqurtetno12eflatmajorop127.xwm": ("String Quartet No. 12 in E-flat Major, Op. 127", None),
}


ARTIST_FIXES = {"Phil Greeen": "Phil Green"}


@dataclass(frozen=True)
class Song:
    title: str
    artist: str        # "" when the file does not say
    source: str        # the station it comes from
    path: str          # the archive path, as the game addresses it

    @property
    def key(self) -> str:
        return re.sub(r"[^a-z0-9]", "", f"{self.title}|{self.artist}".lower())

    def billing(self) -> str:
        return f'"{self.title}" by {self.artist}' if self.artist else f'"{self.title}"'


def words(camel: str) -> str:
    """'BettyHutton' -> 'Betty Hutton', 'SuiteInEMinorBWV996' -> 'Suite In E Minor BWV996'."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[A-Za-z])(?=\d)", " ", camel)
    return " ".join(_APOSTROPHES.get(w, w) for w in spaced.split())


def song_from_path(path: str) -> Song | None:
    name = path.replace("/", "\\").split("\\")[-1]
    fix_title, fix_artist = TITLE_FIXES.get(re.sub(r"(?i)\.wav$", ".xwm", name).lower(), (None, None))
    if fix_title and fix_artist and "\\diamondcity\\" in path.lower():
        return Song(fix_title, fix_artist, DIAMOND_CITY, path)
    m = _DIAMOND.match(name)
    if m:
        title = m.group(2)
        if title.upper().endswith("XXX"):         # the game's alternate edit of a song already listed
            return None
        return Song(fix_title or words(title), fix_artist or words(m.group(1)), DIAMOND_CITY, path)
    m = _MAGNOLIA.match(name)
    if m:
        return Song(fix_title or words(m.group(1)), "Magnolia", DIAMOND_CITY, path)
    m = _INSTITUTE.match(name)
    if m:
        return Song(fix_title or words(m.group(2)), fix_artist or words(m.group(1)), CLASSICAL, path)
    if "backlotradio" in path.lower():
        m = _BACKLOT.match(name)
        if m:
            title = m.group(1).replace("`", "'").strip()
            artist = re.sub(r"\s+", " ", (m.group(2) or "").replace("`", "'")).strip()
            artist = ARTIST_FIXES.get(artist, artist)
            return Song(title, artist, BACKLOT, path)
    return None


def library_from_paths(paths) -> list[Song]:
    """Songs from archive paths, one per title and artist (a song on two stations counts once)."""
    out, seen = [], set()
    for p in paths:
        song = song_from_path(p)
        if song and song.key not in seen:
            seen.add(song.key)
            out.append(song)
    return out


def load_library(archives: list[Path]) -> list[Song]:
    """Every song in these BA2 archives (the base game's sounds, Backlot Radio's main archive, ...)."""
    from src.game_voice_references import ba2_index
    paths = []
    for archive in archives:
        try:
            with io.open(archive, "rb") as fh:
                paths += [e.name for e in ba2_index(fh)]
        except OSError:
            continue
    return library_from_paths(paths)


class Rotation:
    """What plays next: never a song from the last `no_repeat` plays, and the stations take turns by
    `weights` (share of the airtime per source)."""

    def __init__(self, songs: list[Song], no_repeat: int = 40, weights: dict[str, float] | None = None,
                 recent: list[str] | None = None, rng: random.Random | None = None):
        self._songs = list(songs)
        self._no_repeat = min(no_repeat, max(len(self._songs) - 1, 0))
        self._weights = weights or {DIAMOND_CITY: 0.5, BACKLOT: 0.3, CLASSICAL: 0.2}
        self.recent: list[str] = list(recent or [])
        self._rng = rng or random.Random()

    def next(self) -> Song | None:
        if not self._songs:
            return None
        blocked = set(self.recent[-self._no_repeat:]) if self._no_repeat else set()
        free = [s for s in self._songs if s.key not in blocked] or self._songs
        sources = sorted({s.source for s in free})
        weights = [self._weights.get(src, 0.1) for src in sources]
        source = self._rng.choices(sources, weights=weights)[0]
        song = self._rng.choice([s for s in free if s.source == source])
        self.recent.append(song.key)
        return song
