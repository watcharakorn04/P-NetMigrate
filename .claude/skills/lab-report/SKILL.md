---
name: lab-report
description: Write a Thai EVE-NG lab test report for NetMigrate in Report_Document/สรุปผลทดลอง/ from real deployment records (module 4) and the user's lab notes, in the same format as the existing รายงานทดสอบ-EVE-NG report. Use when the user types /lab-report or asks to record/summarise an EVE-NG test run.
argument-hint: "[deployment ids, e.g. 12 13 14; empty = list recent deployments]"
---

# EVE-NG lab report

Turns one lab session into `Report_Document/สรุปผลทดลอง/รายงานทดสอบ-EVE-NG-<YYYY-MM-DD>.md`, matching the existing report
(`Report_Document/สรุปผลทดลอง/รายงานทดสอบ-EVE-NG-2026-12-15.md`; read it first for tone and layout). Facts only: every number in
the report must come from a deployment record or from the user.

## 1. Gather facts

1. Deployment records (read-only, credentials masked):
   ```
   .venv/Scripts/python .claude/skills/lab-report/scripts/deploy_facts.py $ARGUMENTS
   ```
   With no ids it lists the last 20 deployments; ask the user which ones belong to this session, then rerun with
   those ids.
2. Ask the user (one message, only what is missing) for: test date, EVE-NG version and host (VM, RAM, cores), each
   device's image **name + version** (e.g. Huawei USG6000V, Cisco Cat9kv 17.x), what they checked on the device
   afterwards (`display` / `show` output, ping, OSPF/BGP neighbors), and problems met. Without image versions the
   results cannot be interpreted (CLAUDE.md §12.1); say so if they are unknown.
3. If any command was rejected (`ERROR` lines), analyse it with the `eve-lab-analyst` agent before writing:
   rule bug vs image mismatch vs environment.

## 2. Write the report (Thai, same sections as the existing one)

```
# รายงานผลการทดสอบ NetMigrate กับ EVE-NG
วันที่ทดสอบ: <วัน เดือน พ.ศ.>
## สรุปผล            2–3 sentences: what was pushed, errors, saved or not, and what this does NOT prove
## สภาพแวดล้อม        table: ระบบจำลอง / อุปกรณ์ทดสอบ (image + version, mgmt IP) / การเชื่อมต่อ (Netmiko, Paramiko versions)
## ผลการทดสอบ          table: ครั้งที่ | ชุดคำสั่ง | โหมด (จำลอง/ส่งจริง) | จำนวนคำสั่ง | ข้อผิดพลาด | ผล
                     + a paragraph: conversion direction and mode, coverage %, what the config contained
## ปัญหาที่พบและการแก้ไข  table: ปัญหา | สาเหตุ | การแก้ไข  (write "ยังไม่ทราบแน่ชัด" when the cause is unproven)
## ข้อจำกัด            bullets: what was not tested (adjacency, traffic, other direction, S-series vs this image …)
## งานถัดไป            numbered list
```

Use Thai Buddhist-era dates (2026 → 2569). Get the pytest count by running `.venv/Scripts/python -m pytest -q` if
the report mentions it. Netmiko/Paramiko versions: `.venv/Scripts/python -m pip show netmiko paramiko`.

## 3. Rules

- Syntax accepted ≠ feature works. Claim an OSPF/BGP adjacency, route or ping only with evidence from the user.
- Never copy credentials, usernames, keys, SNMP communities or `.env` values into the report, even from logs; the
  script masks them, keep it that way for anything the user pastes.
- Do not overwrite an existing report for the same date: add `-2`, or append a new section if the user prefers.
- After writing, list the CLAUDE.md §12 "Results so far" text that should change and offer to update it (or hand it
  to the `docs-scope-keeper` agent). Do not commit unless asked.
