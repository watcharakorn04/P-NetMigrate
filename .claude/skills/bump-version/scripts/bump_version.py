"""Bump NetMigrate's web.ASSET_VERSION and every place that must match it.

Usage (from the repository root):
    .venv/Scripts/python .claude/skills/bump-version/scripts/bump_version.py [NEW] [--dry-run]

NEW defaults to the current version with the patch number + 1. Changes:
  * backend/web.py            ASSET_VERSION = "<new>"
  * tests/**/*.py, tests/js/*.js   every exact occurrence of the old version
  * CLAUDE.md, README.md, frontend/README.md   only the lines that state the *current* version
    (history markers such as "(v0.6.25, ringOrder ...)" are left alone and listed for review)
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
WEB = ROOT / "backend" / "web.py"
VERSION_RE = re.compile(r'^ASSET_VERSION = "(\d+)\.(\d+)\.(\d+)"\r?$', re.M)

# Doc lines that state the current version: (file, substring identifying the line).
DOC_MARKERS = [
    ("CLAUDE.md", 'ASSET_VERSION = "'),
    ("CLAUDE.md", "Bump `web.ASSET_VERSION`"),
    ("CLAUDE.md", "grep -rn '"),
    ("README.md", "สถานะ:"),
    ("README.md", "web.ASSET_VERSION"),
    ("frontend/README.md", "# Frontend:"),
    ("frontend/README.md", "asset_v"),
    ("frontend/README.md", "ปัจจุบัน"),
]
SCAN_SUFFIXES = {".py", ".js", ".html", ".md", ".json", ".txt"}
SKIP_DIRS = {".venv", ".git", "node_modules", ".claude", "__pycache__", ".pytest_cache"}


def read(path: Path) -> str:
    with path.open(encoding="utf-8", newline="") as f:
        return f.read()


PENDING: dict[Path, str] = {}


def write(path: Path, text: str, dry: bool) -> None:
    PENDING[path] = text
    if not dry:
        with path.open("w", encoding="utf-8", newline="") as f:
            f.write(text)


def current(path: Path) -> str:
    """The file as it is (or, in a dry run, as it would be) after the bump."""
    return PENDING[path] if path in PENDING else read(path)


def version_pattern(v: str) -> re.Pattern[str]:
    return re.compile(r"(?<![\d.])" + re.escape(v) + r"(?![\d])(?!\.\d)")


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    args = [a for a in argv if not a.startswith("--")]

    m = VERSION_RE.search(read(WEB))
    if not m:
        print("ERROR: ASSET_VERSION line not found in backend/web.py")
        return 2
    old_t = tuple(int(x) for x in m.groups())
    old = ".".join(map(str, old_t))
    if args:
        new = args[0].lstrip("v")
        if not re.fullmatch(r"\d+\.\d+\.\d+", new):
            print(f"ERROR: '{new}' is not MAJOR.MINOR.PATCH")
            return 2
    else:
        new = f"{old_t[0]}.{old_t[1]}.{old_t[2] + 1}"
    if tuple(int(x) for x in new.split(".")) <= old_t:
        print(f"ERROR: new version {new} must be greater than {old}")
        return 2

    pat = version_pattern(old)
    changed: dict[str, int] = {}

    # 1. backend/web.py
    text = read(WEB)
    write(WEB, text.replace(f'ASSET_VERSION = "{old}"', f'ASSET_VERSION = "{new}"', 1), dry)
    changed["backend/web.py"] = 1

    # 2. tests: every exact occurrence
    for path in sorted((ROOT / "tests").rglob("*")):
        if path.suffix not in {".py", ".js"} or not path.is_file():
            continue
        text = read(path)
        new_text, n = pat.subn(new, text)
        if n:
            write(path, new_text, dry)
            changed[path.relative_to(ROOT).as_posix()] = n

    # 3. docs: only marked lines
    unmatched = []
    for rel, marker in DOC_MARKERS:
        path = ROOT / rel
        if not path.exists():
            unmatched.append((rel, marker))
            continue
        lines = current(path).splitlines(keepends=True)
        hits = 0
        for i, line in enumerate(lines):
            if marker in line and pat.search(line):
                lines[i] = pat.sub(new, line)
                hits += 1
        if hits:
            write(path, "".join(lines), dry)
            changed[rel] = changed.get(rel, 0) + hits
        else:
            unmatched.append((rel, marker))

    print(f"{'DRY RUN: ' if dry else ''}ASSET_VERSION {old} -> {new}")
    for rel, n in changed.items():
        print(f"  changed  {rel}  ({n})")
    for rel, marker in unmatched:
        print(f"  WARNING  no current-version line found in {rel} for marker {marker!r} (doc drift?)")

    # 4. what still mentions the old version (history markers, reports): for human review
    left = []
    for path in ROOT.rglob("*"):
        if path.suffix not in SCAN_SUFFIXES or not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        rel = path.relative_to(ROOT).as_posix()
        try:
            for no, line in enumerate(current(path).splitlines(), 1):
                if pat.search(line):
                    left.append(f"  {rel}:{no}: {line.strip()[:140]}")
        except UnicodeDecodeError:
            continue
    if left:
        print(f"{'Would still' if dry else 'Still'} mention {old} (review; history markers and reports are expected to stay):")
        print("\n".join(left))
    else:
        print(f"No other mention of {old} left.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
