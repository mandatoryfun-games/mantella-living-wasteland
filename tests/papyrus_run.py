"""Runs simple functions of the game scripts (papyrus/*.psc) as they are written, with the game faked by the test.

Covers what small state-keeping functions use: if/elseif/else, while, locals, returns, calls, arrays of strings. The
language ignores case, so everything outside string literals is lower-cased; Debug.Trace lines are left out.
"""
import pathlib
import re
import types

PAPYRUS = pathlib.Path(__file__).resolve().parents[1] / "papyrus"
_DECL = re.compile(r"^(?:bool|int|float|string|actor|objectreference|form|sound)(\[\])?\s+(\w+)\s*(?:=\s*(.*))?$")
_START = re.compile(r"^(?:(?:\w+(?:\[\])?)\s+)?(?:function|event)\s+(\w+)\s*\(([^)]*)\)", re.I)


def _lower_outside_strings(line: str) -> str:
    """Lower case and Python's operators outside string literals; the comment dropped."""
    out = []
    for i, part in enumerate(re.split(r'("[^"]*")', line)):
        if i % 2:
            out.append(part)
            continue
        code, semicolon, _ = part.partition(";")
        code = code.lower()
        code = code.replace("&&", " and ").replace("||", " or ")
        code = re.sub(r"!(?!=)", " not ", code)
        code = re.sub(r"\btrue\b", "True", code)
        code = re.sub(r"\bfalse\b", "False", code)
        code = re.sub(r"\bnone\b", "None", code)
        code = re.sub(r"\bnew string\[(\d+)\]", r'[""] * \1', code)
        code = re.sub(r"\bnew \w+\[0\]", "[]", code)
        code = re.sub(r"\s+as\s+[a-z_]\w*", "", code)              # a cast: the faked value is what it is
        out.append(code)
        if semicolon:
            break
    return "".join(out).strip()


def _functions(script: str) -> dict[str, tuple[list[str], list[str]]]:
    found, name, body, args = {}, None, [], []
    for raw in (PAPYRUS / f"{script}.psc").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if name is None:
            m = _START.match(line)
            if m:
                name = m.group(1).lower()
                args = [a.split("=")[0].split()[-1].lower() for a in m.group(2).split(",") if a.strip()]
                body = []
        elif re.match(r"end(function|event)\b", line, re.I):
            found[name], name = (args, body), None
        else:
            body.append(line)
    return found


class Script:
    """One script object: its variables are attributes (lower case), its functions callable by name."""

    def __init__(self, script: str, **world):
        self._functions = _functions(script)
        self._world = world

    def has(self, function: str) -> bool:
        return function.lower() in self._functions

    def call(self, function: str, *values):
        args, body = self._functions[function.lower()]
        local, lines, depth = set(args), [], 1
        for raw in body:
            line = _lower_outside_strings(raw)
            if not line or line.startswith("debug.trace"):
                continue
            if re.match(r"(endif|endwhile)\b", line):
                depth -= 1
                continue
            if re.match(r"(elseif|else)\b", line):
                depth -= 1
            m = re.match(r"(if|elseif|while)\b\s*(.*)$", line)
            if m:
                word = {"elseif": "elif"}.get(m.group(1), m.group(1))
                lines.append("    " * depth + f"{word} {self._names(m.group(2), local)}:")
                lines.append("    " * (depth + 1) + "pass")
                depth += 1
                continue
            if line == "else":
                lines += ["    " * depth + "else:", "    " * (depth + 1) + "pass"]
                depth += 1
                continue
            d = _DECL.match(line)
            if d:
                value = self._names(d.group(3), local) if d.group(3) else "0"
                local.add(d.group(2))
                line = f"{d.group(2)} = {value}"
            else:
                line = self._names(line, local)
            lines.append("    " * depth + line)
        code = f"def run({', '.join(['this', 'world', *args])}):\n" + "\n".join(lines or ["    pass"])
        scope = {}
        exec(compile(code, function, "exec"), scope)
        return scope["run"](self, types.SimpleNamespace(**self._world), *values)

    def _names(self, code: str, local: set[str]) -> str:
        """Bare names become this script's own, or the faked game's."""
        def one(m):
            name = m.group(0)
            if name in local or name in ("and", "or", "not", "return", "True", "False", "None"):
                return name
            if name in self._functions:
                return f"this.{name}"
            return f"world.{name}" if name in self._world else f"this.{name}"
        parts = re.split(r'("[^"]*")', code)
        return "".join(p if i % 2 else re.sub(r"(?<![\w.])[A-Za-z_]\w*", one, p) for i, p in enumerate(parts))

    def __getattr__(self, name):
        if not name.startswith("_") and name in self.__dict__.get("_functions", {}):
            return lambda *values: self.call(name, *values)
        raise AttributeError(name)
