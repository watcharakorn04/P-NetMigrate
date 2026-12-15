"""Module 4 — deployment guardrails (Security Non-Negotiable #3). Never weaken these tests.

Netmiko is replaced by a fake: no test ever opens a socket.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings, get_settings
from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, Vendor
from backend.core.prescan import prescan_config
from backend.deps import get_translator
from backend.main import app
from backend.services import deploy_service as deploy
from backend.services import history_service as history
from tests.test_ai_hybrid import FakeLLM, echo_items

FIXTURES = Path(__file__).parent / "fixtures"
C, H = Vendor.CISCO_IOS_XE, Vendor.HUAWEI_VRP
SSH_USER, SSH_PASS = "eveadmin-UniqueUser", "EveLabPass-Unique-7731"


class FakeConn:
    instances: list["FakeConn"] = []

    def __init__(self, **params):
        self.params = dict(params)
        self.sent: list[str] = []
        self.config_mode_calls = 0
        self.exit_config_mode_calls = 0
        FakeConn.instances.append(self)

    def config_mode(self):
        self.config_mode_calls += 1
        return ""

    def exit_config_mode(self):
        self.exit_config_mode_calls += 1
        return ""

    def send_config_set(self, commands, **kwargs):
        self.sent.extend(commands)
        return "\n".join(commands)

    def set_base_prompt(self):
        return ""

    def save_config(self):
        return "ok"

    def disconnect(self):
        pass


@pytest.fixture(autouse=True)
def fake_netmiko(monkeypatch):
    FakeConn.instances = []
    monkeypatch.setattr(deploy, "ConnectHandler", FakeConn)
    yield


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def L(text, prov="RULE", comment=False):
    return {"text": text, "provenance": prov, "is_comment": comment}


def wait(job, timeout=5.0):
    end = time.time() + timeout
    while not job.done and time.time() < end:
        time.sleep(0.01)
    assert job.done


def add_device(client, **kw):
    data = {"name": "EVE-R1", "ip": "192.0.2.11", "vendor": "huawei_vrp", "ssh_port": 2222}
    data.update(kw)
    r = client.post("/api/devices", json=data)
    assert r.status_code == 201, r.text
    return r.json()


def ai_record(db) -> int:
    """A hybrid conversion with AI-labelled lines, stored in history."""
    text = "hostname R1\nip http server\ninterface GigabitEthernet0/0/1\n speed 100\nipv6 unicast-routing\n"
    llm = FakeLLM(echo_items())
    result = convert(text, C, H, mode=ConversionMode.HYBRID, translator=llm.translator())
    assert result.ai_line_count > 0
    return history.record_conversion(db, text, result, prescan_config(text, C, H))


# ----------------------------------------------------------------------------- filtering


class TestPlanFiltering:
    def test_removes_comments_ai_unconverted_and_credentials(self):
        plan = deploy.build_plan([
            L("sysname R1"),
            L("# [มาจากกฎ] header", comment=True),
            L("! a cisco comment"),
            L("AI-ip http server", "AI"),
            L("# [มาจาก AI ต้องตรวจสอบก่อนใช้] translated", "AI", comment=True),
            L("# [แปลงไม่ได้] ipv6 unicast-routing", "UNCONVERTED", comment=True),
            L("ipv6 something raw", "UNCONVERTED"),
            L("local-user admin password irreversible-cipher Hush123"),
            L("snmp-agent community read PubComm"),
            L(" ipv4-family unicast", "SYSTEM"),
            L("return"),
        ], H)
        assert plan.commands == ["sysname R1", " ipv4-family unicast"]
        reasons = [r["reason"] for r in plan.removed]
        assert reasons.count(deploy.R_COMMENT) == 2
        assert reasons.count(deploy.R_AI) == 2 and reasons.count(deploy.R_UNCONVERTED) == 2
        assert reasons.count(deploy.R_SECRET) == 2 and reasons.count(deploy.R_TERMINATOR) == 1
        assert plan.ai_review_count == 1 and plan.requires_review_ack
        dumped = json.dumps(plan.to_json())
        assert "Hush123" not in dumped and "PubComm" not in dumped and "admin" not in dumped

    def test_pasted_text_strips_comments_and_secrets(self):
        plan = deploy.plan_from_text("hostname R1\n!\nusername bob secret 9 $9$x\nenable secret Zz\nend\n", C)
        assert plan.commands == ["hostname R1"]
        assert not plan.requires_review_ack

    def test_final_refilter_blocks_ai_text_pasted_back(self):
        commands, removed = deploy.final_commands("sysname R1\nAI-ip http server\n# c\nsuper password cipher X1\n",
                                                  H, blocked_texts=["AI-ip http server"])
        assert commands == ["sysname R1"]
        assert {r["reason"] for r in removed} == {deploy.R_AI, deploy.R_COMMENT, deploy.R_SECRET}

    def test_every_provenance_is_considered(self):
        for p in Provenance:
            plan = deploy.build_plan([L("x command", p.name)], H)
            assert (plan.commands == ["x command"]) == p.deployable


# ----------------------------------------------------------------------------- API guardrails


class TestDeployApi:
    def test_plan_from_history_record(self, client, db):
        rid = ai_record(db)
        plan = client.post("/api/deploy/plan", json={"conversion_id": rid}).json()
        assert plan["requires_review_ack"] is True and plan["ai_review_count"] >= 1
        assert not any(c.startswith("AI-") or c.lstrip().startswith("AI-") for c in plan["commands"])
        assert not any(c.lstrip().startswith("#") for c in plan["commands"])
        assert "sysname R1" in plan["commands"]

    def test_confirmation_required(self, client):
        r = client.post("/api/deploy/run", json={"vendor": "huawei_vrp", "commands": "sysname R1"})
        assert r.status_code == 400

    def test_ai_lines_block_without_acknowledgement(self, client, db):
        rid = ai_record(db)
        plan = client.post("/api/deploy/plan", json={"conversion_id": rid}).json()
        base = {"vendor": "huawei_vrp", "commands": "\n".join(plan["commands"]), "conversion_id": rid, "confirm": True}
        assert client.post("/api/deploy/run", json=base).status_code == 409
        ok = client.post("/api/deploy/run", json={**base, "acknowledge_review": True})
        assert ok.status_code == 200

    def test_ai_line_reinserted_by_user_is_still_stripped(self, client, db):
        rid = ai_record(db)
        rec = history.get_conversion(db, rid)
        ai_text = next(l["text"] for l in rec["lines"] if l["provenance"] == "AI" and not l["is_comment"])
        body = {"vendor": "huawei_vrp", "commands": "sysname R1\n" + ai_text, "conversion_id": rid,
                "confirm": True, "acknowledge_review": True}
        res = client.post("/api/deploy/run", json=body).json()
        assert res["commands"] == ["sysname R1"]
        assert any(r["reason"] == "ai_review" for r in res["removed"])

    def test_simulation_is_default_and_contacts_nothing(self, client):
        res = client.post("/api/deploy/run", json={"vendor": "huawei_vrp", "commands": "sysname R1\nvlan 10", "confirm": True}).json()
        assert res["mode"] == "simulation"
        job = deploy.get_job(res["job_id"])
        wait(job)
        assert FakeConn.instances == []
        assert job.status == "success"
        levels = [e["level"] for e in job.logs]
        assert levels.count("COMMAND") == 2 and "SUCCESS" in levels

    def test_sse_stream(self, client):
        res = client.post("/api/deploy/run", json={"vendor": "cisco_ios_xe", "commands": "hostname R1", "confirm": True}).json()
        wait(deploy.get_job(res["job_id"]))
        with client.stream("GET", f"/api/deploy/jobs/{res['job_id']}/events") as s:
            assert s.headers["content-type"].startswith("text/event-stream")
            text = "".join(s.iter_text())
        assert "event: log" in text and "event: done" in text and '"level": "COMMAND"' in text
        assert client.get("/api/deploy/jobs/nope/events").status_code == 404

    def test_live_requires_inventory_device_lab_confirm_and_credentials(self, client):
        base = {"vendor": "huawei_vrp", "commands": "sysname R1", "confirm": True, "mode": "live"}
        assert client.post("/api/deploy/run", json=base).status_code == 422  # no device
        dev = add_device(client)
        with_dev = {**base, "device_id": dev["id"]}
        assert client.post("/api/deploy/run", json=with_dev).status_code == 422  # no lab confirm
        assert client.post("/api/deploy/run", json={**with_dev, "lab_confirm": True}).status_code == 422  # no creds
        cisco_dev = add_device(client, name="EVE-C1", vendor="cisco_ios_xe")
        r = client.post("/api/deploy/run", json={**base, "device_id": cisco_dev["id"], "lab_confirm": True,
                                                  "username": "u", "password": "p"})
        assert r.status_code == 422  # vendor mismatch
        assert FakeConn.instances == []

    def test_live_push_strips_and_never_persists_credentials(self, client, db, caplog):
        dev = add_device(client)
        cmds = "sysname R1\n# comment\nlocal-user bob password cipher Pw1\nvlan 10\n"
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": cmds, "confirm": True, "mode": "live", "device_id": dev["id"],
            "lab_confirm": True, "username": SSH_USER, "password": SSH_PASS})
        assert res.status_code == 200, res.text
        job = deploy.get_job(res.json()["job_id"])
        wait(job)
        assert job.status == "success"
        conn = FakeConn.instances[0]
        assert conn.sent == ["sysname R1", "vlan 10"]  # comment + credential line stripped before push
        assert conn.params["device_type"] == "huawei" and conn.params["port"] == 2222
        assert conn.params["host"] == "192.0.2.11"
        # credentials: used for the connection only, never stored or logged
        dep = client.get(f"/api/deployments/{job.deployment_id}")
        log = client.get(f"/api/deployments/{job.deployment_id}/log.txt")
        db_dump = b"".join(p.read_bytes() for p in db.path.parent.glob(db.path.name + "*")).decode("utf-8", "ignore")
        everything = dep.text + log.text + db_dump + caplog.text + json.dumps(job.logs) + res.text
        for secret in (SSH_USER, SSH_PASS, "Pw1"):
            assert secret not in everything, secret
        assert "sysname R1" in log.text and "[COMMAND]" in log.text

    def test_live_failure_logs_type_only(self, client, monkeypatch):
        class Boom(FakeConn):
            def __init__(self, **params):
                raise RuntimeError(f"auth failed for {params['username']} / {params['password']}")
        monkeypatch.setattr(deploy, "ConnectHandler", Boom)
        dev = add_device(client)
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": "sysname R1", "confirm": True, "mode": "live",
            "device_id": dev["id"], "lab_confirm": True, "username": SSH_USER, "password": SSH_PASS}).json()
        job = deploy.get_job(res["job_id"])
        wait(job)
        assert job.status == "failed"
        text = json.dumps(job.logs)
        assert "RuntimeError" in text and SSH_USER not in text and SSH_PASS not in text

    @pytest.mark.parametrize("vendor, device_output", [
        ("huawei_vrp", "sysname R1\nvlan 10\n          ^\nError: Unrecognized command found at '^' position.\n"),
        ("huawei_vrp", "sysname R1\nError: Wrong parameter found at '^' position.\n"),
        ("huawei_vrp", "sysname R1\nError: Incomplete command found at '^' position.\n"),
        ("cisco_ios_xe", "hostname R1\nvlan 10\n          ^\n% Invalid input detected at '^' marker.\n"),
        ("cisco_ios_xe", "hostname R1\n% Incomplete command.\n"),
        ("cisco_ios_xe", "hostname R1\n% Ambiguous command:  \"vl 10\"\n"),
    ])
    def test_live_cli_errors_skip_save_and_fail_the_run(self, client, monkeypatch, vendor, device_output):
        saved: list[bool] = []

        class ErrConn(FakeConn):
            def send_config_set(self, commands, **kwargs):
                self.sent.extend(commands)
                return device_output

            def save_config(self):
                saved.append(True)
                return "ok"

        monkeypatch.setattr(deploy, "ConnectHandler", ErrConn)
        dev = add_device(client, name=f"EVE-{vendor}", vendor=vendor)
        cmds = "sysname R1\nvlan 10" if vendor == "huawei_vrp" else "hostname R1\nvlan 10"
        res = client.post("/api/deploy/run", json={
            "vendor": vendor, "commands": cmds, "confirm": True, "mode": "live", "device_id": dev["id"],
            "lab_confirm": True, "username": SSH_USER, "password": SSH_PASS})
        assert res.status_code == 200, res.text
        job = deploy.get_job(res.json()["job_id"])
        wait(job)
        assert saved == []  # a partially-failed push is never written to startup config
        assert job.status != "success" and job.status == "failed"
        levels = [e["level"] for e in job.logs]
        assert "ERROR" in levels
        assert not any(e["level"] == "SUCCESS" and "command(s) sent" in e["message"] for e in job.logs)
        assert not any("configuration saved" in e["message"] for e in job.logs)
        item = client.get(f"/api/deployments/{job.deployment_id}").json()
        assert item["status"] == "failed"
        text = json.dumps(job.logs)
        assert SSH_USER not in text and SSH_PASS not in text

    def test_live_clean_output_still_saves_and_succeeds(self, client, monkeypatch):
        saved: list[bool] = []

        class OkConn(FakeConn):
            def save_config(self):
                saved.append(True)
                return "ok"

        monkeypatch.setattr(deploy, "ConnectHandler", OkConn)
        dev = add_device(client)
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": "sysname R1", "confirm": True, "mode": "live",
            "device_id": dev["id"], "lab_confirm": True, "username": SSH_USER, "password": SSH_PASS}).json()
        job = deploy.get_job(res["job_id"])
        wait(job)
        assert saved == [True] and job.status == "success"

    def test_live_to_decommissioned_device_is_refused(self, client, db):
        dev = add_device(client, status="decommissioned")
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": "sysname R1", "confirm": True, "mode": "live",
            "device_id": dev["id"], "lab_confirm": True, "username": SSH_USER, "password": SSH_PASS})
        assert res.status_code == 422
        assert "decommissioned" in res.text
        assert SSH_USER not in res.text and SSH_PASS not in res.text
        assert FakeConn.instances == []  # no SSH session is ever opened
        assert client.get("/api/deployments").json()["items"] == []  # nothing recorded as a run

    def test_service_refuses_live_to_decommissioned_device(self, db):
        device = {"id": 1, "name": "OLD", "ip": "192.0.2.50", "vendor": "huawei_vrp", "ssh_port": 22,
                  "status": "decommissioned"}
        with pytest.raises(deploy.DeployError) as exc:
            deploy.start_deployment(db, vendor=H, commands=["sysname R1"], removed=[], mode="live",
                                    device=device, username=SSH_USER, password=SSH_PASS,
                                    runner=lambda fn: fn())
        assert exc.value.code == "decommissioned"
        assert FakeConn.instances == []

    def test_simulation_against_decommissioned_device_contacts_nothing(self, client):
        dev = add_device(client, status="decommissioned")
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": "sysname R1", "confirm": True, "mode": "simulation",
            "device_id": dev["id"]})
        assert res.status_code == 200, res.text
        wait(deploy.get_job(res.json()["job_id"]))
        assert FakeConn.instances == []

    def test_nothing_deployable(self, client):
        r = client.post("/api/deploy/run", json={"vendor": "cisco_ios_xe", "commands": "! only a comment\nend", "confirm": True})
        assert r.status_code == 422

    def test_deployment_history(self, client):
        client.post("/api/deploy/run", json={"vendor": "cisco_ios_xe", "commands": "hostname R1", "confirm": True})
        items = client.get("/api/deployments").json()["items"]
        assert len(items) == 1 and items[0]["mode"] == "simulation" and items[0]["command_count"] == 1
        assert client.get("/api/deployments/999").status_code == 404

    def test_page(self, client):
        html = client.get("/deploy?lang=en").text
        assert "Configuration Deployment" in html and 'value="simulation" checked' in html
        assert "ส่งชุดคำสั่งไปติดตั้งบนอุปกรณ์" in client.get("/deploy?lang=th").text


# ----------------------------------------------------------------------------- H2: multiset re-filter

# Gi0/0/2's body came from AI with texts identical to RULE lines elsewhere in the plan.
MIXED_PLAN = [
    L("interface GigabitEthernet0/0/1"),
    L(" description uplink"),
    L(" port link-type trunk"),
    L(" shutdown"),
    L("quit"),
    L("interface GigabitEthernet0/0/2"),
    L("# [มาจาก AI ต้องตรวจสอบก่อนใช้] แปลโดย AI", "AI", comment=True),
    L(" description uplink", "AI"),
    L(" port link-type trunk", "AI"),
    L(" shutdown", "AI"),
    L("quit", "AI"),
    L("interface GigabitEthernet0/0/3"),
    L(" shutdown"),
    L("quit"),
]


class TestPositionAwareRefilter:
    def _plan(self):
        plan = deploy.build_plan(MIXED_PLAN, H)
        assert plan.commands == ["interface GigabitEthernet0/0/1", " description uplink", " port link-type trunk",
                                 " shutdown", "quit", "interface GigabitEthernet0/0/2",
                                 "interface GigabitEthernet0/0/3", " shutdown", "quit"]
        return plan

    def test_ai_line_does_not_drop_identical_confirmed_rule_lines(self):
        plan = self._plan()
        commands, removed = deploy.final_commands("\n".join(plan.commands), H, plan.blocked_texts, plan.commands)
        assert commands == plan.commands
        assert not any(r["reason"] == deploy.R_AI for r in removed)

    def test_extra_copies_pasted_back_from_ai_are_still_blocked(self):
        plan = self._plan()
        edited = plan.commands[:6] + [" description uplink", " port link-type trunk", " shutdown", "quit"] \
            + plan.commands[6:]
        commands, removed = deploy.final_commands("\n".join(edited), H, plan.blocked_texts, plan.commands)
        assert commands == plan.commands
        ai_removed = [r["text"].strip() for r in removed if r["reason"] == deploy.R_AI]
        assert sorted(ai_removed) == sorted(["description uplink", "port link-type trunk", "shutdown", "quit"])

    def test_counts_are_respected(self):
        plan = self._plan()
        edited = plan.commands + ["quit", "quit"]  # the plan confirms exactly two `quit`
        commands, removed = deploy.final_commands("\n".join(edited), H, plan.blocked_texts, plan.commands)
        assert commands.count("quit") == 2
        assert [r["text"] for r in removed if r["reason"] == deploy.R_AI] == ["quit", "quit"]

    def test_without_a_confirmed_plan_every_blocked_text_is_removed(self):
        commands, removed = deploy.final_commands("sysname R1\nquit\n", H, blocked_texts=["quit"])
        assert commands == ["sysname R1"]
        assert [r["reason"] for r in removed] == [deploy.R_AI]

    def test_api_keeps_rule_lines_and_blocks_ai_paste(self, client, monkeypatch):
        monkeypatch.setattr(history, "get_conversion",
                            lambda db, cid: {"target_vendor": "huawei_vrp", "lines": MIXED_PLAN})
        plan = client.post("/api/deploy/plan", json={"conversion_id": 1}).json()
        base = {"vendor": "huawei_vrp", "conversion_id": 1, "confirm": True, "acknowledge_review": True}
        res = client.post("/api/deploy/run", json={**base, "commands": "\n".join(plan["commands"])}).json()
        assert res["commands"] == plan["commands"]
        assert res["commands"].count(" shutdown") == 2 and res["commands"].count("quit") == 2
        pasted = "\n".join(plan["commands"] + ["quit", " description uplink"])
        res2 = client.post("/api/deploy/run", json={**base, "commands": pasted}).json()
        assert res2["commands"] == plan["commands"]
        assert sum(r["reason"] == "ai_review" for r in res2["removed"]) == 2


# ----------------------------------------------------------------------------- M1: job lifecycle


def _insert_deployment(db, status: str) -> int:
    with db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO deployments (created_at, vendor, mode, status, commands_json, removed_json) "
            "VALUES ('2026-01-01T00:00:00+00:00', 'huawei_vrp', 'live', ?, '[\"sysname R1\"]', '[]')", (status,))
        return int(cur.lastrowid)


class TestJobLifecycle:
    def test_stale_running_deployments_are_marked_failed(self, db):
        stale = _insert_deployment(db, "running")
        ok = _insert_deployment(db, "success")
        assert deploy.recover_interrupted_deployments(db) == 1
        dep = deploy.get_deployment(db, stale)
        assert dep["status"] == "failed" and dep["finished_at"]
        assert any(e["level"] == "ERROR" and "interrupted" in e["message"] for e in dep["log"])
        assert deploy.get_deployment(db, ok)["status"] == "success"
        assert deploy.recover_interrupted_deployments(db) == 0

    def test_app_startup_recovers_stale_running_deployments(self, tmp_path, monkeypatch):
        from backend.db import Database
        path = tmp_path / "startup.db"
        dep_id = _insert_deployment(Database(path), "running")
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path.as_posix()}")
        get_settings.cache_clear()
        with TestClient(app):
            pass
        assert deploy.get_deployment(Database(path), dep_id)["status"] == "failed"

    def test_job_done_is_set_even_if_the_final_db_write_fails(self, db, monkeypatch):
        captured = []
        job = deploy.start_deployment(db, vendor=H, commands=["sysname R1"], removed=[], sim_delay=0,
                                      runner=captured.append)

        def broken():
            raise RuntimeError("disk full")
        monkeypatch.setattr(db, "connect", broken)
        captured[0]()  # must not raise out of the worker
        assert job.done is True and job.status == "failed"

    def test_job_done_is_set_when_the_live_worker_crashes(self, db, monkeypatch):
        captured = []
        job = deploy.start_deployment(db, vendor=H, commands=["sysname R1"], removed=[], mode="live",
                                      device={"id": 1, "name": "EVE", "ip": "192.0.2.1", "ssh_port": 22},
                                      username="u", password="p", runner=captured.append)
        monkeypatch.setattr(deploy, "_finish", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        captured[0]()
        assert job.done is True and job.status == "failed"

    def test_job_registry_is_bounded_and_keeps_running_jobs(self, db, monkeypatch):
        monkeypatch.setattr(deploy, "_JOBS", {})
        monkeypatch.setattr(deploy, "MAX_JOBS", 3)
        running = deploy.start_deployment(db, vendor=H, commands=["sysname R1"], removed=[],
                                          runner=lambda fn: None)  # never runs: stays running
        done = [deploy.start_deployment(db, vendor=H, commands=["sysname R1"], removed=[], sim_delay=0,
                                        runner=lambda fn: fn()) for _ in range(6)]
        assert all(j.done for j in done)
        assert len(deploy._JOBS) <= 3
        assert deploy.get_job(running.id) is running
        assert deploy.get_job(done[-1].id) is done[-1]
        assert deploy.get_job(done[0].id) is None


# ----------------------------------------------------------------------------- M2: stop on first CLI error


class TestLiveStopsOnFirstError:
    def test_push_stops_at_the_first_rejected_command(self, client, monkeypatch):
        saved: list[bool] = []

        class StopConn(FakeConn):
            def send_config_set(self, commands, **kwargs):
                assert kwargs.get("enter_config_mode") is False and kwargs.get("exit_config_mode") is False
                self.sent.extend(commands)
                if commands == ["vlan 4095"]:
                    return "vlan 4095\nError: Wrong parameter found at '^' position."
                return "\n".join(commands)

            def save_config(self):
                saved.append(True)

        monkeypatch.setattr(deploy, "ConnectHandler", StopConn)
        dev = add_device(client)
        res = client.post("/api/deploy/run", json={
            "vendor": "huawei_vrp", "commands": "sysname R1\nvlan 4095\nvlan 20\ninterface Vlanif20",
            "confirm": True, "mode": "live", "device_id": dev["id"], "lab_confirm": True,
            "username": SSH_USER, "password": SSH_PASS}).json()
        job = deploy.get_job(res["job_id"])
        wait(job)
        conn = FakeConn.instances[0]
        assert conn.sent == ["sysname R1", "vlan 4095"]  # nothing after the first error is applied
        assert conn.config_mode_calls == 1 and conn.exit_config_mode_calls == 1
        assert saved == [] and job.status == "failed"
        commands_logged = [e["message"] for e in job.logs if e["level"] == "COMMAND"]
        assert commands_logged == ["sysname R1", "vlan 4095"]
        assert any(e["level"] == "ERROR" and "2 command(s) not sent" in e["message"] for e in job.logs)
