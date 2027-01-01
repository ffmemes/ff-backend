# Code rules

`python scripts/strict.py` compares your change with the base commit and fails on every new
finding. Old debt passes until you touch that line. A file or function over a limit may only shrink.

| Command | Result |
|---|---|
| `python scripts/strict.py` | new findings as `file:line CODE message`, or `STRICT OK` |
| `python scripts/strict.py --brief` | what the change adds and removes, plus the review questions below |
| `python scripts/strict.py --debt` | all remaining debt by rule and by file |
| `python scripts/strict.py --own-rules` | judge by the rules you are editing |

The rules come from the base commit, so editing them does not make the same pull request pass.
If a rule is wrong for a real case, change it in a separate pull request and say why there.
Settings: `ruff-strict.toml`, `[tool.mypy]` and `[tool.strict]` in `pyproject.toml`.

## Rules

| Code | Catches | Real fix | Not a fix |
|---|---|---|---|
| CMT001 | any comment, `noqa`, `type: ignore`, bare string | change the code that needed the comment: a name, a constant, a type, a database constraint. A decision goes to `docs/adr/` | moving the text into a docstring, a log line or a variable name |
| CMT002 | comment inside SQL | name the CTE or the column | |
| DOC001 | docstring over 3 lines | one sentence on what the caller gets; the reason goes to `docs/adr/` | |
| LAY001 | import against the layers in `[tool.strict]`; Telegram handlers, Prefect flows and admin routes do not import each other | move the shared function into the domain package below both | an import inside a function (also caught) |
| OWN001 | a write to shared state outside its owner in `[[tool.strict.owners]]`: meme status, source status, payouts, the meme queue, channel names | a named function in the owner module; create the module if it is not there yet | |
| DUP001 | the same 10 lines twice | one function; for SQL, one query with a parameter | reordering lines |
| WRP001 | function that only passes its arguments on | call the target | |
| BRL001 | module that only re-exports | import from the source module | |
| RTY001 | `sleep` inside `except` | the retry helper of that resource, for Telegram `src/tgbot/telegram_retry.py` | recursion |
| SUP001 | `suppress(Exception)` | suppress the exact exception | |
| SIZ001 | file over 500 lines, table definitions not counted | split by responsibility | `utils.py`, `part2.py` |
| RES001 | outcome returned as a dict with a `status` or `outcome` string | one frozen dataclass per outcome, a `type Result = A \| B` union, `match` at the caller; mypy then reports a forgotten case (`exhaustive-match`) | an enum next to fields that are sometimes `None` |
| OPT001 | optional argument nobody passes, tests included | delete it or make it a constant | passing it once from a test |
| DEAD001 | code used only by tests or by nothing | delete it | calling it once |
| BLE001, S110 | swallowed exception | catch the exact exception, or `logger.exception(...)` and re-raise | |
| C901, PLR09xx | too many branches, arguments, statements | a table, a dataclass, or two functions with separate jobs | splitting into `_part1` and `_part2` |
| S608 | SQL built from strings | bind parameters; SQLAlchemy expressions for structure | hiding the string in `text()` |
| RUF006 | `asyncio.create_task` without a reference, so Python may drop the task halfway | await it, or keep the reference | |
| DTZ003 | `utcnow()` | `datetime.now(UTC)`; drop the timezone only where a naive column is written | |
| `mypy:unreachable`, `redundant-expr`, `truthy-bool` | a guard against a state the types already exclude | delete the guard; if the state is real, fix the type | |
| `mypy:*` | missing, wrong or `Any` types | a dataclass or `TypedDict` for a row; check `update.effective_user` for `None` once at the top of a handler | `cast`, `Any` |

Everything else is ruff's own message: `ruff rule <CODE>` explains it.

## Review questions

You review one change. The linter already covered style, types, duplicates and layers: skip those.
Read the diff and the code around it, then answer:

1. Does it need to exist? Name what gets better for a user, a metric or an operator. If nothing does, ask to delete it.
2. Does the repository, the standard library, PostgreSQL, python-telegram-bot, Prefect or redis-py already do it? Name the function.
3. For each new definition used once: is the code shorter without it?
4. For each new setting: who changes it, and when? If nobody, it is a constant.
5. What happens on the second run? Telegram repeats updates, Prefect repeats jobs, a deploy kills the process halfway. Two users or two updates at once count too.
6. Where does a failure show up? A returned `None`, `False` or empty list that the caller cannot tell from success is a finding.
7. Which rule lives only in call order, a name or a string value? Can a type, an enum or a database constraint hold it?
8. Did an explanation move somewhere else (docstring, log, long name, pull request text) while the problem stayed?
9. If it ends an experiment, is the losing code gone?

Report `PASS` or `FAIL`. For every finding give `file:line`, the input or event that breaks it, and
the smaller code that replaces it. No findings without a trigger. No praise.
