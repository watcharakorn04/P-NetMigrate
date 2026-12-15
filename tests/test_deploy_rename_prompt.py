"""Live push of `sysname` / `hostname`: the prompt changes in the middle of the session.

Netmiko waits for the prompt it learned at login, so a rename used to end in ReadTimeout (Huawei: at
the rename itself, Cisco: while saving) although the device had applied the command. These tests run
the REAL Netmiko drivers against a small emulated CLI; nothing is contacted.
"""
from __future__ import annotations

import pytest

from backend.core.ir import Vendor
from backend.services import deploy_service as deploy

netmiko = pytest.importorskip("netmiko")


class FakeCli:
    """Echoes each line, then prints the prompt of the current mode."""

    def __init__(self, vendor: Vendor, reject: str = ""):
        self.huawei = vendor is Vendor.HUAWEI_VRP
        self.name, self.mode, self.reject = "OLDNAME", "", reject
        self.out = self.buf = ""
        self.applied: list[str] = []
        self.saved = False

    def prompt(self) -> str:
        if self.huawei:
            if not self.mode:
                return f"<{self.name}>"
            return f"[{self.name}]" if self.mode == "config" else f"[{self.name}-{self.mode}]"
        return f"{self.name}#" if not self.mode else f"{self.name}({self.mode})#"

    def write_channel(self, data: str) -> None:
        self.buf += data
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.out += line + "\r\n"
            self._run(line.strip())

    def _run(self, cmd: str) -> None:
        if cmd in ("system-view", "configure terminal"):
            self.mode = "config"
        elif cmd in ("return", "end"):
            self.mode = ""
        elif cmd == "save":
            self.out += "Are you sure to continue?[Y/N]"
            return
        elif cmd in ("y", "write mem"):
            self.saved = True
        elif self.mode and cmd:
            if cmd == self.reject:
                self.out += "Error: Wrong parameter found at '^' position.\r\n"
            else:
                self.applied.append(cmd)
                if cmd.startswith(("sysname ", "hostname ")):
                    self.name = cmd.split()[1]
                elif cmd.startswith("interface "):
                    self.mode = "config-if" if not self.huawei else cmd.split()[1]
                elif cmd in ("quit", "exit"):
                    self.mode = "config"
        self.out += self.prompt()

    def read_channel(self) -> str:
        out, self.out = self.out, ""
        return out


def push(db, monkeypatch, vendor: Vendor, commands: list[str], reject: str = ""):
    cli = FakeCli(vendor, reject)

    def connect(**params):
        # read_timeout_override keeps a regression from blocking the suite for 100 s
        conn = netmiko.ConnectHandler(**params, auto_connect=False, read_timeout_override=3)
        conn.channel = cli
        conn.disconnect = lambda: None
        conn.session_preparation()
        return conn

    monkeypatch.setattr(deploy, "ConnectHandler", connect)
    device = {"id": None, "name": "LAB", "ip": "192.0.2.11", "ssh_port": 22, "status": "active"}
    job = deploy.start_deployment(db, vendor=vendor, commands=commands, removed=[], mode="live", device=device,
                                  username="u", password="p", runner=lambda fn: fn())
    return cli, job


CASES = [
    (Vendor.HUAWEI_VRP, "sysname", ["interface LoopBack100", " description T", " quit"]),
    (Vendor.CISCO_IOS_XE, "hostname", ["interface Loopback100", " description T", " exit"]),
]


@pytest.mark.parametrize("vendor,word,rest", CASES)
def test_rename_does_not_break_the_rest_of_the_push(db, monkeypatch, vendor, word, rest):
    cli, job = push(db, monkeypatch, vendor, [f"{word} NEWNAME", *rest])
    assert cli.applied == [f"{word} NEWNAME", *[c.strip() for c in rest]]
    assert cli.saved
    assert job.status == "success", job.logs
    assert not [e for e in job.logs if e["level"] in ("WARNING", "ERROR")]


@pytest.mark.parametrize("vendor,word,rest", CASES)
def test_rename_as_last_command(db, monkeypatch, vendor, word, rest):
    cli, job = push(db, monkeypatch, vendor, [*rest, f"{word} NEWNAME"])
    assert cli.name == "NEWNAME" and cli.saved and job.status == "success", job.logs


def test_rejected_rename_still_stops_the_push(db, monkeypatch):
    cli, job = push(db, monkeypatch, Vendor.HUAWEI_VRP, ["sysname BAD", "interface LoopBack100"], reject="sysname BAD")
    assert cli.applied == [] and not cli.saved and job.status == "failed"
    assert any("Wrong parameter" in e["message"] for e in job.logs)
