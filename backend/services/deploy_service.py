"""Configuration deployment (proposal §2.3.1 module 4, Security Non-Negotiable #3).

Pipeline:  labelled lines / text ─► build_plan()  (strip_secrets + filter)  ─► user reviews and
           may edit (4.1) ─► confirm (4.4) ─► final re-filter ─► simulation (default) | live Netmiko

Before ANY push (4.5) these are removed, in every mode, on every path:
  * comment lines (`!` / `#`), including every "แปลงไม่ได้" / "ไม่ต้องใช้คำสั่งนี้" comment;
  * lines labelled "มาจาก AI ต้องตรวจสอบก่อนใช้" or "แปลงไม่ได้" — the label follows the text, so an
    AI line pasted back verbatim into the edited command list is still removed;
  * credential / user-account lines (`strip_secrets` + `contains_secret`);
  * interactive commands that would hang the push (`rsa local-key-pair create`, ...).
If AI-labelled lines were present, deployment is blocked until the user explicitly ticks the
review acknowledgement (they were removed and must be reviewed/configured by hand).

Live mode connects ONLY to self-built EVE-NG virtual devices (§2.3.2 item 1): the device must
be in the inventory and the user must confirm it is an EVE-NG lab node. SSH credentials are
passed straight to the worker thread, never logged, never written to SQLite, and dropped as
soon as the connection is made.
"""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Callable, Iterable, Optional

from backend.core.ir import Provenance, Vendor
from backend.core.secret_stripper import contains_secret, is_interactive_command, strip_secrets
from backend.db import Database, utcnow

try:  # optional at import time so the app still serves without the SSH stack
    from netmiko import ConnectHandler  # type: ignore
except Exception:  # pragma: no cover
    ConnectHandler = None  # type: ignore

NETMIKO_DEVICE_TYPE = {Vendor.CISCO_IOS_XE: "cisco_xe", Vendor.HUAWEI_VRP: "huawei"}
LEVELS = ("INFO", "SUCCESS", "WARNING", "ERROR", "COMMAND")
SIM_DELAY = 0.15  # seconds between simulated log lines (so the SSE stream is visibly live)
# Mode entry/exit and save lines are never pushed: Netmiko enters and leaves config mode
# itself and saves with save_config() after a successful push.
TERMINATORS = {
    "end", "return",
    "configure terminal", "conf t", "system-view",
    "save", "save force", "write", "write memory", "wr", "copy running-config startup-config",
}

# Removal reasons (stable codes; the UI translates them)
R_COMMENT = "comment"
R_AI = "ai_review"
R_UNCONVERTED = "unconverted"
R_SECRET = "credential"
R_TERMINATOR = "terminator"
R_NOT_NEEDED = "not_needed"
R_INTERACTIVE = "interactive"
_BLOCKED_LABELS = {Provenance.AI.name, Provenance.UNCONVERTED.name}


class DeployError(Exception):
    """A guardrail refused the request (message is safe to show)."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass
class DeployPlan:
    vendor: Vendor
    commands: list[str]
    removed: list[dict]  # {"line": int, "text": str, "reason": str} — text omitted for credentials
    ai_review_count: int
    unconverted_count: int
    blocked_texts: list[str] = field(default_factory=list)  # AI/unconverted texts (for re-filtering edits)

    @property
    def requires_review_ack(self) -> bool:
        return self.ai_review_count > 0

    def to_json(self) -> dict:
        return {
            "vendor": self.vendor.value,
            "commands": self.commands,
            "removed": self.removed,
            "ai_review_count": self.ai_review_count,
            "unconverted_count": self.unconverted_count,
            "requires_review_ack": self.requires_review_ack,
        }


def _is_comment(text: str, vendor: Vendor) -> bool:
    s = text.strip()
    return s.startswith("!") or s.startswith("#")


def _physical_lines(lines: Iterable[dict]) -> Iterable[tuple[int, str, dict]]:
    """(labelled line number, one physical line, labelled line) for every line of every text.

    A `text` that holds a line break (`\\n`, `\\r`, U+2028, ...) is split exactly as
    `str.splitlines` (and the device CLI) would, so each part is filtered on its own under the
    label of its line: a credential can never ride inside another command, and the line numbers
    the filter reports stay those of the labelled lines.
    """
    for no, line in enumerate(lines, start=1):
        for part in str(line.get("text") or "").splitlines():
            yield no, part, line


def build_plan(lines: Iterable[dict], vendor: Vendor) -> DeployPlan:
    """Filter labelled lines ({text, provenance(enum name), is_comment?}) into a deployable plan."""
    commands: list[str] = []
    removed: list[dict] = []
    blocked: list[str] = []
    ai = unconverted = 0
    secret_lines: set[int] = set()
    parts = list(_physical_lines(lines))
    # One pass over the whole text, so a line inside a multi-line key / certificate block (a hex
    # or base64 body line, `quit`) is stripped by its position too, not only by what it says.
    in_block = set(strip_secrets("\n".join(p for _no, p, _l in parts), vendor).stripped_line_numbers)
    for idx, (no, part, line) in enumerate(parts, start=1):
        text = part.rstrip()
        prov = line.get("provenance") or Provenance.RULE.name
        if not text.strip():
            continue
        if idx in in_block or contains_secret(text):  # Non-Negotiable #3
            if no in secret_lines:
                continue  # one report per labelled line
            secret_lines.add(no)
            removed.append({"line": no, "text": "", "reason": R_SECRET})  # never echo the credential
            continue
        if is_interactive_command(text):
            removed.append({"line": no, "text": text, "reason": R_INTERACTIVE})
            continue
        if prov == Provenance.AI.name:
            if not (line.get("is_comment") or _is_comment(text, vendor)):
                ai += 1
                blocked.append(text.strip())
            removed.append({"line": no, "text": text, "reason": R_AI})
            continue
        if prov == Provenance.UNCONVERTED.name:
            unconverted += 1
            blocked.append(text.strip())
            removed.append({"line": no, "text": text, "reason": R_UNCONVERTED})
            continue
        if line.get("is_comment") or _is_comment(text, vendor):
            removed.append({"line": no, "text": text, "reason": R_COMMENT})
            continue
        # Strict allow-list: only labels that are deployable (RULE / SYSTEM) are ever pushed.
        label = Provenance.__members__.get(prov)
        if label is None or not label.deployable:
            removed.append({"line": no, "text": text, "reason": R_NOT_NEEDED})
            continue
        if text.strip().lower() in TERMINATORS:
            removed.append({"line": no, "text": text, "reason": R_TERMINATOR})
            continue
        commands.append(text)
    return DeployPlan(vendor, commands, removed, ai, unconverted, blocked)


def plan_from_text(text: str, vendor: Vendor) -> DeployPlan:
    """Pasted text has no provenance: comments, terminators and credentials are still removed."""
    return build_plan(({"text": t, "provenance": Provenance.RULE.name} for t in text.splitlines()), vendor)


def final_commands(
    edited: str,
    vendor: Vendor,
    blocked_texts: Iterable[str] = (),
    confirmed_commands: Iterable[str] = (),
) -> tuple[list[str], list[dict]]:
    """Re-filter the (possibly user-edited, 4.1) command list right before sending.

    A line whose text matches an AI / unconverted line of the plan is removed, unless it is
    one of the deployable lines of the confirmed plan, matched by position and count: the
    edited list is aligned with the confirmed commands (each confirmed line matches at most
    one edited line), so a RULE `quit` / ` shutdown` the plan confirmed N times is kept N
    times, in place, even when an AI line has the same text, while every extra copy (an AI
    line pasted back anywhere) is still removed.
    """
    plan = plan_from_text(edited, vendor)
    blocked = {b.strip() for b in blocked_texts if b.strip()}
    edited_keys = [c.strip() for c in plan.commands]
    confirmed_keys = [c.strip() for c in confirmed_commands if c.strip()]
    matched: set[int] = set()
    if blocked and confirmed_keys:
        sm = SequenceMatcher(None, edited_keys, confirmed_keys, autojunk=False)
        for tag, i1, i2, _j1, _j2 in sm.get_opcodes():
            if tag == "equal":
                matched.update(range(i1, i2))
    commands, removed = [], list(plan.removed)
    for i, c in enumerate(plan.commands):
        if edited_keys[i] in blocked and i not in matched:
            removed.append({"line": None, "text": c, "reason": R_AI})
        else:
            commands.append(c)
    return commands, removed


# ----------------------------------------------------------------------------- jobs & logs


@dataclass
class DeployJob:
    id: str
    deployment_id: int
    mode: str
    logs: list[dict] = field(default_factory=list)
    done: bool = False
    status: str = "running"
    lock: threading.Lock = field(default_factory=threading.Lock)

    def log(self, level: str, message: str) -> None:
        assert level in LEVELS
        with self.lock:
            self.logs.append({"seq": len(self.logs), "ts": utcnow(), "level": level, "message": message})

    def since(self, seq: int) -> list[dict]:
        with self.lock:
            return self.logs[seq:]


_JOBS: dict[str, DeployJob] = {}  # insertion-ordered: oldest first
_JOBS_LOCK = threading.Lock()
MAX_JOBS = 200  # finished jobs kept for SSE replay; their full log is in SQLite anyway


def get_job(job_id: str) -> Optional[DeployJob]:
    with _JOBS_LOCK:
        return _JOBS.get(job_id)


def _register(job: DeployJob) -> None:
    """Add a job, evicting the oldest FINISHED jobs beyond MAX_JOBS (running jobs are kept)."""
    with _JOBS_LOCK:
        _JOBS[job.id] = job
        excess = len(_JOBS) - MAX_JOBS
        if excess > 0:
            for old_id in [i for i, j in _JOBS.items() if j.done and j is not job][:excess]:
                del _JOBS[old_id]


INTERRUPTED_MESSAGE = ("deployment interrupted: the server stopped before it finished — "
                       "review the running configuration on the device")


def recover_interrupted_deployments(db: Database) -> int:
    """Mark deployments left `running` by a previous process (crash / restart) as failed.

    Called once at application startup, when no worker thread of this process exists yet.
    Returns how many records were recovered.
    """
    with db.connect() as conn:
        rows = conn.execute("SELECT id, log_json FROM deployments WHERE status = 'running'").fetchall()
        now = utcnow()
        for r in rows:
            try:
                log = json.loads(r["log_json"] or "[]")
            except ValueError:
                log = []
            log.append({"seq": len(log), "ts": now, "level": "ERROR", "message": INTERRUPTED_MESSAGE})
            conn.execute("UPDATE deployments SET status = 'failed', finished_at = ?, log_json = ? WHERE id = ?",
                         (now, json.dumps(log, ensure_ascii=False), r["id"]))
    return len(rows)


def _finish(db: Database, job: DeployJob, status: str) -> None:
    job.status = status
    try:
        with db.connect() as conn:
            conn.execute("UPDATE deployments SET status = ?, finished_at = ?, log_json = ? WHERE id = ?",
                         (status, utcnow(), json.dumps(job.since(0), ensure_ascii=False), job.deployment_id))
    finally:
        job.done = True  # the SSE stream must always end, even if the record could not be written


def _run_worker(job: DeployJob, fn: Callable[[], None]) -> None:
    """Worker entry point: whatever happens, the job ends `done` (failed unless it succeeded)."""
    try:
        fn()
    except Exception as exc:
        job.status = "failed"
        job.log("ERROR", f"deployment worker failed: {type(exc).__name__}")  # type only, never the message
    finally:
        if not job.done:
            if job.status == "running":
                job.status = "failed"
            job.done = True


def _simulate(db: Database, job: DeployJob, host: str, commands: list[str], delay: float) -> None:
    try:
        job.log("INFO", f"[SIMULATION] no device is contacted — replaying the push to {host or 'virtual device'}")
        time.sleep(delay)
        job.log("SUCCESS", "[SIMULATION] session opened")
        job.log("INFO", "entering configuration mode")
        for c in commands:
            time.sleep(delay)
            job.log("COMMAND", c)
        job.log("INFO", "leaving configuration mode")
        job.log("SUCCESS", f"[SIMULATION] {len(commands)} command(s) applied")
        _finish(db, job, "success")
    except Exception as exc:  # pragma: no cover
        job.log("ERROR", f"simulation failed: {type(exc).__name__}")
        _finish(db, job, "failed")


# CLI error markers in send_config_set() output (Cisco `% ...`, Huawei `Error: ...`).
_CLI_ERROR_MARKERS = ("% invalid", "% incomplete", "% ambiguous", "% unknown command", "error:",
                      "unrecognized command")


def is_cli_error(line: str) -> bool:
    low = line.lower()
    return any(m in low for m in _CLI_ERROR_MARKERS)


# Commands that change the device name, and with it the prompt Netmiko waits for.
_RENAME_RE = re.compile(r"^\s*(?:(?:undo|no)\s+)?(?:sysname|hostname)\b", re.IGNORECASE)


def _send_one(conn: Any, command: str, device_type: str) -> str:
    """Send one configuration command inside the open configuration session.

    Netmiko reads until the prompt it learned at login. After a rename that prompt never comes back,
    so on Huawei a rename waits for the closing `]` of any system-view prompt and the new name is
    learned at once. (Cisco configuration prompts already end in `#`, Netmiko's default terminator.)
    """
    options: dict[str, Any] = {"enter_config_mode": False, "exit_config_mode": False}
    rename = device_type == "huawei" and bool(_RENAME_RE.match(command))
    if rename:
        options["terminator"] = r"\]"
    output = conn.send_config_set([command], **options)
    if rename:
        conn.set_base_prompt()
    return str(output or "")


def _live(db: Database, job: DeployJob, params: dict[str, Any], commands: list[str]) -> None:
    host = params.get("host", "")
    try:
        if ConnectHandler is None:
            raise RuntimeError("netmiko is not installed")
        job.log("INFO", f"connecting to {host}:{params.get('port')} via SSH ({params['device_type']})")
        device_type = params["device_type"]
        conn = ConnectHandler(**params)
        params.clear()  # drop the credentials as soon as the session exists
        errors = 0
        try:
            job.log("SUCCESS", "SSH session established")
            # One configuration session; commands are sent one at a time so the push stops at the
            # first command the device rejects (nothing after it is applied).
            conn.config_mode()
            sent = 0
            try:
                for c in commands:
                    job.log("COMMAND", c)
                    output = _send_one(conn, c, device_type)
                    sent += 1
                    for line in output.splitlines():
                        if not is_cli_error(line):
                            continue
                        errors += 1
                        # Count every error, but never echo a line that carries a credential.
                        if not contains_secret(line):
                            job.log("ERROR", line.strip())
                    if errors:
                        break
            finally:
                try:
                    conn.exit_config_mode()
                except Exception:
                    job.log("WARNING", "could not leave configuration mode cleanly")
            if errors:
                # A partially-applied push must never reach the startup configuration.
                job.log("ERROR", f"the device rejected a command — push stopped, {len(commands) - sent} "
                                 f"command(s) not sent; configuration NOT saved; review the running "
                                 "configuration on the device and roll back if needed")
            else:
                try:
                    if any(_RENAME_RE.match(c) for c in commands):
                        conn.set_base_prompt()  # save_config() waits for the (new) exec prompt
                    conn.save_config()
                    job.log("INFO", "configuration saved")
                except Exception:
                    job.log("WARNING", "could not save the configuration automatically — save it on the device")
        finally:
            conn.disconnect()
        if errors:
            _finish(db, job, "failed")
            return
        job.log("SUCCESS", f"{len(commands)} command(s) sent to {host}")
        _finish(db, job, "success")
    except Exception as exc:
        params.clear()
        # Only the exception TYPE is logged: messages of auth errors may echo the username.
        job.log("ERROR", f"deployment failed: {type(exc).__name__}")
        _finish(db, job, "failed")


def _unsafe_command(command: object) -> bool:
    """Final guard: what must never reach a device, whoever built the command list."""
    if not isinstance(command, str) or not command.strip():
        return True
    if command.splitlines() != [command]:  # a line break would send a second, unfiltered command
        return True
    return contains_secret(command) or is_interactive_command(command) or command.lstrip().startswith(("!", "#"))


def start_deployment(
    db: Database,
    *,
    vendor: Vendor,
    commands: list[str],
    removed: list[dict],
    mode: str = "simulation",
    device: Optional[dict] = None,
    conversion_id: Optional[int] = None,
    username: str = "",
    password: str = "",
    sim_delay: Optional[float] = None,
    runner: Callable[[Callable[[], None]], None] | None = None,
) -> DeployJob:
    """Record the deployment and start it in a worker thread. Returns the job (for SSE)."""
    if mode not in ("simulation", "live"):
        raise DeployError("bad_mode", "mode must be simulation or live")
    if not commands:
        raise DeployError("empty", "no deployable commands remain after filtering")
    # Fail closed: the routes pass final_commands() output, which never holds these; any other
    # caller gets nothing recorded and nothing sent. The message never echoes the command.
    unsafe = sum(1 for c in commands if _unsafe_command(c))
    if unsafe:
        raise DeployError("unsafe_command",
                          f"{unsafe} command(s) are not deployable (multi-line, credential, interactive or "
                          "comment) — rebuild the plan with /api/deploy/plan")
    if mode == "live" and device is None:
        raise DeployError("no_device", "live mode needs a device from the inventory")
    if mode == "live" and str(device.get("status") or "").lower() == "decommissioned":  # type: ignore[union-attr]
        raise DeployError("decommissioned",
                          "the target device is decommissioned — live deployment is refused; "
                          "change its inventory status first")
    host =device["ip"] if device else ""
    with db.connect() as conn:
        cur = conn.execute(
            """INSERT INTO deployments (created_at, device_id, device_name, host, vendor, mode, status,
                   conversion_id, commands_json, removed_json) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (utcnow(), device["id"] if device else None, device["name"] if device else "", host, vendor.value, mode,
             "running", conversion_id, json.dumps(commands, ensure_ascii=False),
             json.dumps(removed, ensure_ascii=False)),
        )
        dep_id = int(cur.lastrowid)
    job = DeployJob(id=uuid.uuid4().hex, deployment_id=dep_id, mode=mode)
    _register(job)
    skipped = len(removed)
    if skipped:
        job.log("WARNING", f"{skipped} line(s) removed before sending (comments / review-required / unconverted / credentials)")

    if mode == "simulation":
        delay = SIM_DELAY if sim_delay is None else sim_delay
        target: Callable[[], None] = lambda: _simulate(db, job, host, commands, delay)
    else:
        params = {
            "device_type": NETMIKO_DEVICE_TYPE[vendor],
            "host": host,
            "port": int(device.get("ssh_port") or 22),  # type: ignore[union-attr]
            "username": username,
            "password": password,
            "fast_cli": False,
        }
        target = lambda: _live(db, job, params, commands)
    worker: Callable[[], None] = lambda: _run_worker(job, target)
    (runner or (lambda fn: threading.Thread(target=fn, daemon=True).start()))(worker)
    return job


def list_deployments(db: Database, limit: int = 50) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, created_at, finished_at, device_id, device_name, host, vendor, mode, status, conversion_id, "
            "commands_json FROM deployments ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["command_count"] = len(json.loads(d.pop("commands_json")))
        out.append(d)
    return out


def deployment_stats(db: Database) -> dict:
    """Counts over the whole deployments table (the history list itself is capped)."""
    with db.connect() as conn:
        r = conn.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(mode = 'simulation'), 0) AS simulation, COALESCE(SUM(mode = 'live'), 0) AS live, "
            "COALESCE(SUM(status = 'success'), 0) AS success, COALESCE(SUM(status = 'failed'), 0) AS failed "
            "FROM deployments").fetchone()
    return {k: int(r[k]) for k in ("total", "simulation", "live", "success", "failed")}


def get_deployment(db: Database, deployment_id: int) -> Optional[dict]:
    with db.connect() as conn:
        r = conn.execute("SELECT * FROM deployments WHERE id = ?", (deployment_id,)).fetchone()
    if r is None:
        return None
    d = dict(r)
    for k in ("commands", "removed", "log"):
        d[k] = json.loads(d.pop(f"{k}_json"))
    return d


def log_text(deployment: dict) -> str:
    head = [f"NetMigrate deployment #{deployment['id']} — {deployment['mode']} — {deployment['status']}",
            f"device: {deployment['device_name'] or '-'} {deployment['host']}", ""]
    return "\n".join(head + [f"{e['ts']} [{e['level']}] {e['message']}" for e in deployment["log"]]) + "\n"
