"""Old World Radio's stations, as Mantella has to find them.

Generated from OWR.esp and OWR2.esp; regenerate with the scratchpad script
gen_owr_stations.py when either mod is updated.

Both plugins build their stations the way the game does: a workshop-buildable
Radio<CODE>Receiver / Radio<CODE>ReceiverOff pair, which is the shape
BuildRadioData already scans for Diamond City, Radio Freedom, the Institute and
Atomic Radio. FormIDs are LOCAL - the low 24 bits - because the Papyrus side
resolves them with Game.GetFormFromFile(id, plugin), which returns None when
the plugin is not installed.

What is deliberately NOT here is a track table. OWR names every audio file by
number (1.xwm, 2.xwm), its terminals hold only volume settings, and the
per-station TrackToPlayNext global is the NEXT track rather than the one
playing. There is nothing to map an index onto, so a station here is named
without a track - see radio_context, which must say so rather than let the
model invent a title.
"""
from typing import NamedTuple


class Station(NamedTuple):
    code: str           # OWR's own abbreviation, as used on the wire
    name: str           # what the station calls itself
    plugin: str         # the file GetFormFromFile resolves against
    receiver: int       # base object of the workshop radio, switched on
    receiver_off: int   # ... and the variant the recipe actually builds
    track_global: int   # TrackToPlayNext_<CODE>, 0 if the plugin has none


STATIONS: tuple[Station, ...] = (
    Station("8BH", "8-bit Hits", "OWR.esp", 0x004CB7, 0x004CB8, 0x004900),
    Station("ASR", "Agatha's Song", "OWR.esp", 0x0030E1, 0x0030E2, 0x003063),
    Station("BBB", "Billy-Bob's Bunker", "OWR.esp", 0x003251, 0x003252, 0x00310B),
    Station("CJRS", "Cadillac Jack's Radio Shack", "OWR.esp", 0x0032F9, 0x0032FA, 0x00327B),
    Station("CTDN", "Chilling Tales for Dark Nights", "OWR.esp", 0x004E4F, 0x004E50, 0x004CE1),
    Station("CVD", "Civil Defense Radio", "OWR.esp", 0x003F92, 0x003F93, 0x003F2C),
    Station("FNGS", "Radio FNGS", "OWR.esp", 0x003A97, 0x003A98, 0x003933),
    Station("GNR", "Galaxy News Radio", "OWR.esp", 0x005AB6, 0x005AB7, 0x0056FF),
    Station("GOP", "Gopnik Radio", "OWR.esp", 0x002C86, 0x002C87, 0x002C2C),
    Station("MB", "MechaBetty", "OWR.esp", 0x0048D6, 0x0048D7, 0x004880),
    Station("MSM", "Malt Shop Mayhem", "OWR.esp", 0x003909, 0x00390A, 0x0036DD),
    Station("NFR", "Nightfall", "OWR.esp", 0x003E10, 0x003E11, 0x003D33),
    Station("NIN", "NIИ", "OWR.esp", 0x002D7E, 0x002D7F, 0x002CB0),
    Station("NWR", "Nuka World Radio", "OWR.esp", 0x0056D5, 0x0056D6, 0x005693),
    Station("OWT", "Old World Tunes", "OWR.esp", 0x0036B3, 0x0036B4, 0x003540),
    Station("PEW", "Pee-Wee's Playlist", "OWR.esp", 0x003F08, 0x003F09, 0x003E3A),
    Station("PPT", "Pulp-Pourri Theatre", "OWR.esp", 0x004F35, 0x004F36, 0x004E7B),
    Station("RRRB", "Red Rocket Radio Bop", "OWR.esp", 0x002E44, 0x002E45, 0x002DA8),
    Station("SFM", "Synthstream FM", "OWR.esp", 0x003039, 0x00303A, 0x002F61),
    Station("TFC", "The French Connection", "OWR.esp", 0x002F37, 0x002F38, 0x002E6E),
    Station("TSB", "The Sealed Book", "OWR.esp", 0x003D09, 0x003D0A, 0x003C18),
    Station("TT", "Tumbleweed Tunes", "OWR.esp", 0x0033A1, 0x0033A2, 0x003323),
    Station("TTZ", "The Twilight Zone", "OWR.esp", 0x0050BB, 0x0050BC, 0x004F61),
    Station("TVE", "True Vault Escapades", "OWR.esp", 0x005124, 0x005125, 0x0050DA),
    Station("TWC", "The Weird Circle", "OWR.esp", 0x003516, 0x003517, 0x0033CB),
    Station("WAA", "We're Alive", "OWR.esp", 0x00526E, 0x00526F, 0x005150),
    Station("WVR", "West Vault Radio", "OWR.esp", 0x003FEF, 0x003FF0, 0x003FAD),
    Station("XM", "X Minus One", "OWR.esp", 0x004042, 0x004043, 0x004008),
    Station("ZH", "The Zero Hour", "OWR.esp", 0x003BEE, 0x003BEF, 0x003AC1),
    Station("ENB", "Enclave National Broadcast", "OWR2.esp", 0x0036B3, 0x0036B4, 0x003540),
    Station("HCB", "Hubris Comics Broadcast", "OWR2.esp", 0x003D09, 0x003D0A, 0x003C18),
    Station("RCR", "Repconn Radio", "OWR2.esp", 0x006363, 0x006364, 0x0060F6),
    Station("RRF", "Radio Retrofuture", "OWR2.esp", 0x000FA5, 0x000FA6, 0x000BE3),
    Station("TCL", "The Cleansed", "OWR2.esp", 0x003516, 0x003517, 0x0033CB),
    Station("TCM", "The Cat's Meow (Atom Cats Radio)", "OWR2.esp", 0x006A11, 0x006A12, 0x006795),
    Station("WYN", "Wynabego Warrior", "OWR2.esp", 0x0060CB, 0x0060CC, 0x005F7B),
)


BY_CODE: dict[str, Station] = {s.code: s for s in STATIONS}
