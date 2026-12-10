"""Which Mantella scripts the game will actually load, and whether they are current.

Five mods in the MO2 list ship a compiled MantellaConversation.pex and only the
highest-priority copy reaches the game. Nothing says so out loud: install a new
bundle BELOW an old one and the game quietly runs the old script, the newer wire
fields stop arriving, and the server reads their absence as "this feature is
off" rather than "these scripts are stale". The radio reading is the live
example - an older build sends no station:atomicradio, no dist:, no off:/none,
and every one of those looks like an ordinary empty value.

Checked 2026-09-22 after the question came up: MantellaFlightQuestFix_v was
winning all five, and was the current build. This exists so the next time is
checked rather than assumed.

Each winning .pex is compared against papyrus/*.psc in this repo by string
literal - every literal the source compiles in should be somewhere in the
file's string table. The losing copies are listed with their compile times, so
an accidental override is obvious at a glance.

    python check_installed_scripts.py
    python check_installed_scripts.py --profile "FO4VR List"

Exits 1 if a script the game loads is behind the source here.
"""
import argparse
import os
import re
import struct
import sys
from datetime import datetime, timezone

MO2 = os.environ.get("MANTELLA_MO2", "")     # for running this by hand; the server passes its own
PAPYRUS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "papyrus")

# MO2 writes modlist.txt highest-priority first, the reverse of the pane.
# Confirmed 2026-09-22: the generated outputs (xLODGenOutput, BodyslideOutput)
# are at the top of the file and the *Unmanaged: DLC entries at the bottom,
# which is the opposite of where they sit in the UI.
ENABLED = "+"

# Papyrus string literals. No escape handling: a literal carrying one is
# skipped in literals() rather than mis-compared.
QUOTED = re.compile('"([^"]*)"')

PEX_MAGIC = 0xFA57C0DE

# Below this, a literal is punctuation - "|", ":" - and says nothing about
# which build a file is.
SHORTEST_MEANINGFUL = 3


def read_pex(path):
    """(compiled_at, source_path, {string table}) for a Fallout 4 .pex.

    Header: magic, major, minor, gameID, compilation time, then the source
    file name, user and machine, then the string table. Fallout 4 writes it
    little-endian - Skyrim does not, and reading it the Skyrim way gives a
    string count in the millions.
    """
    with open(path, "rb") as f:
        blob = f.read()
    magic = struct.unpack_from("<I", blob, 0)[0]
    if magic != PEX_MAGIC:
        raise ValueError(f"{path}: not a Fallout 4 .pex (magic {magic:08X})")
    pos = 4 + 1 + 1 + 2
    compiled = struct.unpack_from("<Q", blob, pos)[0]
    pos += 8

    def wstring(p):
        n = struct.unpack_from("<H", blob, p)[0]
        return blob[p + 2:p + 2 + n].decode("utf-8", "replace"), p + 2 + n

    source, pos = wstring(pos)
    _user, pos = wstring(pos)
    _machine, pos = wstring(pos)
    count = struct.unpack_from("<H", blob, pos)[0]
    pos += 2
    strings = set()
    for _ in range(count):
        s, pos = wstring(pos)
        strings.add(s)
    return compiled, source, strings


def literals(psc_path):
    """Every string literal the source would compile in, comments dropped."""
    found = set()
    with open(psc_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            code = "" if line.lstrip().startswith(";") else line.split(";", 1)[0]
            for lit in QUOTED.findall(code):
                # An escape sequence is stored decoded, so it would never match.
                if len(lit) >= SHORTEST_MEANINGFUL and chr(92) not in lit:
                    found.add(lit)
    return found


def missing_literals(pex_strings, psc_path):
    """Literals from the source that the compiled file does not carry.

    Papyrus is case-insensitive and the compiler keeps one spelling per string,
    so "none" and "None" are one entry. It also prefixes a custom event with
    its script name - SendCustomEvent("Foo_Bar") is stored as
    "mantellaconversation_Foo_Bar" - so the literal is a substring of the
    entry, not the whole of it, and the comparison is against one joined blob.
    """
    blob = chr(0).join(sorted(s.casefold() for s in pex_strings))
    found = [l for l in literals(psc_path) if l.casefold() not in blob]
    # Wire tokens first. An old build missing "station:atomicradio" or "off:"
    # is the case that matters - the server reads their absence as the feature
    # being off - while a missing log line is only noise, and there are far
    # more of those, so alphabetical order buried the ones worth reading.
    return sorted(found, key=lambda l: (not _is_wire_token(l), l))


def _is_wire_token(literal: str) -> bool:
    """Whether this literal is something the server parses off the wire.

    The shapes the context values use: a key:value pair, a |field, or one of
    the mantella_ names. A log line contains a colon too, so anything with a
    space in front of one is left out.
    """
    text = literal.strip()
    if text.startswith(("|", "mantella_")):
        return True
    key, sep, rest = text.partition(":")
    # "station:atomicradio", "off:" - never a space after the colon; a
    # label like "continue: purge ..." (the v67 timing lines) is a log line
    return bool(sep) and key.isidentifier() and not rest.startswith(" ")


def enabled_mods(profile_dir):
    """Mod names from modlist.txt, highest priority first, disabled ones out."""
    with open(os.path.join(profile_dir, "modlist.txt"),
              encoding="utf-8", errors="replace") as f:
        return [l.strip()[1:] for l in f if l.strip().startswith(ENABLED)]


def providers(mods_dir, order, script):
    """Every enabled mod holding this script, highest priority first."""
    out = []
    for mod in order:
        p = os.path.join(mods_dir, mod, "Scripts", script)
        if os.path.exists(p):
            out.append((mod, p))
    return out


def selected_profile(mo2_dir):
    """The profile MO2 last used, or the only one there is when its file names none."""
    with open(os.path.join(mo2_dir, "ModOrganizer.ini"),
              encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            # MO2 writes key=value; a list installer that rewrites the file
            # writes key = value, and that stands until MO2 first saves it.
            key, sep, value = line.partition("=")
            if sep and key.strip() == "selected_profile":
                value = value.strip()
                # Written as @ByteArray(FO4VR List) or a bare/quoted name.
                # Not str.strip('@ByteArray()"'): that strips CHARACTERS,
                # and 't' is one of them: "FO4VR List" came back as "FO4VR Lis".
                m = re.fullmatch(r'@ByteArray\((.*)\)', value)
                name = m.group(1) if m else value.strip('"')
                if name:
                    return name
    profiles = os.path.join(mo2_dir, "profiles")
    names = [n for n in (os.listdir(profiles) if os.path.isdir(profiles) else [])
             if os.path.isfile(os.path.join(profiles, n, "modlist.txt"))]
    return names[0] if len(names) == 1 else None


def _stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M")


def report(mo2_dir, profile, papyrus_dir=PAPYRUS, out=print):
    """Print the state of every script, and return how many need attention."""
    mods_dir = os.path.join(mo2_dir, "mods")
    order = enabled_mods(os.path.join(mo2_dir, "profiles", profile))
    out(f"profile: {profile}   ({len(order)} mods enabled)\n")

    problems = 0
    for psc in sorted(os.listdir(papyrus_dir)):
        if not psc.endswith(".psc"):
            continue
        script = psc[:-4] + ".pex"
        found = providers(mods_dir, order, script)
        if not found:
            out(f"{script}: NOT INSTALLED - no enabled mod ships it\n")
            problems += 1
            continue

        winner_mod, winner_path = found[0]
        compiled, source, strings = read_pex(winner_path)
        missing = missing_literals(strings, os.path.join(papyrus_dir, psc))

        out(f"{script}")
        out(f"   loaded from : {winner_mod}   (compiled {_stamp(compiled)} UTC)")
        out(f"   built from  : {source}")
        for mod, path in found[1:]:
            when, _, _ = read_pex(path)
            out(f"   overridden  : {mod}   (compiled {_stamp(when)} UTC)")
        if missing:
            problems += 1
            out(f"   STALE - {len(missing)} literal(s) in papyrus/{psc} are not in it:")
            # Every wire token is named: they are what the server goes by, and
            # with twelve lines in all the v77 names pushed "station:atomicradio"
            # off the end. Log lines, the noise, are still cut short.
            wire = [l for l in missing if _is_wire_token(l)]
            shown = wire + [l for l in missing if not _is_wire_token(l)][:max(0, 12 - len(wire))]
            for lit in shown:
                out(f"       {lit!r}")
            if len(missing) > len(shown):
                out(f"       ... and {len(missing) - len(shown)} more")
        else:
            out("   up to date with papyrus/ in this repo")
        out("")

    if problems:
        out(f"{problems} script(s) need attention. A stale winner usually means a "
            f"newer bundle was installed BELOW an older one - in MO2 the mod lower "
            f"in the pane wins, and modlist.txt lists that one first.")
    else:
        out("Every script the game loads matches the source in this repo.")
    return problems


def mo2_root_for(mod_folder):
    """The MO2 instance a mod folder belongs to, or None.

    The config names the Mantella mod folder (…\\mods\\MantellaMod); the
    instance is the nearest ancestor holding ModOrganizer.ini. None for a
    mod folder that is not under an MO2 instance at all (a plain Data
    folder install), which is not an error - there is nothing to check.
    """
    here = os.path.abspath(mod_folder or "")
    for _ in range(6):
        if os.path.isfile(os.path.join(here, "ModOrganizer.ini")):
            return here
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    return None


SKIP_ENV = "MANTELLA_SKIP_SCRIPT_CHECK"


def startup_check(mod_folder, out=print, papyrus_dir=PAPYRUS):
    """Run at server start-up (user 2026-09-25: fail fast). True when the
    scripts the game will load match this repo, or when there is nothing
    to check; False when a stale or missing script would go live.

    The failure this catches: a newer bundle installed below an older one
    in MO2, so the game silently loads last week's script while the server
    speaks this week's protocol - the 'stale voice line' and 'wrong power
    armour' class of bug, which looks like anything but a load-order issue.
    """
    if os.environ.get(SKIP_ENV):
        out(f"installed-script check skipped ({SKIP_ENV} is set)")
        return True
    root = mo2_root_for(mod_folder)
    if not root:
        out(f"installed-script check skipped: {mod_folder!r} is not inside an MO2 instance")
        return True
    try:
        profile = selected_profile(root)
    except OSError as e:
        out(f"installed-script check skipped: {e}")
        return True
    if not profile or not os.path.isdir(os.path.join(root, "profiles", profile)):
        out(f"installed-script check skipped: MO2 profile {profile!r} not found under {root}")
        return True
    return report(root, profile, papyrus_dir=papyrus_dir, out=out) == 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Check the Mantella scripts MO2 will load.")
    ap.add_argument("--mo2", default=MO2, required=not MO2, help="the MO2 instance folder")
    ap.add_argument("--profile", default=None,
                    help="profile name; the one MO2 last used by default")
    args = ap.parse_args(argv)
    profile = args.profile or selected_profile(args.mo2)
    return 1 if report(args.mo2, profile) else 0


if __name__ == "__main__":
    sys.exit(main())
