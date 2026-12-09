"""requirements.txt is what setup installs on a player's PC: every package the server imports must come from it,
at the version it was tested with. Several arrived only because some other package happened to bring them, two
were missing (the wiki build failed on a clean install) and one was not pinned at all."""
import ast
import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements.txt"
# imported only inside a try that carries on without them
OPTIONAL = {"moonshine_onnx", "moonshine", "jsonschema_rs"}


def _pins() -> dict[str, str]:
    pins = {}
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, _, version = line.partition("==")
            pins[_norm(name)] = version.strip()
    return pins


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower().strip()


def _imported_modules() -> set[str]:
    files = list((ROOT / "src").rglob("*.py")) + [ROOT / "main.py", ROOT / "check_installed_scripts.py"]
    found = set()
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    own = {path.stem for path in ROOT.glob("*.py")}          # the repository's own modules beside main.py
    return {m for m in found if m not in sys.stdlib_module_names and m not in own | {"src", "__future__"}}


def _brought_in(pins) -> set[str]:
    """The pinned distributions and everything they require, as installed here."""
    seen, todo = set(), list(pins)
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        try:
            requires = metadata.requires(name) or []
        except metadata.PackageNotFoundError:
            continue
        for spec in requires:
            if "extra ==" in spec:
                continue
            todo.append(_norm(re.split(r"[ ;<>=!~\[(]", spec, 1)[0]))
    return seen


def test_every_line_is_pinned_to_one_version():
    bare = [name for name, version in _pins().items() if not version]
    assert not bare, f"not pinned: {bare}"


def test_every_package_the_server_imports_comes_from_the_list():
    pins = _pins()
    reached = _brought_in(pins)
    owners = metadata.packages_distributions()
    missing, direct_only_by_accident = [], []
    for module in sorted(_imported_modules() - OPTIONAL):
        dists = {_norm(d) for d in owners.get(module, [])}
        if not dists:
            missing.append(f"{module}: not installed here")
            continue
        if not dists & reached:
            missing.append(f"{module} ({', '.join(sorted(dists))}): nothing in requirements.txt brings it")
        elif not dists & set(pins):
            direct_only_by_accident.append(f"{module} ({', '.join(sorted(dists))})")
    assert not missing, missing
    # used by the server's own code: pinned by name, not left to whichever package brings it today
    assert not direct_only_by_accident, direct_only_by_accident


def test_the_pinned_versions_are_the_ones_tested_here():
    wrong = []
    for name, version in _pins().items():
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            wrong.append(f"{name}: not installed here")
            continue
        if installed != version:
            wrong.append(f"{name}: pinned {version}, tested with {installed}")
    assert not wrong, wrong


def test_tools_for_building_the_documentation_are_not_installed_for_a_player():
    assert not [name for name in _pins() if name.startswith(("sphinx", "furo", "myst"))]


CONSTRAINTS = ROOT / "constraints.txt"


def test_everything_the_list_brings_in_is_held_at_the_tested_version():
    """requirements.txt names the server's own packages; pip took the newest of everything they need. A trial
    install got 43 of 122 packages newer than the ones tested here, the speech recogniser's engine among them."""
    held = {}
    for line in CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, _, version = line.partition("==")
            held[_norm(name)] = version.strip()
    wrong = []
    for name in sorted(_brought_in(_pins())):
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue                    # a requirement for another platform
        if held.get(name) != installed:
            wrong.append(f"{name}: held {held.get(name)}, tested with {installed}")
    assert not wrong, wrong


def test_setup_installs_with_the_held_versions():
    setup = (ROOT / "setup.bat").read_text(encoding="utf-8")
    assert "-r requirements.txt -c constraints.txt" in setup
