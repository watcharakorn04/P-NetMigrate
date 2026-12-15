"""Read-only facts about NetMigrate deployments, for an EVE-NG lab report.

Usage (from the repository root):
    .venv/Scripts/python .claude/skills/lab-report/scripts/deploy_facts.py            # last 20 deployments
    .venv/Scripts/python .claude/skills/lab-report/scripts/deploy_facts.py 12 13 14   # details for these ids
    ... --db path/to/netmigrate.db                                                     # another DB file

The database is opened read-only. Every printed line is checked with secret_stripper.contains_secret and
replaced by "(credential line, removed)" if it matches, so no credential reaches the report.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from backend.core.secret_stripper import contains_secret  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass


def safe(text: str) -> str:
    return "(credential line, removed)" if text and contains_secret(text) else text


def connect(db: Path) -> sqlite3.Connection:
    if not db.exists():
        sys.exit(f"ERROR: {db} not found (set --db, or check DATABASE_URL in .env)")
    con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def errors(log: list[dict]) -> int:
    return sum(1 for e in log if e.get("level") == "ERROR")


def listing(con: sqlite3.Connection) -> None:
    rows = con.execute(
        "SELECT id, created_at, device_name, host, vendor, mode, status, commands_json, log_json "
        "FROM deployments ORDER BY id DESC LIMIT 20"
    ).fetchall()
    print("id | created_at | device | host | vendor | mode | status | commands | ERROR lines")
    for r in rows:
        print(
            f"{r['id']} | {r['created_at']} | {r['device_name']} | {r['host']} | {r['vendor']} | {r['mode']} | "
            f"{r['status']} | {len(json.loads(r['commands_json']))} | {errors(json.loads(r['log_json']))}"
        )


def detail(con: sqlite3.Connection, dep_id: int) -> None:
    r = con.execute("SELECT * FROM deployments WHERE id = ?", (dep_id,)).fetchone()
    if r is None:
        print(f"\n## deployment {dep_id}: not found")
        return
    commands = json.loads(r["commands_json"])
    removed = json.loads(r["removed_json"])
    log = json.loads(r["log_json"])
    print(f"\n## deployment {dep_id}")
    print(f"created {r['created_at']}  finished {r['finished_at']}")
    print(f"device {r['device_name']} ({r['host']}), vendor {r['vendor']}, mode {r['mode']}, status {r['status']}")
    if r["conversion_id"]:
        c = con.execute(
            "SELECT direction, requested_mode, effective_mode, coverage_percent, count_rule, count_ai, "
            "count_system, count_unconverted, count_not_needed FROM conversions WHERE id = ?",
            (r["conversion_id"],),
        ).fetchone()
        if c:
            print(
                f"conversion {r['conversion_id']}: {c['direction']}, mode {c['requested_mode']} -> "
                f"{c['effective_mode']}, coverage {c['coverage_percent']}%, rule {c['count_rule']}, "
                f"ai {c['count_ai']}, system {c['count_system']}, unconverted {c['count_unconverted']}, "
                f"not_needed {c['count_not_needed']}"
            )
    print(f"\ncommands sent/planned ({len(commands)}):")
    for i, cmd in enumerate(commands, 1):
        print(f"  {i:>3}  {safe(cmd if isinstance(cmd, str) else json.dumps(cmd, ensure_ascii=False))}")
    reasons = Counter(x.get("reason", "?") for x in removed if isinstance(x, dict))
    print(f"\nremoved by the deploy filter ({len(removed)}): {dict(reasons)}")
    print(f"\nlog ({len(log)} lines, {errors(log)} ERROR):")
    for e in log:
        print(f"  {e.get('ts')} [{e.get('level')}] {safe(str(e.get('message', '')))}")
    saved = any("save" in str(e.get("message", "")).lower() for e in log)
    print(f"\nlog mentions save: {'yes' if saved else 'no'} (confirm against the log text above)")


def main(argv: list[str]) -> int:
    db = ROOT / "netmigrate.db"
    if "--db" in argv:
        i = argv.index("--db")
        db = Path(argv[i + 1])
        argv = argv[:i] + argv[i + 2 :]
    con = connect(db)
    ids = [int(a) for a in argv if a.isdigit()]
    if not ids:
        listing(con)
    for dep_id in ids:
        detail(con, dep_id)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
