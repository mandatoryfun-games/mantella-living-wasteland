"""What the server says to a player names the things that exist. Settings are on the server's pages (config.ini is
read in once and set aside), and the server runs from start.bat, not Mantella.exe: an error that said to fix the
'model' setting in config.ini sent a player to a file that is not there."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STALE = ("config.ini", "Mantella.exe")
# the one-time import of an old install's config.ini: these are about that very file
ABOUT_THE_OLD_FILE = (
    "config.ini could not be read",
    "Settings read in from config.ini and stored",
    "config.ini was read in but could not be set aside",
    "previous Mantella.exe runtime folder(s) found",      # only ever written by the old packaged .exe
    "_MEIxxxxxx",                                         # the clean-up setting for that .exe's folders
)
# the old stand-alone editor and a wiki prompt tool: never started by the server
NOT_THE_SERVER = {"config_editor.py", "create_wiki_prompts.py"}


def _texts(tree):
    """Every string in the code, docstrings left out."""
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                docstrings.add(id(first.value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node.lineno, node.value


def test_no_message_or_setting_names_a_file_or_program_that_is_gone():
    found = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        if path.name in NOT_THE_SERVER:
            continue
        for line, text in _texts(ast.parse(path.read_text(encoding="utf-8"))):
            if text.strip() in STALE:
                continue                    # the file name itself, in the code that reads the old file in
            if any(word in text for word in STALE) and not any(ok in text for ok in ABOUT_THE_OLD_FILE):
                found.append(f"{path.relative_to(ROOT)}:{line}: {text.strip()[:90]}")
    assert not found, "\n".join(found)
