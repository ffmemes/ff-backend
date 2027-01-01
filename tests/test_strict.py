import importlib.util
import tomllib
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "strict.py"
spec = importlib.util.spec_from_file_location("strict", SCRIPT)
strict = importlib.util.module_from_spec(spec)
spec.loader.exec_module(strict)

LAYERS = {"storage": 0, "tgbot.handlers": 1, "flows": 1}
BLOCK = "\n".join(f"value_{row} = compute({row})" for row in range(strict.DUPLICATE_WINDOW))


def module(source, path="src/storage/sample.py"):
    return strict.parse(path, source)


def codes(source, path="src/storage/sample.py"):
    sample = module(source, path)
    checks = (strict.comments, strict.prose_in_strings, strict.shape)
    found = [finding for check in checks for finding in check(sample)]
    return [f.code for f in (*found, *strict.layering([sample], LAYERS))]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("x = 1  # retry twice\n", ["CMT001"]),
        ("x = f()  # noqa: E501\n", ["CMT001"]),
        ("x = 1\n'''why x is 1'''\n", ["CMT001"]),
        ('"""a\nb\nc\nd"""\n', ["DOC001"]),
        ("q = '''SELECT 1\n-- only fresh rows\nFROM meme'''\n", ["CMT002"]),
        ("q = 'SELECT 1\\n\\n-- fresh\\nFROM meme'\n", ["CMT002"]),
        ("from src.config import a\n__all__ = ['a']\n", ["BRL001"]),
        ("def f(a, b):\n    return g(a, b)\n", ["WRP001"]),
        ("try:\n    f()\nexcept OSError:\n    time.sleep(1)\n", ["RTY001"]),
        ("def f():\n    from src.flows import memes\n", ["LAY001"]),
        ("with contextlib.suppress(Exception):\n    f()\n", ["SUP001"]),
        ("with contextlib.suppress(KeyError):\n    f()\n", []),
        ("class A:\n    def f(self, a):\n        return g(a)\n", ["WRP001"]),
        ("def f():\n    return {'status': 'closed', 'poll': poll}\n", ["RES001"]),
        ("def f():\n    return {'status': POLL_PASSED}\n", ["RES001"]),
        ("def f():\n    return {'status': row['status']}\n", []),
        ("@app.get('/')\ndef f():\n    return {'status': 'ok'}\n", []),
        ("x = 1\n" * (strict.MAX_FILE_LINES + 1), ["SIZ001"]),
        ("t = Table(\n" + "    1,\n" * strict.MAX_FILE_LINES + ")\n", []),
        ("#!/usr/bin/env python\nx = 'a -- b'\n", []),
        ("def f(a, b):\n    return g(b, a)\n", []),
        ("for a in b:\n    f(a)\n    time.sleep(1)\n", []),
    ],
)
def test_rule_reports_the_pattern(source, expected):
    assert codes(source) == expected


@pytest.mark.parametrize(
    ("calls", "reported"),
    [
        ("f(1)", ["b", "c"]),
        ("f(1, 2)", ["c"]),
        ("f(1, c=3)", ["b"]),
        ("f(1, **options)", []),
        ("f(*values)", []),
        ("schedule(f)\nf(1)", []),
        ("", []),
    ],
)
def test_optional_argument_nobody_passes(calls, reported):
    own = module(f"def f(a, b=1, *, c=2):\n    return a + b + c\n\n{calls}\n")
    assert [finding.key.split()[1] for finding in strict.unused_options([own], [])] == reported


def test_optional_argument_passed_by_a_test_or_to_a_method():
    own = module("class A:\n    def f(self, a=1):\n        return a\n")
    test = module("def test():\n    A().f(2)\n", "tests/test_a.py")
    assert list(strict.unused_options([own], [test])) == []


def test_entry_points_do_not_import_each_other():
    assert codes("from src.flows import memes\nmemes.run()\n", "src/tgbot/handlers/a.py") == [
        "LAY001"
    ]
    assert codes("from src.storage import upload\nupload.run()\n", "src/tgbot/handlers/a.py") == []


def test_new_package_needs_a_layer():
    assert codes("x = 1\n", "src/brand_new/a.py") == ["LAY001"]


@pytest.mark.parametrize(
    ("source", "owned"),
    [
        ("update_meme(1, status='ok')", True),
        ("execute(update(meme).where(a).values(status='ok'))", True),
        ("execute(sa.update(meme).values({'status': 'ok'}))", True),
        ("execute(insert(meme).values(a).on_conflict_do_update(set_={'status': 'ok'}))", True),
        ("text('UPDATE meme SET a = 1, status = 2 WHERE id = 3')", True),
        ("text('update public.meme m set status = 2')", True),
        ("treasury_trx.insert().values(amount=1)", True),
        ("send('tgchannelru')", True),
        ("update_meme(1, caption='ok')", False),
        ("text('UPDATE meme SET a = 1 WHERE status = 2')", False),
        ("select(meme).where(meme.c.status == 'ok')", False),
    ],
)
def test_shared_state_is_written_only_by_its_owner(source, owned):
    rules = tomllib.loads((SCRIPT.parents[1] / "pyproject.toml").read_text())
    owners = rules["tool"]["strict"]["owners"]
    assert len(list(strict.ownership([module(source)], owners))) == owned


def test_same_line_in_another_function_is_new():
    old = module("def f():\n    try_it()\n", "a.py")
    new = module("def g():\n    try_it()\n", "b.py")
    raw = [finding(path=path, code="BLE001", key="")._replace(line=2) for path in ("a.py", "b.py")]
    modules = {"a.py": old, "b.py": new}
    before, after = (strict.with_key(item, modules) for item in raw)
    assert strict.new_findings([after], [before]) == [after]


def test_copied_block_is_reported_in_both_places():
    copies = [module(BLOCK, "src/storage/a.py"), module(BLOCK, "src/storage/b.py")]
    assert [f.path for f in strict.duplicates(copies)] == ["src/storage/a.py", "src/storage/b.py"]


def finding(path="a.py", code="CMT001", message="m", key="# old"):
    return strict.Finding(path, 1, code, message, key)


def test_old_debt_and_moved_code_pass():
    assert strict.new_findings([finding(path="b.py")], [finding()]) == []


def test_swapping_one_comment_for_another_fails():
    fresh = finding(key="# new excuse")
    assert strict.new_findings([fresh], [finding()]) == [fresh]


def test_second_copy_of_old_debt_fails():
    assert len(strict.new_findings([finding(), finding(path="b.py")], [finding()])) == 1


def test_oversized_function_may_only_shrink():
    before, smaller, bigger = (
        finding(code="C901", message=f"too complex ({size} > 10)", key="f") for size in (15, 14, 16)
    )
    assert strict.new_findings([smaller], [before]) == []
    assert strict.new_findings([bigger], [before]) == [bigger]
