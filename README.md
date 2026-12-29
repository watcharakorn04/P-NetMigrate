# NetMigrate

**ระบบแปลงการตั้งค่าอุปกรณ์เครือข่ายสำหรับการย้ายระบบข้ามผู้ผลิต**
*Network Configuration Conversion System for Multi-Vendor Migration*

ระบบแปลงไฟล์ตั้งค่าอุปกรณ์เครือข่ายแบบสองทิศทาง **Cisco IOS / IOS-XE ⇄ Huawei VRP** สำหรับโปรโตคอล **IPv4**
พัฒนาตามข้อเสนอโครงงานพิเศษ [`691114-ทก1`](691114-ทก1.md) (ทก.01) ซึ่งเป็นเอกสารอ้างอิงหลักของโครงงาน

> **สถานะ:** เวอร์ชันล่าสุด **`v0.6.25`** พัฒนาครบทั้ง 8 โมดูลแล้ว (Milestone 1–5) และผ่านการทดสอบ `pytest` ทั้งหมด **2,496 รายการ**
> (รวมงานเสริมความแข็งแรงใน branch `fix/audit-hardening-by-farm` ดู[หัวข้อ 12](#12-สถานะปัจจุบันและหมายเหตุสำหรับทีม))
> **เริ่มทดสอบกับอุปกรณ์จริงบน EVE-NG แล้ว** (Huawei USG6000V ส่งจริง 17 คำสั่ง ไม่มี error) ยังต้องยืนยันอีกหลายส่วน ดู[หัวข้อ 13](#13-การทดสอบจริงบน-eve-ng-สิ่งที่ยังต้องยืนยัน)

---

## สารบัญ

1. [ภาพรวมระบบ](#1-ภาพรวมระบบ)
2. [การแปลงแบบสองทิศทาง](#2-การแปลงแบบสองทิศทาง)
3. [ฟีเจอร์ระดับองค์กร (Enterprise / High-tier)](#3-ฟีเจอร์ระดับองค์กร-enterprise--high-tier)
4. [โหมดการแปลง 3 แบบ](#4-โหมดการแปลง-3-แบบ)
5. [นโยบายความปลอดภัย: ไม่เติมคำสั่งเอง](#5-นโยบายความปลอดภัย-ไม่เติมคำสั่งเอง)
6. [มาตรการความปลอดภัยของข้อมูลลับและการ Deploy](#6-มาตรการความปลอดภัยของข้อมูลลับและการ-deploy)
7. [ความสามารถทั้ง 8 โมดูลและส่วนติดต่อผู้ใช้](#7-ความสามารถทั้ง-8-โมดูลและส่วนติดต่อผู้ใช้)
8. [เทคโนโลยีที่ใช้](#8-เทคโนโลยีที่ใช้)
9. [การติดตั้งและเริ่มต้นใช้งาน](#9-การติดตั้งและเริ่มต้นใช้งาน)
10. [การทดสอบอัตโนมัติ](#10-การทดสอบอัตโนมัติ)
11. [โครงสร้างโปรเจกต์](#11-โครงสร้างโปรเจกต์)
12. [สถานะปัจจุบันและหมายเหตุสำหรับทีม](#12-สถานะปัจจุบันและหมายเหตุสำหรับทีม)
13. [การทดสอบจริงบน EVE-NG: สิ่งที่ยังต้องยืนยัน](#13-การทดสอบจริงบน-eve-ng-สิ่งที่ยังต้องยืนยัน)
14. [เครื่องมือ Claude Code ของโปรเจกต์ (Agents และ Skills)](#14-เครื่องมือ-claude-code-ของโปรเจกต์-agents-และ-skills)

---

## 1. ภาพรวมระบบ

NetMigrate ช่วยผู้ดูแลระบบเครือข่ายย้ายการตั้งค่าระหว่างอุปกรณ์ Cisco และ Huawei โดยไม่ต้องแปลงคำสั่งทีละบรรทัดด้วยมือ
ระบบรองรับเฉพาะคู่ผู้ผลิต Cisco IOS/IOS-XE ⇄ Huawei VRP และเฉพาะ IPv4 เท่านั้น

### สถาปัตยกรรม: Parser → IR → Renderer

```
raw text ─► strip_secrets ─► Parser (แยกตามผู้ผลิต) ─► IR (ไม่ผูกกับผู้ผลิต) ─► Renderer (แยกตามผู้ผลิต) ─► บรรทัดผลลัพธ์พร้อมป้ายกำกับ
                                   │
                                   └─► (hybrid / ai_only / ผู้ใช้เลือกเอง) บรรทัดที่กรองความลับแล้ว ─► AI ─► "มาจาก AI ต้องตรวจสอบก่อนใช้"
```

| ชั้น | หน้าที่ |
|---|---|
| **Parser** (`backend/core/parsers/`) | อ่านคำสั่งของผู้ผลิตต้นทางแล้วแปลงเป็น IR โดยไม่สร้างคำสั่งของปลายทาง |
| **Intermediate Representation (IR)** (`backend/core/ir.py`) | เก็บ *เจตนา* ของการตั้งค่า (ไม่ใช่ข้อความ) การตรวจ round-trip ทำที่ระดับ IR เสมอ |
| **Renderer** (`backend/core/renderers/`) | สร้างคำสั่งของผู้ผลิตปลายทางจาก IR โดยไม่อ่านข้อความต้นฉบับ |
| **Rules** (`backend/core/rules/`) | กฎการแปลง 3 ระดับความเสี่ยง แต่ละกฎรายงานว่าแปลงบล็อกได้ครบหรือไม่ (`complete: bool`) |

ความแตกต่างของไวยากรณ์แบ่งเป็น 3 ประเภท:

- **D (Direct):** แปลงคำต่อคำ / บรรทัดต่อบรรทัด
- **T (Transform):** 1 บรรทัด → 1 บรรทัด แต่รูปแบบอาร์กิวเมนต์เปลี่ยน เช่น `10,20,30-35` ⇄ `10 20 30 to 35`
- **S (Structural):** โครงสร้างบล็อกหรือลำดับเปลี่ยน เช่น OSPF

### ป้ายกำกับที่มาของทุกบรรทัด (Per-line Provenance)

ทุกบรรทัดผลลัพธ์มีป้ายกำกับเพียงหนึ่งป้ายเสมอ ในทุกโหมด

| ป้ายกำกับ | ความหมาย | Deploy ได้ |
|---|---|---|
| `มาจากกฎ` | แปลงด้วยกฎแบบ deterministic | ✅ |
| `ระบบสร้างขึ้นเอง` | ระบบสร้างหรือกำหนดค่าเอง (เช่น บล็อก BGP ของ Huawei, เลข ACL ที่ระบบกำหนด, คอมเมนต์แนะนำ) | ✅ (เฉพาะคำสั่ง ไม่รวมคอมเมนต์) |
| `มาจาก AI ต้องตรวจสอบก่อนใช้` | ผลจาก AI ต้องให้ผู้ดูแลตรวจสอบก่อน | ❌ |
| `แปลงไม่ได้` | ไม่รองรับ อยู่นอกขอบเขต หรือตั้งใจไม่แปลง | ❌ |
| `ไม่ต้องใช้คำสั่งนี้` | คำสั่งซ้ำซ้อนเพราะเป็นค่าเริ่มต้นของปลายทางอยู่แล้ว (เช่น `switchport trunk encapsulation dot1q` → Huawei) หรือไม่ใช่การตั้งค่า (บรรทัดหัวของ `show running-config`) ซึ่งต่างจาก `แปลงไม่ได้`: คำสั่งที่ฟังก์ชันจะ**หายไป**บนปลายทาง (เช่น `spanning-tree bpduguard enable` รายพอร์ต → Huawei, `ip source check user-bind enable` ใน `vlan <id>` → Cisco) จะเป็น `แปลงไม่ได้` (ตั้งใจไม่แปลง) เสมอ | ❌ |

ระบบไม่ทิ้งคำสั่งจากต้นทางแบบเงียบ ๆ คำสั่งที่ไม่รองรับจะถูกเขียนเป็นคอมเมนต์ด้วยเครื่องหมายของผู้ผลิตปลายทาง
(`!` สำหรับ Cisco, `#` สำหรับ Huawei) พร้อมคำเตือนให้ตรวจสอบ

### การรับไฟล์ต้นทางที่จัดรูปแบบไม่เรียบร้อย

- **บล็อก interface ที่ไม่เยื้องหรือเยื้องไม่สม่ำเสมอ:** `_build_tree` (`backend/core/parsers/common.py`) จะนับคำสั่งที่อยู่คอลัมน์ 0
  ใต้หัว `interface …` (Huawei รวม `port-group …`) ว่าเป็นของ interface นั้น **เฉพาะ**คำสั่งที่อยู่ในรายการคำสั่งระดับ interface
  เท่านั้น (allow-list ไม่เดา) เหมือนที่อุปกรณ์รันจริง บรรทัดว่าง `!`/`#` คำสั่ง global หรือหัวบล็อกอื่นจะปิดบล็อก interface
  คำสั่งจึงไม่หลุดไปเป็นคำสั่ง global และในโหมด `hybrid` บรรทัดที่ต้องส่ง AI จะถูกส่งพร้อมหัว interface เป็นบริบทเสมอ
- **ผลลัพธ์ `show running-config` ของ Cisco:** บรรทัด `Building configuration...`, `Current configuration : <n> bytes`
  และ `version <x.y>` ระดับบนสุด ได้ป้าย `ไม่ต้องใช้คำสั่งนี้` ไม่ส่ง AI และไม่ถูก deploy (`version 2` ใน `router rip` ยังแปลงตามปกติ)

---

## 2. การแปลงแบบสองทิศทาง

| ทิศทาง | ตัวอย่างการแปลง |
|---|---|
| **Cisco → Huawei** | `hostname` → `sysname`, `configure terminal` → `system-view`, `end` → `return`, `exit` → `quit`, `interface Vlan10` → `interface Vlanif10`, `interface Port-channel1` → `interface Eth-Trunk1`, `interface range` → `port-group group-member`, `banner motd` → `header shell information` |
| **Huawei → Cisco** | `sysname` → `hostname`, `vlan batch 10 20` → บล็อก `vlan` แยกทีละ VLAN, `port link-type trunk` → `switchport mode trunk`, `stp edged-port disable` → `no spanning-tree portfast`, `info-center source default channel 2 log level informational` → `logging trap informational` |

- **เลขพอร์ตไม่ถูกแปลง:** เปลี่ยนเฉพาะชื่อประเภท interface (เตือนเมื่อ slot ไม่ใช่ 0) ยกเว้น interface เสมือน เช่น `Vlanif10` ⇔ `interface Vlan10`
- **ค่าเริ่มต้นไม่ตรงกัน: เตือน ไม่เดาค่า** เช่น static route AD=1 (Cisco) กับ Preference=60 (Huawei), Serial HDLC กับ PPP, metric ของ redistribute
- **เลข ACL แมปตามประเภท** ไม่คัดลอกเลขตรง ๆ

  | ประเภท | Cisco IOS-XE | Huawei VRP |
  |---|---|---|
  | Standard / Basic | 1–99 | 2000–2099 |
  | Standard / Basic | 1300–1999 | 2100–2799 |
  | Extended / Advanced | 100–199 | 3000–3099 |
  | Extended / Advanced | 2000–2699 | 3100–3799 |

  Huawei 2800–2999 และ 3800–3999 ไม่มีเลขที่เทียบได้ใน Cisco จึงถูกระบุว่า `แปลงไม่ได้`

### การตรวจแก้ขั้นสุดท้ายเมื่อปลายทางเป็น Cisco (ทุกโหมด รวมผลจาก AI)

ขั้นตอน `engine._finalize` ตรวจผลลัพธ์ฝั่ง Cisco ก่อนส่งคืนเสมอ โดยแก้รูปแบบคำสั่ง Huawei ที่หลุดมา (ส่วนใหญ่มาจาก AI)
และ**คงป้ายกำกับเดิมไว้** บรรทัดจาก AI จึงยังเป็น `มาจาก AI ต้องตรวจสอบก่อนใช้` และไม่ถูก deploy

| ฟังก์ชัน (`backend/core/renderers/cisco_iosxe.py`) | สิ่งที่ทำ |
|---|---|
| `normalize_huawei_leaks` | `sysname` → `hostname`; `interface range ... to ...` → รูปแบบขีด `-`; `interface Vlanif<id>` → `interface Vlan<id>`; `class-map match-or <name>` → `class-map match-any <name>`; `ip snmp mib-view <args>` → `snmp-server view <args>`; `ospf network <type>` ภายใน interface → `ip ospf network <type>` (`p2p` → `point-to-point`); `spanning-tree portfast enable/disable` → `[no] spanning-tree portfast`; `snmp-server engineID local` ที่ไม่มี engine ID แบบ hex → คอมเมนต์ให้ตรวจสอบพร้อม `WARN_CISCO_SNMP_ENGINE_ID` (Cisco ตอบ `% Incomplete command`); `ip dhcp snooping trust` / `ip arp inspection trust` ที่อยู่ในระดับ global (เป็นคำสั่งระดับ interface เท่านั้น) ถูกย้ายไปไว้ที่ `interface Port-channel` หรือพอร์ต trunk แรก (`WARN_CISCO_SNOOPING_TRUST_RELOCATED`) หรือเป็นคอมเมนต์ให้ตรวจสอบหากไม่มีพอร์ต uplink (`WARN_CISCO_SNOOPING_TRUST_GLOBAL`) และเมื่อมี `ip arp inspection vlan` ระบบเติม `ip arp inspection trust` ให้ทุก interface ที่มี `ip dhcp snooping trust` (`WARN_DAI_TRUST_DERIVED`) |
| `hoist_nested_track` | ย้าย `track <id> interface <if> line-protocol` ที่ซ้อนอยู่ในบล็อก `interface` ออกมาเป็นคำสั่ง global ก่อนบล็อก `interface` นั้น |
| `order_global_stp` | ย้ายบล็อก `spanning-tree mode ...` / `spanning-tree mst configuration` ไปไว้ก่อน interface แรก โดยย้าย `exit` ที่ปิดบล็อก `spanning-tree mst configuration` ไปพร้อมกัน ไม่ทิ้งไว้ท้ายไฟล์ |
| `strip_stray_global_exit` | ลบ `exit` ที่อยู่ในระดับ Global Config (ไม่ได้อยู่ใน sub-mode ใด) เพราะจะหลุดจาก `(config)#` ไปที่ `#` และทำให้คำสั่งถัดไปหรือ `end` ขึ้น `% Invalid input detected` |
| `guard_empty_policy_map` | เตือน `WARN_CISCO_EMPTY_POLICY_MAP` เฉพาะ `policy-map` ที่ถูกใช้แต่ไม่มี `class` จริง ๆ (ตรวจทุกบรรทัดในบล็อก ไม่ว่าจะเยื้องหรือไม่ มีคอมเมนต์หรือ `exit` คั่น) |
| `guard_ip_ssh_server_enable`, `guard_orphan_login_authentication`, `guard_vlan_ip_verify_source` | เปลี่ยนคำสั่งที่ใช้ไม่ได้บน Cisco (`ip ssh server enable`, `login authentication` ที่ไม่มี AAA list, `ip verify source` ในบล็อก `vlan`) เป็นคอมเมนต์ให้ตรวจสอบ |
| `propagate_port_channel_l2` | คัดลอก `switchport mode trunk` / native / allowed VLAN ของ `Port-channel` ไปยังพอร์ตสมาชิก (Cisco จะ suspend สมาชิกที่ตั้งค่าไม่ตรงกัน) |
| `ensure_port_channel_no_shutdown` | เติม ` no shutdown` ให้ทุก `interface Port-channel<N>` ที่ไม่ได้ระบุ `shutdown`/`no shutdown` เพื่อไม่ให้ค้างสถานะ administratively down (ป้าย `ระบบสร้างขึ้นเอง` หรือ `มาจาก AI ต้องตรวจสอบก่อนใช้` หากหัวบล็อกมาจาก AI, `WARN_CISCO_PORT_CHANNEL_NO_SHUT`) |
| `advise_cisco_deploy` | (เฉพาะ Huawei → Cisco) เพิ่มคำเตือนก่อน deploy: `switchport trunk encapsulation dot1q` บน Catalyst รุ่นเก่า, พอร์ต L2 ที่ไม่มี `switchport mode` (DTP `dynamic auto`) และเลขพอร์ตแบบ `0/0/x` |

### การตรวจแก้ขั้นสุดท้ายเมื่อปลายทางเป็น Huawei (ทุกโหมด รวมผลจาก AI)

| ฟังก์ชัน (`backend/core/renderers/huawei_vrp.py`) | สิ่งที่ทำ |
|---|---|
| `strip_premature_quit` | (ทำก่อน `close_views`) ลบ `quit` ที่ AI ใส่ไว้ทันทีหลังหัว `interface`, `port-group`, `user-interface`, `acl`, `ospf` หรือ `bgp` ก่อนคำสั่งในบล็อก (เกิดจากการแปล `!` ของ Cisco เป็น `quit`) และรวม `quit` ที่ซ้ำติดกันให้เหลือบรรทัดเดียว |
| `close_views` | เติม `quit` ที่ขาดหลัง `interface`, `port-group`, `user-interface`, `radius-server template`, `hwtacacs-server template`, `stp region-configuration` และ `bgp <asn>` (ปิด `ipv4-family` ก่อน) |
| `order_undo_portswitch`, `order_lacp_static`, `order_eth_trunk` | จัดให้ `undo portswitch` เป็นบรรทัดแรกของ interface, `mode lacp-static` เป็นคำสั่งแรกของ Eth-Trunk และแสดง Eth-Trunk ก่อนพอร์ตสมาชิก |
| `guard_eth_trunk_members` | เปลี่ยนคำสั่ง L2 (`port link-type`, `port trunk ...`, `port default vlan`) ที่ AI ใส่ในพอร์ตสมาชิก Eth-Trunk เป็นคอมเมนต์ให้ตรวจสอบ |
| `dedupe_ospf_router_id` | เก็บ router-id ไว้เฉพาะในหัว `ospf <id> router-id <rid>` |
| `order_global_dhcp_snooping` | วาง `dhcp snooping enable` ส่วนกลาง (และคำแนะนำ `dhcp enable`) ก่อน interface ที่มี `dhcp snooping trusted` |
| `advise_snmp_agent` | เขียนคอมเมนต์แนะนำ `# แนะนำ: snmp-agent …` หนึ่งครั้งก่อนบรรทัด `snmp-agent` แรก (ไม่สร้างคำสั่งเอง) |
| `guard_invalid_ipv4` | เปลี่ยนคำสั่งที่มี IPv4 address/mask ผิด (octet > 255 เช่น `255.255.255.3255`) เป็นคอมเมนต์พร้อม `WARN_INVALID_IPV4` |
| `guard_snmp_advanced_acl` | `snmp-agent group … acl 3000–3999` (Advanced ACL ซึ่ง Huawei VRP ไม่รับ) → เปลี่ยนเป็น Basic ACL หมายเลขที่ตรงกัน (เช่น 3000 → 2000) หากมีในไฟล์ (`WARN_SNMP_ACL_ADVANCED_REMAPPED`) มิฉะนั้นเป็นคอมเมนต์ให้ตรวจสอบ (`WARN_SNMP_ACL_ADVANCED`) |
| `guard_snmp_acl_refs` | เตือน `WARN_SNMP_ACL_MISSING` เมื่อ `snmp-agent group v3 … acl <num>` อ้างถึง ACL ที่ไม่มีในผลลัพธ์ |
| `fix_bare_vrrp_preempt` | `vrrp vrid <g> preempt-mode` ที่ไม่มี `timer delay`/`disable` (VRP แจ้ง `Error: Incomplete command`) → `vrrp vrid <g> preempt-mode timer delay 0` (`WARN_HUAWEI_VRRP_PREEMPT_DELAY`) |

**ไม่เติมคำสั่งบันทึกเอง (ทั้งสองทิศทาง ทุกโหมด):** หากไฟล์ต้นทางไม่มีคำสั่งบันทึก `common.strip_unrequested_save` จะลบ `save` / `save force` (Huawei) และ `write memory` / `copy run start` (Cisco) ที่ AI เติมมาเองออกทั้งหมด

---

## 3. ฟีเจอร์ระดับองค์กร (Enterprise / High-tier)

| กลุ่ม | ความสามารถ | วิธีแปลง |
|---|---|---|
| **VLAN / Trunk / Voice VLAN** | access/trunk, native/allowed VLAN, `vlan batch`, `switchport voice vlan` ⇄ `voice-vlan <id> enable` (พอร์ต access + voice → hybrid บน Huawei และกลับเป็น access + voice บน Cisco), port-security, storm-control | กฎ |
| **LACP Port-channel / Eth-Trunk** | `channel-group <id> mode active` ⇄ `eth-trunk <id>` + `mode lacp-static`, Eth-Trunk แสดงก่อนสมาชิกเสมอ | กฎ |
| **STP / RSTP / MSTP** | `spanning-tree mode rapid-pvst` ⇄ `stp mode rstp`, BPDU guard, PortFast/edged-port, root primary/secondary (ระบุ VLAN ให้ PVST+ อัตโนมัติจาก VLAN ที่ประกาศในไฟล์), บล็อก MSTP ถูกจัดไว้ในส่วน Spanning-Tree ส่วนกลาง | กฎ + ตัวตรวจขั้นสุดท้าย |
| **OSPFv2** | single process, multi-area, stub, silent/passive-interface, `ip ospf network point-to-point` ⇄ `ospf network-type p2p`, default-route originate | กฎ |
| **BGP** | single AS, IPv4 neighbor, `bgp log-neighbor-changes` ⇄ `log-peer-change`, สร้าง `ipv4-family unicast` + `peer <ip> enable` ให้ Huawei อัตโนมัติ | กฎ (มี behavioural tests) |
| **VRRP + Object Tracking** | HSRP/VRRP → `vrrp vrid`, preempt delay, `track <obj> interface <if> line-protocol` ⇄ `track interface <if> reduced <n>` | กฎ + ตัวตรวจขั้นสุดท้าย |
| **ACL** | IPv4 basic/advanced แบบตั้งชื่อและแบบตัวเลข, การผูกกับ interface; ACL ที่มีบางรายการแปลงไม่ได้จะถูกปฏิเสธทั้งบล็อก (ไม่ส่งชิ้นส่วนให้ AI) | กฎ (มี behavioural tests) |
| **NAT** | ไม่มีกฎแปลง NAT ในขอบเขตของข้อเสนอโครงงาน สามารถแปลงผ่าน AI ได้ (`ai_only` หรือผู้ใช้เลือกส่งเอง) และผลลัพธ์จะติดป้าย `มาจาก AI ต้องตรวจสอบก่อนใช้` เสมอ | AI เท่านั้น (ต้องตรวจสอบ) |
| **QoS MQC** | Huawei `traffic classifier` / `traffic behavior` / `traffic policy` → Cisco `class-map` / `policy-map` (คำสั่งของ behavior อยู่ใต้ `class <classifier>` ใน `policy-map` เดียวกัน), `operator or` → `class-map match-any` | AI + ตัวตรวจขั้นสุดท้าย (QoS policy อยู่นอกขอบเขตของกฎ) |
| **DHCP Snooping / DAI / IPSG** | `ip dhcp snooping vlan` ⇄ `dhcp snooping enable` รายบล็อก VLAN, trust ⇄ `dhcp snooping trusted`, DAI (`arp anti-attack check user-bind`) → `ip arp inspection vlan/trust`, IPSG `ip source check user-bind enable` ⇄ `ip verify source` | กฎ |
| **SSH / AAA / SNMPv3** | SSH version/timeout/retries/source-interface, `login local` ⇄ `authentication-mode aaa` (Huawei `aaa` ที่ใช้เข้า AAA view → `ไม่ต้องใช้คำสั่งนี้`), SNMP view (`snmp-server view` ⇄ `snmp-agent mib-view`) และ location (`snmp-server location` ⇄ `snmp-agent sys-info location`), Huawei `snmp-agent sys-info version …` → `ไม่ต้องใช้คำสั่งนี้` (Cisco เปิด SNMPv3 เองเมื่อมี `snmp-server group … v3`), แปลงกลุ่ม SNMPv3 แบบ deterministic เต็มรูปแบบ: `snmp-agent group v3 <g> privacy\|authentication\|noauthentication [read-view <rv>] [write-view <wv>] [notify-view <nv>] [acl <num>]` → `snmp-server group <g> v3 priv\|auth\|noauth [read <rv>] [write <wv>] [notify <nv>] [access <acl>]` (เลข Basic ACL ถูกแมปตามชนิดเป็น Standard ACL ของ Cisco; Advanced ACL ตั้งใจไม่แปลงเพราะ `access` รับเฉพาะ Standard ACL); **ข้อมูลลับทั้งหมดถูกลบออก** (รหัสผ่าน, ผู้ใช้, คีย์ VRRP/HSRP, community, ผู้ใช้ SNMPv3) และแทนด้วยคอมเมนต์แนะนำให้ตั้งค่าใหม่บนอุปกรณ์ | กฎ + ตัวกรองข้อมูลลับ |

**นอกขอบเขต** (เขียนเป็นคอมเมนต์พร้อมป้ายให้ตรวจสอบ ไม่ทิ้ง): IPv6, OSPFv3, RIPng, IS-IS, Route-Map/Route-Policy, VRF,
Tunnel และ ATM interface รวมถึงรายการ "ไม่รองรับ" อื่น ๆ ตามข้อเสนอโครงงาน

---

## 4. โหมดการแปลง 3 แบบ

ก่อนแปลงทุกครั้ง ระบบจะรัน **Pre-scan** (`POST /api/prescan`) ซึ่งไม่แปลงอะไรเลย แต่รายงานเปอร์เซ็นต์ที่กฎครอบคลุม
และเลขบรรทัดที่กฎไม่รองรับ เพื่อให้ผู้ใช้เลือกโหมดได้

| โหมด | พฤติกรรม |
|---|---|
| `rule_only` | ไม่ส่งข้อมูลออกภายนอกเลย บรรทัดที่แปลงไม่ได้จะถูกติดป้าย `แปลงไม่ได้` และผู้ใช้เลือกส่งให้ AI เองภายหลังได้ (`POST /api/convert/selected`) |
| `hybrid` (**ค่าเริ่มต้น**) | ใช้กฎก่อน เรียก AI เฉพาะเมื่อไม่มีกฎรองรับ กฎรายงานว่าแปลงไม่ครบ หรือหัวบล็อกตรงกับ `AI_COMPLEX_COMMANDS` และ**ไม่ส่งอัตโนมัติ** (`auto_ai_eligible`) สำหรับบรรทัดที่อยู่นอกขอบเขต ไม่รองรับ ตั้งใจไม่แปลง มีค่าไม่ถูกต้อง (`REASON_BAD_VALUE`) หรืออ้างชื่อ interface ที่ไม่รู้จัก (`REASON_UNKNOWN_IF`) กฎนี้ใช้กับบล็อก `AI_COMPLEX_COMMANDS` ด้วย (ส่งเฉพาะบรรทัดที่ส่งได้ ที่เหลือยังเป็น `แปลงไม่ได้`) |
| `ai_only` | ส่งทุกคำสั่ง (ที่กรองความลับแล้ว) ไปให้ AI แล้วผ่านตัวตรวจขั้นสุดท้ายชุดเดียวกับโหมดอื่น |

- หาก AI ใช้งานไม่ได้ ไม่มี API key หรือตอบผิดรูปแบบ ระบบจะคืนผลแบบ `rule_only` พร้อมข้อความแจ้งเตือน และไม่หยุดทำงาน
- ระบบ**ไม่ใช้**ค่าความมั่นใจที่ AI รายงานเองในการตัดสินความน่าเชื่อถือ

---

## 5. นโยบายความปลอดภัย: ไม่เติมคำสั่งเอง

ระบบ**ไม่สร้างคำสั่งที่ต้นทางไม่ได้ระบุ** (no auto-fill) เพราะคำสั่งที่ดูถูกต้องแต่ความหมายเพี้ยนอันตรายกว่าการบอกว่า `แปลงไม่ได้`

- **ข้อยกเว้นเดียว:** BGP → Huawei ระบบสร้าง `ipv4-family unicast` + `peer <ip> enable` ให้ทุก neighbor (ติดป้าย `ระบบสร้างขึ้นเอง`)
  เพราะ Cisco เปิดใช้งาน neighbor อัตโนมัติแต่ Huawei ไม่ทำ (session จะขึ้นแต่ไม่แลกเปลี่ยน route)
- คำสั่งที่จำเป็นบนปลายทางแต่ต้นทางไม่มี (เช่น `stelnet server enable`, `dhcp enable`, `port trunk allow-pass vlan all`)
  จะถูกเขียนเป็น**คอมเมนต์แนะนำ**เท่านั้น ไม่ใช่คำสั่ง
- ตัวตรวจขั้นสุดท้ายฝั่ง Cisco ไม่เพิ่มคำสั่งใหม่ มีเพียงการจัดลำดับ แก้รูปแบบ หรือแปลงเป็นคอมเมนต์ให้ตรวจสอบ
  (ยกเว้น `propagate_port_channel_l2` ที่คัดลอกบรรทัด trunk ที่มีอยู่แล้วของ `Port-channel` ไปยังสมาชิก)
- บรรทัดที่ตั้งใจไม่แปลง เช่น `port trunk allow-pass vlan all` (H→C), `ip route ... name X` (C→H), redistribute ที่ไม่ระบุ metric,
  การอ้างอิง Route-Map/Route-Policy และบรรทัดรหัสผ่าน จะแสดงเป็นบรรทัดให้ตรวจสอบ

---

## 6. มาตรการความปลอดภัยของข้อมูลลับและการ Deploy

**การกรองข้อมูลลับอัตโนมัติ (`strip_secrets`)** ใช้กฎแบบ deterministic ใน `backend/core/secret_stripper.py`

| จุด | มาตรการ |
|---|---|
| ก่อนบันทึกลง SQLite (`netmigrate.db`) | `history_service` เรียก `strip_secrets_keep_lines()` แทนบรรทัดที่มีข้อมูลลับด้วยข้อความแนะนำคงที่ (เลขบรรทัดยังตรงกัน) ตาราง `devices` ไม่มีคอลัมน์ username/password ด่านสุดท้าย `_safe_line` ตรวจทีละบรรทัดจริง (แม้ข้อความมีหลายบรรทัด) และยอมให้ผ่านเฉพาะข้อความแนะนำของตัวกรองที่ตรงรูปแบบคงที่ทุกตัวอักษร (`is_secret_advisory`) บรรทัดอื่นที่แค่มีป้าย `[ระบบสร้างขึ้นเอง]` แต่มีคำต้องสงสัยจะถูกบันทึกเป็น `[ตัดข้อมูลลับออกก่อนบันทึก]` |
| ก่อนเรียก LLM API | ลบรหัสผ่าน ชื่อผู้ใช้ คีย์ (รวมคีย์ VRRP/HSRP/GLBP แม้ไม่ระบุหมายเลขกลุ่ม, IS-IS, `server-private … key`, `pac key`, `tunnel key`, `ntp-service authentication-keyid`, `authentication-mode <อัลกอริทึม>`), ชื่อผู้ใช้ PPP/dialer และ community string ก่อนประกอบคำขอทุกครั้ง คำนำหน้า `no` / `undo` ไม่ทำให้หลุดการกรอง และ `ai_translator.py` กรองซ้ำอีกชั้น (defence in depth) |
| คีย์/ใบรับรองหลายบรรทัด | บล็อก PEM (`-----BEGIN …-----`), `crypto pki certificate chain`, `crypto key pubkey-chain`, การวาง `crypto pki import` / `crypto key import`, เลขฐานสิบหกต่อจาก `key-string` และ Huawei `rsa peer-public-key` / `public-key-code` ถูกตัดทุกบรรทัดตามตำแหน่ง แต่ละบรรทัดได้ข้อความแนะนำของตัวเอง (เลขบรรทัดยังตรงกัน) บล็อก PEM ที่ไม่ปิดจะตัดทุกบรรทัดที่ตามมา (fail closed) |
| Banner ที่มีบรรทัดถูกตัด | ถ้าบรรทัดหัวหรือบรรทัดปิดของ banner หลายบรรทัดถูกตัด (เช่นมีคำว่า password) parser จะได้บรรทัดแทนที่มีเพียงคีย์เวิร์ดกับตัวคั่น (`banner_header`) ไม่มีข้อความที่ถูกตัดเลย banner จึงยังปิดครบ ข้อความในนั้นไม่หลุดไปเป็นคำสั่ง global ที่ส่ง AI และบรรทัดแทนที่ไม่ถูกนับหรือเลือกส่ง AI |
| ผลลัพธ์จาก AI | ทุกบรรทัดถูกตรวจด้วย `contains_secret()` หากพบจะถูกแทนด้วย `ADVISORY_AI_SECRET` และคำสั่งแบบโต้ตอบ (เช่น `crypto key generate`) ถูกแทนด้วย `ADVISORY_AI_INTERACTIVE` |
| ไฟล์ที่แปลงแล้ว | ไม่มีรหัสผ่าน hash หรือคีย์ ทั้งในคำสั่งและในคอมเมนต์ `!` / `#` มีเพียงคำแนะนำให้ตั้งค่าใหม่บนอุปกรณ์ปลายทาง |
| SNMPv3 | ผู้ใช้ SNMPv3 ถูกลบออกเสมอ ระบบจึงเขียนคอมเมนต์ `ADVISORY_SNMPV3_USER` ก่อน `snmp-server group ... v3` / `snmp-agent group v3` แรก และเตือนให้สร้างผู้ใช้เอง |

**ความปลอดภัยในการ Deploy ด้วย Netmiko** (`backend/services/deploy_service.py`)

- **โหมดจำลอง (Simulation / Dry-Run) เป็นค่าเริ่มต้น** และไม่เชื่อมต่ออุปกรณ์ใดเลย
- Deploy **เฉพาะ** บรรทัดคำสั่งที่มีป้าย `มาจากกฎ` และ `ระบบสร้างขึ้นเอง` เท่านั้น
- ตัดออกอัตโนมัติ: คอมเมนต์, `มาจาก AI ต้องตรวจสอบก่อนใช้`, `แปลงไม่ได้`, `ไม่ต้องใช้คำสั่งนี้`, บรรทัดรหัสผ่าน/ผู้ใช้, คำสั่งแบบโต้ตอบ
  และคำสั่งเข้า/ออกโหมดหรือบันทึก (`configure terminal`, `system-view`, `end`, `return`, `save force`, `write memory`) เพราะ Netmiko จัดการเอง
- `build_plan` แยกข้อความที่มีตัวขึ้นบรรทัด (`\n`, `\r`, U+2028 …) เป็นบรรทัดจริงแล้วกรองทีละบรรทัด ข้อมูลลับจึงแฝงมากับคำสั่งอื่นไม่ได้
  และบรรทัดในบล็อกคีย์/ใบรับรองถูกตัดตามตำแหน่งด้วย
- **ปฏิเสธตั้งแต่ต้น (`start_deployment`):** หากมีคำสั่งหลายบรรทัด ข้อมูลลับ คำสั่งแบบโต้ตอบ หรือคอมเมนต์ จะปฏิเสธทั้งคำขอ (`unsafe_command`)
  ก่อนบันทึกหรือส่งสิ่งใด และข้อความแจ้งบอกเพียงจำนวน ไม่แสดงคำสั่ง
- แสดงรายการคำสั่งทั้งหมดและต้องได้รับการยืนยันจากผู้ใช้ก่อนเสมอ
- **กรองรายการที่ยืนยันแล้วซ้ำก่อนส่ง (`final_commands`):** บรรทัดที่ข้อความตรงกับบรรทัด AI / แปลงไม่ได้ จะถูกตัดออก
  ยกเว้นบรรทัดที่ตรงกับคำสั่งที่ deploy ได้ในแผนที่ยืนยันแล้ว **ตามตำแหน่งและจำนวน** ดังนั้น `quit` / ` shutdown` ที่มาจากกฎ
  จะไม่ถูกตัดทิ้งเพียงเพราะมีบรรทัด AI ข้อความเดียวกัน แต่สำเนาเกินที่วางกลับมาจากผล AI ยังถูกตัดออกเสมอ
- โหมดจริงใช้ได้กับอุปกรณ์ในทะเบียนที่ผู้ใช้ยืนยันว่าเป็น lab node ของ **EVE-NG** ที่สร้างเอง
- ข้อมูล SSH อยู่ **ในหน่วยความจำเท่านั้น** ไม่ถูกบันทึกใน log ไม่ถูกเขียนลง SQLite และถูกล้าง (`params.clear()`) ทันทีที่เปิด session ได้
- **ปฏิเสธอุปกรณ์ที่ปลดระวางแล้ว:** โหมดจริงจะไม่ส่งคำสั่งไปยังอุปกรณ์ที่มีสถานะ `decommissioned` (ปลดระวางแล้ว) ในทะเบียน
  (API ตอบ HTTP 422) ต้องเปลี่ยนสถานะในทะเบียนก่อน ส่วนโหมดจำลองยังใช้ได้ตามปกติและไม่เชื่อมต่ออุปกรณ์
- **ตรวจข้อผิดพลาดจาก CLI ของอุปกรณ์:** ระบบส่งคำสั่ง**ทีละบรรทัด**ใน config session เดียว และตรวจผลลัพธ์ทุกบรรทัด (`is_cli_error`) หาข้อความเช่น
  `% Invalid`, `% Incomplete`, `% Ambiguous`, `% Unknown command`, `Error:` และ `Unrecognized command`
  เมื่อพบ error ครั้งแรก ระบบจะ**หยุดส่งทันที** (คำสั่งที่เหลือไม่ถูกส่ง) **ไม่บันทึกค่า (`save_config()`)** เพื่อไม่ให้ค่าที่ใช้ได้เพียงบางส่วนไปอยู่ใน startup configuration
  บันทึก log ระดับ `ERROR` พร้อมจำนวนคำสั่งที่ยังไม่ได้ส่ง ให้ตรวจสอบหรือ rollback running configuration บนอุปกรณ์ และสรุปงานเป็น `failed`
  (บรรทัด error ที่มีข้อมูลลับจะถูกนับแต่ไม่แสดงข้อความ)
- **สถานะงานไม่ค้าง:** งาน deploy จะถูกปิด (`done`) ใน `finally` เสมอ แม้เขียน SQLite ไม่สำเร็จหรือ worker ล้ม ทำให้ SSE log จบเสมอ
  รายการงานในหน่วยความจำ (`_JOBS`) จำกัดไว้ที่ `MAX_JOBS = 200` โดยลบงานที่เสร็จแล้วที่เก่าที่สุดก่อน (log เต็มยังอยู่ใน SQLite)
- **กู้สถานะเมื่อเริ่มเซิร์ฟเวอร์ใหม่:** ตอนเริ่มแอป `recover_interrupted_deployments` จะเปลี่ยนรายการ deploy ที่ค้างสถานะ `running`
  จากการรันครั้งก่อน (เซิร์ฟเวอร์หยุดกลางคัน) เป็น `failed` พร้อม log ให้ตรวจสอบ running configuration บนอุปกรณ์

**ความปลอดภัยของไฟล์ Batch `.zip`** (`backend/services/batch_service.py`)

- อ่านไฟล์ zip ทั้งหมด **ในหน่วยความจำ** ไม่แตกไฟล์ลงดิสก์
- ป้องกัน **Zip Slip**: ปฏิเสธ absolute path, drive letter, `..` และเทคนิค backslash และลดชื่อไฟล์ผลลัพธ์ให้เหลือ basename ที่ปลอดภัย
- รับเฉพาะ `.txt` / `.cfg` ข้ามไฟล์ที่ **เข้ารหัส** และไฟล์ **ไบนารี** (มี NUL byte หรือถอดรหัสไม่ได้)
- ป้องกัน **Zip Bomb** ด้วย `MAX_ENTRIES`, `MAX_FILE_BYTES` (อ่านแบบจำกัดขนาดจริง ไม่เชื่อขนาดที่ประกาศ), `MAX_TOTAL_BYTES`, `MAX_RATIO`

---

## 7. ความสามารถทั้ง 8 โมดูลและส่วนติดต่อผู้ใช้

เมนูด้านซ้ายแบ่งโมดูลเป็น 3 กลุ่ม: **การย้ายระบบ** (โมดูล 1–2), **การปฏิบัติงาน** (โมดูล 3–5) และ **การวิเคราะห์และระบบ** (โมดูล 6–8)

| # | โมดูล | หน้าเว็บ | API หลัก |
|---|---|---|---|
| 1 | แปลง CLI / ไฟล์เดี่ยว (Single Conversion) | `/` | `POST /api/prescan`, `POST /api/convert`, `POST /api/convert/selected`, `GET /api/health` |
| 2 | แปลงไฟล์แบบกลุ่ม (Batch Conversion) | `/batch` | `POST /api/batch/convert`, `GET /api/batch/{batch_id}`, `GET /api/batch/{batch_id}/download` (zip + `migration_report.txt/.json`) |
| 3 | ทะเบียนอุปกรณ์ (Device Inventory) | `/inventory` | `GET/POST /api/devices`, `GET/PUT/DELETE /api/devices/{device_id}` |
| 4 | นำค่าตั้งไปใช้งาน (Deployment) | `/deploy` | `POST /api/deploy/plan`, `POST /api/deploy/run`, `GET /api/deploy/jobs/{job_id}/events` (SSE log), `GET /api/deployments` |
| 5 | แดชบอร์ดและประวัติการตรวจสอบ (Dashboard & Audit History) | `/history`, `/history/{conversion_id}` | `GET /api/dashboard`, `GET /api/history`, `GET /api/history/compare` (เปรียบเทียบเวอร์ชันด้วย `difflib`), `GET /api/history/{id}/diff`, `POST /api/diff` |
| 6 | ตั้งค่าระบบและสถานะ API (Settings & API Health) | `/settings` | `GET /api/settings/coverage`, `GET /api/health` |
| 7 | วิเคราะห์ Topology และคำแนะนำการตั้งค่า (Topology Analysis) | `/topology` | `POST /api/topology/analyze`, `POST /api/topology/tailor` (ปรับคำแนะนำตามความต้องการ), `POST /api/topology/describe` (คำอธิบายจาก AI แบบกรองความลับ) |
| 8 | ตรวจสอบความเข้ากันได้ของฮาร์ดแวร์ (Hardware Compatibility) | `/hardware` | `GET /api/hardware/catalog`, `POST /api/hardware/check` |

### รายละเอียดแต่ละโมดูล

1. **แปลง CLI / ไฟล์เดี่ยว:** วางคำสั่งหรืออัปโหลดไฟล์ ระบบตรวจจับผู้ผลิตอัตโนมัติ รัน Pre-scan เพื่อแสดง % ที่กฎครอบคลุม
   แล้วแปลงตามโหมดที่เลือก (`hybrid` / `rule_only` / `ai_only`) ผลลัพธ์แสดงเทียบบรรทัดต่อบรรทัดพร้อมป้ายกำกับที่มา
   ผู้ใช้เลือกบรรทัด `แปลงไม่ได้` เพื่อส่งให้ AI เองได้ และดาวน์โหลดหรือคัดลอกผลลัพธ์ได้ทันที
2. **แปลงไฟล์แบบกลุ่ม:** อัปโหลดไฟล์ `.zip` (หรือโหลดชุดตัวอย่าง) ระบบอ่านในหน่วยความจำ แปลงทุกไฟล์ `.txt` / `.cfg`
   และให้ดาวน์โหลด zip ผลลัพธ์พร้อมรายงาน `migration_report.txt` / `.json` ไฟล์ที่ถูกข้าม (เข้ารหัส ไบนารี ชื่อไม่ปลอดภัย) แสดงพร้อมเหตุผล
3. **ทะเบียนอุปกรณ์:** บันทึกข้อมูลอุปกรณ์ (ชื่อ ผู้ผลิต รุ่น ที่อยู่ IP) เพื่อใช้ในโมดูลอื่น เป็นทะเบียนเท่านั้น
   **ไม่อ่านค่าจากอุปกรณ์** และไม่มีคอลัมน์ username/password แต่ละแถวมีปุ่ม `ตรวจฮาร์ดแวร์` (Check HW) และ `ส่งคำสั่ง` (Deploy)
   ที่อยู่ IP ต้องเป็น IPv4 ที่ใช้ SSH ได้จริง ระบบปฏิเสธ loopback (`127.0.0.0/8`), `0.0.0.0`, multicast และ `255.255.255.255` (HTTP 422)
4. **นำค่าตั้งไปใช้งาน:** สร้างแผน deploy ที่กรองเหลือเฉพาะคำสั่ง `มาจากกฎ` / `ระบบสร้างขึ้นเอง` แสดงรายการทั้งหมดให้ยืนยันก่อน
   ค่าเริ่มต้นคือ **โหมดจำลอง** ส่วนโหมดจริงใช้ Netmiko กับ lab node ของ EVE-NG เท่านั้น ติดตาม log แบบสดผ่าน SSE และดาวน์โหลด log ได้
5. **แดชบอร์ดและประวัติการตรวจสอบ:** สถิติการแปลงและการ deploy ประวัติที่กรองข้อมูลลับแล้ว ดู diff ก่อน/หลัง
   เปรียบเทียบสองเวอร์ชันด้วย `difflib` และส่งออก / ดาวน์โหลดผลย้อนหลังได้
6. **ตั้งค่าระบบและสถานะ API:** แสดงสถานะ AI engine (มี API key หรือไม่ ชื่อโมเดล) ตารางความครอบคลุมของกฎ Tier 1–3 ทั้งสองทิศทาง
   พร้อมช่องค้นหาและส่งออก JSON ตัวเลือกภาษาและธีม ป้าย `AI ready` บนแถบด้านบนจะพามาที่หน้านี้
7. **วิเคราะห์ Topology:** วิเคราะห์ไฟล์ config หลายไฟล์ด้วยกฎ เพื่อค้นหาลิงก์ระหว่างอุปกรณ์ แสดงตารางลิงก์ ส่งออก JSON / SVG
   และสร้างเทมเพลตคำแนะนำการตั้งค่า **3 ระดับ** สำหรับทั้ง Cisco และ Huawei (มีคำอธิบายจาก AI แบบกรองความลับเป็นตัวเลือก)
   - **ทิศทางของลิงก์:** แสดงแยกตามอุปกรณ์และพอร์ตของแต่ละฝั่ง เป็น **ขาออก** (ไปทาง WAN / Core) / **ขาเข้า** (มาจากฝั่งผู้ใช้ / สาขา) / สองทาง พร้อมเหตุผลเมื่อชี้เมาส์ (NAT, Default Route, คำอธิบายพอร์ต ฯลฯ) ถ้าไม่มีหลักฐานจะแสดงว่าระบุไม่ได้
   - **อุปกรณ์ที่ยังไม่ได้อัปโหลด / ภายนอก:** Next Hop, BGP Neighbor, ชื่อในคำอธิบายพอร์ต, NTP/Syslog ที่ถูกอ้างถึง แสดงเป็นไอคอนเส้นประ
     พร้อมพอร์ตและ IP โดยไม่เดายี่ห้อ รุ่น หรือบทบาท เซิร์ฟเวอร์บริการ (NTP/Syslog/DHCP) ซ่อนจากผังไว้ก่อน กดปุ่มในกลุ่ม "แสดงบนแผนผัง" เพื่อแสดงได้
   - **ผังแบบไดอะแกรม:** อุปกรณ์เป็นไอคอน (เราเตอร์ / สวิตช์ / สวิตช์ L3) พร้อมชื่อและแพลตฟอร์มด้านล่าง ปลายเส้นแสดงเฉพาะพอร์ต IP และลูกศรทิศทาง
     ชี้ที่เส้นหรืออุปกรณ์เพื่อดู Subnet โปรโตคอล หลักฐาน และชั้นเครือข่าย คลิกเพื่อตรึงรายละเอียดไว้ (Config ไม่ได้ระบุรุ่นฮาร์ดแวร์ ระบบจึงไม่เดา)
     ระบบจัดลำดับอุปกรณ์บนผังให้เส้นตัดกันน้อยที่สุดเท่าที่หาได้ และวางการ์ดรายละเอียดให้ห่างจากป้ายพอร์ตและ IP เมื่อมีพื้นที่ว่าง
   - **ตัวกรองชั้นเครือข่าย:** ปุ่ม ทั้งหมด / L3 & Routing / L2 & VLAN เหนือผัง กรองผัง ตารางลิงก์ และตารางปลายทาง ลิงก์ข้ามชั้น (เช่น เราเตอร์ ⇄ สวิตช์)
     แสดงเป็นเส้นจางและซ่อนได้จากกลุ่มปุ่ม "แสดงบนแผนผัง" ซึ่งแยกจากปุ่มเลือกชั้น อุปกรณ์ที่ไม่เหลือลิงก์ในชั้นนั้นจะถูกซ่อนไว้ก่อน ไฟล์ SVG ตรงกับผังที่เห็นพร้อมคำบรรยายตัวกรอง ส่วน JSON เป็นข้อมูลทั้งเครือข่ายเสมอ
   - **ตรวจสอบ Config:** แสดงสิ่งที่ขาด ไม่ครบ หรือเสี่ยง พร้อมคำสั่งที่แนะนำของทั้งสองยี่ห้อ ค่าที่ไม่มีในไฟล์แสดงเป็น `<PLACEHOLDER>`
   - **ปรับตามความต้องการ:** พิมพ์ภาษาไทยหรืออังกฤษ เช่น `NTP 10.1.1.10` หรือ `จำกัดความเร็ว Uplink 50 Mbps` ใช้กฎก่อน
     ส่งข้อที่กฎไม่เข้าใจให้ AI เฉพาะเมื่อผู้ใช้เลือก ผลลัพธ์เป็นตัวอย่างที่ต้องตรวจสอบ ระบบไม่ส่งไปที่อุปกรณ์
   - **เน้นอุปกรณ์:** คลิกอุปกรณ์บนผัง (หรือกด Enter) เพื่อเน้นลิงก์และอุปกรณ์ที่เชื่อมต่อโดยตรง ส่วนอื่นจะจางลง ยกเลิกด้วยการคลิกซ้ำ คลิกพื้นที่ว่าง หรือกด `Esc` ไฟล์ SVG ที่ดาวน์โหลดจะแสดงตามที่เห็นบนหน้าจอ
8. **ตรวจสอบความเข้ากันได้ของฮาร์ดแวร์:** เทียบพอร์ตที่ผลการแปลงใช้กับแคตตาล็อกรุ่นอุปกรณ์ด้วยกฎล้วน (deterministic)
   ให้ผลตัดสิน **4 ระดับ** ค้นหาในแคตตาล็อกได้ และรับผลการแปลงที่ส่งต่อมาจากโมดูลอื่นผ่าน `?conversion=<id>`
   สถานะพอร์ตมี 3 แบบ: `active` (ใช้งาน), `prepared` (ตั้งค่าไว้แต่ `shutdown`) และ `unused` (ไม่ได้ใช้)
   พอร์ตถือว่า "มีการตั้งค่า" เมื่อมีค่าใดค่าหนึ่ง เช่น description, IPv4, VLAN, ACL, OSPF รวมถึง `channel-group`/Eth-Trunk,
   พอร์ตแบบ routed, port-security, voice VLAN, DHCP snooping trust, IP Source Guard, DAI trust, storm-control,
   DHCP relay และ VRRP พอร์ตเหล่านี้จึงไม่ถูกนับเป็นพอร์ตว่างและไม่ถูกแนะนำให้ `shutdown`

### ฟีเจอร์เด่นของส่วนติดต่อผู้ใช้

- **เชื่อมการทำงานข้ามโมดูล:** หลังแปลงเสร็จ กดปุ่ม `ตรวจฮาร์ดแวร์` (Check Hardware) หรือ `ติดตั้งคอนฟิก` (Deploy)
  เพื่อเปิดโมดูล 8 หรือโมดูล 4 โดยเลือกผลการแปลงนั้นไว้แล้ว ในหน้าทะเบียนอุปกรณ์ก็มีปุ่ม `Check HW` และ `Deploy` ต่อแถวเช่นกัน
- **Sidebar ย่อ-ขยายได้:** ควบคุมด้วยปุ่มบนแถบด้านบน (`#nav-open`) เพียงปุ่มเดียว บนจอกว้าง (ตั้งแต่ 1024px) จะย่อเหลือแถบไอคอน
  (`w-16`) และจำสถานะไว้ใน `localStorage` บนมือถือจะเปิดเป็น **Slide-over Drawer** พร้อมพื้นหลังมืด ปิดได้ด้วยการกดพื้นหลัง
  ปุ่ม `Esc` หรือการเลือกลิงก์ ตั้งแต่ `v0.6.18` ไม่มีปุ่มค้นหาคำสั่งและไม่มีคีย์ลัด (`Ctrl+K`, `Ctrl+B`) เพื่อไม่ให้ชนกับคีย์ลัดของเบราว์เซอร์
- **2 ภาษา ไทย / อังกฤษ:** ทุกหน้าและทุกข้อความแจ้งเตือน สลับได้ด้วยปุ่ม `EN | TH` บนแถบด้านบน (`backend/i18n.py`, `backend/i18n_pages.py`)
- **โหมดสว่าง / มืด (Light / Dark):** Tailwind `darkMode: "class"` บันทึกใน `localStorage["netmigrate-theme"]` และใช้ก่อนแสดงผลครั้งแรก
  (`frontend/templates/partials/theme_init.html`) จึงไม่มีหน้าจอกะพริบ
- **ความปลอดภัยเป็นอันดับแรก:** รหัสผ่าน ชื่อผู้ใช้ คีย์ และ community string ถูก**ตัดออกเสมอก่อนประมวลผล** ก่อนบันทึก
  ก่อนส่ง AI และก่อน deploy (ดูหัวข้อ 6) ข้อมูล SSH สำหรับ deploy อยู่ในหน่วยความจำเท่านั้น
- **แอนิเมชันที่นุ่มนวล:** ใช้เส้นโค้งเดียว `--nm-ease` ทั้งระบบ เปลี่ยนหน้าแบบเลื่อนขึ้นพร้อมการ์ดที่ไล่ปรากฏทีละใบ ข้อความใน Sidebar ค่อย ๆ จางขณะย่อ/ขยาย การ์ดสรุปยกตัวเมื่อชี้ และปิดแอนิเมชันอัตโนมัติเมื่อผู้ใช้ตั้งค่า `prefers-reduced-motion`

---

## 8. เทคโนโลยีที่ใช้

| ด้าน | เทคโนโลยี |
|---|---|
| ภาษา | Python 3.11+ |
| Web framework | FastAPI + Uvicorn, Jinja2 templates, `python-multipart` |
| UI | Tailwind CSS 3.4.16 (CDN), JavaScript ล้วนแยกตามหน้า (`frontend/static/js/`), ฟอนต์ Inter + IBM Plex Sans Thai + JetBrains Mono |
| ฐานข้อมูล | SQLite ไฟล์เดียว ผ่าน `sqlite3` ของ stdlib (`backend/db.py`) |
| การตั้งค่า | `pydantic-settings` + `python-dotenv` |
| LLM client | `httpx` เชื่อมต่อ endpoint ที่เข้ากันได้กับ **OpenAI** Chat Completions (และ Google Gemini REST API) |
| SSH deploy | `netmiko` |
| การทดสอบ | `pytest` (+ Node harness เสริมใน `tests/js/`) |
| Stdlib อื่น ๆ | `difflib` (diff / เปรียบเทียบเวอร์ชัน), `zipfile` (batch), `ipaddress` |

---

## 9. การติดตั้งและเริ่มต้นใช้งาน

ตัวอย่างคำสั่งสำหรับ **Windows PowerShell**

**1. Clone repository**

```powershell
git clone https://github.com/watcharakorn04/P-NetMigrate.git
cd P-NetMigrate
```

**2. สร้าง virtual environment และติดตั้ง dependencies**

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

**3. ตั้งค่าไฟล์ `.env`**

```powershell
copy .env.example .env
```

| ตัวแปร | ค่าเริ่มต้น | หน้าที่ |
|---|---|---|
| `LLM_API_KEY` | *(ว่าง)* | หากว่าง → AI ใช้ไม่ได้ → ระบบใช้ `rule_only` อัตโนมัติพร้อมแจ้งเตือน |
| `LLM_API_BASE_URL` | `https://api.openai.com/v1` | base URL ที่เข้ากันได้กับ OpenAI (ระบบ POST ไปที่ `{base}/chat/completions`) |
| `LLM_MODEL` | `gpt-4o-mini` | ชื่อโมเดล |
| `LLM_TIMEOUT_SECONDS` | `60` | เวลารอสูงสุดของคำขอ (วินาที) |
| `AI_COMPLEX_COMMANDS` | *(ว่าง)* | prefix ของหัวบล็อกที่ hybrid จะส่ง AI เสมอ คั่นด้วยจุลภาค เช่น `router bgp,bgp` |
| `DATABASE_URL` | `sqlite:///./netmigrate.db` | ไฟล์ SQLite |

ตัวอย่าง **OpenAI**:

```
LLM_API_KEY=<OpenAI API key>
LLM_API_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-4o-mini
```

ตัวอย่าง **Google AI Studio / Gemini** (ระบบสลับไปใช้ native REST API ให้อัตโนมัติ):

```
LLM_API_KEY=<AI Studio key>
LLM_API_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-2.5-flash
```

> หากไม่ใส่ `LLM_API_KEY` ระบบยังใช้งานได้ตามปกติในโหมด `rule_only` โดยอัตโนมัติ
> ห้าม commit ไฟล์ `.env` หรือไฟล์ config ของอุปกรณ์จริงที่มีข้อมูลลับ

**4. รันเซิร์ฟเวอร์**

```powershell
.venv\Scripts\python -m uvicorn backend.main:app --reload
```

เปิดเบราว์เซอร์ที่ <http://127.0.0.1:8000> (มีไฟล์ตัวอย่างใน `frontend/static/samples/`)

---

## 10. การทดสอบอัตโนมัติ

```powershell
.venv\Scripts\python -m pytest -q
```

- ปัจจุบันผ่านการทดสอบทั้งหมด **2,496 รายการ** (`2496 passed`) ถือเป็น baseline ห้ามให้ลดลงหรือมีรายการล้มเหลว
- `tests/conftest.py` สร้างไฟล์ SQLite ชั่วคราวแยกให้ทุกการทดสอบ ฐานข้อมูลจริง `netmigrate.db` **จะไม่ถูกแตะต้อง**
- **แยกสภาพแวดล้อมของการทดสอบ:** fixture อัตโนมัติใน `tests/conftest.py` ล้างตัวแปร `LLM_*`, `AI_COMPLEX_COMMANDS`
  และ `DATABASE_URL` ไม่อ่านไฟล์ `.env` ของเครื่องนักพัฒนา และกำหนด `get_settings` ให้ไม่มี API key
  ดังนั้นแม้ใน `.env` จะมี key จริง การทดสอบก็จะไม่เรียก LLM จริงเด็ดขาด (ตรวจโดย `tests/test_env_isolation.py`)
- การทดสอบ AI ใช้ translator จำลอง ไม่เรียก LLM endpoint จริง
- มีการทดสอบยืนยันว่าไม่มีข้อมูลลับรั่วไหล (ข้อความที่ส่ง AI, ไฟล์ผลลัพธ์รวมคอมเมนต์, แถวใน SQLite, payload สำหรับ deploy)
- Node harness ใน `tests/js/` รันสคริปต์หน้าเว็บจริงกับ DOM จำลอง และจะถูกข้ามอัตโนมัติหากไม่ได้ติดตั้ง Node.js
- พัฒนาแบบ TDD: เขียนการทดสอบที่ล้มเหลวก่อนเขียนกฎทุกครั้ง

---

## 11. โครงสร้างโปรเจกต์

```
691114-ทก1.md               ข้อเสนอโครงงานที่อนุมัติแล้ว (เอกสารอ้างอิงหลัก)
CLAUDE.md  README.md
requirements.txt  pytest.ini  .env.example  .gitignore
.claude/                    เครื่องมือ Claude Code ของทีม (ดูหัวข้อ 14)
  agents/                   subagent 6 ตัว (security-gate-reviewer, rule-author, test-runner, eve-lab-analyst,
                            ui-i18n-checker, docs-scope-keeper)
  skills/                   bump-version/ และ lab-report/ (SKILL.md + scripts/)
Report_Document/            Project Report/ (รายงานโครงงานบทที่ 2–5), สรุปผลทดลอง/ (รายงานทดสอบ EVE-NG),
                            รายงานความก้าวหน้า/
backend/                    ส่วน Backend (แพ็กเกจ Python): เซิร์ฟเวอร์ กฎการแปลง และ service ต่างๆ
  main.py                   แอป FastAPI: route ของโมดูล 1 + รวม router อื่น
  config.py                 การตั้งค่า (pydantic-settings, .env)
  db.py                     sqlite3: ตาราง conversions, devices, deployments, batch_skipped
  deps.py                   dependency get_db / get_translator
  web.py                    Jinja2, เมนูนำทาง, ภาษา, ASSET_VERSION
  i18n.py  i18n_pages.py    ข้อความ UI ภาษาไทย / อังกฤษ
  routes/                   router ของโมดูล 2–8
    batch.py  deploy.py  hardware.py  history.py  inventory.py  settings_page.py  topology.py
  core/
    ir.py                   IR และ enum (Vendor, ConversionMode, SyntaxCategory, Provenance)
    engine.py               pipeline: strip → parse → rules/AI → render → ตรวจขั้นสุดท้าย (_finalize)
    prescan.py              คำนวณ % ความครอบคลุมและรายการบรรทัดที่ไม่รองรับ
    secret_stripper.py      ตัวกรองข้อมูลลับ (security gate)
    vendor_detect.py        ตรวจจับ Cisco / Huawei อัตโนมัติ
    diff.py                 diff ก่อน/หลัง และเปรียบเทียบเวอร์ชันด้วย difflib
    topology.py  advisory.py  โมดูล 7: วิเคราะห์ topology และเทมเพลต 3 ระดับ
    topology_layers.py        โมดูล 7: ชั้นเครือข่าย (L2 / L3) ของอุปกรณ์และลิงก์ สำหรับตัวกรองบนผัง
    topology_peers.py  config_audit.py  requirements.py  โมดูล 7: ทิศทาง/อุปกรณ์ที่ไม่ได้อัปโหลด ตรวจ Config และความต้องการของผู้ใช้
    hardware.py             โมดูล 8: แคตตาล็อกและตรวจความเข้ากันได้ 4 ผลตัดสิน
    parsers/                Parser แยกตามผู้ผลิต (cisco_iosxe.py, huawei_vrp.py)
    renderers/              Renderer แยกตามผู้ผลิต + ตัวตรวจขั้นสุดท้าย (cisco_iosxe.py, huawei_vrp.py)
    rules/                  กฎการแปลง Tier 1–3 และ interface_names.py
  services/
    ai_translator.py        LLM client (httpx) + กฎใน prompt + กรองข้อมูลลับขาเข้า/ขาออก
    mode_selector.py        เลือกโหมด hybrid / rule_only / ai_only
    batch_service.py        จัดการ zip ในหน่วยความจำ + รายงาน batch
    deploy_service.py       กรองคำสั่ง deploy, โหมดจำลอง, งาน Netmiko, SSE log
    history_service.py      ประวัติที่กรองข้อมูลลับแล้ว + สถิติแดชบอร์ด
    inventory_service.py    CRUD ทะเบียนอุปกรณ์
frontend/                   ส่วน Frontend (หน้าเว็บอย่างเดียว ไม่มีโค้ด Python) ดูวิธีแก้ไขที่ frontend/README.md
  templates/                เทมเพลต Jinja2 ของทุกหน้า
    base.html               โครงหน้าหลัก (head, body, block title/content/scripts) + include partial
    partials/               ชิ้นส่วนที่ใช้ร่วมกันทุกหน้า:
                            theme_init.html (ธีม Light/Dark ก่อนแสดงผล), styles.html (Tailwind, ฟอนต์,
                            class กลาง nm-*, แอนิเมชัน), header.html (แถบบน), sidenav.html (เมนู 8 โมดูล),
                            footer.html, toasts.html (ข้อความแจ้งเตือนมุมขวาล่าง), convert_tabs.html,
                            guided_empty.html (ขั้นตอนแนะนำเมื่อยังไม่มีข้อมูล)
  static/                   ให้บริการที่ /static
    js/                     สคริปต์ประจำแต่ละหน้า
    samples/                cisco_sample.txt, huawei_sample.txt, batch/ (ชุดตัวอย่างสำหรับหน้า Batch)
tests/
  conftest.py               SQLite ชั่วคราวต่อการทดสอบ + แยก env / .env ออกจากการทดสอบ
  test_env_isolation.py     ยืนยันว่าไม่มีตัวแปร LLM/DB หรือ .env ของเครื่องหลุดเข้าการทดสอบ
  helpers.py
  fixtures/                 ไฟล์ config ตัวอย่าง Cisco / Huawei (tier1, tier23, with_secrets)
  js/*_harness.js           Node harness ทดสอบสคริปต์หน้าเว็บจริง (convert, align, batch, inventory, deploy,
                            history, settings, hardware, topology, shell)
  test_*.py                 ชุดทดสอบ: secret stripper, prescan, กฎ Tier 1–3, AI/hybrid, batch, deploy,
                            history, inventory/hardware, topology/settings, web UI และการตรวจขั้นสุดท้าย
                            ฝั่ง Cisco (test_cisco_target_postprocessing.py), SNMPv3 (test_snmpv3_polish.py)
                            Huawei AAA view (test_huawei_aaa_view.py) และตัวตรวจขั้นสุดท้ายสองทิศทาง
                            สำหรับ ai_only / hybrid (test_bidirectional_guardrails.py)
                            บล็อก interface ที่ไม่เยื้อง + การแยก NOT_NEEDED/แปลงไม่ได้ (test_parser_context_and_not_needed.py)
                            บรรทัดหัว show running-config (test_showrun_boilerplate.py)
                            โครงสร้าง Backend / Frontend + partial ของ base.html (test_frontend_layout.py)
                            และ UI ของทุกหน้า, shell แบบ responsive, แอนิเมชัน (test_*_ui.py,
                            test_responsive_shell.py, test_saas_shell_polish.py, test_ui_motion.py)
```

---

## 12. สถานะปัจจุบันและหมายเหตุสำหรับทีม

**สถานะ**

| รายการ | สถานะ |
|---|---|
| Milestone 1–5 (ครบ 8 โมดูลตามข้อเสนอ §2.3.1) | ✅ เสร็จสมบูรณ์ |
| เวอร์ชัน UI (`web.ASSET_VERSION`) | `0.6.25` |
| ผลการทดสอบ `pytest` | ✅ `2496 passed` |
| ทดสอบจริงบน EVE-NG | ⏳ เริ่มแล้ว: Huawei USG6000V ผ่านการยอมรับไวยากรณ์ ยังไม่ได้ทดสอบ Cisco และพฤติกรรมเครือข่าย (ดูหัวข้อ 13) |
| Branch ปัจจุบัน | `fix/audit-hardening-by-farm` (เสริมความปลอดภัยของ security gate, deploy และ history ต่อจาก v0.6.19) |

**สิ่งที่เพิ่มใน branch `fix/audit-hardening-by-farm`**

- **แยกสภาพแวดล้อมของการทดสอบ** ออกจาก `.env` และตัวแปร `LLM_*` / `DATABASE_URL` ของเครื่อง (ดูหัวข้อ 10)
- **ตรวจสถานะพอร์ตครบขึ้น** ใน `backend/core/hardware.py` เช่น Eth-Trunk member, port-security, DHCP snooping trust,
  VRRP จึงไม่ถูกจัดเป็นพอร์ตว่าง (ดูโมดูล 8 ในหัวข้อ 7)
- **Deploy ปลอดภัยขึ้น** ใน `backend/services/deploy_service.py`: หยุดส่งที่ error แรกและไม่บันทึกค่า, ปฏิเสธการ deploy จริง
  ไปยังอุปกรณ์ `decommissioned`, กรองรายการที่ยืนยันแล้วตามตำแหน่ง (`final_commands`), ปิดงานใน `finally` และจำกัด `_JOBS`,
  กู้รายการ `running` ที่ค้างเมื่อเริ่มเซิร์ฟเวอร์ใหม่ (ดูหัวข้อ 6)
- **รับ config ที่ไม่เยื้อง** และบรรทัดหัวของ `show running-config` ได้ถูกต้อง (ดูหัวข้อ 1)
- **แยกป้ายให้ถูกความหมาย:** `REASON_BPDUGUARD_INTERFACE` และ `REASON_IPSG_VLAN` เปลี่ยนจาก `ไม่ต้องใช้คำสั่งนี้` เป็น `แปลงไม่ได้` (ตั้งใจไม่แปลง)
  เพราะไม่ใช่ค่าเริ่มต้นของปลายทาง ส่วนกรณีที่เป็นค่าเริ่มต้นจริงยังเป็น `ไม่ต้องใช้คำสั่งนี้`
- **hybrid ส่ง AI รัดกุมขึ้น:** `auto_ai_eligible` ใช้กับบล็อก `AI_COMPLEX_COMMANDS` ด้วย และไม่ส่ง `REASON_BAD_VALUE` / `REASON_UNKNOWN_IF` (ดูหัวข้อ 4)
- **ตรวจ IP ในทะเบียนอุปกรณ์** และกรองคีย์ GLBP / IS-IS เพิ่ม (ดูหัวข้อ 6–7)
- **เสริม security gate** (`tests/test_audit_hardening_gates.py`): `no` / `undo` ไม่ซ่อนข้อมูลลับ, รูปแบบคีย์/ชื่อผู้ใช้เพิ่มขึ้น,
  ตัดบล็อกคีย์/ใบรับรองหลายบรรทัด, banner ปิดครบแม้บรรทัดหัว/ปิดถูกตัด, history ยอมเฉพาะข้อความแนะนำที่ตรงรูปแบบ,
  deploy กรองทีละบรรทัดจริงและปฏิเสธคำสั่งที่ไม่ปลอดภัย (ดูหัวข้อ 6)

**หมายเหตุสำหรับสมาชิกในทีม**

- [`691114-ทก1.md`](691114-ทก1.md) คือเอกสารอ้างอิงหลัก หากเอกสารอื่นขัดแย้งให้ยึดข้อเสนอโครงงาน และห้ามขยายขอบเขตเกินกว่าที่ระบุ
  (Cisco IOS-XE ⇄ Huawei VRP, IPv4 เท่านั้น)
- กฎการพัฒนาโดยละเอียด (สำหรับนักพัฒนาและ Claude Code) อยู่ใน [`CLAUDE.md`](CLAUDE.md)
- ห้ามแก้ไขข้อความป้ายกำกับภาษาไทยทั้ง 5 แบบ และห้ามลดหรือข้ามการทดสอบที่ยืนยันว่าไม่มีข้อมูลลับรั่วไหล
- ทุกข้อความ UI ใหม่ต้องมีทั้งภาษาไทยและอังกฤษ (`backend/i18n.py`, `backend/i18n_pages.py`) และใช้ได้ทั้งธีม Light / Dark
- เมื่อแก้ไข UI หรือ JavaScript ให้เพิ่มเลข `web.ASSET_VERSION` และแก้ค่าที่ตรวจในชุดทดสอบด้วย
- ต้องรัน `.venv\Scripts\python -m pytest -q` ให้ผ่านทั้งหมดก่อนส่งงานทุกครั้ง

---

## 13. การทดสอบจริงบน EVE-NG: สิ่งที่ยังต้องยืนยัน

ชุดทดสอบอัตโนมัติทั้งหมดใช้อุปกรณ์และ AI **จำลอง** เท่านั้น การทดสอบกับ image จริงเพิ่งเริ่ม

**ผลการทดสอบจริงครั้งแรก (15 ธ.ค. 2569, EVE-NG Community 6.2.0-4)** รายละเอียดใน
[`Report_Document/สรุปผลทดลอง/รายงานทดสอบ-EVE-NG-2026-12-15.md`](Report_Document/สรุปผลทดลอง/รายงานทดสอบ-EVE-NG-2026-12-15.md)

| ครั้งที่ | ชุดคำสั่ง | โหมด | จำนวนคำสั่ง | ข้อผิดพลาด | ผล |
|---|---|---|---|---|---|
| 1–2 | สร้าง loopback | จำลอง / ส่งจริง | 4 | 0 | สำเร็จ |
| 3–4 | config ที่แปลงจาก Cisco (`rule_only`, ครอบคลุม 100%) | จำลอง / ส่งจริง | 17 | 0 | สำเร็จ บันทึกค่าแล้ว |

- อุปกรณ์: Huawei **USG6000V** (VRP5) ผ่าน Netmiko 4.8.0 + Paramiko 4.0.0 config ที่ส่งประกอบด้วย `sysname`, loopback,
  IP ของ `GigabitEthernet1/0/1`, OSPF area เดียว และ static route
- ผลนี้ยืนยัน **การยอมรับไวยากรณ์เท่านั้น** ยังไม่ได้ทดสอบ OSPF neighbor การรับส่งข้อมูล หรือทิศทาง Huawei → Cisco
- ปัญหาที่แก้แล้ว: Paramiko 5 ตัด SHA-1 key exchange ที่ USG รองรับ (จึงกำหนด `paramiko>=4.0,<5.0`) และการเปลี่ยน
  `sysname`/`hostname` ทำให้ Netmiko รอ prompt เดิมจน `ReadTimeout` (แก้ใน `deploy_service._send_one` + `tests/test_deploy_rename_prompt.py`)
- image AR1000v 5.170 บูตไม่ถึง CLI ส่วน NE40E เป็น VRP8 ที่ต้องใช้ `commit` จึงยังใช้เป็นปลายทางไม่ได้ และยังไม่ได้ทดสอบ image Cisco ใด ๆ

1. **เลือก image ก่อน** (ฝั่ง Cisco ยังไม่ได้กำหนด): image ฝั่ง Cisco (IOS-XE / IOSv-L2 / Catalyst 9000v) และฝั่ง Huawei VRP
   กฎฝั่ง Huawei หลายข้ออิงไวยากรณ์ของ **สวิตช์ S-series** ส่วน image Huawei ที่มักใช้บน EVE-NG (เช่น CE, AR/NE) อาจรับชุดคำสั่งต่างกัน
   หากอุปกรณ์ปฏิเสธคำสั่งอาจเป็นเพราะ image ไม่ตรง ไม่ใช่กฎผิดเสมอไป บันทึกชื่อ/เวอร์ชัน image ไว้กับผลทดสอบทุกครั้ง
2. **เตรียม:** ลงทะเบียน node ในหน้า Inventory ด้วย IPv4 สำหรับจัดการ (management) และผู้ผลิตให้ถูกต้อง สถานะ `active`
   รัน **Simulation** ก่อนเสมอ ตรวจรายการคำสั่งทั้งหมด แล้วจึงเปลี่ยนเป็นโหมดจริง
3. **สิ่งที่ต้องยืนยันบน lab (ชุดทดสอบพิสูจน์ไม่ได้):**
   - `device_type` ของ Netmiko, การ login SSH / เข้า config mode, การจับ prompt และ `save_config()` บนแต่ละ image
   - ข้อความ error ที่ image จริงพิมพ์ออกมาตรงกับ `_CLI_ERROR_MARKERS` (เช่น Huawei `Error: Unrecognized command found at '^' position.`,
     Cisco `% Invalid input detected at '^' marker.`) เพื่อให้หยุดส่งที่ error แรกและไม่บันทึกค่าจริง
   - image รับไวยากรณ์ที่แปลงได้: ชื่อ/เลขพอร์ต (`0/0/x` กับ 2-tuple), `switchport trunk encapsulation dot1q`,
     คำสั่งเฉพาะ S-series (`port-group`, `dhcp snooping`, `arp anti-attack`, `voice-vlan`, `storm-control … percent`, `stp bpdu-protection`),
     SNMPv3, VRRP/track และ BGP `ipv4-family unicast` + `peer <ip> enable` ที่แลกเปลี่ยน route ได้จริง
   - คำสั่งที่ระบบให้เป็นคอมเมนต์แนะนำและต้องตั้งเอง (`stelnet server enable`, `dhcp enable`, ผู้ใช้ SNMPv3, `crypto key generate rsa`, รหัสผ่าน)
   - การกู้สถานะเมื่อหยุดเซิร์ฟเวอร์ระหว่าง deploy (รายการต้องกลายเป็น `failed`)
4. **รายงานผล** ต่อ image: คำสั่งที่ส่ง, error ที่พบ, มีการบันทึกค่าหรือไม่ และบรรทัดที่อุปกรณ์ปฏิเสธ
   หากบรรทัด `มาจากกฎ` / `ระบบสร้างขึ้นเอง` ถูกปฏิเสธ ให้ถือเป็นบั๊กของกฎ: เขียนการทดสอบที่ล้มเหลวก่อนแล้วจึงแก้กฎ
   ห้ามผ่อนตัวกรอง deploy ป้ายกำกับ หรือมาตรการความปลอดภัยเพื่อให้ lab ผ่าน

---

## 14. เครื่องมือ Claude Code ของโปรเจกต์ (Agents และ Skills)

โฟลเดอร์ [`.claude/`](.claude/) เก็บผู้ช่วยเฉพาะทางสำหรับ [Claude Code](https://claude.com/claude-code) ซึ่งทุกคนในทีมใช้ร่วมกันได้
ทุกตัวอ้างอิงกฎใน [`CLAUDE.md`](CLAUDE.md) และไม่ผ่อนมาตรการความปลอดภัย ป้ายกำกับ หรือตัวกรอง deploy

**Subagents** (`.claude/agents/*.md`) เรียกใช้ด้วยการสั่ง เช่น "ใช้ test-runner ตรวจหน่อย" หรือให้ Claude เลือกเองตาม `description`

| Agent | หน้าที่ | ใช้เมื่อ | โมเดล | แก้ไฟล์ |
|---|---|---|---|---|
| `security-gate-reviewer` | ตรวจ diff ตามมาตรการหัวข้อ 6: ข้อมูลลับรั่ว, ป้ายกำกับ, การส่ง AI, ตัวกรอง deploy, zip | แก้ `secret_stripper` / `engine` / `ai_translator` / `deploy_service` และก่อนเปิด PR | opus | ไม่ได้ |
| `rule-author` | เพิ่ม/แก้กฎแปลงคำสั่งแบบ TDD (เขียนเทสต์ที่ล้มเหลวก่อน) | ต้องรองรับคำสั่งใหม่ หรืออุปกรณ์ปฏิเสธคำสั่ง | opus | ได้ (ตัวเดียว) |
| `test-runner` | รัน `pytest` เทียบกับ baseline และสรุปสาเหตุที่ล้มเหลว | ก่อนบอกว่างานเสร็จ และก่อน commit | haiku | ไม่ได้ |
| `eve-lab-analyst` | วิเคราะห์ log การ deploy บน EVE-NG: บั๊กของกฎ / image ไม่ตรง / สภาพแวดล้อม และร่างเทสต์ | หลังทดสอบบน lab | opus | เฉพาะรายงาน |
| `ui-i18n-checker` | ตรวจข้อความ TH/EN, ธีม Light/Dark, `ASSET_VERSION`, กฎ shell และผังโมดูล 7 | แก้ `frontend/` หรือ `i18n*.py` | sonnet | ไม่ได้ |
| `docs-scope-keeper` | ตรวจขอบเขตเทียบ `691114-ทก1.md` และทำให้ CLAUDE.md / README / รายงานตรงกับโค้ด | ก่อนเปิด PR หรือหลังเพิ่มฟีเจอร์ | sonnet | เฉพาะเอกสาร |

**Skills** (`.claude/skills/*/SKILL.md`) เรียกด้วยคำสั่ง `/`

| Skill | หน้าที่ |
|---|---|
| `/bump-version [x.y.z]` | เพิ่ม `web.ASSET_VERSION` และแก้ assertion ใน `tests/` และบรรทัดเวอร์ชันปัจจุบันใน CLAUDE.md / README ด้วยสคริปต์ `scripts/bump_version.py` (มี `--dry-run`) แล้วรันเทสต์ ไม่แก้บรรทัดที่เป็นประวัติและ `Report_Document/` |
| `/lab-report [deployment ids]` | เขียนรายงานทดสอบ EVE-NG ภาษาไทยใน `Report_Document/สรุปผลทดลอง/` จากข้อมูล deploy จริง โดยสคริปต์ `scripts/deploy_facts.py` อ่าน `netmigrate.db` แบบอ่านอย่างเดียวและปิดบรรทัดที่มีข้อมูลลับ |

หากพิมพ์ `/agents` หรือ `/` แล้วไม่เห็นรายการ ให้เปิด session ของ Claude Code ใหม่
