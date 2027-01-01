"""Fail when a change adds a code-quality finding that its base commit does not have.

Rules, fixes and the review questions: docs/code-rules.md.
"""

import argparse
import ast
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tokenize
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
from pathlib import Path
from typing import NamedTuple, TypeGuard

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
CACHE = ROOT / ".cache" / "strict"
OWN_SCOPE = ("src", "scripts")
RUFF_SCOPE = ("src", "scripts", "tests")
MAX_FILE_LINES = 500
MAX_DOCSTRING_LINES = 3
DUPLICATE_WINDOW = 10
EXCESS = re.compile(r"\((\d+) > (\d+)\)")
DEFINITION = re.compile(r"(?:async )?(?:def|class) \w+")
SQL_COMMENT = re.compile(r"(?m)(?:^|\s)--\s+\S|/\*")
SQL_KEYWORD = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE|WITH|WHERE|FROM)\b")
BLIND_SUPPRESS = re.compile(r"(?:contextlib\.)?suppress\(.*\b(?:Base)?Exception\b")
VULTURE_IGNORES = (
    "--ignore-names=model_config",
    "--ignore-decorators=@app.*,@router.*,@event.*,@field_validator,@model_validator",
)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFINITIONS = (ast.ClassDef, *FUNCTIONS)


class Finding(NamedTuple):
    path: str
    line: int
    code: str
    message: str
    key: str

    @property
    def excess(self) -> int:
        found = EXCESS.search(self.message)
        return int(found[1]) if found else 1

    def __str__(self) -> str:
        return f"{self.path}:{self.line} {self.code} {self.message}"


class Module(NamedTuple):
    path: str
    name: str
    source: str
    lines: list[str]
    tree: ast.Module
    scopes: dict[int, str]


def load(tree: Path, scope: tuple[str, ...]) -> list[Module]:
    modules = []
    for file in sorted(itertools.chain.from_iterable((tree / d).rglob("*.py") for d in scope)):
        path = file.relative_to(tree).as_posix()
        modules.append(parse(path, file.read_text(encoding="utf-8-sig")))
    return modules


def parse(path: str, source: str) -> Module:
    name = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
    tree = ast.parse(source, path)
    owners = (node for node in ast.walk(tree) if isinstance(node, DEFINITIONS))
    scopes = {row: n.name for n in owners for row in range(n.lineno, (n.end_lineno or 0) + 1)}
    return Module(path, name, source, source.removesuffix("\n").split("\n"), tree, scopes)


def docstring_nodes(tree: ast.Module) -> set[int]:
    owners = (n for n in ast.walk(tree) if isinstance(n, (ast.Module, *DEFINITIONS)))
    return {id(n.body[0].value) for n in owners if ast.get_docstring(n) is not None}


def comments(module: Module) -> Iterator[Finding]:
    for token in tokenize.generate_tokens(io.StringIO(module.source).readline):
        if token.type == tokenize.COMMENT and not token.string.startswith("#!"):
            message = "comment: fix the code that needs it, or move the reason to docs/adr/"
            yield Finding(module.path, token.start[0], "CMT001", message, token.string)


def prose_in_strings(module: Module) -> Iterator[Finding]:
    docstrings = docstring_nodes(module.tree)
    statements = {id(n.value) for n in ast.walk(module.tree) if isinstance(n, ast.Expr)}
    for node in ast.walk(module.tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        size = len(node.value.strip().splitlines())
        if id(node) in docstrings and size > MAX_DOCSTRING_LINES:
            message = f"docstring is too long ({size} > {MAX_DOCSTRING_LINES}): use docs/adr/"
            yield Finding(module.path, node.lineno, "DOC001", message, node.value[:80])
        if id(node) in statements - docstrings:
            message = "bare string used as a comment"
            yield Finding(module.path, node.lineno, "CMT001", message, node.value)
        for match in SQL_COMMENT.finditer(node.value) if SQL_KEYWORD.search(node.value) else ():
            above = node.value[: match.end()].count("\n")
            line = min(node.lineno + above, node.end_lineno or node.lineno)
            message = "comment inside SQL: name the CTE or column instead"
            yield Finding(module.path, line, "CMT002", message, node.value.splitlines()[above])


def shape(module: Module) -> Iterator[Finding]:
    tables = [
        node
        for node in module.tree.body
        if isinstance(node, ast.Assign) and ast.unparse(node.value).startswith("Table(")
    ]
    size = len(module.lines) - sum((t.end_lineno or 0) - t.lineno + 1 for t in tables)
    if size > MAX_FILE_LINES:
        message = f"file is too long ({size} > {MAX_FILE_LINES}): split it by responsibility"
        yield Finding(module.path, 1, "SIZ001", message, module.path)
    exported = [n for n in module.tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    code = module.tree.body[1:] if ast.get_docstring(module.tree) else module.tree.body
    defined = [node for node in code if node not in exported]
    if exported and all(ast.unparse(n).startswith("__all__ =") for n in defined):
        names = sum(len(node.names) for node in exported)
        message = f"module only re-exports names ({names} > 0): import the source"
        yield Finding(module.path, 1, "BRL001", message, module.path)
    for node in ast.walk(module.tree):
        if isinstance(node, FUNCTIONS) and (target := passes_through(node)):
            message = f"`{node.name}` only calls `{target}` with its own arguments: call it"
            yield Finding(module.path, node.lineno, "WRP001", message, node.name)
        if isinstance(node, ast.ExceptHandler) and sleeps(node):
            message = "sleep in except is a hand-written retry: use one shared retry helper"
            yield Finding(module.path, node.lineno, "RTY001", message, ast.unparse(node))
        if isinstance(node, ast.Call) and BLIND_SUPPRESS.match(ast.unparse(node)):
            message = "suppress(Exception) hides every failure: name the exact error"
            yield Finding(module.path, node.lineno, "SUP001", message, "")
        if isinstance(node, FUNCTIONS) and not node.decorator_list:
            for outcome in filter(returns_status, ast.walk(node)):
                message = "outcome as a dict with a status string: one dataclass per outcome"
                yield Finding(module.path, outcome.lineno, "RES001", message, "")


def passes_through(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str | None:
    body = node.body[1:] if ast.get_docstring(node) else node.body
    if node.decorator_list or len(body) != 1 or not isinstance(body[0], (ast.Return, ast.Expr)):
        return None
    call = body[0].value
    call = call.value if isinstance(call, ast.Await) else call
    if not isinstance(call, ast.Call):
        return None
    arguments = (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
    own = [a.arg for a in arguments if a.arg not in {"self", "cls"}]
    given = [ast.unparse(value) for value in (*call.args, *(k.value for k in call.keywords))]
    return ast.unparse(call.func) if own and own == given else None


def returns_status(node: ast.AST) -> TypeGuard[ast.Return]:
    if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Dict):
        return False
    pairs = zip(node.value.keys, node.value.values, strict=True)
    return any(
        isinstance(key, ast.Constant)
        and key.value in {"status", "outcome"}
        and isinstance(value, (ast.Constant, ast.Name))
        for key, value in pairs
    )


def name_of(node: ast.AST) -> str:
    return node.id if isinstance(node, ast.Name) else getattr(node, "attr", "")


def optional_arguments(node: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[tuple[int, str]]:
    positional = [*node.args.posonlyargs, *node.args.args]
    bound = bool(positional) and positional[0].arg in {"self", "cls"}
    required = len(positional) - len(node.args.defaults)
    for index, argument in enumerate(positional[required:], required - bound):
        yield index, argument.arg
    for argument, default in zip(node.args.kwonlyargs, node.args.kw_defaults, strict=True):
        if default is not None:
            yield sys.maxsize, argument.arg


def unused_options(modules: list[Module], tests: list[Module]) -> Iterator[Finding]:
    nodes = [node for module in (*modules, *tests) for node in ast.walk(module.tree)]
    calls: defaultdict[str, list[ast.Call]] = defaultdict(list)
    for node in nodes:
        if isinstance(node, ast.Call):
            calls[name_of(node.func)].append(node)
    called = {id(call.func) for group in calls.values() for call in group}
    names = (node for node in nodes if isinstance(node, (ast.Name, ast.Attribute)))
    passed_around = {name_of(node) for node in names if id(node) not in called}
    functions = [
        (module, node)
        for module in modules
        for node in ast.walk(module.tree)
        if isinstance(node, FUNCTIONS) and not node.decorator_list
    ]
    defined = Counter(node.name for _, node in functions)
    for module, node in functions:
        uses = calls[node.name]
        unpacked = any(
            isinstance(value, ast.Starred) for call in uses for value in call.args
        ) or any(keyword.arg is None for call in uses for keyword in call.keywords)
        if not uses or unpacked or defined[node.name] > 1 or node.name in passed_around:
            continue
        given = {keyword.arg for call in uses for keyword in call.keywords}
        longest = max(len(call.args) for call in uses)
        for index, name in optional_arguments(node):
            if index >= longest and name not in given:
                message = f"nobody passes `{name}` to `{node.name}`: make it a constant"
                yield Finding(module.path, node.lineno, "OPT001", message, f"{node.name} {name}")


def sleeps(node: ast.AST) -> bool:
    calls = (ast.unparse(n.func) for n in ast.walk(node) if isinstance(n, ast.Call))
    return any(call.endswith("sleep") for call in calls)


def imported(module: Module, known: set[str]) -> Iterator[tuple[int, str]]:
    for node in ast.walk(module.tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            children = {f"{node.module}.{alias.name}" for alias in node.names}
            targets = {child if child in known else node.module for child in children}
            yield from ((node.lineno, target) for target in sorted(targets))


def layer_of(name: str, layers: dict[str, int]) -> str | None:
    parts = name.removeprefix("src.").split(".")
    prefixes = (".".join(parts[:size]) for size in range(len(parts), 0, -1))
    return next((prefix for prefix in prefixes if prefix in layers), None)


def package_edges(modules: list[Module], layers: dict[str, int]) -> Iterator[tuple[str, ...]]:
    known = {module.name for module in modules}
    for module in modules:
        if not module.name.startswith("src."):
            continue
        for line, target in imported(module, known):
            if target.startswith("src."):
                here, there = layer_of(module.name, layers), layer_of(target, layers)
                yield module.path, str(line), target, here or "", there or ""


def layering(modules: list[Module], layers: dict[str, int]) -> Iterator[Finding]:
    for module in modules:
        placed = not module.name.startswith("src.") or layer_of(module.name, layers)
        if not placed and module.tree.body:
            message = "module has no layer: add it to [tool.strict] layers in pyproject.toml"
            yield Finding(module.path, 1, "LAY001", message, module.name)
    for path, line, target, here, there in package_edges(modules, layers):
        if here and there and here != there and layers[here] <= layers[there]:
            message = f"`{here}` must not import `{there}`: move the shared code below both"
            yield Finding(path, int(line), "LAY001", message, f"{here} -> {target}")


def ownership(modules: list[Module], owners: list[dict[str, str]]) -> Iterator[Finding]:
    for module in modules:
        rules = [rule for rule in owners if rule["module"] != module.path]
        found = {}
        for node in ast.walk(module.tree) if module.name.startswith("src.") else ():
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                matches, text = re.search, " ".join(node.value.split())
            elif isinstance(node, ast.Call):
                matches, text = re.match, ast.unparse(node)
            else:
                continue
            for rule in rules:
                if matches(rule["pattern"], text):
                    message = f"{rule['what']} belongs to {rule['module']}: call a function there"
                    found[Finding(module.path, node.lineno, "OWN001", message, "")] = None
        yield from found


def duplicates(modules: list[Module]) -> Iterator[Finding]:
    places: defaultdict[str, list[tuple[Module, int]]] = defaultdict(list)
    for module in modules:
        skipped = {
            row
            for node in ast.walk(module.tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for row in range(node.lineno, (node.end_lineno or node.lineno) + 1)
        }
        rows = [
            (row, text.strip())
            for row, text in enumerate(module.lines, 1)
            if row not in skipped and re.search(r"\w", text) and not text.lstrip().startswith("#")
        ]
        for start in range(len(rows) - DUPLICATE_WINDOW + 1):
            window = rows[start : start + DUPLICATE_WINDOW]
            places["\n".join(text for _, text in window)].append((module, window[0][0]))
    for key, copies in places.items():
        for index, (module, line) in enumerate(copies if len(copies) > 1 else []):
            other, other_line = copies[index - 1]
            message = f"same {DUPLICATE_WINDOW} lines as {other.path}:{other_line}: extract them"
            yield Finding(module.path, line, "DUP001", message, key)


def run(tree: Path, *command: str) -> str:
    argv = [sys.executable, "-m", *command]
    done = subprocess.run(argv, cwd=tree, capture_output=True, text=True, check=False)
    if done.returncode not in {0, 1, 3}:
        sys.exit(f"{' '.join(command)}\n{done.stdout[-2000:]}{done.stderr[-2000:]}")
    return done.stdout


def ruff(tree: Path, rules: Path) -> Iterator[Finding]:
    config = str(rules / "ruff-strict.toml")
    flags = ("--ignore-noqa", "--no-cache", "--output-format", "json", "--config", config)
    for hit in json.loads(run(tree, "ruff", "check", *RUFF_SCOPE, *flags)):
        path = Path(hit["filename"]).resolve().relative_to(tree.resolve()).as_posix()
        yield Finding(path, hit["location"]["row"], hit["code"], hit["message"], "")


def mypy(tree: Path, rules: Path) -> Iterator[Finding]:
    found = run(tree, "mypy", "src", "--config-file", str(rules / "pyproject.toml"))
    for path, line, message, code in re.findall(
        r"(?m)^(\S+?):(\d+): error: (.+)  \[(.+)\]$", found
    ):
        yield Finding(path, int(line), f"mypy:{code}", message, "")


def vulture(tree: Path, rules: Path, modules: list[Module]) -> Iterator[Finding]:
    texts = (n.value for m in modules for n in ast.walk(m.tree) if isinstance(n, ast.Constant))
    queries = (text for text in texts if isinstance(text, str) and SQL_KEYWORD.search(text))
    alive = {word for query in queries for word in re.findall(r"\w+", query)}
    fields = {
        (module.path, str(field.lineno))
        for module in modules
        for node in ast.walk(module.tree)
        if isinstance(node, ast.ClassDef) and module.path != "src/config.py"
        for field in node.body
        if isinstance(field, ast.AnnAssign)
    }
    flags = ("--min-confidence", "60", "--config", str(rules / "pyproject.toml"))
    found = run(tree, "vulture", *OWN_SCOPE, *flags, *VULTURE_IGNORES)
    pattern = r"(?m)^(\S+?):(\d+): (.+ '(.+)') \(\d+% confidence\)$"
    for path, line, message, name in re.findall(pattern, found):
        if name not in alive and (path, line) not in fields:
            yield Finding(path, int(line), "DEAD001", f"{message}: delete it", message)


def with_key(finding: Finding, modules: dict[str, Module]) -> Finding:
    if finding.key:
        return finding
    module = modules[finding.path]
    text = module.lines[finding.line - 1].strip()
    detail = EXCESS.sub("", finding.message) if DEFINITION.match(text) else text
    return finding._replace(key=f"{module.scopes.get(finding.line, '')}: {detail}")


def layer_ranks(config: dict[str, list[list[str]]]) -> dict[str, int]:
    return {name: rank for rank, names in enumerate(config["layers"]) for name in names}


def collect(tree: Path, rules: Path) -> list[Finding]:
    config = tomllib.loads((rules / "pyproject.toml").read_text())["tool"]["strict"]
    layers = layer_ranks(config)
    modules = load(tree, OWN_SCOPE)
    tests = load(tree, ("tests",))
    by_path = {module.path: module for module in (*modules, *tests)}
    checks = (comments, prose_in_strings, shape)
    own = (finding for module in modules for check in checks for finding in check(module))
    crossed = (
        *layering(modules, layers),
        *ownership(modules, config["owners"]),
        *unused_options(modules, tests),
    )
    found = itertools.chain(own, crossed, duplicates(modules))
    tools = itertools.chain(ruff(tree, rules), mypy(tree, rules), vulture(tree, rules, modules))
    return [with_key(finding, by_path) for finding in itertools.chain(found, tools)]


def new_findings(head: list[Finding], base: list[Finding]) -> list[Finding]:
    before: defaultdict[tuple[str, str], list[int]] = defaultdict(list)
    for finding in base:
        before[finding.code, finding.key].append(finding.excess)
    fresh = []
    for finding in sorted(head, key=lambda f: -f.excess):
        allowed = before[finding.code, finding.key]
        if allowed and max(allowed) >= finding.excess:
            allowed.remove(max(allowed))
        else:
            fresh.append(finding)
    shown: list[Finding] = []
    for finding in sorted(fresh):
        last = shown[-1] if shown else None
        run = last and last.code == finding.code == "DUP001" and last.path == finding.path
        if not run:
            shown.append(finding)
    return shown


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def base_tree(ref: str) -> Path:
    commit = git("merge-base", "HEAD", ref).strip()
    target = CACHE / commit
    if not target.exists():
        shutil.rmtree(CACHE, ignore_errors=True)
        archive = subprocess.run(
            ["git", "archive", commit], cwd=ROOT, capture_output=True, check=True
        )
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            tar.extractall(CACHE / "partial", filter="data")
        (CACHE / "partial").rename(target)
    return target


def follow_renames(findings: list[Finding], commit: str) -> list[Finding]:
    renames = git("diff", "-M", "--diff-filter=R", "--name-status", commit).splitlines()
    moved = dict(row.split("\t")[1:] for row in renames)
    return [finding._replace(key=moved.get(finding.key, finding.key)) for finding in findings]


def debt(findings: list[Finding]) -> str:
    codes = Counter(f.code for f in findings).most_common()
    files = Counter(f.path for f in findings if f.path.startswith("src/")).most_common(15)
    rows = [f"{count:6} {name}" for name, count in (*codes, *files)]
    return "\n".join([f"{len(findings)} findings", *rows])


def surface(tree: Path, layers: dict[str, int]) -> set[str]:
    modules = load(tree, OWN_SCOPE)
    nodes = ((module, node) for module in modules for node in ast.walk(module.tree))
    settings = re.findall(r"(?m)^    ([A-Z_]+):", (tree / "src/config.py").read_text())
    packages = "\n".join(file.read_text() for file in (tree / "requirements").glob("*.txt"))
    return {
        *(f"file {module.path}" for module in modules),
        *(f"definition {n.name} in {m.path}" for m, n in nodes if isinstance(n, DEFINITIONS)),
        *(f"import {here} -> {there}" for *_, here, there in package_edges(modules, layers)),
        *(f"setting {name}" for name in settings),
        *(f"requirement {row}" for row in packages.splitlines() if row),
    }


def brief(base: Path) -> str:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["strict"]
    old, new = (surface(tree, layer_ranks(config)) for tree in (base, ROOT))
    sources = [[module.source for module in load(tree, OWN_SCOPE)] for tree in (base, ROOT)]
    before, after = (sum(source.count("\n") for source in side) for side in sources)
    uses = Counter(re.findall(r"\w+", "\n".join(sources[1])))
    added = [
        f"+ {fact} (used {uses[fact.split()[1]] - 1}x)"
        if fact.startswith("definition")
        else f"+ {fact}"
        for fact in sorted(new - old)
    ]
    removed = [f"- {fact}" for fact in sorted(old - new)]
    questions = (ROOT / "docs/code-rules.md").read_text().split("## Review questions\n")[1]
    size = f"src and scripts: {before} -> {after} lines ({after - before:+})"
    return "\n".join([size, *added, *removed, "", questions.strip()])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/production", help="commit to compare with")
    parser.add_argument("--debt", action="store_true", help="count every finding in the tree")
    parser.add_argument("--brief", action="store_true", help="print facts for an AI reviewer")
    parser.add_argument("--own-rules", action="store_true", help="judge by the edited rules")
    args = parser.parse_args()
    if missing := [name for name in ("ruff", "mypy", "vulture") if find_spec(name) is None]:
        sys.exit(f"missing {', '.join(missing)}: pip install -r requirements/dev.txt")
    if args.debt:
        print(debt(collect(ROOT, ROOT)))
        return
    base = base_tree(args.base)
    if args.brief:
        print(brief(base))
        return
    judge = base / "scripts" / "strict.py"
    if judge.exists() and not args.own_rules and Path(__file__).resolve() != judge.resolve():
        command = [sys.executable, str(judge), "--base", args.base]
        sys.exit(subprocess.run(command, cwd=ROOT, check=False).returncode)
    rules = base if judge.exists() and not args.own_rules else ROOT
    with ThreadPoolExecutor() as pool:
        head, old = pool.map(lambda tree: collect(tree, rules), (ROOT, base))
    if fresh := new_findings(head, follow_renames(old, base.name)):
        print(*fresh, sep="\n")
        sys.exit(f"STRICT FAILED: {len(fresh)} new findings. Fixes: docs/code-rules.md")
    print("STRICT OK: no new findings")


if __name__ == "__main__":
    main()
