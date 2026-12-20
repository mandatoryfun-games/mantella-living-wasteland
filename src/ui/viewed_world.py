"""The playthrough every page shows.

The one played last (worlds.json), so the pages follow the game. The switcher in the top bar can show
another one instead, until a different save is played.
"""
from src import worlds

_chosen: dict[str, tuple[str, str]] = {}      # save folder -> (world shown, world played when chosen)


def viewed(save_folder) -> str:
    played = worlds.current(save_folder)
    choice = _chosen.get(str(save_folder))
    if choice and choice[1] != played:
        del _chosen[str(save_folder)]      # another save was played: the choice is over, for good
        return played
    return choice[0] if choice else played


def choose(save_folder, world: str) -> None:
    w = worlds.clean(world)
    if w in dict(worlds.played(save_folder)):
        _chosen[str(save_folder)] = (w, worlds.current(save_folder))
