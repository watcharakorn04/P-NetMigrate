# NetMigrate — Project Rules for Claude Code

Single source of truth: [691114-ทก1.md](691114-ทก1.md) (approved project proposal, ทก.01).
If anything here conflicts with that file, the proposal wins. Do not expand scope beyond it.

## 1. Project status & tech stack

Network Configuration Conversion System for Multi-Vendor Migration.
Bidirectional translation **Cisco IOS-XE ⇄ Huawei VRP**, **IPv4 only**. No other vendor pair.

**Status: feature-complete, `ASSET_VERSION = "0.6.25"`.** Milestones 1–5 are done and the baseline is
**2,496 `pytest` tests passing** (`.venv\Scripts\python -m pytest -q` → `2496 passed`; the Node harnesses in `tests/js/`
are skipped automatically without Node). Live EVE-NG validation has only just
started (one USG6000V, see §12).
Branch `fix/audit-hardening-by-farm` (on top of v0.6.19; `ASSET_VERSION` is `0.6.25` because of the module 7 UI) adds:
- module 7: link/port direction, stub nodes for peers that were not uploaded, config audit, advisory tailored to free-text
  requirements (§7 "Module 7 rules");
- test environment isolation (`tests/conftest.py`, `tests/test_env_isolation.py`, §10);
- expanded port-state detection in `backend/core/hardware.py` (§11);
- flat (unindented / loosely indented) interface blocks keep their interface context (§2 "Parser input tolerance");
- `REASON_BPDUGUARD_INTERFACE` and `REASON_IPSG_VLAN` moved out of `NOT_NEEDED` to intentional `"แปลงไม่ได้"` (§4);
- Cisco `show running-config` header lines handled as `NOT_NEEDED` (§2 "Parser input tolerance");
- hybrid AI dispatch tightened: `auto_ai_eligible` also on `AI_COMPLEX_COMMANDS` blocks, never for
  `REASON_BAD_VALUE` / `REASON_UNKNOWN_IF` (§3);
- deploy hardening: position-aware `final_commands`, startup recovery of interrupted `running` deployments, `finally`
  job completion + bounded `_JOBS`, live push stops at the first CLI error without saving, decommissioned devices
  refused for live mode (§5.4);
- inventory IPv4 validation rejects unusable SSH targets (§7);
- secret stripper also covers GLBP (`glbp <g> authentication …`) and IS-IS (`isis authentication-mode …`,
  `domain-authentication-mode …`) keys (§5.2);
- security-gate hardening (§5.1, §5.2, §5.4; tests `tests/test_audit_hardening_gates.py`): a `no`/`undo` prefix never
  hides a credential, more key/username patterns, multi-line key/certificate blocks stripped line by line, banners
  stay closed when a stripped line was their header or closing line, the history guard lets only the stripper's
  exact advisory through, and the deploy plan/start filter every physical line and refuse unsafe commands.

| Milestone | Delivered |
|---|---|
| 1 | Core foundation: IR, enums, security gate (`secret_stripper.py`) |
| 2 | Pre-scan analyzer, bidirectional parsers/renderers, Tier-1 rules |
| 3 | Tier-2 and Tier-3 rules |
| 4 | AI/Hybrid translation engine, bilingual TH/EN web UI |
| 5 | All 8 modules from proposal §2.3.1 |

All 8 modules are implemented. Every page has a bilingual **TH/EN** UI (`backend/i18n.py`,
`backend/i18n_pages.py`) and **Light/Dark** themes (Tailwind `darkMode: "class"`, saved in
`localStorage["netmigrate-theme"]` and applied before first paint in `frontend/templates/partials/theme_init.html`).
The shell is responsive: the header toggle `#nav-open` (the only trigger, `app.js`) opens the sidebar as a
slide-over drawer with a dimmed backdrop below `lg` (1024px; closes on backdrop click, `Escape` or a link click) and
collapses it to an icon-only mini rail (`w-16`, native `title` tooltips) at `lg` and up, saved in
`localStorage["nm_sidebar_collapsed"]` and restored before first paint as `<html class="nm-sidebar-collapsed">`.
Sidebar links never get count badges or extra elements (number + icon + label only). The 8 modules are grouped
(Migration 1–2, Operations 3–5, Analysis & System 6–8, `web.NAV_MODULES[i]["group"]`) by separate divider `<li>` items;
group labels hide in the mini rail. The top bar has a desktop version pill (`#app-version`, `v{{ asset_v }}`), then on the
right only the AI status pill (`#health-badge`, links to `/settings`, live-pulse `#health-pulse` while AI is ready), a
segmented EN | TH switcher and the theme toggle. **No global keyboard shortcuts (v0.6.18):** there is no command palette,
no search pill, no `Ctrl+K` / `Ctrl+B` listener and no sidebar footer hint, so standard browser shortcuts are never
intercepted; `app.js` only handles `Escape` to close the mobile drawer. Do not reintroduce them.
Motion (v0.6.19, `partials/styles.html`): one spring-like curve `--nm-ease: cubic-bezier(0.22, 1, 0.36, 1)`;
`#sidenav` uses `transition-all duration-[340ms] ease-[cubic-bezier(0.22,1,0.36,1)]` and its number/label/group heading
fade + slide over 250ms (`--nm-dur-label`; the mini rail never uses `display: none`, labels go `position: absolute` +
`opacity: 0`, the icon is centred by padding). `#nav-backdrop` fades opacity + backdrop blur in over 250ms (`nmBackdropIn`).
`#main-content` has the 380ms `nm-page-enter` entrance (`translateY(14px) scale(0.992)`) plus `nm-stagger`: its top-level
`> div` / `> section` / `> form` cascade in (`nmStaggerIn`, 420ms, 55ms steps); `app.js` removes `nm-stagger` after
`STAGGER_DONE_MS` (900ms) so panels revealed later don't replay it. Toasts (`#nm-toasts`, `partials/toasts.html`,
`window.showToast`) enter in 280ms from `translateY(16px) scale(0.95)` and get `.nm-toast-leaving` (240ms, `TOAST_EXIT_MS`
in `app.js`) before removal. `.nm-btn*` / sidebar links have `transition-all duration-200` + `active:scale-[0.98]`,
sidebar links also `hover:translate-x-0.5`; KPI tiles (`.nm-kpi` on the history tiles, every `dl[id$="-summary"] > div`)
lift with `hover:-translate-y-0.5 hover:shadow-md`. Entrances use `backwards` fill (no lingering transform). Open/closed
state is still the `hidden` class. Under `prefers-reduced-motion: reduce` keyframes are off, transitions are 0.01ms and
toasts are removed at once (spinners keep running).

**Stack** (Python 3.11+, see [requirements.txt](requirements.txt)):

| Concern | Library |
|---|---|
| Web framework | FastAPI + Uvicorn, Jinja2 templates, `python-multipart` |
| UI | Tailwind CSS (CDN), vanilla JS per page in `frontend/static/js/` |
| Persistence | SQLite, one file, stdlib `sqlite3` via `backend/db.py` (tables created on demand) |
| Settings | `pydantic-settings` + `python-dotenv` (`backend/config.py`) |
| LLM client | `httpx`, talking to any **OpenAI-compatible** Chat Completions endpoint |
| SSH deploy | `netmiko` + `paramiko>=4.0,<5.0` (Paramiko 5 dropped SHA-1 key exchange / `ssh-rsa`, the only ones the EVE-NG USG6000V offers) |
| Tests | `pytest` (+ optional Node harness in `tests/js/`) |
| Stdlib | `difflib` (diff/version compare), `zipfile` (batch), `ipaddress` |

## 2. Architecture: source-to-source translator

```
raw text ─► strip_secrets ─► Parser (per vendor) ─► IR (vendor-agnostic) ─► Renderer (per vendor) ─► labelled lines
                                   │
                                   └─► (hybrid / ai_only / user-selected) sanitized lines ─► AI ─► "มาจาก AI ต้องตรวจสอบก่อนใช้"
```

- `backend/core/engine.py` is the pipeline entrypoint (`convert`, `convert_selected`).
- `backend/core/parsers/` has one parser per vendor. Parsers never emit target syntax.
- `backend/core/ir.py` is the Intermediate Representation: it represents config *intent*, not text.
- `backend/core/renderers/` has one renderer per vendor. Renderers never read source text.
- `backend/core/rules/` holds the conversion rules. Each rule reports whether it converted its block
  **completely** (`complete: bool`) so the mode engine knows whether to fall back.
- Every syntax difference is classified **D** (Direct: 1:1 word/line), **T** (Transform:
  1 line → 1 line, argument format changes, e.g. `10,20,30-35` ⇄ `10 20 30 to 35`) or
  **S** (Structural: block nesting/order changes, e.g. OSPF).
- Round-trip fidelity is compared **at the IR level**, never at the text level.

### Parser input tolerance (`backend/core/parsers/common.py::_build_tree`, `rules/tier1_system.py`)

- **Flat interface blocks:** hand-typed or flattened configs often put interface sub-commands at column 0 (or with
  uneven indentation). `_build_tree` (`_adopt_flat_interface_children`) re-indents a column-0 line under the
  `interface …` (Huawei also `port-group …`) header above it **only** when it matches the per-vendor allow-list of
  interface-only commands (`_FLAT_IF_CHILD`, also with a `no ` / `undo ` prefix), exactly as the device would run it in
  interface mode. Any other line (global command, another view header, the exit word, a `!`/`#` separator, a blank
  line) ends the interface context; multi-line banner headers never take children. Children are therefore never
  orphaned to global config, and in `hybrid` an unconverted child is sent to AI with its parent interface header
  (`AIItem.parent_source` / `parent_target`), never as a bare global line. Tests:
  `tests/test_parser_context_and_not_needed.py`.
- **Cisco `show running-config` header:** `Building configuration...`, `Current configuration : <n> bytes` and a
  top-level `version <x.y>` are `NOT_NEEDED` (`REASON_SHOW_RUN_BOILERPLATE`): counted as covered by pre-scan, never
  sent to AI, never deployed. `version 2` inside `router rip` is still converted. Tests:
  `tests/test_showrun_boilerplate.py`.

### Rule coverage (3 risk tiers, all implemented)

| Tier | File(s) | Coverage |
|---|---|---|
| 1 | `tier1_system.py`, `tier1_vlan.py`, `tier1_interface.py`, `tier1_routing.py`, `interface_names.py` | hostname/domain/NTP target/syslog target/file assembly (`configure terminal`⇄`system-view` rendered first, `end`⇄`return`, `write memory`/`copy run start`⇄`save force` after it, `no ip domain-lookup`, `ip routing`, bare `enable`, `aaa new-model` (VRP runs AAA by default; never `aaa-enable`), `aaa group server tacacs+ <name>` block (VRP uses `hwtacacs-server template` directly; never `acs-group`), `service password-encryption` and `logging synchronous` (anywhere, incl. inside `line con`/`line vty`) → not needed); `snmp-server location <text>`⇄`snmp-agent sys-info location <text>` (whenever SNMP config is translated, final assembly `huawei_vrp.advise_snmp_agent` writes the SYSTEM comment `# แนะนำ: snmp-agent …` once before the first `snmp-agent` line, rule or AI output, never the command; Huawei bare `snmp-agent` → not needed for Cisco; Huawei `snmp-agent sys-info version v1|v2c|v3|all` → not needed with `REASON_SNMP_SYS_INFO_VERSION` (Cisco enables SNMPv3 and generates the local engine ID once `snmp-server group … v3` exists); final Cisco assembly `normalize_huawei_leaks` turns a top-level `snmp-server engineID local` without a hex engine ID into a review comment with `WARN_CISCO_SNMP_ENGINE_ID` (`% Incomplete command`), and the Cisco AI prompt forbids it); SNMP views `snmp-server view <name> <oid> included|excluded`⇄`snmp-agent mib-view included|excluded <name> <oid>` (never without `mib-view`; wildcard `*` OIDs stay unconverted); view exits `exit`⇄`quit` (one per nested Huawei view; every rendered Huawei `vlan <id>`, `interface`, `port-group`, `user-interface` and `bgp <asn>` block always ends with `quit`, source `exit` or not; final assembly `huawei_vrp.close_views` (every mode, incl. AI output) adds any missing `quit` after `interface`, `port-group`, `user-interface`, `radius-server template`, `hwtacacs-server template`, `stp region-configuration` and `bgp <asn>`, where ` quit` closes `ipv4-family` first; an added `quit` after an AI header keeps the AI label); banners `banner login <d>…<d>`⇄`header login information <d>…<d>` and `banner motd <d>…<d>`⇄`header shell information <d>…<d>` (never `header banner`; multi-line text kept verbatim; unsafe delimiter replaced with a warning); VLAN & port (access/trunk/STP edge; port-security `maximum <n>`⇄`max-mac-num <n>`, violation⇄`protect-action`, sticky; `ip dhcp snooping trust`⇄`dhcp snooping trusted`, `no ip dhcp snooping trust`⇄`undo dhcp snooping trusted`; interface-level `spanning-tree bpduguard enable` → intentional `"แปลงไม่ได้"` (`REASON_BPDUGUARD_INTERFACE`: Huawei has no per-port BPDU guard and `stp bpdu-protection` is system-view only, so this is **not** a target default); `stp edged-port disable`⇄`no spanning-tree portfast` (never `spanning-tree portfast enable|disable`; final Cisco assembly `normalize_huawei_leaks` rewrites leaked AI forms, provenance kept, `WARN_CISCO_PORTFAST_SYNTAX`); IP Source Guard interface `ip source check user-bind enable`⇄`ip verify source`; Huawei per-VLAN `ip source check user-bind enable` (inside `vlan <id>`) → intentional `"แปลงไม่ได้"` with `REASON_IPSG_VLAN` (the VLAN loses IPSG unless the admin configures the ports, so **not** a target default; TH/EN advice to apply `ip verify source` on the access ports), and `cisco_iosxe.guard_vlan_ip_verify_source` turns any `ip verify source` inside a Cisco `vlan <id>` block (AI output) into a review comment with `WARN_CISCO_VLAN_IP_VERIFY`); interfaces incl. `interface range`⇄`port-group group-member` (numbers verbatim); `no switchport`⇄`undo portswitch`, always the **first** line of the interface view (`huawei_vrp.order_undo_portswitch` also reorders AI output); EtherChannel `interface Port-channel<id>`⇄`interface Eth-Trunk<id>`, member `channel-group <id> mode active`⇄`eth-trunk <id>` + `mode lacp-static` in the Eth-Trunk (`mode on` → manual; PAgP/passive not supported; `mode lacp-static` is the **first** command of the Eth-Trunk view (only `undo portswitch` precedes it; `huawei_vrp.order_lacp_static` also reorders AI output); Eth-Trunk always rendered before its members, also for AI output via `huawei_vrp.order_eth_trunk`; member L2 settings (`switchport mode/access vlan/trunk allowed vlan/trunk native vlan`) are never rendered on the member: `"ไม่ต้องใช้คำสั่งนี้"` when the Eth-Trunk has the same value, otherwise intentional `"แปลงไม่ได้"`; AI `port link-type`/`port trunk pvid|allow-pass`/`port default vlan` inside a member become review comments via `huawei_vrp.guard_eth_trunk_members`; Cisco target, every mode: `cisco_iosxe.propagate_port_channel_l2` copies `switchport mode trunk` + `switchport trunk native vlan`/`allowed vlan` of `interface Port-channel<id>` into every member (`interface` or `interface range`) with `channel-group <id> mode …`, before the channel-group line, keeping the Port-channel line's provenance (AI stays AI), skipping settings the member already states, `WARN_PORT_CHANNEL_MEMBER_L2`; Huawei `port trunk pvid vlan` itself is still `"แปลงไม่ได้"`); `storm-control <type> level <max> [<min>]`⇄`storm-control <type> min-rate percent <min> max-rate percent <max>` (always `percent`, whole numbers only); `switchport voice vlan <id>`⇄`voice-vlan <id> enable`; access + voice VLAN → `port link-type hybrid`, `port hybrid pvid vlan <avid>`, `port hybrid untagged vlan <avid>`, `port hybrid tagged vlan <vvid>`, `voice-vlan <vvid> enable` (VRP access ports reject `voice-vlan`; voice-only keeps the hybrid-port warning); Huawei → Cisco voice port (`voice-vlan <v> enable` with exactly `port link-type hybrid`/`port hybrid pvid vlan <p>`/`port hybrid untagged vlan <p>`/`port hybrid tagged vlan <v>`, `tier1_vlan._finalize_voice_hybrid`) → `switchport mode access` + `switchport access vlan <p>` + `switchport voice vlan <v>`, the untagged/tagged lines `"ไม่ต้องใช้คำสั่งนี้"` (`REASON_VOICE_HYBRID_ABSORBED`); any other hybrid VLAN set stays `"แปลงไม่ได้"`; Huawei → Cisco `switchport mode access` (RULE, `WARN_CISCO_ACCESS_MODE_ADDED`, source line = the port-security/voice line) is rendered before `switchport port-security`/`switchport voice vlan` on a port with no mode (not routed/member/virtual, no unconverted `port link-type`/`hybrid`/`trunk` line), since Cisco rejects port-security on a dynamic port; HSRP `standby <g> ip/priority/track` → `vrrp vrid <g> virtual-ip/priority/track interface <if> reduced <dec>` inside the interface (object tracks resolved from `track <obj> interface <if> line-protocol`, never a standalone `bfd track`; `standby preempt` → not needed); Cisco VRRP `vrrp <g> ip/priority/track <obj> decrement <dec>` → the same Huawei `vrrp vrid` lines through the same track-object resolver (global `track` consumed, never sent to AI; no HSRP warning; `vrrp <g> preempt` → not needed); VRRP preemption `vrrp vrid <g> preempt-mode timer delay <s>`⇄`vrrp <g> preempt delay minimum <s>`, `preempt-mode disable`⇄`no vrrp <g> preempt`, Huawei bare `preempt-mode` → `vrrp <g> preempt` (never `vrrp <g> timers preempt …`, also forbidden in the Cisco AI prompt); Huawei `vrrp vrid <g> track interface <if> reduced <n>` → global `track <obj> interface <if> line-protocol` (SYSTEM, assigned number) + `vrrp <g> track <obj> decrement <n>`, never `vrrp <g> track <if>`; static routes; OSPFv2 incl. `ip ospf network point-to-point`⇄`ospf network-type p2p`, `passive-interface default`⇄`silent-interface all`, `no passive-interface <if>`⇄`undo silent-interface <if>`; every Huawei `area` view closed with ` quit`, then `default-route-advertise` and `log-peer-change` (⇄ `log-adjacency-changes [detail]`, never `log-peer-change enable`; `detail` warns) at `ospf` view level, then `quit` (never nested inside an area); router-id only in the `ospf <id> router-id <rid>` header (AI duplicates inside the view become comments via `huawei_vrp.dedupe_ospf_router_id`) |
| 2 | `tier2_services.py` | RIP, redistribute, default route, NTP, syslog, VTY/console (`login local`⇄`authentication-mode aaa`, `line con 0`⇄`user-interface con 0`), SSH server (`ip ssh version 2`⇄`ssh server compatible-ssh1x disable`, `time-out`⇄`ssh server timeout`, `authentication-retries`⇄`ssh server authentication-retries`, `ip ssh source-interface <if>`⇄`ssh server source-interface <if>`, never `source-ip`; Huawei `stelnet server enable` → not needed (Cisco SSH starts once `ip domain name` + `crypto key generate rsa` exist, optionally `ip ssh version 2`); **never** `ip ssh server enable` (does not exist on Cisco) in any mode: final Cisco assembly `cisco_iosxe.guard_ip_ssh_server_enable` comments it out with `WARN_CISCO_NO_SSH_SERVER_ENABLE`), Huawei standalone `aaa` (enters the AAA view) → not needed with `REASON_HUAWEI_AAA_VIEW` (a bare `aaa` on Cisco IOS gives `% Incomplete command.`; its child lines stay unconverted/reviewed individually; the Cisco AI prompt forbids bare `aaa`), `clock timezone ICT 7 0`⇄`clock timezone ICT add 07:00:00`, DHCP snooping (`ip dhcp snooping vlan 10,20` → per-VLAN `vlan <id>`/` dhcp snooping enable`/`quit`, never `dhcp snooping enable vlan …`; `dhcp enable` only as a comment advisory), global `spanning-tree portfast bpduguard default`⇄`stp bpdu-protection`, `spanning-tree mode rapid-pvst`⇄`stp mode rstp` and `spanning-tree portfast default`⇄`stp edged-port default` (both with a semantics warning; other STP modes unconverted), `spanning-tree vlan <list> root primary|secondary` → `stp root primary|secondary` (no vlan parameter, single-instance warning; when both roles appear, only `stp root primary` is kept whatever the source order and every secondary line gets the intentional `REASON_STP_ROOT_CONFLICT` (MSTP needed for per-VLAN roots); H→C `stp root primary|secondary` → `spanning-tree vlan <every VLAN declared in the source> root …` (resolved in a parse finalizer, `WARN_STP_ROOT_PVST_VLANS`; no declared VLAN → intentional `REASON_STP_ROOT_NO_VLANS`; never a bare `spanning-tree root …`; primary wins over secondary); `stp bpdu-protection` → `spanning-tree portfast bpduguard default` (never without `portfast`); Huawei per-VLAN `dhcp snooping enable` → one global `ip dhcp snooping vlan <list>` (+ `ip dhcp snooping` from the global line); `ssh server compatible-ssh1x disable` → `ip ssh version 2` (the Cisco AI prompt forbids `ip ssh server algorithm …`/3des-cbc lists and an unrequested `write memory`)), H→C SNMPv3 group `snmp-agent group v3 <g> [privacy|authentication|noauthentication] [read-view <rv>] [write-view <wv>] [notify-view <nv>] [acl <num>|acl name <n>]` → one `snmp-server group <g> v3 priv|auth|noauth [read <rv>] [write <wv>] [notify <nv>] [access <acl>]` (IR `snmp_groups`, rendered after the ACLs; Basic ACL numbers mapped by type; Advanced ACL → intentional `REASON_SNMP_ACL_ADVANCED`, Cisco `access` takes standard ACLs only; range-gap ACL or unknown clause → `"แปลงไม่ได้"`; a group whose ACL is rejected as a whole is demoted with `REASON_ACL_BINDING_DROPPED`), `ip arp inspection vlan <list>` (DAI) → intentional `"แปลงไม่ได้"` `REASON_DAI_PER_VIEW` (VRP S-series needs `arp anti-attack check user-bind enable` per interface/VLAN view, no system-view equivalent; never auto-sent to AI); H→C: per-VLAN `arp anti-attack check user-bind enable` (inside `vlan <id>`) → one global `ip arp inspection vlan <list>` (IR `dai_vlans`), interface `arp anti-attack check user-bind trust` → `ip arp inspection trust`, and when DAI VLANs exist every `dhcp snooping trusted` interface also gets `ip arp inspection trust` (RULE, translation of the trusted line, `WARN_DAI_TRUST_DERIVED`; Huawei DAI trusts snooping-trusted ports, Cisco needs the line), `logging source-interface <if>`⇄`info-center loghost source <if>`, `logging trap <level|0-7>`⇄`info-center source default channel 2 log level <level>` (per-vendor level names, never `info-center loghost trap`; H→C also accepts a trailing `state on` and `channel loghost`, e.g. `… log level informational` → `logging trap informational`, never `logging message-counter`; other channels stay unconverted), interface `ip helper-address <ip>`⇄` dhcp select relay` (once per interface) + `dhcp relay server-ip <ip>` (VRP S-series; SYSTEM comment advisory `ADVISORY_DHCP_RELAY` that `dhcp enable` is needed in system-view, never the command; Huawei `dhcp select relay` → not needed) (no user-account commands). Final Huawei assembly (`huawei_vrp.order_global_dhcp_snooping`, every mode incl. AI output) keeps global `dhcp snooping enable` + its `dhcp enable` advisory before any interface/port-group with `dhcp snooping trusted` |
| 3 | `tier3_bgp_acl.py` | BGP, ACL, with behavioural tests (silent-failure risk). `bgp log-neighbor-changes`⇄`log-peer-change` at `bgp` view level (never inside `ipv4-family`, never `trap-modify-enable`, never `log-neighbor-changes` on VRP). An ACL with any unconvertible entry is rejected as a whole, and **every** line of its block (incl. the failing entry, e.g. `deny ip any any log`) gets the intentional `REASON_ACL_PARTIAL`, so hybrid never sends an ACL fragment to AI |

## 3. Pre-scan + 3 conversion modes

- **Pre-scan** (`backend/core/prescan.py`, `POST /api/prescan`) always runs first and converts nothing.
  It reports the rule-coverage % for the file and lists the line numbers the rules do not support,
  so the user can choose a mode. `backend/services/mode_selector.py` resolves the effective mode.
- `hybrid` (**default**): rules first. AI is called **only** when (a) no rule matches the block,
  (b) a rule matched but reported incomplete, or (c) the block header matches the configured
  complex-command list (`AI_COMPLEX_COMMANDS`; there the AI output replaces the rule output).
  - Cisco-target snippets (hybrid and user-selected, not `ai_only`): `engine._ai_lines` drops every
    standalone `configure terminal` / `conf t` / `configure` / `end` line from the AI answer before
    inserting it (inside an `interface`/`line` view they cause `% Invalid input detected`); the Cisco
    AI prompt also forbids them in snippet answers.
  - Hybrid **never auto-sends** lines whose reason is out-of-scope, "not supported",
    intentionally-not-converted, `REASON_BAD_VALUE` (invalid value in the source line) or `REASON_UNKNOWN_IF`
    (unknown interface name) (`rules/base.py::auto_ai_eligible`): for the last two the source line itself is wrong
    and an AI would only guess a "corrected" value. Saying `"แปลงไม่ได้"` is safer than producing a plausible
    command whose meaning has shifted.
  - `auto_ai_eligible` also applies to `AI_COMPLEX_COMMANDS` blocks (case c, `engine._build_jobs`): only the
    block's eligible lines are sent; ineligible unconverted lines stay `"แปลงไม่ได้"`. When the header itself is
    not sendable, the sent children keep the parent header as context. A block with nothing sendable is skipped.
  - The user can still pick any of those `"แปลงไม่ได้"` lines **manually** and send only them
    via `POST /api/convert/selected` (`engine.convert_selected`).
- `rule_only`: never sends anything externally. Unconvertible lines are kept, labelled
  `"แปลงไม่ได้"`, and listed so the user can *manually* pick which ones to send to AI.
- `ai_only`: sends all (sanitized) commands to AI.
- If the AI service or API key is unavailable, or the AI answers garbage, the result is exactly
  the `rule_only` result plus a notice (`NOTICE_AI_UNAVAILABLE` / `NOTICE_AI_FAILED`).
  The service never stops.
- AI self-reported confidence is **never** used to decide trustworthiness.

### Bidirectional final-assembly guardrails (`engine._finalize`, every mode incl. `ai_only`/`hybrid`)

- **No auto-fill save (both targets):** unless the source had a save command (`ir.field_lines["save"]`),
  `common.strip_unrequested_save` removes every `save` / `save force` (Huawei) or `write memory` / `wr` /
  `copy run start` (Cisco) line, AI-injected or not. Both AI prompts forbid an unrequested save.
- **Huawei target:**
  - `huawei_vrp.strip_premature_quit` (runs before `close_views`): a `quit` directly after an `interface`,
    `port-group`, `user-interface`, `acl`, `ospf` or `bgp` header that is followed by the block's indented
    commands (AI turning Cisco `!` into `quit`) is removed; consecutive identical `quit` lines collapse into
    one. An empty block (`quit` then a top-level command) is kept. The prompt forbids `!` → `quit`.
  - `huawei_vrp.fix_bare_vrrp_preempt`: bare `vrrp vrid <g> preempt-mode` (`Error: Incomplete command`) →
    `vrrp vrid <g> preempt-mode timer delay 0`, provenance kept, `WARN_HUAWEI_VRRP_PREEMPT_DELAY`.
  - `huawei_vrp.guard_snmp_advanced_acl` (before `guard_snmp_acl_refs`): `snmp-agent group … acl
    3000–3999` (Advanced, rejected by VRP) → the matching Basic ACL (num − 1000, e.g. 3000 → 2000) when that
    ACL is defined in the output (`WARN_SNMP_ACL_ADVANCED_REMAPPED`), otherwise a review comment
    (`WARN_SNMP_ACL_ADVANCED`). The prompt allows Basic 2000–2999 only.
- **Cisco target:**
  - Inside `normalize_huawei_leaks`: `guard_global_snooping_trust` moves an `ip dhcp snooping trust` /
    `ip arp inspection trust` written in global config mode (mode tracked as a pasted script would, so an
    unindented line right after `interface …` still belongs to it) into the first `interface Port-channel<N>`,
    else the first `switchport mode trunk` interface (`WARN_CISCO_SNOOPING_TRUST_RELOCATED`); when an
    interface already has it or there is no uplink it becomes a review comment
    (`WARN_CISCO_SNOOPING_TRUST_GLOBAL`). Then `inject_arp_inspection_trust` adds `ip arp inspection trust`
    after every `ip dhcp snooping trust` when `ip arp inspection vlan …` exists (provenance kept,
    `WARN_DAI_TRUST_DERIVED`). The prompt says both are interface-level and both go on uplinks with DAI.
  - `cisco_iosxe.ensure_port_channel_no_shutdown`: every `interface Port-channel<N>` without
    `shutdown`/`no shutdown` gets ` no shutdown` after its last command (AI when the header is AI, otherwise
    `SYSTEM`; `WARN_CISCO_PORT_CHANNEL_NO_SHUT`). The H→C→H round trip therefore sees an explicit admin-up
    Eth-Trunk (VRP's default).

## 4. Per-line provenance labels (exact Thai strings, do not paraphrase)

Every output line carries exactly one label, in every mode (`backend/core/ir.py::Provenance`):

| Enum (`Provenance`) | Exact string | Deployable |
|---|---|---|
| `RULE` | `"มาจากกฎ"` | yes |
| `AI` (alias `AI_REVIEW`, the same member) | `"มาจาก AI ต้องตรวจสอบก่อนใช้"` | **no** |
| `SYSTEM` | `"ระบบสร้างขึ้นเอง"` | yes (commands only; comments are always stripped) |
| `UNCONVERTED` | `"แปลงไม่ได้"` | **no** |
| `NOT_NEEDED` | `"ไม่ต้องใช้คำสั่งนี้"`: the command is redundant because of a target default (e.g. `switchport trunk encapsulation dot1q` → Huawei; `switchport nonegotiate` → Huawei, which has no DTP — never `undo negotiation auto`) or is not configuration intent (`show running-config` header lines). This is **not** the same as `"แปลงไม่ได้"`: a command whose function would be **lost** on the target (e.g. `REASON_BPDUGUARD_INTERFACE`, `REASON_IPSG_VLAN`) is intentional `"แปลงไม่ได้"`, never `NOT_NEEDED`. | **no** |

`Provenance.deployable` returns true only for `RULE` and `SYSTEM`.

**What `SYSTEM` covers (as implemented):**
- **The only command block the system adds on its own:** for Huawei BGP, `ipv4-family unicast` +
  `peer <ip> enable` per neighbor (see §6). The only other auto-added command is the Cisco-target
  ` no shutdown` on an `interface Port-channel<N>` that states no admin state (see §3 guardrails).
- ACL header lines whose number the system *assigned* during type-based mapping
  (`acl number …` / `ip access-list … <n>`) carry `SYSTEM` plus a collision warning. These are
  translations of a source line, not added commands.
- Advisories written as target-vendor **comments**, never as commands: credential-stripped notices,
  the AI-secret notice, and `stelnet server enable`. Huawei needs SSH enabled with this command, but
  the renderer only writes it as a `SYSTEM` comment advisory (`ADVISORY_STELNET`) and never emits it
  as a command. Likewise a Cisco trunk with no allowed-VLAN list gets the comment advisory
  `ADVISORY_TRUNK_ALLOW_ALL` ("…port trunk allow-pass vlan all") right after `port link-type trunk`,
  never the command itself.

Nothing is ever silently dropped. Unsupported or out-of-scope commands are written as comments
using the **target** vendor's comment marker (`!` Cisco, `#` Huawei) with a review warning.
Out of scope (comment + review label, never dropped): IPv6, OSPFv3, RIPng, IS-IS, QoS policy,
Route-Map/Route-Policy, VRF, Tunnel & ATM interfaces, and every "not supported" item in §6.

## 5. SECURITY & DEPLOYMENT GUARDRAILS (non-negotiable, every mode, every code path)

1. **Strip before storage.** `history_service` runs `strip_secrets_keep_lines()` (a wrapper over
   `strip_secrets`) before writing to SQLite (`netmigrate.db`). Credential lines are replaced by a
   fixed-text advisory so before/after line numbers still align. The `devices` table has no
   username/password columns. `deployments` stores the filtered commands and the log, never SSH
   credentials. The final persistence guard (`history_service._safe_line`) checks every physical line of a
   multi-line text on its own and lets a credential-looking line through **only** when it is exactly the
   stripper's own advisory (`secret_stripper.is_secret_advisory`, anchored regex over the fixed text and the known
   categories); any other line that merely carries the `[ระบบสร้างขึ้นเอง]` label is stored as
   `[ตัดข้อมูลลับออกก่อนบันทึก]` when it contains a trigger word.
2. **Strip before AI.** Credentials, usernames, keys and community strings (incl. VRRP/HSRP/GLBP keys: Huawei `vrrp vrid <g>
   authentication-mode …`, Cisco `vrrp|standby|glbp <g> authentication …`; IS-IS `isis authentication-mode …` /
   `domain-authentication-mode …`) are removed by
   *deterministic rules* (`backend/core/secret_stripper.py::strip_secrets`) **before** any request to an
   external AI API is assembled. This applies in `hybrid`, `ai_only`, user-selected sends from
   `rule_only`, and topology descriptions. `ai_translator.py` re-applies the filter (defence in
   depth). **Stripper coverage** (`_RULES`, first match wins, matched after removing leading blanks, a comment
   marker and any `no ` / `undo ` prefix, so `undo local-user admin` or `no tacacs-server key X` are still
   stripped): besides the lines above, AAA sub-mode keys `server-private … key …` and `pac key …`; group-less
   `standby|vrrp|glbp authentication …` (group 0); `crypto key|isakmp key|pki|ca …`; `tunnel key …`;
   `ntp-service authentication-keyid …`; PPP/dialer usernames (`ppp chap hostname|user`, `ppp pap sent-username|
   local-user`, `ppp eap identity|local password`, `dialer remote-name|user|hostname`); the catch-all trigger words
   `password|passwd|secret|cipher|irreversible-cipher|shared-key|community|username|pass-phrase|passphrase|wpa-psk|psk`
   and `authentication-mode md5|hmac-*|sha*|simple|plain|cipher|keychain` anywhere in a line. **Multi-line key /
   certificate blocks** (`_line_categories`, a state machine over the whole text) are stripped by position, each
   body line with its own fixed advisory so line numbers stay aligned: PEM armor `-----BEGIN …-----` … `-----END …-----`
   (an unterminated PEM block strips everything after it, fail closed), `crypto pki|ca certificate chain` and
   `crypto key pubkey-chain` (indented / hex / `certificate` / `quit` body up to the next column-0 command), paste-in
   `crypto pki import|authenticate` / `crypto key import` (until `quit` or a blank line), `key-string` hex
   continuation lines, Huawei `rsa|dsa|ecc|sm2 peer-public-key` … `peer-public-key end` and `public-key-code begin` …
   `public-key-code end`. **Banners with a stripped line** (`engine._parser_input`): when a multi-line banner's header
   or closing line was stripped (e.g. `banner motd ^C Forgot your password?`), the parser gets a stand-in made only of
   the banner keywords + delimiter (`tier1_system.banner_header`) or the bare delimiter, never any stripped text, so
   the banner stays one closed block and its text lines never become stray global commands (unconverted, sent to AI);
   the stand-in line is `IGNORED` (never counted, selected or sent to AI) and the stripped line keeps its advisory. **Output sanitization:** every AI answer line is checked with `contains_secret()` and
   dropped, replaced by the `ADVISORY_AI_SECRET` advisory. Never rely on prompt instructions to hide
   secrets. **IPv4 octet guard:** final Huawei assembly (`huawei_vrp.guard_invalid_ipv4`, every mode)
   turns any command containing an IPv4 address/mask with an octet > 255 (LLM typo such as
   `255.255.255.3255`) into a review comment with `WARN_INVALID_IPV4` (also added to the result
   warnings), so it is never deployed; banner bodies are skipped. The Huawei AI prompt also requires
   ACL `destination-port eq`/`source-port eq` (never bare `destination eq`), VTY `access-class <acl> in`
   kept as `acl <num> inbound`, and `storm-control action` only `block`/`normal` (never `protect`); ACL `any` is implicit (never `source any`/`destination any`); SNMP views always `snmp-agent mib-view …`; `snmp-agent group v3 … acl <num>` numeric Basic 2000–2999 only (from Cisco standard ACLs; never Advanced 3000–3999, see `guard_snmp_advanced_acl` in §3), never a named ACL; final assembly `huawei_vrp.guard_snmp_acl_refs` (every mode) gives a group whose ACL is not defined by an emitted `acl [number] <num>` (source ACL blocked/unconverted) the warning `WARN_SNMP_ACL_MISSING` (also in the result warnings) plus a SYSTEM comment to create the Basic ACL first; Cisco `root primary` + `root secondary` → only `stp root primary` (comment that `stp mode mstp` is needed); every `ip dhcp snooping trust` interface MUST get `dhcp snooping trusted`. **SNMPv3 orphan groups:** SNMPv3 users (`snmp-agent usm-user` / `snmp-server user`) are always stripped, so final assembly `common.advise_snmpv3_users` (both targets, every mode) writes the SYSTEM comment `ADVISORY_SNMPV3_USER` once before the first emitted `snmp-server group <n> v3 …` / `snmp-agent group v3 …` plus `WARN_SNMPV3_USER_MANUAL` in the result warnings (never creates the user). **Interactive commands** (`rsa local-key-pair create`, `crypto key generate`, …;
   `secret_stripper.is_interactive_command`) in AI answers are replaced by the SYSTEM comment
   `ADVISORY_AI_INTERACTIVE` ("ตัดข้อมูลลับออก …") because they prompt `[Y/N]` and hang scripted pushes.
   **Cisco target final assembly** (`engine._finalize`, every mode incl. AI output; never invents commands, only
   `propagate_port_channel_l2` copies existing Port-channel trunk lines onto its members, see Tier 1):
   `cisco_iosxe.normalize_huawei_leaks` (top-level `sysname <name>` → `hostname <name>`; `interface range
   <type><prefix><a> to [<type>]<prefix><b>` → `interface range <type><prefix><a> - <b>`, same prefix/type only;
   `interface Vlanif<id>` (any case) → `interface Vlan<id>`; `class-map match-or <name>` (Huawei `operator or`) →
   `class-map match-any <name>`; `ip snmp mib-view <args>` → `snmp-server view <args>` (Huawei order
   `included|excluded <view> <oid>` reordered to `<view> <oid> included|excluded`); indented `ospf network <type>`
   inside an `interface` block → `ip ospf network <type>` (`p2p`/`p2mp`/`nbma` → `point-to-point`/
   `point-to-multipoint`/`non-broadcast`); a top-level `snmp-server engineID local` without a hex engine ID →
   review comment with `WARN_CISCO_SNMP_ENGINE_ID` (`% Incomplete command`); provenance kept, so AI stays AI; the Cisco AI prompt also requires `hostname`, dash ranges, `logging trap
   <level>` for `info-center source … log level <level>`, keeping `interface Eth-Trunk<id>` `description`
   lines on `interface Port-channel<id>`, `interface Vlan<id>` (never `Vlanif`), global `track <id> interface …`
   before the interface, `class-map match-any` for `operator or`, `ip ospf network …` and `snmp-server view …`),
   `hoist_nested_track` (an indented `track <id> interface <if> …` inside an `interface` block moves, unindented with
   its provenance, to global config right before that `interface` header), `guard_ip_ssh_server_enable` (see Tier 2), `guard_vlan_ip_verify_source` (see Tier 1), `order_global_stp` (global `spanning-tree mode …` / `spanning-tree mst …` blocks, incl. `spanning-tree mst configuration`, found after the first `interface` move before it, unchanged; a column-0 `exit` right after `spanning-tree mst configuration` moves with it, never orphaned), `strip_stray_global_exit` (runs after `order_global_stp`: a column-0 `exit` while already in global config mode, i.e. no open `interface`/`line`/`vlan`/`router`/`policy-map` (+ nested `class`)/`class-map`/`ip access-list`/`spanning-tree mst configuration`/`track`/… sub-mode, is removed because it drops `(config)#` to `#` and the next command or `end` fails with `% Invalid input detected`; sub-mode exits, indented exits and banner bodies are kept), `guard_empty_policy_map` (an applied `policy-map` with no `class` gets `WARN_CISCO_EMPTY_POLICY_MAP`; the scan covers every line after the header, indented or not, skipping comments, `!` text and `exit` lines, and ends at the first column-0 non-policy-body command, so an unindented `class <name>` is no false positive; the Cisco AI prompt requires Huawei `traffic behavior` actions directly under `class <classifier>` inside the applied `policy-map <policy>`, never a separate `policy-map <behavior>`), and `guard_orphan_login_authentication`, which
   turns `login authentication <list>` inside `line con`/`line vty` into a review comment with
   `WARN_CISCO_AAA_LIST_MISSING` unless the output also has `aaa new-model` and
   `aaa authentication login <list> …` (the Cisco AI prompt forbids it too; use `login local` or manual AAA
   review). For Huawei → Cisco only, `advise_cisco_deploy` adds result warnings (TH/EN): `WARN_CISCO_TRUNK_ENCAP`
   when `switchport mode trunk` is emitted (older L3 Catalyst need `switchport trunk encapsulation dot1q`,
   Catalyst 9000 rejects it; never auto-added), `WARN_CISCO_DTP_DEFAULT` for a shutdown physical L2 port with no
   `switchport mode` (`dynamic auto`; recommend `switchport mode access` + `switchport nonegotiate`), and
   `WARN_CISCO_PORT_NUMBERING` once per conversion when a physical interface keeps 3-tuple `0/0/x` numbering.
3. **Never output secrets.** Passwords, hashes and keys never appear in converted files, neither as
   commands nor **inside `!` or `#` comments**. Emit a manual-configuration advisory instead, telling
   the admin to reconfigure on the target device.
4. **Strip before deploy** (`backend/services/deploy_service.py::build_plan`):
   - Push **only** `RULE` (`"มาจากกฎ"`) and `SYSTEM` (`"ระบบสร้างขึ้นเอง"`) command lines.
   - Always strip comment lines, `UNCONVERTED`, `AI`/`AI_REVIEW`, and `NOT_NEEDED` lines.
   - Mode entry/exit and save lines (`TERMINATORS`: `configure terminal`, `system-view`, `end`,
     `return`, `save force`, `write memory`, …) are not pushed: Netmiko enters/leaves config mode
     itself and saves with `save_config()`.
   - Also strip credential/user lines (`strip_secrets` + `contains_secret`). Removed credentials
     are reported without their text. Interactive commands are stripped too (reason `interactive`).
     `build_plan` splits every labelled `text` into physical lines (`str.splitlines`: `\n`, `\r`, U+2028, …) and filters
     each one under its line's label, so a credential can never ride inside another command; one `strip_secrets` pass
     runs over the whole text, so a line inside a multi-line key/certificate block is removed by its position too; a
     labelled line is reported at most once, with its own line number.
   - **Fail-closed start** (`start_deployment`, `_unsafe_command`): any command that is not a single non-empty
     line, or that is a credential, an interactive command or a comment, rejects the whole request with
     `DeployError("unsafe_command", …)` before anything is recorded or sent; the message gives only a count, never the
     command. `final_commands` output never contains such lines, so this only stops other callers.
   - Deployment always shows the full command list and requires explicit user confirmation.
   - **Confirmed-list re-filter** (`final_commands`, called by `POST /api/deploy/run`): the (possibly edited) list is
     filtered again; a line whose text matches an AI / unconverted line of the plan is removed **unless** it aligns
     (by position and count, `difflib.SequenceMatcher`) with a deployable line of the confirmed plan. So a RULE
     `quit` / ` shutdown` confirmed N times is kept N times in place even when an AI line has the same text, while
     every extra copy (AI text pasted back anywhere) is still removed.
   - **Simulation (dry-run) is the default** and contacts nothing. Real mode needs a device from the
     inventory that the user confirms is a self-built **EVE-NG** lab node.
   - Target SSH credentials stay **in memory only**. They are handed to the worker thread, never
     logged, never written to SQLite, and cleared (`params.clear()`) once the session opens.
   - **Decommissioned devices:** `start_deployment` refuses `live` mode to an inventory device whose status is
     `decommissioned` (`DeployError("decommissioned", …)`, HTTP 422 from `/api/deploy/run`); change the inventory
     status first. Simulation against such a device is still allowed and contacts nothing.
   - **CLI errors in live mode:** one config session (`config_mode()`), commands sent **one at a time** with
     `send_config_set([c], enter_config_mode=False, exit_config_mode=False)`; every output line is checked with
     `deploy_service.is_cli_error` (`_CLI_ERROR_MARKERS`: `% invalid`, `% incomplete`, `% ambiguous`,
     `% unknown command`, `error:`, `unrecognized command`, case-insensitive). Each match is counted and logged at
     `ERROR` level (a line carrying a credential is counted but never echoed). The push **stops at the first rejected
     command** (nothing after it is sent), config mode is left in a `finally`, `save_config()` is **not** called (a
     partially applied push must never reach the startup configuration), an `ERROR` line reports how many commands
     were not sent and tells the admin to review / roll back the running configuration, and the job finishes
     `failed`. Only clean output is saved and finishes `success`.
   - **Renames in live mode** (`_send_one`, `_RENAME_RE`): `sysname` / `hostname` changes the prompt Netmiko learned at
     login. On Huawei the rename is sent with `terminator=r"\]"` and `set_base_prompt()` follows at once; for both
     vendors `set_base_prompt()` runs again before `save_config()`. Without it the push ends in `ReadTimeout` although
     the device applied the command. Tests: `tests/test_deploy_rename_prompt.py` (real Netmiko drivers, emulated CLI).
   - **Job lifecycle:** `_finish` sets `job.done = True` in a `finally`, so the SSE stream always ends even when the
     final SQLite write fails or the worker crashes. `_JOBS` is bounded (`MAX_JOBS = 200`): the oldest **finished**
     jobs are evicted, running jobs are kept (the full log stays in SQLite). At startup (`main.py` lifespan)
     `recover_interrupted_deployments` marks every `deployments` row still `running` from a previous process as
     `failed` and appends an `ERROR` log line (`INTERRUPTED_MESSAGE`: review the device's running configuration).
5. **Batch `.zip` safety** (`backend/services/batch_service.py`):
   - Archives are read entirely **in memory** and never extracted to disk.
   - **Zip Slip:** absolute paths, drive letters, `..` components and backslash tricks are
     rejected, and output names are reduced to a safe basename.
   - Only `.txt`/`.cfg`. **Encrypted** entries and **binary** content (NUL bytes, undecodable) are
     skipped.
   - **Zip-bomb limits:** `MAX_ENTRIES`, `MAX_FILE_BYTES` (read with a hard cap, never trusting the
     declared size), `MAX_TOTAL_BYTES`, `MAX_RATIO`.

Tests asserting zero leakage (AI-bound text, output files incl. comments, SQLite rows, deploy
payload) must always pass. Do not weaken or skip them.

## 6. Critical vendor edge cases

- **BGP → Huawei:** Cisco activates neighbors automatically; Huawei does not. Always
  auto-generate `ipv4-family unicast` + `peer <ip> enable` per neighbor, labelled
  `"ระบบสร้างขึ้นเอง"`. (Without it the session comes up but silently exchanges no routes.)
- **ACL numbers:** map by ACL *type*, never copy the number.

  | Type | Cisco IOS-XE | Huawei VRP |
  |---|---|---|
  | Standard/Basic | 1–99 | 2000–2099 |
  | Standard/Basic | 1300–1999 | 2100–2799 |
  | Extended/Advanced | 100–199 | 3000–3099 |
  | Extended/Advanced | 2000–2699 | 3100–3799 |

  Huawei 2800–2999 and 3800–3999 have no Cisco equivalent → mark unconvertible / warn.
  Any number the system assigns is labelled `"ระบบสร้างขึ้นเอง"` with a collision warning.
  ACL rule sequence numbers are renumbered preserving order.
- **Port numbers are never translated.** Only the interface *type name* changes; slot/port
  numbers are kept as-is, with a warning when the slot is non-zero. Exception: virtual
  interfaces (`Loopback`, `Vlanif`, `Eth-Trunk`) whose number is just a name
  (`Vlanif10` ⇔ `interface Vlan10`).
- **Default mismatches: warn, never guess values.** Static route AD=1 (Cisco) vs
  Preference=60 (Huawei); Serial HDLC (Cisco) vs PPP (Huawei), so cross-vendor serial must be PPP
  on both; default-gateway style; redistribute default metrics; BGP neighbor activation.
  (No warning for default port admin state.) Only auto-fill the BGP block above.
- **Intentionally not converted** (shown as review lines): `port trunk allow-pass vlan all`
  (H→C), `ip route ... name X` (C→H), redistribute without explicit metric (both),
  Huawei ACL 2800–2999/3800–3999 (H→C), `port link-type hybrid` (except the H→C voice VLAN pattern, Tier 1), `vlan 10,20` followed by
  `name X`, anything referencing Route-Map/Route-Policy, RIP with >1 process, password lines.
- **Allowed normalizations:** `vlan batch 10 20 30` → one VLAN block each; prefix length
  → full dotted mask; ACL rule renumbering; Cisco `line vty 0 15` → Huawei `user-interface vty 0 4`
  (with a note: common Huawei maximum); top-level unconverted/AI lines are placed in source order
  (after the section that precedes them in the source), not appended at the end.

### Supported vs not supported

| Group | Supported | Not supported |
|---|---|---|
| OSPFv2 | single process, multi-area, stub, silent-interface, interface params, default-route originate | multi-process, NSSA, virtual link, ABR summarization, authentication, timers, no-summary |
| RIP | v2, single process | authentication, timers |
| BGP | single AS, IPv4 neighbors | peer group, RR, confederation, route filtering, other AFs |
| ACL | IPv4 basic/advanced, named & numbered, applied to interface | L2 ACL, time-range, user-defined, other policy use |
| Serial | type name, basic props, link-layer protocol | clock rate, channelization, frame relay |
| Redistribute | static, direct/connected, OSPF, RIP (metric must be explicit) | route-map/route-policy |

## 7. The 8 modules & route map (proposal §2.3.1)

| # | Module | Pages | API | Code (under `backend/`) |
|---|---|---|---|---|
| 1 | Single CLI / File Conversion | `GET /` | `GET /api/health`, `POST /api/prescan`, `POST /api/convert`, `POST /api/convert/selected` | `main.py`, `core/engine.py`, `core/prescan.py` |
| 2 | Batch File Conversion | `GET /batch` | `POST /api/batch/convert`, `GET /api/batch/{batch_id}`, `GET /api/batch/{batch_id}/download` (zip + `migration_report.txt/.json`) | `routes/batch.py`, `services/batch_service.py` |
| 3 | Device Inventory (registry only, never reads devices; IPv4 must be a usable SSH target, see below) | `GET /inventory` | `GET/POST /api/devices`, `GET/PUT/DELETE /api/devices/{device_id}` | `routes/inventory.py`, `services/inventory_service.py` |
| 4 | Configuration Deployment | `GET /deploy` | `POST /api/deploy/plan`, `POST /api/deploy/run`, `GET /api/deploy/jobs/{job_id}/events` (SSE log), `GET /api/deployments` (items + whole-table `summary` counts), `GET /api/deployments/{id}`, `GET /api/deployments/{id}/log.txt` | `routes/deploy.py`, `services/deploy_service.py` |
| 5 | Dashboard & Audit History | `GET /history`, `GET /history/{conversion_id}` | `GET /api/dashboard`, `GET /api/history`, `GET /api/history/export`, `GET /api/history/compare` (**`difflib` version comparison**), `GET/DELETE /api/history/{id}`, `GET /api/history/{id}/diff`, `/download`, `/export`, `POST /api/diff` | `routes/history.py`, `services/history_service.py`, `core/diff.py` |
| 6 | System Settings & UI | `GET /settings` | `GET /api/settings/coverage` | `routes/settings_page.py`, `i18n*.py`, `web.py` |
| 7 | Topology Analysis & Configuration Advisory (3-level templates) | `GET /topology` | `POST /api/topology/analyze`, `POST /api/topology/tailor` (advisory preview for free-text requirements), `POST /api/topology/describe` (optional AI prose, sanitized) | `routes/topology.py`, `core/topology.py`, `core/topology_layers.py`, `core/topology_peers.py`, `core/config_audit.py`, `core/requirements.py`, `core/advisory.py` |
| 8 | Hardware Compatibility Validation (pure rules, 4 verdicts) | `GET /hardware` | `GET /api/hardware/catalog`, `POST /api/hardware/check` | `routes/hardware.py`, `core/hardware.py` |

**Module 7 rules** (tests: `tests/test_topology_advisory_upgrade.py`):
- **Stubs** (`core/topology_peers.py`): peers the configs reference but nobody uploaded (next hop, BGP neighbor, the other host
  of a /30 or /31, a device name in a port description, NTP/syslog/DHCP server, a routed subnet) go to `result["stubs"]` /
  `["stub_links"]`, **never** into `devices` / `links`. `status` is `unuploaded` or `external` (ISP, public address, other AS).
  Vendor, model and role of a stub are never guessed; an address derived from the subnet is marked `inferred_p2p`; the local
  port of a remote server is given only when a connected subnet or static route proves it, otherwise `null`.
- **Direction** (`uplink`/`downlink`/`peer`/`unknown` + `traffic` + `direction_reason`) is seen from the device owning the port
  (links: from side `a`, `b_direction` is the mirror). Evidence order: NAT, default route, description, eBGP (stubs), tier,
  static route, LAN subnet. Contradicting ends skip that evidence; no evidence gives `unknown`.
- **Direction wording:** `uplink` = `"ขาออก"` / Outbound, `downlink` = `"ขาเข้า"` / Inbound, always tied to the device + port it
  belongs to: in the tables and cards both ends have their own label, glyph and tooltip (`dirTip`: node, port, peer, evidence); on
  the map each end has its own arrow (leaves the device = outbound, enters = inbound, diamond = both ways) and the wording is in the
  details card. Never one generic label for a whole link.
- **Map** (v0.6.23 diagram look, `topology.js`): a node is an icon with its text below, no box. Icon = role (`ICONS`, `ROLE_ICON`:
  router, switch, L3 switch, `?` when unknown), colour = vendor, second line = platform; a hardware model is never shown because a
  config does not state one. Not-uploaded peers are dashed (`?`, cloud for external), service stubs are a server icon.
  On the canvas a link has only port name + that port's address + direction arrow at each end. Subnet, protocols, evidence, layer
  and cross-layer go to the `#topo-detail` card (`describe`): hover / focus shows it, click / Enter pins it, ×, Escape on the focused
  item or a click on the background closes it. `placeCard` puts it where it covers least (never the item or the pointer, rather not
  connected nodes / labels / links, inside the visible part of the map) and keeps `CLEAR` (20px) to nodes and labels while there is
  room. Never put mid-link text back. The same text is the `aria-label`; the .svg file has it
  as `<title>` instead. Key handlers sit on the map items, never on `document`.
  Stubs with `service: true` (categories only NTP/syslog/DHCP) are off the map until `#topo-services` is toggled, but always in the
  stub table and JSON export. Stubs fan out behind their own device (`sectors`), stub edges are thinner than links, names wrap and are
  never cut with `…`, and the canvas grows until nodes and labels have room (label growth is bounded).
- **Node highlight** (v0.6.24, `select` / `setFocus` / `paintFocus`; tests: `TestNodeFocus`): a click / Enter / Space on a node (device or
  stub) pins its card and dims everything except the node, its links, their labels and the nodes at the other end. The same node
  again, the background, Escape or a redraw (filter, toggle, new analysis) clears both; × closes only the card. A click on a link of
  the highlighted node keeps the highlight, any other link clears it. `#topo-view-status` announces it (its line height is
  reserved, the map must not move on a click) and is the .svg caption. Dimming is `opacity` **attributes** set by `paintFocus` on the
  page and on the file alike, never page-only CSS. JSON records `map_view.highlighted_node` only. Display only: no API call.
- **Layer filter** (v0.6.22, `core/topology_layers.py` + `topology.js`; tests: `tests/test_topology_layers.py`): pure rules put `layers`
  (`l2` / `l3`) on devices, links and stub links. A switch with one addressed VLAN interface and no routing is `l2` only (management IP);
  a subnet that ends on a VLAN interface belongs to both layers. `#topo-layer-all|l3|l2` narrows the map, the link table and the peer
  table (counts read `n / total`); the KPI strip, device cards, subnet/VLAN tables, AI summary and JSON data always cover the whole
  network (JSON only adds `map_view`). A link with exactly one end in the layer is cross-layer: dimmed with its outside device, marked
  in the table, hidden by `#topo-toggle-cross`. Devices of the layer left without a link are hidden (named in `#topo-view-status`) until
  `#topo-toggle-unlinked`; `#topo-toggle-stubs` hides not-uploaded peers. These toggles change the map only, never a table. The SVG
  file is the map as shown, with the status line as caption. A new analysis resets the layer to All.
- **Device order** (v0.6.25, `ringOrder`; tests: `TestDeviceOrder`): devices keep the upload order on the ring unless links cross in it;
  then they move to where the fewest links cross, first device fixed at the top. Made once per result from all links, so a layer or
  toggle never shuffles the devices that stay. Drawing only: `devices`, tables and JSON keep the upload order.
- **Control bar** (v0.6.25): `#topo-layers` (segmented buttons, what network) and `#topo-toggles` (on/off pills, what else is drawn,
  incl. `#topo-services`) are two labelled groups with a divider; the second hides when no pill applies. `#topo-export` holds exports only.
- **Port labels**: beside their line, as close to their own port as possible (`findSpot`), and the two labels of one link are placed
  together on the same side (`placeLabels`), at least `GAP`, better `ROOM`, from other labels when there is room, not on another link's line and nearer to their own
  line than to any other. `placeAll` lets every link choose again once all labels are placed. Never place them one by one again.
- **Audit** (`core/config_audit.py`, `device["audit"]`): pure rules, TH/EN text inside the finding. Raw text is only used for
  yes/no checks: a finding has line numbers and fixed text, never any part of a credential line. Values missing from the file are
  commented `<PLACEHOLDER>` lines, never guessed.
- **Requirements** (`core/requirements.py`, `POST /api/topology/tailor`, stateless: the same files are sent again): rules turn each
  clause into `advisory.Adjustments` (default = the unchanged standard templates); a negated value is never applied; every clause
  is reported as applied / problem / not understood. Clauses no rule understood go to AI only when the user ticks the box, and
  **never** when any line looks like a credential. AI gets those clauses + port names/VLAN ids only; its answer is gated by
  `ai_section` (credentials, interactive, mode/save, reload/erase, invalid IPv4, placeholders) and labelled
  `"มาจาก AI ต้องตรวจสอบก่อนใช้"`. The output is a preview: no provenance lines, not stored, no path to `/api/deploy`.

**Inventory IP validation** (`inventory_service`, `DeviceIn._ipv4`): IPv4 only, and never an unusable SSH target:
loopback `127.0.0.0/8`, unspecified `0.0.0.0`, multicast `224.0.0.0/4` and limited broadcast `255.255.255.255` are
rejected (HTTP 422). Use the EVE-NG node's management IP.

## 8. Repository layout

```
691114-ทก1.md               approved proposal (single source of truth)
CLAUDE.md  README.md
requirements.txt  pytest.ini  .env.example  .gitignore
.claude/                    team Claude Code tooling, committed (see §13)
  agents/                   security-gate-reviewer  rule-author  test-runner  eve-lab-analyst
                            ui-i18n-checker  docs-scope-keeper
  skills/                   bump-version/ (SKILL.md + scripts/bump_version.py)
                            lab-report/   (SKILL.md + scripts/deploy_facts.py)
Report_Document/            Thai project report (history: never rewrite old results):
  Project Report/            chapters 2–5
  สรุปผลทดลอง/                EVE-NG lab reports + Claude Code tooling summary
  รายงานความก้าวหน้า/          progress reports
backend/                    Python package (server, rules, services); run as `backend.main:app`
  main.py                   FastAPI app: module 1 routes + includes routers below
  config.py                 Settings (pydantic-settings, .env)
  db.py                     stdlib sqlite3; tables conversions, devices, deployments, batch_skipped
  deps.py                   get_db / get_translator dependencies
  web.py                    Jinja2 env, FRONTEND_DIR/TEMPLATES_DIR/STATIC_DIR, nav, lang helpers, ASSET_VERSION
  i18n.py  i18n_pages.py    TH/EN strings (every UI key must have both languages)
  routes/
    batch.py  deploy.py  hardware.py  history.py  inventory.py  settings_page.py  topology.py
  core/
    ir.py                   IR + enums (Vendor, ConversionMode, SyntaxCategory, Provenance)
    engine.py               pipeline: strip → parse → rules/AI → render; convert / convert_selected
    prescan.py              coverage % + unsupported line list (no conversion)
    secret_stripper.py      deterministic credential filter (security gate)
    vendor_detect.py        Cisco vs Huawei auto-detection
    diff.py                 difflib-based before/after and version diffs
    topology.py             module 7 rule-based topology analysis
    topology_layers.py      module 7 network layer (L2 / L3) of devices and links, for the map filter
    topology_peers.py       module 7 link direction + stubs for peers that were not uploaded
    config_audit.py         module 7 gaps / risks + suggested lines per device (pure rules)
    requirements.py         module 7 free-text requirements -> template adjustments + AI answer gates
    advisory.py             module 7 three-level configuration templates
    hardware.py             module 8 catalogue + 4-verdict compatibility (pure rules)
    parsers/    __init__.py  common.py  cisco_iosxe.py  huawei_vrp.py
    renderers/  __init__.py  common.py  cisco_iosxe.py  huawei_vrp.py
    rules/      __init__.py  base.py  interface_names.py
                tier1_system.py  tier1_vlan.py  tier1_interface.py  tier1_routing.py
                tier2_services.py  tier3_bgp_acl.py
  services/
    ai_translator.py        OpenAI-compatible httpx client + input/output secret filtering
    mode_selector.py        resolves hybrid / rule_only / ai_only (+ unavailable fallback)
    batch_service.py        in-memory zip handling + batch conversion + reports
    deploy_service.py       deploy plan filter, simulation & Netmiko jobs, SSE logs
    history_service.py      sanitized audit history + dashboard stats
    inventory_service.py    device registry CRUD
frontend/                   UI only (no Python): served by the backend, see frontend/README.md
  templates/                Jinja2 pages (rendered by backend/web.py::render_page)
    base.html               page shell: <head>, body, blocks title/content/scripts + partial includes
    partials/               theme_init.html (theme before first paint)  styles.html (Tailwind CDN,
                            config, fonts, nm-* component classes)  header.html (top bar)
                            sidenav.html (8-module nav: mobile drawer / desktop mini rail)  footer.html
                            convert_tabs.html (Single/Batch switcher, included by both pages)
                            toasts.html (#nm-toasts region filled by window.showToast in app.js)
                            guided_empty.html (guided_steps macro: 3-step empty states, Single + Hardware)
    convert_single.html  batch.html  inventory.html  deploy.html
    history.html  history_detail.html  settings.html  topology.html  hardware.html
  static/                   mounted at /static
    js/       app.js  convert.js  batch.js  inventory.js  deploy.js
              history.js  history_detail.js  settings.js  topology.js  hardware.js
    samples/  cisco_sample.txt  huawei_sample.txt
              batch/  sw-access-01.cfg  core-rtr-01.txt  huawei-dist-01.cfg  ("Load sample batch", fictional lab values)
tests/
  conftest.py               per-test temp SQLite (real netmigrate.db never touched) + autouse env/.env isolation
  helpers.py
  fixtures/                 cisco_tier1.txt  cisco_tier23.txt  cisco_with_secrets.txt
                            huawei_tier1.txt huawei_tier23.txt huawei_with_secrets.txt
  js/                       Node harnesses running the real page scripts against a stub DOM (skipped without Node):
                            align_harness.js  batch_harness.js  convert_harness.js  deploy_harness.js
                            hardware_harness.js  history_harness.js  inventory_harness.js  settings_harness.js
                            shell_harness.js (app.js: no shortcuts, toasts, NM.copy, sidebar)  topology_harness.js
  # core, rules and security
  test_secret_stripper.py  test_prescan.py  test_tier1_rules.py  test_tier2_rules.py  test_tier3_rules.py
  test_ai_hybrid.py  test_ai_translator.py  test_ai_only_safeguards.py  test_hybrid_verification.py
  test_huawei_accuracy.py  test_two_tuple_ports.py  test_medium_verification.py  test_banner_stp_vlan_order.py
  test_enterprise_verification.py  test_enterprise_guardrails.py  test_enterprise_core_upgrades.py
  test_final_refinements.py  test_rule_refinements_round3.py  test_vrp_precision_polish.py
  test_vrp_semantic_refinements.py  test_cisco_target_refinements.py  test_cisco_target_postprocessing.py
  test_huawei_cisco_medium_refinements.py  test_huawei_cisco_final_fixes.py  test_huawei_cisco_enterprise_tier.py
  test_snmpv3_polish.py  test_huawei_aaa_view.py  test_bidirectional_guardrails.py
  test_parser_context_and_not_needed.py  (flat interface blocks, NOT_NEEDED vs intentional reclassification)
  test_showrun_boilerplate.py            (`show running-config` header lines)
  test_env_isolation.py     (no LLM/DB env var or local .env reaches a test)
  test_audit_hardening_gates.py  (no/undo prefix, new key patterns, key/cert blocks, banner stand-ins,
                            exact history advisory, per-line deploy filter, fail-closed start_deployment)
  # modules and services
  test_batch.py  test_deploy.py  test_deploy_rename_prompt.py  test_history.py  test_inventory_hardware.py  test_topology_settings.py
  test_topology_advisory_upgrade.py      (direction, stubs, audit, tailored advisory: rules, API, UI)
  test_topology_layers.py   (module 7 layer filter, cross-layer links, label spacing, diagram look, details card)
  # web UI
  test_web_ui.py  test_ui_samples.py  test_frontend_layout.py  test_batch_ui.py  test_inventory_ui.py
  test_deploy_ui.py  test_history_ui.py  test_settings_ui.py  test_hardware_ui.py  test_topology_ui.py
  test_final_ux_polish.py  test_visual_inventory_polish.py  test_deploy_dashboard_polish.py
  test_responsive_shell.py  test_saas_shell_polish.py  test_ui_motion.py
```

Static URLs carry `?v={{ asset_v }}`. Bump `web.ASSET_VERSION` (currently `"0.6.25"`) on any UI/JS change and update
the version assertions in `tests/` (`grep -rn '0.6.25' tests`).
Partials are included at column 0 (`{% include "partials/x.html" %}`) because each partial keeps its
own indentation; keep it that way so the rendered HTML stays unchanged. UI text lives in
`backend/i18n.py` / `backend/i18n_pages.py` (the backend also translates warnings with it), not in
`frontend/`.

## 9. Environment configuration (`.env`, see `.env.example`)

| Variable | Default | Purpose |
|---|---|---|
| `LLM_API_KEY` | *(empty)* | Empty → AI unavailable → automatic `rule_only` fallback with a notice |
| `LLM_API_BASE_URL` | `https://api.openai.com/v1` | Any OpenAI-compatible base; the client POSTs to `{base}/chat/completions` |
| `LLM_MODEL` | `gpt-4o-mini` | Model name sent to the endpoint |
| `LLM_TIMEOUT_SECONDS` | `60` | Request timeout |
| `AI_COMPLEX_COMMANDS` | *(empty)* | Comma-separated, case-insensitive block-header prefixes hybrid always sends to AI, e.g. `router bgp,bgp` |
| `DATABASE_URL` | `sqlite:///./netmigrate.db` | Single SQLite file |

**Google AI Studio / Gemini**: when the base URL contains `generativelanguage.googleapis.com` or the
model starts with `gemini-`, `ai_translator.py` automatically uses the native REST API
(`/v1beta/models/{model}:generateContent`, `x-goog-api-key` header, JSON response mode) instead of
`/chat/completions`. On failure, the fallback banner shows the reason (auth / invalid model / rate
limit / timeout / network / server / bad request / unusable answer), and the client logs the HTTP
status and provider message. The key is never logged.

```
LLM_API_KEY=<AI Studio key>
LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.5-flash
```

Never commit `.env` or real device configs containing secrets.

## 10. Running & testing

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                                   # then fill in LLM_* if AI is wanted
.venv\Scripts\python -m uvicorn backend.main:app --reload    # http://127.0.0.1:8000
.venv\Scripts\python -m pytest -v                        # must be all green before "done"
```

- `tests/conftest.py` gives every test its own throw-away SQLite file. Tests must **never**
  touch the live `netmigrate.db`; keep any new DB-using test on that fixture.
- AI tests use fake translators and never call a real LLM endpoint.
- **Environment isolation** (autouse fixture `_isolated_env` in `tests/conftest.py`): every test runs with
  `LLM_API_KEY`, `LLM_API_BASE_URL`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `AI_COMPLEX_COMMANDS` and `DATABASE_URL`
  removed from the environment, `Settings.model_config["env_file"]` set to `None` (the local `.env` is never read),
  the `get_settings` cache cleared before and after, and `app.dependency_overrides[get_settings]` set to
  `safe_settings()` (defaults, empty API key). A developer's real key can therefore never make a test reach a real
  LLM; a test that needs AI must inject a fake translator explicitly. `tests/test_env_isolation.py` guards this.
- JS harness tests in `tests/js/` are skipped automatically when Node is not installed.
- **Baseline: `2496 passed`.** A change that lowers this count (other than deliberately removed tests) or turns any
  test red is not done.

## 11. Development methodology

- **TDD with pytest**: write the failing test for a rule *before* the rule. Fixtures live in
  `tests/fixtures/`. Run `.venv\Scripts\python -m pytest -v` before declaring work done.
- Rules were built in the 3 risk tiers of §2, in order. Tier 3 (BGP, ACL) is not "done"
  without behavioural tests (silent-failure risk).
- Hardware compatibility checks (module 8) are pure rules, deterministic and fully unit-tested.
  **Port state** (`hardware.port_state`, `PortState` `active` / `prepared` / `unused`): a physical port counts as
  configured when any `_CONFIG_FIELDS` entry is set (`_is_set`: list fields such as `storm_control`,
  `dhcp_relay_servers`, `vrrp_groups` count only when non-empty; `None`/`False` never count) or it has notes.
  Besides description, IPv4, port mode, access/trunk VLANs, STP edge, link protocol, OSPF params and ACLs, the list
  includes `channel_group`, `routed`, port-security (`port_security`, `_max`, `_action`, `_sticky`), `voice_vlan`,
  `dhcp_snooping_trusted`, `ip_source_guard`, `dai_trusted`, `storm_control`, `dhcp_relay_servers` and
  `vrrp_groups`. Configured + `shutdown` → `prepared`; configured or explicit `no shutdown`/`undo shutdown` →
  `active`; otherwise `unused`. So feature-only ports (e.g. an Eth-Trunk member, a DHCP-snooping-trusted uplink)
  are never trim candidates and are never shut by topology/advisory templates.
- Every new UI string needs both TH and EN entries. Every new page must work in Light and Dark.

## 12. EVE-NG live validation: status and what still depends on it

Everything above is verified by unit/behavioural tests with **simulated** devices only (fake Netmiko, fake AI). The
exception is one first live push (2026-12-15, results below). A teammate picking this up for lab testing:

1. **Choose the images first.** Live behaviour depends on the EVE-NG images selected, and the choice is still open:
   a Cisco image (IOS-XE / IOSv-L2 / Catalyst 9000v) and a Huawei VRP image. Several Huawei rules target VRP
   **S-series switch** syntax; the Huawei images usually available for EVE-NG (e.g. CE switch, AR/NE router) may
   accept a different command set, so a rejection there may be an image mismatch rather than a rule bug.
   Record the exact image names/versions with the results.
2. **Set up:** register each node in **Inventory** with its management IPv4 (not loopback/`0.0.0.0`/multicast/
   broadcast) and the correct vendor, keep status `active`, and confirm it is a self-built EVE-NG lab node.
   Always run **Simulation** first, review the full command list, then switch to live.
3. **What only the lab can confirm** (not provable by the test suite):
   - Netmiko `device_type` mapping, SSH login/enable/`config_mode()` on the chosen images, prompt detection and
     timing, and `save_config()` (`write memory` / `save` + `[Y/N]` confirmation) on each image.
   - That `_CLI_ERROR_MARKERS` match the error text the chosen images actually print (e.g. Huawei
     `Error: Unrecognized command found at '^' position.`, Cisco `% Invalid input detected at '^' marker.`), so the
     push really stops at the first rejected command and nothing is saved.
   - Image-specific syntax acceptance: interface naming and numbering (`0/0/x` vs 2-tuple), `switchport trunk
     encapsulation dot1q` (older L3 Catalyst vs Catalyst 9000), Huawei S-series-only commands (`port-group`,
     `dhcp snooping`, `arp anti-attack`, `voice-vlan`, `storm-control … percent`, `stp bpdu-protection`), SNMPv3
     group/view lines, VRRP/track, and BGP `ipv4-family unicast` + `peer <ip> enable` actually exchanging routes.
   - Advisory-only items the admin must apply by hand (`stelnet server enable`, `dhcp enable`, SNMPv3 users,
     `crypto key generate rsa`, credentials) and the behaviour after they are applied.
   - Startup recovery after stopping the server mid-push (row becomes `failed` with the interrupted message).
   **Results so far** (EVE-NG CE 6.2.0-4): Huawei **USG6000V** (VRP5) accepted SSH login, `config_mode()`, 4 loopback
   commands and `save_config()` through module 4, then a 17-command `rule_only` conversion from Cisco (`sysname`, loopback,
   `GigabitEthernet1/0/1` address, single-area OSPF, static route) with no CLI error, prompt renamed, saved. This shows
   syntax acceptance only: no OSPF adjacency or traffic was tested, and every Cisco image is still untested. Its
   `GigabitEthernet0/0/0` (management) is in `vpn-instance default`, so global routes cannot use that subnet. The AR1000v 5.170 image at hand never reached a CLI. NE40E is VRP8 and needs
   `commit`, which the `huawei` device type does not send, so it is not a usable target yet.
4. **Report** per image: commands sent, CLI errors seen, whether save ran, and any rule output the device rejected.
   A rejected RULE/SYSTEM line is a rule bug: add a failing test first (§11), then fix the rule. Do not loosen the
   deploy filter, provenance labels or security gates to make a lab run pass.

## 13. Claude Code agents & skills (`.claude/`)

Project tooling added 2026-12-15. Every agent and skill applies the rules of this file and never loosens a guardrail.

| Agent (`.claude/agents/`) | Use for | Model | May edit |
|---|---|---|---|
| `security-gate-reviewer` | §4–§5 review of a diff: secret flow, labels, AI dispatch, deploy filter, zip; before every PR | opus | no |
| `rule-author` | add/fix a conversion rule test-first (§2–§6, §11) | opus | code + tests (the only one) |
| `test-runner` | run `pytest`, compare with the §10 baseline, summarize failures | haiku | no |
| `eve-lab-analyst` | map device-rejected commands to rules: rule bug / image mismatch / environment; draft failing tests (§12) | opus | lab reports only |
| `ui-i18n-checker` | TH/EN, Light/Dark, `ASSET_VERSION`, shell and module 7 map rules (§1, §7, §8) | sonnet | no |
| `docs-scope-keeper` | scope vs `691114-ทก1.md`; keep CLAUDE.md, README.md, `Report_Document/` in step with the code | sonnet | docs only |

| Skill (`.claude/skills/`) | What it does |
|---|---|
| `/bump-version [x.y.z]` | `scripts/bump_version.py` (`--dry-run` first) bumps `web.ASSET_VERSION`, every exact match in `tests/**/*.py` and `tests/js/*.js`, and only the *current-version* lines of CLAUDE.md, README.md and frontend/README.md (marker list `DOC_MARKERS`); history markers such as `(v0.6.25, …)` and `Report_Document/` stay; then runs the tests. CRLF-safe. |
| `/lab-report [deployment ids]` | `scripts/deploy_facts.py` reads `netmigrate.db` **read-only** (`mode=ro`), masks every line with `contains_secret`, and the skill writes a Thai `Report_Document/สรุปผลทดลอง/รายงานทดสอบ-EVE-NG-<date>.md` in the existing format; never claims adjacency/traffic without evidence. |

When a guardrail, file or version in this file changes, update the matching agent/skill text too (e.g. a new
`DOC_MARKERS` entry if a doc gains another current-version line).
