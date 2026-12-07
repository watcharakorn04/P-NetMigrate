# NetMigrate

**ระบบแปลงการตั้งค่าอุปกรณ์เครือข่ายสำหรับการย้ายระบบข้ามผู้ผลิต**
*Network Configuration Conversion System for Multi-Vendor Migration*

ระบบแปลงไฟล์ตั้งค่าอุปกรณ์เครือข่ายแบบสองทิศทาง **Cisco IOS / IOS-XE ⇄ Huawei VRP** สำหรับโปรโตคอล **IPv4**
พัฒนาตามข้อเสนอโครงงานพิเศษ [`691114-ทก1`](691114-ทก1.md) (ทก.01) ซึ่งเป็นเอกสารอ้างอิงหลักของโครงงาน

> **สถานะ:** เวอร์ชันล่าสุด **`v0.6.19`** พัฒนาครบทั้ง 8 โมดูลแล้ว (Milestone 1–5) และผ่านการทดสอบ `pytest` ทั้งหมด **2111 รายการ**
> (รวมงานเสริมความแข็งแรงใน branch `fix/audit-hardening-by-farm` ดู[หัวข้อ 12](#12-สถานะปัจจุบันและหมายเหตุสำหรับทีม))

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
| `ไม่ต้องใช้คำสั่งนี้` | คำสั่งซ้ำซ้อนเพราะเป็นค่าเริ่มต้นของปลายทางอยู่แล้ว (เช่น `switchport trunk encapsulation dot1q` → Huawei) ซึ่งต่างจาก `แปลงไม่ได้` | ❌ |

ระบบไม่ทิ้งคำสั่งจากต้นทางแบบเงียบ ๆ คำสั่งที่ไม่รองรับจะถูกเขียนเป็นคอมเมนต์ด้วยเครื่องหมายของผู้ผลิตปลายทาง
(`!` สำหรับ Cisco, `#` สำหรับ Huawei) พร้อมคำเตือนให้ตรวจสอบ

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
| `hybrid` (**ค่าเริ่มต้น**) | ใช้กฎก่อน เรียก AI เฉพาะเมื่อไม่มีกฎรองรับ กฎรายงานว่าแปลงไม่ครบ หรือหัวบล็อกตรงกับ `AI_COMPLEX_COMMANDS` และ**ไม่ส่งอัตโนมัติ**สำหรับบรรทัดที่อยู่นอกขอบเขต ไม่รองรับ หรือตั้งใจไม่แปลง |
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
| ก่อนบันทึกลง SQLite (`netmigrate.db`) | `history_service` เรียก `strip_secrets_keep_lines()` แทนบรรทัดที่มีข้อมูลลับด้วยข้อความแนะนำคงที่ (เลขบรรทัดยังตรงกัน) ตาราง `devices` ไม่มีคอลัมน์ username/password |
| ก่อนเรียก LLM API | ลบรหัสผ่าน ชื่อผู้ใช้ คีย์ (รวมคีย์ VRRP/HSRP) และ community string ก่อนประกอบคำขอทุกครั้ง และ `ai_translator.py` กรองซ้ำอีกชั้น (defence in depth) |
| ผลลัพธ์จาก AI | ทุกบรรทัดถูกตรวจด้วย `contains_secret()` หากพบจะถูกแทนด้วย `ADVISORY_AI_SECRET` และคำสั่งแบบโต้ตอบ (เช่น `crypto key generate`) ถูกแทนด้วย `ADVISORY_AI_INTERACTIVE` |
| ไฟล์ที่แปลงแล้ว | ไม่มีรหัสผ่าน hash หรือคีย์ ทั้งในคำสั่งและในคอมเมนต์ `!` / `#` มีเพียงคำแนะนำให้ตั้งค่าใหม่บนอุปกรณ์ปลายทาง |
| SNMPv3 | ผู้ใช้ SNMPv3 ถูกลบออกเสมอ ระบบจึงเขียนคอมเมนต์ `ADVISORY_SNMPV3_USER` ก่อน `snmp-server group ... v3` / `snmp-agent group v3` แรก และเตือนให้สร้างผู้ใช้เอง |

**ความปลอดภัยในการ Deploy ด้วย Netmiko** (`backend/services/deploy_service.py`)

- **โหมดจำลอง (Simulation / Dry-Run) เป็นค่าเริ่มต้น** และไม่เชื่อมต่ออุปกรณ์ใดเลย
- Deploy **เฉพาะ** บรรทัดคำสั่งที่มีป้าย `มาจากกฎ` และ `ระบบสร้างขึ้นเอง` เท่านั้น
- ตัดออกอัตโนมัติ: คอมเมนต์, `มาจาก AI ต้องตรวจสอบก่อนใช้`, `แปลงไม่ได้`, `ไม่ต้องใช้คำสั่งนี้`, บรรทัดรหัสผ่าน/ผู้ใช้, คำสั่งแบบโต้ตอบ
  และคำสั่งเข้า/ออกโหมดหรือบันทึก (`configure terminal`, `system-view`, `end`, `return`, `save force`, `write memory`) เพราะ Netmiko จัดการเอง
- แสดงรายการคำสั่งทั้งหมดและต้องได้รับการยืนยันจากผู้ใช้ก่อนเสมอ
- โหมดจริงใช้ได้กับอุปกรณ์ในทะเบียนที่ผู้ใช้ยืนยันว่าเป็น lab node ของ **EVE-NG** ที่สร้างเอง
- ข้อมูล SSH อยู่ **ในหน่วยความจำเท่านั้น** ไม่ถูกบันทึกใน log ไม่ถูกเขียนลง SQLite และถูกล้าง (`params.clear()`) ทันทีที่เปิด session ได้
- **ปฏิเสธอุปกรณ์ที่ปลดระวางแล้ว:** โหมดจริงจะไม่ส่งคำสั่งไปยังอุปกรณ์ที่มีสถานะ `decommissioned` (ปลดระวางแล้ว) ในทะเบียน
  (API ตอบ HTTP 422) ต้องเปลี่ยนสถานะในทะเบียนก่อน ส่วนโหมดจำลองยังใช้ได้ตามปกติและไม่เชื่อมต่ออุปกรณ์
- **ตรวจข้อผิดพลาดจาก CLI ของอุปกรณ์:** ระบบตรวจผลลัพธ์ของ `send_config_set()` ทุกบรรทัด (`is_cli_error`) หาข้อความเช่น
  `% Invalid`, `% Incomplete`, `% Ambiguous`, `% Unknown command`, `Error:` และ `Unrecognized command`
  หากพบแม้แต่บรรทัดเดียว ระบบจะ**ไม่บันทึกค่า (`save_config()`)** เพื่อไม่ให้ค่าที่ใช้ได้เพียงบางส่วนไปอยู่ใน startup configuration
  บันทึก log ระดับ `ERROR` ให้ตรวจสอบหรือ rollback running configuration บนอุปกรณ์ และสรุปงานเป็น `failed`
  (บรรทัด error ที่มีข้อมูลลับจะถูกนับแต่ไม่แสดงข้อความ)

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
| 7 | วิเคราะห์ Topology และคำแนะนำการตั้งค่า (Topology Analysis) | `/topology` | `POST /api/topology/analyze`, `POST /api/topology/describe` (คำอธิบายจาก AI แบบกรองความลับ) |
| 8 | ตรวจสอบความเข้ากันได้ของฮาร์ดแวร์ (Hardware Compatibility) | `/hardware` | `GET /api/hardware/catalog`, `POST /api/hardware/check` |

### รายละเอียดแต่ละโมดูล

1. **แปลง CLI / ไฟล์เดี่ยว:** วางคำสั่งหรืออัปโหลดไฟล์ ระบบตรวจจับผู้ผลิตอัตโนมัติ รัน Pre-scan เพื่อแสดง % ที่กฎครอบคลุม
   แล้วแปลงตามโหมดที่เลือก (`hybrid` / `rule_only` / `ai_only`) ผลลัพธ์แสดงเทียบบรรทัดต่อบรรทัดพร้อมป้ายกำกับที่มา
   ผู้ใช้เลือกบรรทัด `แปลงไม่ได้` เพื่อส่งให้ AI เองได้ และดาวน์โหลดหรือคัดลอกผลลัพธ์ได้ทันที
2. **แปลงไฟล์แบบกลุ่ม:** อัปโหลดไฟล์ `.zip` (หรือโหลดชุดตัวอย่าง) ระบบอ่านในหน่วยความจำ แปลงทุกไฟล์ `.txt` / `.cfg`
   และให้ดาวน์โหลด zip ผลลัพธ์พร้อมรายงาน `migration_report.txt` / `.json` ไฟล์ที่ถูกข้าม (เข้ารหัส ไบนารี ชื่อไม่ปลอดภัย) แสดงพร้อมเหตุผล
3. **ทะเบียนอุปกรณ์:** บันทึกข้อมูลอุปกรณ์ (ชื่อ ผู้ผลิต รุ่น ที่อยู่ IP) เพื่อใช้ในโมดูลอื่น เป็นทะเบียนเท่านั้น
   **ไม่อ่านค่าจากอุปกรณ์** และไม่มีคอลัมน์ username/password แต่ละแถวมีปุ่ม `ตรวจฮาร์ดแวร์` (Check HW) และ `ส่งคำสั่ง` (Deploy)
4. **นำค่าตั้งไปใช้งาน:** สร้างแผน deploy ที่กรองเหลือเฉพาะคำสั่ง `มาจากกฎ` / `ระบบสร้างขึ้นเอง` แสดงรายการทั้งหมดให้ยืนยันก่อน
   ค่าเริ่มต้นคือ **โหมดจำลอง** ส่วนโหมดจริงใช้ Netmiko กับ lab node ของ EVE-NG เท่านั้น ติดตาม log แบบสดผ่าน SSE และดาวน์โหลด log ได้
5. **แดชบอร์ดและประวัติการตรวจสอบ:** สถิติการแปลงและการ deploy ประวัติที่กรองข้อมูลลับแล้ว ดู diff ก่อน/หลัง
   เปรียบเทียบสองเวอร์ชันด้วย `difflib` และส่งออก / ดาวน์โหลดผลย้อนหลังได้
6. **ตั้งค่าระบบและสถานะ API:** แสดงสถานะ AI engine (มี API key หรือไม่ ชื่อโมเดล) ตารางความครอบคลุมของกฎ Tier 1–3 ทั้งสองทิศทาง
   พร้อมช่องค้นหาและส่งออก JSON ตัวเลือกภาษาและธีม ป้าย `AI ready` บนแถบด้านบนจะพามาที่หน้านี้
7. **วิเคราะห์ Topology:** วิเคราะห์ไฟล์ config หลายไฟล์ด้วยกฎ เพื่อค้นหาลิงก์ระหว่างอุปกรณ์ แสดงตารางลิงก์ ส่งออก JSON / SVG
   และสร้างเทมเพลตคำแนะนำการตั้งค่า **3 ระดับ** สำหรับทั้ง Cisco และ Huawei (มีคำอธิบายจาก AI แบบกรองความลับเป็นตัวเลือก)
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

- ปัจจุบันผ่านการทดสอบทั้งหมด **2111 รายการ** (`2111 passed`)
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
| เวอร์ชัน UI (`web.ASSET_VERSION`) | `0.6.19` |
| ผลการทดสอบ `pytest` | ✅ `2111 passed` |
| Branch ปัจจุบัน | `fix/audit-hardening-by-farm` (แก้ไขเฉพาะ backend และ tests ไม่มีการเปลี่ยน UI) |

**สิ่งที่เพิ่มใน branch `fix/audit-hardening-by-farm`**

- **แยกสภาพแวดล้อมของการทดสอบ** ออกจาก `.env` และตัวแปร `LLM_*` / `DATABASE_URL` ของเครื่อง (ดูหัวข้อ 10)
- **ตรวจสถานะพอร์ตครบขึ้น** ใน `backend/core/hardware.py` เช่น Eth-Trunk member, port-security, DHCP snooping trust,
  VRRP จึงไม่ถูกจัดเป็นพอร์ตว่าง (ดูโมดูล 8 ในหัวข้อ 7)
- **Deploy ปลอดภัยขึ้น** ใน `backend/services/deploy_service.py`: ไม่บันทึกค่าเมื่ออุปกรณ์ตอบ error และปฏิเสธการ deploy จริง
  ไปยังอุปกรณ์ `decommissioned` (ดูหัวข้อ 6)

**หมายเหตุสำหรับสมาชิกในทีม**

- [`691114-ทก1.md`](691114-ทก1.md) คือเอกสารอ้างอิงหลัก หากเอกสารอื่นขัดแย้งให้ยึดข้อเสนอโครงงาน และห้ามขยายขอบเขตเกินกว่าที่ระบุ
  (Cisco IOS-XE ⇄ Huawei VRP, IPv4 เท่านั้น)
- กฎการพัฒนาโดยละเอียด (สำหรับนักพัฒนาและ Claude Code) อยู่ใน [`CLAUDE.md`](CLAUDE.md)
- ห้ามแก้ไขข้อความป้ายกำกับภาษาไทยทั้ง 5 แบบ และห้ามลดหรือข้ามการทดสอบที่ยืนยันว่าไม่มีข้อมูลลับรั่วไหล
- ทุกข้อความ UI ใหม่ต้องมีทั้งภาษาไทยและอังกฤษ (`backend/i18n.py`, `backend/i18n_pages.py`) และใช้ได้ทั้งธีม Light / Dark
- เมื่อแก้ไข UI หรือ JavaScript ให้เพิ่มเลข `web.ASSET_VERSION` และแก้ค่าที่ตรวจในชุดทดสอบด้วย
- ต้องรัน `.venv\Scripts\python -m pytest -q` ให้ผ่านทั้งหมดก่อนส่งงานทุกครั้ง
