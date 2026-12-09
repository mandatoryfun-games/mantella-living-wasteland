"""Settings files that live in Documents\\My Games rather than the game folder (FRIK, ROCK, the flashlight and the
like). A mod manager cannot put files there, so the modlist ships them as an unticked mod beside the server's own,
laid out as they go under My Games, and the server copies any the player does not have yet. A file already there
is the player's and is never replaced. An edition can add its own folder: any folder whose name starts with
FOLDER is read."""
import shutil
from pathlib import Path

FOLDER = "Living Wasteland - My Games Files"
MOD_MANAGER_FILES = {"meta.ini"}


def place(server_folder: Path, my_games: Path) -> list[str]:
    """Copies the shipped files the player lacks; returns them as paths under My Games."""
    mods = Path(server_folder).parent
    placed = []
    for source in sorted(p for p in mods.glob(FOLDER + "*") if p.is_dir()):
        for f in sorted(p for p in source.rglob("*") if p.is_file()):
            rel = f.relative_to(source)
            if len(rel.parts) == 1 and rel.name.lower() in MOD_MANAGER_FILES:
                continue
            target = Path(my_games) / rel
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
            placed.append(rel.as_posix())
    return placed
