#!/usr/bin/env python3
"""Public-repo redaction audit.

Scans tracked files for secret values and live trigger material that must
never land in this public repo. Allowed: env var names, redacted issue
slugs, public dashboard hostnames. Forbidden: API keys, full DB URLs with
real passwords, Telegram bot tokens, raw bearer auth headers, Telethon
session strings, and private keys.

Exit code 0 == clean. Exit code 1 == at least one finding (or error).

Usage:
    python3 scripts/redaction_audit.py            # scan tracked files
    python3 scripts/redaction_audit.py path/...   # scan named paths
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urlsplit

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_SNIPPET = 80
PLACEHOLDERS = ("changeme", "redacted", "example", "xxxx", "your-", "mystrongpassword")
DB_PLACEHOLDERS = (
    "changeme",
    "redacted",
    "example",
    "xxxxxxxx",
    "mystrongpassword",
    "<password>",
    "<token>",
    "<secret>",
)
LOCAL_DB_CREDENTIALS = ("app:app", "postgres:postgres")
FILES_ABOUT_THE_PATTERNS = (
    "scripts/redaction_audit.py",
    "scripts/pre-commit-secrets-check.sh",
    "tests/test_redaction_audit.py",
    "docs/public-repo-rule.md",
)
SKIPPED_FOLDERS = (".ralphex/", ".worktrees/")
BINARY_FILE = re.compile(
    r"\.(png|jpe?g|gif|webp|ico|pdf|zip|gz|tar|bin|lock|onnx|pkl|woff2?|ttf|otf)$", re.IGNORECASE
)


class Pattern(NamedTuple):
    name: str
    regex: re.Pattern[str]
    description: str


PATTERNS = (
    Pattern(
        "legacy_public_trigger_path",
        re.compile(r"routine-triggers/public/[A-Za-z0-9_-]{8,}"),
        "Legacy routine trigger URL whose public id acts as a shared secret.",
    ),
    Pattern(
        "bearer_literal",
        re.compile(
            r"""(?ix)
            Bearer\s+
            (?![\$<>{])
            [A-Za-z0-9_\-.]{20,}
            """,
        ),
        "Authorization: Bearer <literal>. Use $VAR_NAME instead.",
    ),
    Pattern(
        "db_url_with_password",
        re.compile(
            r"""(?x)
            postgres(?:ql)?(?:\+\w+)?://
            [^\s:'"$<{]+
            :
            [^\s@/'"$<{]+
            @
            [^\s/'"$<{]+
            """,
        ),
        "postgres URL with a literal password. Use $DATABASE_URL or .env.",
    ),
    Pattern(
        "openai_api_key",
        re.compile(r"\bsk-[A-Za-z0-9_\-]{30,}\b"),
        "OpenAI / Anthropic style API key.",
    ),
    Pattern(
        "aws_access_key",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "AWS access key id.",
    ),
    Pattern(
        "slack_bot_token",
        re.compile(r"\bxox[bp]-[A-Za-z0-9\-]{20,}\b"),
        "Slack bot/user token.",
    ),
    Pattern(
        "telegram_bot_token",
        re.compile(r"\b[0-9]{8,12}:[A-Za-z0-9_-]{35,}\b"),
        "Telegram Bot API token (digits:base64).",
    ),
    Pattern(
        "telethon_session_string",
        re.compile(r"\b1[A-Za-z][A-Za-z0-9+/=_-]{80,}\b"),
        "Telethon string-session blob.",
    ),
    Pattern(
        "private_key_block",
        re.compile(r"-----BEGIN (?:RSA |DSA |EC |OPENSSH )?PRIVATE KEY-----"),
        "Inlined private key.",
    ),
    Pattern(
        "secret_reference_uuid",
        re.compile(
            r"""(?ix)
            [a-z0-9_-]*secret(?:[_-]id)?
            \s*[:=]\s*
            ['"]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}
            """,
        ),
        "Secret reference UUID assignment. Reference secrets by name only.",
    ),
)


class Finding(NamedTuple):
    path: str
    line_no: int
    column: int
    pattern: str
    snippet: str

    def format(self) -> str:
        return f"{self.path}:{self.line_no}:{self.column}: {self.pattern} :: {self.snippet}"


def is_placeholder(pattern: str, secret: str) -> bool:
    if pattern != "db_url_with_password":
        return any(token in secret.lower() for token in PLACEHOLDERS)
    url = urlsplit(secret)
    credentials = unquote(f"{url.username}:{url.password}").lower()
    return credentials in LOCAL_DB_CREDENTIALS or any(t in credentials for t in DB_PLACEHOLDERS)


def list_tracked_files() -> list[str]:
    command = ["git", "ls-files"]
    found = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    return found.stdout.splitlines()


def scan_file(rel_path: str) -> list[Finding]:
    try:
        text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    findings = []
    for name, regex, _ in PATTERNS:
        for match in regex.finditer(text):
            secret = match[0]
            if is_placeholder(name, secret):
                continue
            before = text[: match.start()]
            line, column = before.count("\n") + 1, len(before) - before.rfind("\n")
            snippet = secret if len(secret) <= MAX_SNIPPET else f"{secret[:40]}...{secret[-20:]}"
            findings.append(Finding(rel_path, line, column, name, snippet))
    return findings


def scan(paths: list[str]) -> list[Finding]:
    return [
        finding
        for path in paths
        if path not in FILES_ABOUT_THE_PATTERNS
        and not path.startswith(SKIPPED_FOLDERS)
        and not BINARY_FILE.search(path)
        for finding in scan_file(path)
    ]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="Paths to scan. Defaults to all tracked files.")
    parser.add_argument(
        "--list-patterns", action="store_true", help="Print pattern names + descriptions and exit."
    )
    args = parser.parse_args(argv)
    if args.list_patterns:
        for name, _, description in PATTERNS:
            print(f"{name}: {description}")
        return 0

    paths = args.paths or list_tracked_files()
    findings = scan(paths)
    if not findings:
        print(f"redaction-audit: clean ({len(paths)} files scanned)")
        return 0
    print(f"redaction-audit: {len(findings)} finding(s):")
    for finding in findings:
        print(f"  {finding.format()}")
    print("\nForbidden material in tracked files. See docs/public-repo-rule.md.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
