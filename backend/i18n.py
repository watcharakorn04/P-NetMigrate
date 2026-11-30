"""Bilingual UI dictionary (Thai default, English) — proposal §2.3.1 module 6.

* `t(key, lang)`            — UI strings (navigation, modes, buttons, pre-scan metrics …)
* `provenance_label(p, lang)` — Thai labels are EXACTLY the `Provenance` enum values
* `translate_message(msg, lang)` — English rendering of the engine's Thai warnings, reasons
  and notices. The engine and the converted config always stay Thai (the provenance labels
  inside comments are part of the spec); only what the UI shows around them is translated.
  Unknown messages are returned unchanged, so nothing is ever hidden.
"""

from __future__ import annotations

import re
from typing import Optional

from backend.core import engine
from backend.core.ir import Provenance
from backend.core.renderers import common as R
from backend.core.rules import base as B
from backend.core.rules import tier1_interface as T1I
from backend.core.rules import tier1_system as T1S
from backend.core.rules import tier1_vlan as T1V
from backend.core.rules import tier2_services as T2
from backend.core.rules import tier3_bgp_acl as T3
from backend.i18n_pages import MESSAGES_EN, UI_PAGES

LANGS = ("en", "th")
DEFAULT_LANG = "en"


def normalize_lang(value: Optional[str]) -> str:
    value = (value or "").strip().lower()
    return value if value in LANGS else DEFAULT_LANG


# ----------------------------------------------------------------------------- provenance

PROVENANCE_EN = {
    Provenance.RULE: "Rule-based",
    Provenance.AI: "AI-generated (Review Required)",
    Provenance.SYSTEM: "System-generated",
    Provenance.UNCONVERTED: "Unconverted",
    Provenance.NOT_NEEDED: "Not Needed",
}


def provenance_label(p: Provenance, lang: str) -> str:
    return p.value if normalize_lang(lang) == "th" else PROVENANCE_EN[p]


# ----------------------------------------------------------------------------- UI strings

UI: dict[str, dict[str, str]] = {
    "app_name": {"th": "NetMigrate", "en": "NetMigrate"},
    "app_tagline": {"th": "ระบบแปลงการตั้งค่าอุปกรณ์เครือข่ายหลายผู้ผลิต", "en": "Multi-Vendor Network Configuration Conversion"},
    # navigation — the 8 modules of proposal §2.3.1
    "nav_m1": {"th": "แปลงไฟล์เดี่ยว", "en": "Single Conversion"},
    "nav_m2": {"th": "แปลงแบบกลุ่ม", "en": "Batch Conversion"},
    "nav_m3": {"th": "ทะเบียนอุปกรณ์", "en": "Device Inventory"},
    "nav_m4": {"th": "ส่งคำสั่งไปอุปกรณ์", "en": "Deployment"},
    "nav_m5": {"th": "ภาพรวมและประวัติ", "en": "Dashboard & History"},
    "nav_m6": {"th": "ตั้งค่าและสถานะ API", "en": "Settings & API Health"},
    "nav_m7": {"th": "วิเคราะห์โทโพโลยี", "en": "Topology Analysis"},
    "nav_m8": {"th": "ตรวจความเข้ากันได้ฮาร์ดแวร์", "en": "Hardware Compatibility"},
    "menu": {"th": "เมนู", "en": "Menu"},
    # sidebar toggle (header button + Ctrl+B / Cmd+B): drawer below lg, mini rail at lg and up
    "sidebar_toggle": {"th": "แสดง/ซ่อนแถบเมนู", "en": "Toggle sidebar"},
    "sidebar_open": {"th": "เปิดเมนู", "en": "Open menu"},
    "sidebar_close": {"th": "ปิดเมนู", "en": "Close menu"},
    "sidebar_collapse": {"th": "ย่อแถบเมนู", "en": "Collapse sidebar"},
    "sidebar_expand": {"th": "ขยายแถบเมนู", "en": "Expand sidebar"},
    # header controls
    "theme_toggle": {"th": "สลับธีมสว่าง/มืด", "en": "Toggle light/dark theme"},
    "lang_toggle": {"th": "เปลี่ยนภาษา", "en": "Change language"},
    "health_checking": {"th": "กำลังตรวจสอบ API…", "en": "Checking API…"},
    "health_ai_ready": {"th": "AI พร้อมใช้งาน", "en": "AI ready"},
    "health_rule_only": {"th": "ไม่มี API Key — โหมดกฎอย่างเดียว", "en": "No API key — rule-only mode"},
    "health_offline": {"th": "เชื่อมต่อเซิร์ฟเวอร์ไม่ได้", "en": "Server unreachable"},
    # workspace
    "page_title": {"th": "แปลงคำสั่งแบบไฟล์เดี่ยว", "en": "Single File / CLI Conversion"},
    "page_subtitle": {
        "th": "แปลงสองทิศทางระหว่าง Cisco IOS-XE และ Huawei VRP (IPv4) — ตรวจสอบก่อนแปลง แล้วเลือกโหมดที่เหมาะกับไฟล์",
        "en": "Bidirectional Cisco IOS-XE ⇄ Huawei VRP (IPv4) — pre-scan first, then pick the mode that fits your file",
    },
    "direction": {"th": "ทิศทางการแปลง", "en": "Direction"},
    "dir_c2h": {"th": "Cisco IOS-XE → Huawei VRP", "en": "Cisco IOS-XE → Huawei VRP"},
    "dir_h2c": {"th": "Huawei VRP → Cisco IOS-XE", "en": "Huawei VRP → Cisco IOS-XE"},
    "source_config": {"th": "คอนฟิกต้นทาง", "en": "Source configuration"},
    "editor_placeholder": {"th": "วางคำสั่ง CLI ที่นี่ หรืออัปโหลดไฟล์ .txt", "en": "Paste CLI commands here, or upload a .txt file"},
    "upload_txt": {"th": "อัปโหลด .txt", "en": "Upload .txt"},
    "sample_cisco": {"th": "ตัวอย่าง Cisco", "en": "Cisco sample"},
    "sample_huawei": {"th": "ตัวอย่าง Huawei", "en": "Huawei sample"},
    "clear": {"th": "ล้าง", "en": "Clear"},
    "lines": {"th": "บรรทัด", "en": "lines"},
    "btn_prescan": {"th": "ตรวจสอบก่อนแปลง", "en": "Run Pre-scan"},
    "btn_convert": {"th": "แปลง", "en": "Convert"},
    "working": {"th": "กำลังประมวลผล…", "en": "Working…"},
    "empty_input": {"th": "กรุณาวางคำสั่งหรืออัปโหลดไฟล์ก่อน", "en": "Please paste commands or upload a file first"},
    "request_failed": {"th": "คำขอไม่สำเร็จ", "en": "Request failed"},
    # modes
    "mode": {"th": "โหมดการแปลง", "en": "Conversion mode"},
    "mode_hybrid": {"th": "ผสม (Hybrid)", "en": "Hybrid"},
    "mode_rule_only": {"th": "กฎอย่างเดียว", "en": "Rule Only"},
    "mode_ai_only": {"th": "AI อย่างเดียว", "en": "AI Only"},
    "mode_hybrid_desc": {
        "th": "แปลงด้วยกฎก่อน แล้วส่งเฉพาะส่วนที่กฎแปลงไม่ได้ (ตัดข้อมูลลับแล้ว) ให้ AI",
        "en": "Rules first; only the gaps (secrets stripped) are sent to AI",
    },
    "mode_rule_only_desc": {
        "th": "แปลงด้วยกฎทั้งหมด ไม่ส่งข้อมูลออกไปข้างนอก",
        "en": "Rules only — nothing leaves this server",
    },
    "mode_ai_only_desc": {
        "th": "ส่งคำสั่งทั้งหมด (ตัดข้อมูลลับแล้ว) ให้ AI แปล",
        "en": "All commands (secrets stripped) are translated by AI",
    },
    "mode_default": {"th": "ค่าเริ่มต้น", "en": "default"},
    "mode_disabled_tip": {
        "th": "ยังไม่ได้ตั้งค่า LLM_API_KEY — ใช้ได้เฉพาะโหมดกฎอย่างเดียว",
        "en": "LLM_API_KEY is not set — only Rule Only mode is available",
    },
    # pre-scan
    "prescan_title": {"th": "ผลการตรวจสอบก่อนแปลง", "en": "Pre-scan Report"},
    "prescan_hint": {
        "th": "อ่านไฟล์หนึ่งรอบโดยยังไม่แปลงจริง เพื่อดูว่ากฎครอบคลุมกี่เปอร์เซ็นต์",
        "en": "Reads the file once without converting, to show how much the rules cover",
    },
    "coverage": {"th": "กฎครอบคลุม", "en": "Rule coverage"},
    "total_lines": {"th": "บรรทัดคำสั่งทั้งหมด", "en": "Effective lines"},
    "supported_lines": {"th": "กฎรองรับ", "en": "Supported"},
    "unsupported_lines": {"th": "กฎไม่รองรับ", "en": "Unsupported"},
    "secret_stripped": {"th": "ตัดข้อมูลลับออก", "en": "Secrets stripped"},
    "unsupported_list": {"th": "บรรทัดที่กฎไม่รองรับ", "en": "Lines the rules do not support"},
    "none": {"th": "ไม่มี", "en": "None"},
    "line_no": {"th": "บรรทัด", "en": "Line"},
    "command": {"th": "คำสั่ง", "en": "Command"},
    "reason": {"th": "เหตุผล", "en": "Reason"},
    # result
    "result_title": {"th": "ผลลัพธ์การแปลง", "en": "Conversion Result"},
    "result_empty": {"th": "ยังไม่มีผลลัพธ์ — กด \"แปลง\" เพื่อเริ่ม", "en": "No result yet — press \"Convert\" to start"},
    "requested_mode": {"th": "โหมดที่เลือก", "en": "Requested mode"},
    "effective_mode": {"th": "โหมดที่ใช้จริง", "en": "Effective mode"},
    "copy": {"th": "คัดลอก", "en": "Copy"},
    "copied": {"th": "คัดลอกแล้ว", "en": "Copied"},
    "download_txt": {"th": "ดาวน์โหลด .txt", "en": "Download .txt"},
    "show_labels": {"th": "แสดงป้ายที่มา", "en": "Show labels"},
    "conv_tabs_label": {"th": "รูปแบบการแปลง", "en": "Conversion type"},
    "sync_scroll": {"th": "เลื่อนตามกัน", "en": "Sync scroll"},
    "sync_scroll_tip": {
        "th": "เลื่อนผลลัพธ์แล้วต้นฉบับจะเลื่อนไปยังบรรทัดต้นทางที่ตรงกัน คลิกบรรทัดผลลัพธ์เพื่อไปยังบรรทัดต้นฉบับ",
        "en": "Scrolling the result moves the source to the matching source line; click a result line to jump to its source line",
    },
    "jump_to_source": {"th": "ไปยังบรรทัดต้นฉบับ", "en": "Jump to source line"},
    # result view modes (Line-by-Line aligned comparison ⇄ reordered final output)
    "view_toggle_label": {"th": "รูปแบบการแสดงผลลัพธ์", "en": "Result view"},
    "view_line_by_line": {"th": "เทียบทีละบรรทัด", "en": "Line-by-Line"},
    "view_line_by_line_tip": {
        "th": "เรียงตามบรรทัดต้นฉบับ 1 ถึง N: แต่ละบรรทัดต้นฉบับอยู่แถวเดียวกับคำสั่งที่แปลงได้ ใช้แถบเลื่อนร่วมกัน",
        "en": "Ordered by source line 1 to N: each source line shares a row with what it became, one shared scrollbar",
    },
    "edit_source": {"th": "แก้ไขต้นฉบับ", "en": "Edit Source"},
    "edit_source_tip": {
        "th": "แสดงช่องแก้ไขคอนฟิกต้นฉบับอีกครั้ง (มุมมองแบ่ง 2 คอลัมน์)",
        "en": "Show the source editor again (two-column split view)",
    },
    "view_final_output": {"th": "ผลลัพธ์สุดท้าย", "en": "Final Output"},
    "view_final_output_tip": {
        "th": "คอนฟิกปลายทางที่เรียงลำดับใหม่แล้ว พร้อมนำไปใช้ (คัดลอก/ดาวน์โหลดส่งออกคอนฟิกนี้เสมอ)",
        "en": "The reordered target config, ready to deploy (Copy / Download always export this config)",
    },
    "align_source": {"th": "ต้นฉบับ", "en": "Source"},
    "align_target": {"th": "ผลการแปลง", "en": "Converted"},
    "align_merged": {"th": "รวมอยู่ในบรรทัดอื่น", "en": "Mapped"},
    "align_merged_tip": {
        "th": "บรรทัดนี้ไม่มีผลลัพธ์แยกของตัวเอง เพราะถูกรวมไว้ในคำสั่งหรือบล็อกปลายทางอื่น (เช่น หัวบล็อกหรือการรวมคำสั่ง)",
        "en": "No separate output line: this source line is covered by another target command or block (e.g. a block header or merged command)",
    },
    "align_generated": {"th": "ระบบสร้างขึ้นเอง (ไม่มีบรรทัดต้นฉบับ)", "en": "Generated by the system (no source line)"},
    "warnings": {"th": "คำเตือน", "en": "Warnings"},
    "notices": {"th": "ประกาศจากระบบ", "en": "System notices"},
    "legend": {"th": "ความหมายของป้าย", "en": "Label legend"},
    "ai_sent": {"th": "บรรทัดที่ส่งให้ AI (ตัดข้อมูลลับแล้ว)", "en": "Lines sent to AI (secrets stripped)"},
    # selective AI
    "selective_title": {"th": "เลือกบรรทัดที่แปลงไม่ได้เพื่อส่งให้ AI", "en": "Pick unconverted lines to send to AI"},
    "selective_hint": {
        "th": "ระบบจะไม่ส่งเองในโหมดกฎอย่างเดียว — เลือกเฉพาะบรรทัดที่ต้องการ (ข้อมูลลับถูกตัดออกเสมอ)",
        "en": "Rule Only never sends on its own — tick only the lines you want (secrets are always stripped)",
    },
    "select_all": {"th": "เลือกทั้งหมด", "en": "Select all"},
    "send_selected": {"th": "ส่งบรรทัดที่เลือกให้ AI", "en": "Send Selected to AI"},
    "selective_need_key": {
        "th": "ต้องตั้งค่า LLM_API_KEY ก่อนจึงจะส่งให้ AI ได้",
        "en": "Set LLM_API_KEY to enable sending to AI",
    },
    "footer": {
        "th": "ทุกบรรทัดมีป้ายบอกที่มา • บรรทัดจาก AI ต้องตรวจสอบก่อนใช้ • ไม่มีการส่งรหัสผ่านออกนอกระบบ",
        "en": "Every line carries a provenance label • AI lines need review • Credentials never leave the system",
    },
    # batch workspace (module 2): sample batch, summary strip, per-file preview
    "batch_sample": {"th": "โหลดชุดไฟล์ตัวอย่าง", "en": "Load sample batch"},
    "batch_sample_tip": {
        "th": "เพิ่มคอนฟิกตัวอย่าง 3 ไฟล์เข้าคิว (Cisco IOS-XE 2 ไฟล์, Huawei VRP 1 ไฟล์ — ค่าสมมติสำหรับแล็บ)",
        "en": "Queue 3 demo configs (2 Cisco IOS-XE, 1 Huawei VRP — fictional lab values)",
    },
    "batch_sample_failed": {"th": "โหลดชุดไฟล์ตัวอย่างไม่สำเร็จ", "en": "Could not load the sample batch"},
    "batch_sum_files": {"th": "ไฟล์ที่เสร็จ / ทั้งหมด", "en": "Files completed"},
    "batch_sum_files_tip": {
        "th": "จำนวนรายการในคิวที่ประมวลผลเสร็จแล้ว เทียบกับทั้งหมด",
        "en": "Queued items processed so far, out of the total",
    },
    "batch_sum_coverage": {"th": "กฎครอบคลุมเฉลี่ย", "en": "Avg. rule coverage"},
    "batch_sum_coverage_tip": {
        "th": "ค่าเฉลี่ยเปอร์เซ็นต์ที่กฎครอบคลุมของไฟล์ที่แปลงสำเร็จ",
        "en": "Mean pre-scan rule coverage of the converted files",
    },
    "batch_sum_ai": {"th": "บรรทัดจาก AI (ต้องตรวจสอบ)", "en": "AI lines (Review Required)"},
    "batch_sum_ai_tip": {
        "th": "จำนวนบรรทัด \"มาจาก AI ต้องตรวจสอบก่อนใช้\" รวมทุกไฟล์ — ไม่ถูกส่งไปอุปกรณ์",
        "en": "Total AI-generated lines across all files — never deployed until reviewed",
    },
    "batch_sum_secrets": {"th": "ตัดข้อมูลลับออก", "en": "Secrets stripped"},
    "batch_sum_secrets_tip": {
        "th": "จำนวนบรรทัดข้อมูลลับ (รหัสผ่าน คีย์ community) ที่ถูกตัดออกรวมทุกไฟล์",
        "en": "Credential lines (passwords, keys, communities) removed across all files",
    },
    "batch_sum_attention": {"th": "ไฟล์ที่มีคำเตือน / แปลงไม่ได้", "en": "Files with warnings / unconverted"},
    "batch_sum_attention_tip": {
        "th": "จำนวนไฟล์ที่มีคำเตือนหรือมีบรรทัด \"แปลงไม่ได้\" อย่างน้อยหนึ่งบรรทัด",
        "en": "Files with at least one warning or one unconverted line",
    },
    "batch_preview": {"th": "ดูตัวอย่าง", "en": "Preview"},
    "batch_preview_hide": {"th": "ซ่อน", "en": "Hide"},
    "batch_preview_tip": {
        "th": "ตรวจผลลัพธ์ของไฟล์นี้พร้อมป้ายที่มา โดยไม่ต้องดาวน์โหลด",
        "en": "Inspect this file's output with provenance badges, without downloading",
    },
    "batch_preview_loading": {"th": "กำลังโหลด…", "en": "Loading…"},
    "batch_readd": {
        "th": "กู้คืนคิวแล้ว แต่ไม่มีไฟล์ต้นฉบับในหน้านี้ กรุณาเพิ่มไฟล์อีกครั้งเพื่อแปลง",
        "en": "Restored from the previous visit without its file. Add the file again to convert it",
    },
    "batch_view_tip": {
        "th": "เปิดรายการในประวัติในแท็บใหม่ คิวนี้ยังอยู่",
        "en": "Open the history record in a new tab; this queue stays as it is",
    },
    # ---- Device Inventory workspace (summary strip, sample devices, Deploy shortcut)
    "inv_sum_total": {"th": "อุปกรณ์ทั้งหมด", "en": "Total devices"},
    "inv_sum_total_tip": {
        "th": "จำนวนอุปกรณ์ทั้งหมดในทะเบียน (ไม่ขึ้นกับตัวกรอง)",
        "en": "Every device in the register (ignores the search filters)",
    },
    "inv_sum_cisco": {"th": "อุปกรณ์ Cisco IOS-XE", "en": "Cisco IOS-XE devices"},
    "inv_sum_huawei": {"th": "อุปกรณ์ Huawei VRP", "en": "Huawei VRP devices"},
    "inv_sum_active": {"th": "ใช้งานอยู่", "en": "Active"},
    "inv_sum_active_tip": {"th": "อุปกรณ์ที่มีสถานะ ใช้งาน", "en": "Devices whose status is Active"},
    "inv_sample": {"th": "โหลดอุปกรณ์ตัวอย่าง", "en": "Load sample devices"},
    "inv_sample_tip": {
        "th": "เพิ่มอุปกรณ์แล็บสมมติ 4 เครื่อง (IP ช่วง 192.0.2.0/24 สำหรับเอกสาร) ข้ามชื่อที่มีอยู่แล้ว",
        "en": "Add 4 fictional lab devices (documentation range 192.0.2.0/24); names already registered are skipped",
    },
    "inv_sample_added": {"th": "เพิ่มอุปกรณ์ตัวอย่างแล้ว", "en": "Sample devices added"},
    "inv_sample_skipped": {"th": "ข้าม (มีอยู่แล้ว)", "en": "skipped (already registered)"},
    "inv_sample_failed": {"th": "เพิ่มอุปกรณ์ตัวอย่างไม่สำเร็จ", "en": "Could not add the sample devices"},
    "inv_model_unlisted": {
        "th": "รุ่นที่ไม่มีในรายการ: เลือก “ไม่ระบุรุ่น” แล้วจดชื่อรุ่นไว้ในช่องสถานที่หรือรุ่น OS ได้ (การตรวจฮาร์ดแวร์ใช้ได้กับรุ่นในแค็ตตาล็อกเท่านั้น)",
        "en": "Model not listed? Pick “No model set” and note it under Location or OS version (the hardware check only knows catalogue models)",
    },
    "inv_deploy": {"th": "ส่งคำสั่ง", "en": "Deploy"},
    "inv_deploy_tip": {
        "th": "ไปหน้าส่งคำสั่งโดยเลือกอุปกรณ์นี้ไว้ให้ (เริ่มที่โหมดจำลอง)",
        "en": "Open Deployment with this device pre-selected (starts in simulation)",
    },
    # ---- Device Inventory polish (status filter, reset, export, quick actions, toasts, empty state)
    "inv_f_status_all": {"th": "ทุกสถานะ", "en": "All statuses"},
    "inv_reset": {"th": "ล้างตัวกรอง", "en": "Reset"},
    "inv_reset_tip": {"th": "ล้างคำค้นและตัวกรองทั้งหมด", "en": "Clear the search and every filter"},
    "inv_export": {"th": "ส่งออก JSON", "en": "Export JSON"},
    "inv_export_tip": {
        "th": "ดาวน์โหลดรายการอุปกรณ์ที่แสดงอยู่เป็น JSON (ไม่มีข้อมูลรับรองใด ๆ)",
        "en": "Download the listed devices as JSON (no credentials, ever)",
    },
    "inv_exported": {"th": "ส่งออกอุปกรณ์แล้ว", "en": "Devices exported"},
    "inv_export_empty": {"th": "ไม่มีอุปกรณ์ให้ส่งออก", "en": "No devices to export"},
    "inv_copy_ip_tip": {"th": "คลิกเพื่อคัดลอก IP:พอร์ต", "en": "Click to copy IP:port"},
    "inv_copied_ip": {"th": "คัดลอก IP:พอร์ตแล้ว", "en": "IP:port copied"},
    "inv_check_hw": {"th": "ตรวจฮาร์ดแวร์", "en": "Check HW"},
    "inv_check_hw_tip": {
        "th": "เปิดหน้าตรวจความเข้ากันได้ของฮาร์ดแวร์โดยเลือกอุปกรณ์นี้ไว้ให้",
        "en": "Open Hardware Compatibility with this device pre-selected",
    },
    "inv_saved": {"th": "บันทึกอุปกรณ์แล้ว", "en": "Device saved"},
    "inv_updated": {"th": "แก้ไขอุปกรณ์แล้ว", "en": "Device updated"},
    "inv_deleted": {"th": "ลบอุปกรณ์แล้ว", "en": "Device deleted"},
    "inv_editing": {"th": "กำลังแก้ไข", "en": "Editing"},
    "inv_empty_filtered": {"th": "ไม่มีอุปกรณ์ที่ตรงกับตัวกรอง", "en": "No devices match the filters"},
    "inv_empty_hint": {
        "th": "เพิ่มอุปกรณ์ด้วยฟอร์มด้านซ้าย หรือโหลดอุปกรณ์แล็บตัวอย่าง",
        "en": "Add a device with the form, or load the sample lab devices",
    },
    "inv_empty_filtered_hint": {
        "th": "ลองเปลี่ยนคำค้นหรือล้างตัวกรอง",
        "en": "Try another search or reset the filters",
    },
    # ---- Configuration Deployment workspace (summary strip, 3-step bar, sample commands, log toolbar)
    "dep_sum_total": {"th": "การส่งทั้งหมด", "en": "Total deployments"},
    "dep_sum_total_tip": {
        "th": "จำนวนการส่งคำสั่งทั้งหมดในประวัติ (ทั้งโหมดจำลองและส่งจริง)",
        "en": "Every deployment in the history, simulated or live",
    },
    "dep_sum_sim": {"th": "โหมดจำลอง", "en": "Simulated"},
    "dep_sum_live": {"th": "ส่งจริง", "en": "Live pushes"},
    "dep_sum_devices": {"th": "อุปกรณ์พร้อมใช้งาน", "en": "Active devices"},
    "dep_sum_devices_tip": {
        "th": "อุปกรณ์ในทะเบียนที่มีสถานะ ใช้งาน (เลือกเป็นปลายทางได้)",
        "en": "Inventory devices whose status is Active (ready targets)",
    },
    "dep_steps_label": {"th": "ขั้นตอนการส่งคำสั่ง", "en": "Deployment steps"},
    "dep_stepper_1": {"th": "เลือกชุดคำสั่ง", "en": "Choose configuration"},
    "dep_stepper_2": {"th": "ตรวจสอบคำสั่งที่กรองแล้ว", "en": "Review filtered plan"},
    "dep_stepper_3": {"th": "เลือกปลายทางและส่ง", "en": "Select target & execute"},
    "dep_sample": {"th": "โหลดคำสั่งตัวอย่าง", "en": "Load sample commands"},
    "dep_sample_tip": {
        "th": "ใส่คำสั่งแล็บที่ปลอดภัย (VLAN และพอร์ต) ตามผู้ผลิตที่เลือก แล้วกรองคำสั่งให้ทันที",
        "en": "Fill in safe lab commands (a VLAN and a port) for the selected vendor and build the filtered plan",
    },
    "dep_log_copy": {"th": "คัดลอกบันทึก", "en": "Copy log"},
    "dep_log_copy_tip": {"th": "คัดลอกบรรทัดบันทึกที่แสดงอยู่ (ตามตัวกรอง)", "en": "Copy the log lines currently shown (filters applied)"},
    "dep_log_clear": {"th": "ล้างหน้าจอ", "en": "Clear console"},
    "dep_log_clear_tip": {
        "th": "ล้างบันทึกบนหน้าจอเท่านั้น บันทึกที่เก็บในประวัติยังดาวน์โหลดได้",
        "en": "Clears the console only; the stored log stays downloadable from the history",
    },
    "dep_log_no_match": {"th": "ไม่มีบรรทัดที่ตรงกับตัวกรอง", "en": "No log lines match the filters"},
    "dep_log_levels": {"th": "กรองตามระดับ", "en": "Filter by level"},
    "dep_hist_conversion": {"th": "รายการแปลง", "en": "Conversion"},
    # v0.6.14 Deployment polish: source summary / safety card, terminal bar, history filter
    "dep_srcsum_title": {"th": "สรุปชุดคำสั่งที่เลือก", "en": "Selected source summary"},
    "dep_srcsum_empty": {
        "th": "ยังไม่ได้สร้างแผน เลือกรายการแปลงหรือวางคำสั่ง แล้วกด สร้างแผนคำสั่ง",
        "en": "No plan yet. Pick a conversion or paste commands, then build the plan.",
    },
    "dep_srcsum_source": {"th": "แหล่งที่มา", "en": "Source"},
    "dep_srcsum_vendor": {"th": "ผู้ผลิตปลายทาง", "en": "Target vendor"},
    "dep_srcsum_commands": {"th": "คำสั่งที่จะส่ง", "en": "Commands to push"},
    "dep_srcsum_removed": {"th": "บรรทัดที่ถูกกรองออก", "en": "Lines filtered out"},
    "dep_srcsum_ai": {"th": "บรรทัด AI รอตรวจ", "en": "AI lines to review"},
    "dep_guard_rules_title": {"th": "กฎความปลอดภัยก่อนส่งคำสั่ง", "en": "Pre-push safety rules"},
    "dep_guard_rule_1": {
        "th": "ส่งเฉพาะบรรทัด มาจากกฎ และ ระบบสร้างขึ้นเอง เท่านั้น",
        "en": "Only rule-based and system-generated lines are pushed",
    },
    "dep_guard_rule_2": {
        "th": "ตัดคอมเมนต์ บรรทัดจาก AI บรรทัดที่แปลงไม่ได้ และบรรทัดที่ไม่ต้องใช้ออกเสมอ",
        "en": "Comments, AI, unconverted and not-needed lines are always removed",
    },
    "dep_guard_rule_3": {
        "th": "ตัดรหัสผ่านและคำสั่งแบบโต้ตอบออก ข้อมูลล็อกอิน SSH เก็บในหน่วยความจำเท่านั้น",
        "en": "Credentials and interactive commands are stripped; SSH logins stay in memory only",
    },
    "dep_guard_rule_4": {
        "th": "ค่าเริ่มต้นคือโหมดจำลอง การส่งจริงต้องเป็นอุปกรณ์แล็บ EVE-NG และต้องยืนยันก่อน",
        "en": "Simulation is the default; a live push needs an EVE-NG lab device and confirmation",
    },
    "dep_term_ready": {"th": "พร้อมจำลอง", "en": "simulation-ready"},
    "dep_term_live": {"th": "พร้อมส่งจริง", "en": "live-armed"},
    "dep_term_running": {"th": "กำลังทำงาน", "en": "running"},
    "dep_term_done": {"th": "เสร็จสิ้น", "en": "finished"},
    "dep_term_failed": {"th": "ล้มเหลว", "en": "failed"},
    "dep_term_lines": {"th": "บรรทัด", "en": "lines"},
    "dep_log_save": {"th": "ดาวน์โหลด .log", "en": "Download .log"},
    "dep_log_save_tip": {
        "th": "บันทึกบรรทัดทั้งหมดบนหน้าจอเป็นไฟล์ .log (ไม่มีข้อมูลล็อกอิน)",
        "en": "Save every console line as a .log file (no credentials)",
    },
    "dep_hist_filter_label": {"th": "กรองประวัติตามโหมด", "en": "Filter history by mode"},
    "dep_hist_filter_all": {"th": "ทั้งหมด", "en": "All"},
    "dep_hist_filter_sim": {"th": "จำลอง", "en": "Simulation"},
    "dep_hist_filter_live": {"th": "ส่งจริง", "en": "Live"},
    "dep_hist_filter_empty": {"th": "ไม่มีประวัติในโหมดนี้", "en": "No deployments in this mode"},
    # Dashboard & Audit History (module 5) upgrade
    "history_reset": {"th": "ล้างตัวกรอง", "en": "Reset"},
    "history_reset_tip": {
        "th": "ล้างคำค้นหาและตั้งทิศทาง โหมดการแปลง และประเภทกลับเป็นทั้งหมด",
        "en": "Clear the search and set direction, conversion mode and type back to All",
    },
    "history_deploy": {"th": "ติดตั้ง", "en": "Deploy"},
    "history_deploy_tip": {
        "th": "เปิดหน้าติดตั้งค่าคอนฟิกพร้อมเลือกรายการแปลงนี้ (ค่าเริ่มต้นเป็นโหมดจำลอง)",
        "en": "Open Configuration Deployment with this conversion selected (Simulation by default)",
    },
    "history_check_hw": {"th": "ตรวจฮาร์ดแวร์", "en": "Check HW"},
    "history_check_hw_tip": {
        "th": "เปิดหน้าตรวจความเข้ากันได้ของฮาร์ดแวร์พร้อมเลือกรายการแปลงนี้",
        "en": "Open Hardware Compatibility with this conversion selected",
    },
    "dash_trend_total": {"th": "รวมในช่วงนี้", "en": "Total in period"},
    "dash_chart_error": {
        "th": "โหลดกราฟวิเคราะห์ไม่สำเร็จ ลองรีเฟรชหน้านี้",
        "en": "Could not load the analytics charts. Try refreshing the page.",
    },
    # ---- module 6: settings summary strip, diagnostics helpers, tier filter
    "set_sum_ai": {"th": "เอนจิน AI", "en": "AI Engine"},
    "set_sum_ai_tip": {
        "th": "สถานะ AI จาก /api/health และโมเดลที่ใช้งานอยู่ (ไม่แสดง API Key)",
        "en": "AI status from /api/health and the active model (the API key is never shown)",
    },
    "set_sum_ai_ready": {"th": "AI พร้อมใช้งาน", "en": "AI Ready"},
    "set_sum_ai_offline": {"th": "ออฟไลน์", "en": "Offline"},
    "set_sum_latency": {"th": "เวลาตอบสนอง Health", "en": "Health Latency"},
    "set_sum_latency_tip": {
        "th": "เวลาตอบกลับของ /api/health วัดใหม่ทุกครั้งที่กดรีเฟรช",
        "en": "Round-trip time of /api/health, measured again on every Refresh",
    },
    "set_sum_coverage": {"th": "ความครอบคลุมของกฎ", "en": "Rule Coverage"},
    "set_sum_coverage_tip": {
        "th": "ค่าเฉลี่ยของ Cisco → Huawei และ Huawei → Cisco ทุกกลุ่มใน Tier 1–3",
        "en": "Average of Cisco → Huawei and Huawei → Cisco across every group in Tiers 1–3",
    },
    "set_sum_coverage_groups": {"th": "รวม Tier 1–3 ({n} กลุ่ม)", "en": "Tiers 1–3 ({n} groups)"},
    "set_sum_storage": {"th": "ข้อมูลในฐานข้อมูล", "en": "Database Storage"},
    "set_sum_storage_tip": {
        "th": "จำนวนแถวรวมของประวัติการแปลง ทะเบียนอุปกรณ์ และประวัติการส่งคำสั่ง",
        "en": "Total rows across Conversions, Inventory and Deployments",
    },
    "set_sum_rows": {"th": "แถว (การแปลง + อุปกรณ์ + การส่งคำสั่ง)", "en": "rows (conversions + inventory + deployments)"},
    "set_copy_json": {"th": "คัดลอก JSON", "en": "Copy JSON"},
    "set_copy_json_tip": {
        "th": "คัดลอกผลลัพธ์ /api/health ล่าสุดในรูปแบบ JSON ที่จัดรูปแล้ว",
        "en": "Copy the latest /api/health payload as formatted JSON",
    },
    "set_copy_diag": {"th": "คัดลอกข้อมูลวินิจฉัย", "en": "Copy diagnostics"},
    "set_copy_diag_tip": {
        "th": "คัดลอกเวอร์ชัน การตั้งค่า LLM สถานะ health ความครอบคลุม และจำนวนแถว — ไม่มี API Key หรือรหัสผ่าน",
        "en": "Copy version, LLM settings, health, coverage and row counts — no API key or credentials",
    },
    "set_filter_label": {"th": "กรองตามระดับ", "en": "Filter by tier"},
    "set_filter_all": {"th": "ทั้งหมด", "en": "All"},
    # Hardware Compatibility Validation workspace
    "hw_sum_models": {"th": "รุ่นในรายการ", "en": "Catalogue Models"},
    "hw_sum_models_tip": {
        "th": "จำนวนรุ่นอุปกรณ์ทั้งหมดที่ระบบตรวจสอบได้ (พอร์ตหน้าเครื่องของตัวเครื่องหลัก)",
        "en": "Every model the checker supports (front-panel ports of the base chassis)",
    },
    "hw_sum_cisco": {"th": "รุ่น Cisco IOS-XE", "en": "Cisco IOS-XE Models"},
    "hw_sum_huawei": {"th": "รุ่น Huawei VRP", "en": "Huawei VRP Models"},
    "hw_sum_mapped": {"th": "อุปกรณ์ในทะเบียนที่ระบุรุ่น", "en": "Mapped Inventory Devices"},
    "hw_sum_mapped_tip": {
        "th": "อุปกรณ์ในทะเบียนที่ตั้งค่ารุ่นฮาร์ดแวร์ไว้ ใช้เลือกเป็นปลายทางได้",
        "en": "Inventory devices with a hardware model set — selectable as a target",
    },
    "hw_sample": {"th": "โหลดคำสั่งตัวอย่าง", "en": "Load sample commands"},
    "hw_sample_tip": {
        "th": "ใส่ Config ตัวอย่าง 4 พอร์ตจริง + Loopback + VLAN interface ตามผู้ผลิตที่เลือก",
        "en": "Fill in a sample with 4 physical ports + a Loopback + a VLAN interface for the selected vendor",
    },
    "hw_sample_loaded": {
        "th": "โหลดตัวอย่างแล้ว: 4 พอร์ตจริง (ใช้งาน 3, เตรียมไว้ 1) + 2 อินเทอร์เฟซเสมือน",
        "en": "Sample loaded: 4 physical ports (3 active, 1 prepared) + 2 virtual interfaces",
    },
    "hw_filter_label": {"th": "กรองรายการรุ่น", "en": "Filter catalogue"},
    "hw_filter_all": {"th": "ทั้งหมด", "en": "All"},
    "hw_use_model": {"th": "ใช้รุ่นนี้", "en": "Use model"},
    "hw_use_model_tip": {
        "th": "เลือกรุ่นนี้เป็นรุ่นปลายทาง (จากรายการรุ่น) แล้วเลื่อนขึ้นไปที่ฟอร์ม",
        "en": "Select this model as the target (From catalogue) and scroll up to the form",
    },
    "hw_util": {"th": "การใช้พอร์ต", "en": "Port utilization"},
    "hw_util_label": {"th": "{used} / {total} พอร์ต", "en": "{used} / {total} ports"},
    "hw_util_over": {"th": "เกินจำนวนพอร์ตของรุ่น {n} พอร์ต", "en": "{n} over the model's port count"},
    "hw_status_pass": {"th": "ผ่าน", "en": "Pass"},
    "hw_status_action": {"th": "ต้องแก้ไขก่อน", "en": "Needs action"},
    "hw_status_fail": {"th": "ไม่ผ่าน", "en": "Fail"},
    "hw_matched": {"th": "พอร์ตจริงที่มีบนรุ่นนี้", "en": "Matched physical ports"},
    "hw_matched_tip": {
        "th": "พอร์ตในไฟล์ที่มีหมายเลขตรงกับรุ่นนี้ (ระบบไม่เปลี่ยนหมายเลขพอร์ตให้)",
        "en": "Ports in the file whose number exists on this model (ports are never renumbered)",
    },
    "hw_virtual": {"th": "อินเทอร์เฟซเสมือนที่ไม่นับ", "en": "Skipped virtual interfaces"},
    "hw_virtual_tip": {
        "th": "Loopback / Vlanif / Eth-Trunk ไม่นับเป็นพอร์ตของอุปกรณ์",
        "en": "Loopback / Vlanif / Eth-Trunk never count toward the model's ports",
    },
    "hw_virtual_none": {"th": "ไม่มี", "en": "None"},
    # ---- module 7 workspace upgrade: summary strip, dropzone + queue, export, badges
    "topo_sum_devices": {"th": "อุปกรณ์ที่วิเคราะห์", "en": "Devices Analyzed"},
    "topo_sum_links": {"th": "ลิงก์ที่ค้นพบ", "en": "Discovered Links"},
    "topo_sum_vlans": {"th": "VLAN ที่ใช้งาน", "en": "Active VLANs"},
    "topo_sum_findings": {"th": "ข้อสังเกตที่ต้องตรวจสอบ", "en": "Advisory Findings"},
    "topo_sum_findings_tip": {
        "th": "Trunk ที่กฎหาปลายสายไม่ได้ + ไฟล์ที่ระบุยี่ห้อไม่ได้ + ไฟล์ที่ถูกข้าม",
        "en": "Unresolved trunks + files with no detectable vendor + skipped files",
    },
    "topo_drop": {"th": "ลากไฟล์ Config มาวางที่นี่ หรือคลิกเพื่อเลือก", "en": "Drag & drop config files here, or click to choose"},
    "topo_drop_hint": {
        "th": ".txt / .cfg หรือ .zip ที่รวมไฟล์เหล่านี้ — ใช้ Config หลายเครื่องของเครือข่ายเดียวกัน",
        "en": ".txt / .cfg or a .zip of them — several configs of the same network",
    },
    "topo_samples_tip": {
        "th": "เพิ่มไฟล์ตัวอย่าง Cisco และ Huawei (ค่าสมมติในแล็บ) เข้าคิว",
        "en": "Queue the Cisco and Huawei sample configs (fictional lab values)",
    },
    "topo_queue_title": {"th": "ไฟล์ที่รอวิเคราะห์", "en": "Queued files"},
    "topo_queue_note": {
        "th": "ป้ายยี่ห้อเป็นการคาดเดาเบื้องต้นในเบราว์เซอร์ เซิร์ฟเวอร์จะตรวจยี่ห้ออีกครั้งและตัดข้อมูลลับออกก่อนวิเคราะห์",
        "en": "The vendor badge is a quick in-browser preview; the server detects the vendor again and strips credentials before analysis",
    },
    "topo_queue_count": {"th": "{n} ไฟล์ในคิว", "en": "{n} file(s) queued"},
    "topo_remove": {"th": "นำออก", "en": "Remove"},
    "topo_vendor_zip": {"th": "ไฟล์ ZIP", "en": "ZIP archive"},
    "topo_vendor_pending": {"th": "กำลังตรวจ…", "en": "Detecting…"},
    "topo_vendor_unknown_short": {"th": "ไม่ทราบยี่ห้อ", "en": "Unknown vendor"},
    "topo_ignored": {
        "th": "ข้าม {n} ไฟล์ — รับเฉพาะ .txt, .cfg และ .zip",
        "en": "{n} file(s) ignored — only .txt, .cfg and .zip are accepted",
    },
    "topo_empty": {
        "th": "เพิ่ม Config ของเครือข่ายเดียวกันเข้าคิว แล้วกด วิเคราะห์ เพื่อดูผังเครือข่าย บทบาทอุปกรณ์ ลิงก์ และ VLAN",
        "en": "Queue the configs of one network and click Analyze to see the map, device roles, links and VLANs",
    },
    "topo_export_json": {"th": "ส่งออก JSON", "en": "Export JSON"},
    "topo_export_json_tip": {
        "th": "ดาวน์โหลดโทโพโลยีและคำแนะนำทั้ง 3 ระดับเป็น JSON (ไม่มีข้อมูลลับ)",
        "en": "Download the topology graph and 3-level advisory as JSON (credential-free)",
    },
    "topo_export_svg": {"th": "ดาวน์โหลด SVG", "en": "Download SVG"},
    "topo_export_svg_tip": {"th": "ดาวน์โหลดผังเครือข่ายเป็นไฟล์ภาพ SVG", "en": "Download the network map as an SVG image"},
    "topo_links": {"th": "ลิงก์ที่ค้นพบ", "en": "Discovered links"},
    "topo_link_ends": {"th": "ปลายทางทั้งสองฝั่ง", "en": "Endpoints"},
    "topo_link_kind": {"th": "ประเภท", "en": "Type"},
    "topo_link_protocols": {"th": "โปรโตคอล", "en": "Protocols"},
    "topo_vlan_multi": {"th": "หลายอุปกรณ์", "en": "Multi-device"},
    "topo_vlan_single": {"th": "อุปกรณ์เดียว", "en": "Single device"},
    # ---- Final UX polish: cross-module pipeline, command palette, guided empty states, toasts
    "pipeline_hardware": {"th": "ตรวจฮาร์ดแวร์", "en": "Check Hardware"},
    "pipeline_hardware_tip": {"th": "ตรวจความเข้ากันได้ของพอร์ตสำหรับผลการแปลงนี้", "en": "Check port compatibility for this conversion"},
    "pipeline_deploy": {"th": "ติดตั้งคอนฟิก", "en": "Deploy"},
    "pipeline_deploy_tip": {"th": "เปิดหน้าติดตั้งคอนฟิกโดยเลือกผลการแปลงนี้ไว้แล้ว", "en": "Open deployment with this conversion pre-selected"},
    "pipeline_opening": {"th": "กำลังเปิดโมดูลถัดไป…", "en": "Opening the next module…"},
    "cmdk_open": {"th": "ค้นหาคำสั่ง", "en": "Search commands"},
    "cmdk_title": {"th": "แผงคำสั่ง", "en": "Command palette"},
    "cmdk_placeholder": {"th": "พิมพ์เพื่อค้นหาโมดูลหรือคำสั่ง…", "en": "Type to search modules or actions…"},
    "cmdk_empty": {"th": "ไม่พบคำสั่งที่ตรงกัน", "en": "No matching commands"},
    "cmdk_hint": {"th": "↑↓ เลือก · Enter เปิด · Esc ปิด", "en": "↑↓ to navigate · Enter to open · Esc to close"},
    "cmdk_group_modules": {"th": "โมดูล", "en": "Modules"},
    "cmdk_group_actions": {"th": "การตั้งค่า", "en": "Actions"},
    "cmdk_theme": {"th": "สลับธีมสว่าง/มืด", "en": "Toggle light/dark theme"},
    "cmdk_lang_en": {"th": "เปลี่ยนภาษาเป็น English", "en": "Switch language to English"},
    "cmdk_lang_th": {"th": "เปลี่ยนภาษาเป็นภาษาไทย", "en": "Switch language to Thai (ไทย)"},
    "toast_theme_dark": {"th": "เปลี่ยนเป็นธีมมืดแล้ว", "en": "Dark theme on"},
    "toast_theme_light": {"th": "เปลี่ยนเป็นธีมสว่างแล้ว", "en": "Light theme on"},
    "toast_copied": {"th": "คัดลอกไปยังคลิปบอร์ดแล้ว", "en": "Copied to clipboard"},
    "toast_close": {"th": "ปิดการแจ้งเตือน", "en": "Dismiss notification"},
    "guide_title": {"th": "เริ่มต้นใน 3 ขั้นตอน", "en": "Get started in 3 steps"},
    "guide_conv_1": {"th": "วางคอนฟิก อัปโหลดไฟล์ .txt หรือโหลดตัวอย่าง", "en": "Paste a config, upload a .txt file or load a sample"},
    "guide_conv_2": {"th": "เลือกทิศทาง แล้วกด \"ตรวจสอบก่อนแปลง\" เพื่อดูความครอบคลุม", "en": "Pick the direction, then run Pre-scan to see coverage"},
    "guide_conv_3": {"th": "กด \"แปลง\" แล้วตรวจป้ายกำกับทุกบรรทัดก่อนนำไปใช้", "en": "Press Convert and review every line label before use"},
    "guide_hw_1": {"th": "เลือกผลการแปลงจากประวัติ หรือวางคำสั่ง", "en": "Pick a saved conversion or paste commands"},
    "guide_hw_2": {"th": "เลือกอุปกรณ์จากคลัง หรือรุ่นจากแค็ตตาล็อก", "en": "Choose an inventory device or a catalogue model"},
    "guide_hw_3": {"th": "กด \"ตรวจสอบ\" เพื่อดูผลและการใช้พอร์ต", "en": "Press Check to see the verdict and port usage"},
    # ---- v0.6.16 shell polish: version pill, AI status link, sidebar groups + shortcut hint
    "app_version_tip": {"th": "เวอร์ชันของ NetMigrate", "en": "NetMigrate version"},
    "health_open_settings": {"th": "เปิดหน้าการตั้งค่าระบบและสถานะ API", "en": "Open System Settings & API Health"},
    "nav_group_migration": {"th": "การย้ายคอนฟิก", "en": "Migration"},
    "nav_group_operations": {"th": "การปฏิบัติงาน", "en": "Operations"},
    "nav_group_analysis": {"th": "วิเคราะห์และระบบ", "en": "Analysis & System"},
    "sidebar_hint": {"th": "เพื่อแสดง/ซ่อนแถบเมนู", "en": "to toggle the sidebar"},
    # ---- v0.6.16 Settings: coverage search / export, labelled theme control
    "set_cov_search": {"th": "ค้นหากลุ่มกฎ…", "en": "Search rule groups…"},
    "set_cov_search_label": {"th": "ค้นหาในตารางความครอบคลุมของกฎ", "en": "Search the rule coverage matrix"},
    "set_cov_export": {"th": "ส่งออก JSON", "en": "Export JSON"},
    "set_cov_export_tip": {"th": "ดาวน์โหลดตารางความครอบคลุมของกฎเป็นไฟล์ JSON", "en": "Download the rule coverage matrix as JSON"},
    "set_cov_exported": {"th": "ส่งออกตารางความครอบคลุมเป็น JSON แล้ว", "en": "Coverage matrix exported as JSON"},
    "set_cov_none": {"th": "ไม่พบกลุ่มกฎที่ตรงกับคำค้น", "en": "No rule groups match your search"},
    "set_theme_light": {"th": "สว่าง", "en": "Light"},
    "set_theme_dark": {"th": "มืด", "en": "Dark"},
    # ---- v0.6.16 Hardware: catalogue search + selected row
    "hw_cat_search": {"th": "ค้นหารุ่นหรือช่วงพอร์ต…", "en": "Search models or port ranges…"},
    "hw_cat_search_label": {"th": "ค้นหาในแค็ตตาล็อกฮาร์ดแวร์", "en": "Search the hardware catalogue"},
    "hw_cat_none": {"th": "ไม่พบรุ่นที่ตรงกับตัวกรอง", "en": "No models match the current filter"},
    "hw_selected": {"th": "เลือกแล้ว", "en": "Selected"},
    "hw_selected_toast": {"th": "เลือกรุ่น {model} เป็นรุ่นเป้าหมายแล้ว", "en": "{model} selected as the target model"},
    # ---- v0.6.16 Topology: copy AI explanation, advisory filter
    "topo_ai_copy": {"th": "คัดลอก", "en": "Copy"},
    "topo_ai_copy_tip": {"th": "คัดลอกคำอธิบายจาก AI (ต้องตรวจสอบก่อนใช้)", "en": "Copy the AI explanation (review before use)"},
    "topo_ai_copy_empty": {"th": "ยังไม่มีคำอธิบายจาก AI ให้คัดลอก", "en": "No AI explanation to copy yet"},
    "adv_filter": {"th": "กรองคำสั่ง…", "en": "Filter commands…"},
    "adv_filter_label": {"th": "กรองคำสั่งในคอนฟิกทั้งสองยี่ห้อ", "en": "Filter commands in both vendor configs"},
    "adv_filter_count": {"th": "{shown} / {total} บรรทัด", "en": "{shown} / {total} lines"},
    "adv_filter_none": {"th": "ไม่มีคำสั่งที่ตรงกับตัวกรอง", "en": "No commands match the filter"},
}


UI.update(UI_PAGES)


def t(key: str, lang: str) -> str:
    entry = UI.get(key)
    if entry is None:
        if key.startswith("prov_") and key[5:] in Provenance.__members__:
            return provenance_label(Provenance[key[5:]], lang)
        return key
    return entry[normalize_lang(lang)]


def ui_dict(lang: str) -> dict[str, str]:
    """All UI strings for one language (handed to the browser for dynamic rendering)."""
    lang = normalize_lang(lang)
    out = {k: v[lang] for k, v in UI.items()}
    for p in Provenance:
        out[f"prov_{p.name}"] = provenance_label(p, lang)
    return out


# ----------------------------------------------------------------------------- messages (Thai -> English)

_EXACT: dict[str, str] = {
    # reasons
    B.REASON_NO_RULE: "No rule supports this command yet",
    B.REASON_ORPHAN: "Sub-command without a supported parent block",
    B.REASON_BAD_VALUE: "Invalid value in this command",
    B.REASON_UNKNOWN_IF: "Unknown interface name in this command",
    T1I.REASON_UNKNOWN_IF_TYPE: "No rule supports this interface type yet",
    T1I.REASON_NO_IP: "The target has no IP address on the interface by default",
    T1V.REASON_BAD_VLAN: "Invalid VLAN ID (must be 1–4094)",
    T1V.REASON_DOT1Q: "Huawei supports 802.1Q only, so no encapsulation command is needed",
    T2.REASON_SERVER_NOT_IPV4: "Only servers given as an IPv4 address are supported",
    T2.REASON_STELNET: "Cisco IOS has no SSH service switch (never ip ssh server enable) — SSH starts by itself "
                       "once ip domain name and an RSA key (crypto key generate rsa) are configured "
                       "(optionally ip ssh version 2), which must be done on the target device",
    T2.REASON_TELNET_SERVER: "Cisco already serves Telnet on VTY lines; it is controlled by transport input",
    T2.REASON_DHCP_SERVICE: "Cisco runs the DHCP service (service dhcp) by default",
    T2.REASON_HUAWEI_AAA_VIEW: "Huawei aaa only enters the AAA view — do not emit a bare aaa line on Cisco IOS "
                               "(it causes % Incomplete command.); the commands inside are converted/reviewed "
                               "line by line",
    T2.REASON_DHCP_SELECT_RELAY: "Cisco enables DHCP relay on the port by itself when ip helper-address is set",
    T1S.REASON_AAA_TACACS_GROUP: "Huawei VRP uses hwtacacs-server template <name> directly and has no separate "
                                 "server-group command (never acs-group)",
    T1S.REASON_AAA_NEW_MODEL: "Huawei VRP runs AAA by default and has no separate command to enable it "
                              "(there is no aaa-enable)",
    T1S.REASON_SNMP_AGENT: "Cisco starts the SNMP agent automatically once any snmp-server command is set, "
                           "so there is no separate command to enable it",
    T1S.REASON_SNMP_SYS_INFO_VERSION: "Cisco IOS-XE enables each SNMP version from the commands configured: SNMPv3 "
                                      "is enabled and the local engine ID is generated automatically once "
                                      "snmp-server group ... v3 exists (v1/v2c once a community exists), so there is "
                                      "no version-selection command — never use snmp-server engineID local without a "
                                      "hexadecimal engine ID (Cisco reports % Incomplete command)",
    T2.REASON_SNMP_ACL_ADVANCED: "Intentionally not converted: snmp-agent group v3 references an Advanced ACL "
                                 "(3000–3999), but Cisco snmp-server group ... access accepts standard ACLs only — "
                                 "the system does not guess the rule conversion; create a standard ACL and bind it "
                                 "to this group manually on the target device",
    T1V.REASON_BPDUGUARD_INTERFACE: "On Huawei S-series stp bpdu-protection is a system-view command only (it protects "
                                    "every port with stp edged-port enable), so it is never written inside an "
                                    "interface/port-group — if needed, configure stp bpdu-protection in system-view "
                                    "(Cisco spanning-tree portfast bpduguard default is converted to it automatically)",
    T3.REASON_BGP_SYNC: "BGP synchronization is already disabled by default on the target",
    T3.REASON_BGP_AUTO_SUMMARY: "Huawei already disables BGP auto-summary by default",
    T3.REASON_ACL_REMARK: "ACL remarks have no direct equivalent, kept as a comment (no filtering effect)",
    T3.REASON_ACL_STEP: "Rule ids are renumbered automatically and Cisco has no step command",
    T3.REASON_ACL_KIND_CONFLICT: "This ACL name is used for ACLs of different kinds (basic/advanced)",
    # warnings
    R.WARN_STATIC_DEFAULT_PREFERENCE: "Route preference not stated — Cisco default AD=1 but Huawei Preference=60. "
                                      "The system does not guess; verify route selection is unchanged",
    R.WARN_DEFAULT_GATEWAY: "Cisco uses ip default-gateway when IP routing is off; Huawei has no such command, so it "
                            "is written as a static route to 0.0.0.0 0.0.0.0 (default Preference 60). "
                            "Verify it suits the target device's role",
    R.WARN_RIP_NO_VERSION: "version 2 not stated — only RIPv2 is supported and neither vendor defaults to RIPv2. "
                           "The system does not guess; verify the RIP version",
    R.WARN_BGP_PEER_ENABLE: "Cisco activates BGP neighbors automatically, Huawei requires peer <ip> enable under "
                            "ipv4-family unicast. Without it the session comes up but silently exchanges no routes, "
                            "so the system adds it",
    R.WARN_ACL_NUMBER_ASSIGNED: "The ACL number was assigned by ACL type (the source number is not copied) — it may "
                                "collide with an existing ACL on the target; check before use",
    R.WARN_HUAWEI_ACL_NAME: "Huawei ACL names must start with a letter and be at most 32 characters; please check",
    R.WARN_STELNET: "Huawei needs stelnet server enable for SSH — the system does not add it (it is written as a "
                    "comment advisory). You must also create an RSA key (rsa local-key-pair create) and configure "
                    "SSH users on the target device (user accounts are never converted)",
    R.WARN_CISCO_SSH: "Cisco needs ip domain name and an RSA key (crypto key generate rsa) before SSH works. "
                      "The system creates no keys and converts no user accounts; configure them on the target device",
    R.WARN_DHCP_ENABLE: "Huawei needs dhcp enable before dhcp snooping enable — the system does not add it "
                        "(it is written as a comment advisory); check on the target device",
    R.WARN_DHCP_RELAY: "Huawei needs dhcp enable in system-view before DHCP relay works — the system does not "
                       "add it (it is written as a comment advisory); check on the target device",
    R.WARN_INVALID_IPV4: "Removed: an IPv4 address/mask has an octet above 255 (e.g. an AI typo) — the command "
                         "would be rejected on the device; check and fix the value manually before use",
    R.WARN_SNMP_ACL_MISSING: "snmp-agent group v3 references an ACL that is not in the converted file (the source ACL "
                             "was blocked/unconverted, or never declared) — create the Basic ACL with the same number "
                             "(2000–2999) on the target device first, otherwise SNMP access is not restricted as in "
                             "the source; please check",
    R.WARN_SNMP_AGENT: "Cisco starts the SNMP agent with any snmp-server command, but Huawei needs snmp-agent — "
                       "the system does not add it (it is written as a comment advisory) and never converts SNMP "
                       "communities/users",
    R.WARN_OSPF_LOG_DETAIL: "Huawei log-peer-change has no detail level — OSPF neighbour changes are logged at the "
                            "Huawei default, which may be less detailed than Cisco log-adjacency-changes detail; "
                            "please check",
    R.WARN_DHCP_SNOOPING_VLAN_UNDECLARED: "This VLAN is not declared in the source file — on Huawei, vlan <id> creates "
                                          "the VLAN; please check",
    engine.ADVISORY_AI_INTERACTIVE: "Secret stripped: the AI answered with an interactive key-generation command "
                                    "(rsa local-key-pair create) that prompts [Y/N] and a key size and hangs "
                                    "scripts, so it was removed and is never deployed. Create the key on the "
                                    "target device yourself",
    R.WARN_BANNER_MOTD_SHELL: "Cisco banner motd is shown before login, while Huawei header shell information is "
                              "shown after a successful login — they are paired by rule; check the display timing "
                              "suits your purpose",
    R.WARN_BANNER_DELIMITER: "The original banner delimiter cannot be used on the target (it is the comment marker "
                             "or appears in the text), so another character not found in the text was used; "
                             "please check",
    R.WARN_STP_RSTP: "Cisco rapid-pvst runs one RSTP instance per VLAN, but Huawei stp mode rstp runs a single "
                     "spanning tree for all VLANs — the root bridge and blocked ports may change; check the topology",
    R.WARN_STP_EDGE_DEFAULT: "Cisco spanning-tree portfast default applies to access ports only, but Huawei stp "
                             "edged-port default applies to every port including trunks/uplinks — on Huawei set "
                             "stp edged-port disable on uplink/trunk ports (the system does not add it), "
                             "especially with stp bpdu-protection; please check",
    R.WARN_HUAWEI_VTY_RANGE:"Many Huawei models support VTY 0–4 (some up to 0–14); check the VTY range on the target",
    R.WARN_TWO_TUPLE_PORTS: "2-tuple interface numbering (e.g., 0/1) was preserved from the source — if the target "
                            "Huawei device uses 3-tuple port numbering (e.g., S5700, S6700, AR series), adjust to "
                            "0/0/1 before applying.",
    R.WARN_CISCO_NO_SSH_SERVER_ENABLE: "Removed: Cisco IOS/IOS-XE has no ip ssh server enable command — SSH starts "
                                       "by itself once ip domain name and an RSA key (crypto key generate rsa) "
                                       "exist (optionally ip ssh version 2); configure it on the target device",
    R.WARN_HUAWEI_VRRP_PREEMPT_DELAY: "Huawei VRP: vrrp vrid <g> preempt-mode needs timer delay <seconds> or disable, "
                                      "otherwise VRP reports Error: Incomplete command — timer delay 0 was added "
                                      "(VRP default: preempt immediately); please check",
    R.WARN_SNMP_ACL_ADVANCED_REMAPPED: "snmp-agent group referenced an Advanced ACL (3000–3999), which Huawei VRP "
                                       "rejects — it was changed to the matching Basic ACL (e.g., 3000 → 2000) "
                                       "defined in the file; check that the Basic ACL rules match the intent",
    R.WARN_SNMP_ACL_ADVANCED: "Removed: snmp-agent group referenced an Advanced ACL (3000–3999), which Huawei VRP "
                              "rejects, and no matching Basic ACL (2000–2999) is in the file — create a Basic ACL "
                              "and configure the snmp-agent group manually",
    R.WARN_CISCO_SNOOPING_TRUST_RELOCATED: "Cisco: ip dhcp snooping trust / ip arp inspection trust are "
                                           "interface-level commands only (not global) — moved to the uplink "
                                           "interface (Port-channel / trunk); check that it is the right uplink",
    R.WARN_CISCO_SNOOPING_TRUST_GLOBAL: "Removed: ip dhcp snooping trust / ip arp inspection trust are "
                                        "interface-level commands only (global config gives % Invalid input "
                                        "detected) — configure them on the uplink interface manually",
    R.WARN_CISCO_PORT_CHANNEL_NO_SHUT: "Cisco: no shutdown was added to interface Port-channel so it is not left "
                                       "administratively down (the source did not say shutdown); please check",
    R.WARN_CISCO_SNMP_ENGINE_ID: "Removed: snmp-server engineID local needs a hexadecimal engine ID, otherwise Cisco "
                                 "reports % Incomplete command — Cisco IOS-XE generates the local engine ID by "
                                 "itself once snmp-server group ... v3 is configured, so this command is not needed",
    R.WARN_CISCO_AAA_LIST_MISSING:"Removed: login authentication refers to an AAA method list that is not in the "
                                   "converted file (aaa new-model and aaa authentication login <list> ... are "
                                   "required) — Cisco reports % AAA: Warning: authentication list is not defined "
                                   "and admins may be locked out; use login local (when local users exist) or "
                                   "review the AAA configuration manually",
    R.WARN_CISCO_TRUNK_ENCAP: "Cisco: older Layer 3 Catalyst switches (with ISL support) need switchport trunk "
                              "encapsulation dot1q before switchport mode trunk, while Catalyst 9000 (IOS-XE) "
                              "supports dot1q only and rejects that command — the system does not add it; check "
                              "the target model",
    R.WARN_CISCO_DTP_DEFAULT: "Cisco: a shutdown port without an explicit switchport mode defaults to dynamic auto "
                              "(DTP) — for safety, consider setting switchport mode access and switchport "
                              "nonegotiate yourself (the system does not add them)",
    R.WARN_CISCO_PORT_NUMBERING: "3-tuple interface numbering (e.g., 0/0/1) was preserved from the source — verify "
                                 "the slot/subslot/port format against the target Cisco hardware model (e.g., 0/1, "
                                 "1/0/1 or 0/0/1) before applying.",
    # enterprise switching / FHRP (EtherChannel, STP root, storm-control, voice VLAN, HSRP->VRRP)
    T1I.REASON_CHANNEL_PROTOCOL: "Huawei mode lacp-static in interface Eth-Trunk already selects LACP",
    T1I.REASON_CHANNEL_MODE_CONFLICT: "Members of the same Port-channel use different modes (active and on) — a "
                                      "Huawei Eth-Trunk has a single mode; check the source",
    T1I.REASON_CHANNEL_ON_VIRTUAL: "channel-group / eth-trunk can only be used on physical ports",
    T1I.REASON_LACP_NOT_TRUNK: "mode lacp-static is only valid inside interface Eth-Trunk",
    T1I.REASON_VRRP_PREEMPT: "Huawei VRRP already preempts by default",
    T1I.REASON_TRACK_UNUSED: "Intentionally not converted: no converted standby / vrrp command uses this track object — "
                             "Huawei has no separate track command (never a system-view bfd track), so it only "
                             "exists inside vrrp vrid ... track interface",
    T1I.REASON_TRACK_UNKNOWN: "Intentionally not converted: no interface line-protocol track object matches this "
                              "reference — the system does not guess what to track",
    T1V.REASON_STORM_FRACTION: "Intentionally not converted: Huawei accepts only whole storm-control percentages; "
                               "the system does not round. Use a whole number (1–100) and convert again",
    T2.REASON_STP_ROOT_CONFLICT: "Intentionally not converted: Huawei stp mode rstp has a single spanning tree for all "
                                 "VLANs, so it cannot be root primary and secondary at once — pick one role (or use "
                                 "MSTP: stp instance <id> root primary) and configure it manually",
    T2.REASON_DAI_PER_VIEW: "Intentionally not converted: Cisco Dynamic ARP Inspection (ip arp inspection vlan ...) "
                            "is enabled globally per VLAN list, but Huawei VRP S-Series requires arp anti-attack "
                            "check user-bind enable per interface or per VLAN view (there is no system-view "
                            "equivalent) and a DHCP snooping binding table — the system does not guess where to "
                            "enable it; configure it manually on the target device",
    T2.REASON_STP_ROOT_NO_VLANS: "Intentionally not converted: Cisco needs a VLAN list in spanning-tree vlan <list> "
                                 "root, but Huawei stp root has none and the source declares no VLANs — the "
                                 "system does not guess the VLANs; configure it manually",
    R.WARN_STP_ROOT_PVST_VLANS: "Huawei stp root applies to the single spanning tree of every VLAN, but Cisco PVST+ "
                                "needs a VLAN list — the system used every VLAN declared in the source; add VLAN 1 or "
                                "VLANs created later to spanning-tree vlan <list> root yourself",
    R.WARN_CISCO_ACCESS_MODE_ADDED: "Cisco rejects switchport port-security / switchport voice vlan on a dynamic (DTP) "
                                    "port (% ... is a dynamic port), so the system wrote switchport mode access "
                                    "(Huawei has no DTP); please check",
    R.WARN_PORT_CHANNEL_MEMBER_L2: "The switchport trunk settings of interface Port-channel were copied to this member "
                                   "port — Cisco suspends LACP members whose Layer 2 settings differ from the "
                                   "Port-channel",
    T1V.REASON_VOICE_HYBRID_ABSORBED: "Cisco carries the voice VLAN (tagged) and the data VLAN (untagged) on an access "
                                      "port natively with switchport voice vlan and switchport access vlan — no "
                                      "trunk / allowed VLAN command is needed",
    R.WARN_STP_ROOT_SINGLE_INSTANCE: "Huawei stp mode rstp runs a single spanning-tree instance for all VLANs, so there "
                                     "is no vlan parameter — stp root applies to every VLAN, not only the VLANs in the "
                                     "source (with MSTP use stp instance <id> root primary instead); check the topology",
    R.WARN_ETH_TRUNK_MEMBER: "Huawei: a member port must have default settings before joining an Eth-Trunk, and L2/L3 "
                             "settings (port link-type, VLANs, IP) belong on interface Eth-Trunk, not on the member — "
                             "check the other commands on this port",
    R.WARN_VOICE_VLAN_HYBRID: "Huawei: a port carrying both an access VLAN and a voice VLAN must become port link-type "
                              "hybrid with port hybrid tagged vlan <voice_vid> and port hybrid untagged vlan "
                              "<access_vid> — the system converts it to hybrid only when the source port also has "
                              "switchport access vlan; check it on the target",
    R.WARN_VOICE_VLAN_HYBRID_PORT: "Huawei: port link-type access rejects voice-vlan — the system converted this access + "
                                   "voice VLAN port to port link-type hybrid (pvid and untagged = access VLAN, tagged = "
                                   "voice VLAN); check before use",
    R.WARN_HSRP_TO_VRRP: "HSRP is Cisco-proprietary — Huawei uses VRRP instead, so every device in the group must run "
                         "VRRP, and VRRP preempts by default (HSRP does not); please check",
    R.WARN_VRRP_NO_VIRTUAL_IP: "No convertible virtual IP for this group — Huawei needs vrrp vrid <id> virtual-ip <ip> "
                               "before any other vrrp command of the group; please check",
    R.WARN_TRACK_OBJECT_ASSIGNED: "Cisco needs a track object — the system assigned this track number (Huawei has "
                                  "none); it may collide with an existing track on the target, check before use",
    R.WARN_CISCO_VRRP: "Some IOS-XE models use VRRPv3 (fhrp version vrrp v3 and vrrp <id> address-family ipv4) "
                       "instead of this form; check against the target model",
    # notices
    engine.NOTICE_AI_UNAVAILABLE: "The AI service is unavailable, so the file was converted in rule-only mode. "
                                  "Unconverted lines keep the \"Unconverted\" label and can be sent to AI later",
    engine.NOTICE_AI_FAILED: "The AI call failed or returned an unusable answer, so rule-only output is shown. "
                             "Unconverted lines keep the \"Unconverted\" label",
    engine.NOTICE_AI_REVIEW: "Some lines were translated by AI and are labelled \"AI-generated (Review Required)\". "
                             "Verify them against vendor documentation before use (AI self-reported confidence is never used)",
    engine.NOTICE_HYBRID_NOTHING_TO_SEND: "The rules converted every line that may be sent to AI, so AI was not called",
    engine.NOTICE_NO_SELECTION: "None of the selected lines is labelled \"Unconverted\", so nothing was sent to AI",
}
_EXACT.update(MESSAGES_EN)

# Feature names / explanations used inside reason_out_of_scope / reason_not_supported / reason_intentional.
_PHRASES: dict[str, str] = {
    "Interface ประเภท Tunnel": "Tunnel interfaces",
    "Interface ประเภท ATM": "ATM interfaces",
    "OSPF หลาย Process (Multi-Process)": "multi-process OSPF",
    "ตัวเลือก no-summary": "the no-summary option",
    "การยืนยันตัวตน OSPF (Authentication)": "OSPF authentication",
    "คำสั่งปรับจังหวะเวลา OSPF (Timers)": "OSPF timers",
    "รายการ VLAN แบบ all/none/add/remove/except": "VLAN lists using all/none/add/remove/except",
    "ชื่อเส้นทาง (name) จะหายไปโดยไม่มีอะไรเตือน": "the route name would be silently lost",
    "คำอธิบายเส้นทาง (description) จะหายไปโดยไม่มีอะไรเตือน": "the route description would be silently lost",
    "คำสั่ง vlan หลายหมายเลขที่ตามด้วย name จะตั้งชื่อเดียวกันให้ทุก VLAN ซึ่งแปลงตรง ๆ ไม่ได้โดยไม่เปลี่ยนความหมาย":
        "a multi-VLAN command followed by name gives every VLAN the same name, which cannot be converted "
        "without changing its meaning",
    'ระบบเก็บรายการ VLAN เป็นหมายเลขที่ระบุชัดทีละตัว จึงไม่มีที่ให้เก็บคำว่า "ทั้งหมด"':
        'VLAN lists are stored as explicit IDs, so there is no way to represent "all"',
    "Cisco ไม่มีพอร์ตแบบ hybrid ที่ความหมายตรงกัน": "Cisco has no hybrid port type with the same meaning",
    "ต้นทางไม่ได้ระบุค่าตัววัด (metric) — ค่าเริ่มต้นตอนดึงเส้นทางจากโปรโตคอลอื่นของสองยี่ห้อไม่เท่ากัน "
    "ระบบไม่เดาค่าให้ กรุณาระบุ metric ในคำสั่งต้นทางแล้วแปลงใหม่":
        "no metric stated — the vendors' default redistribution metrics differ. The system does not guess; "
        "add a metric to the source command and convert again",
    "การดึงเส้นทางจากโปรโตคอลนี้ (รองรับเฉพาะ static, connected/direct, OSPF, RIP)":
        "redistributing from this protocol (only static, connected/direct, OSPF, RIP are supported)",
    "RIP มากกว่าหนึ่ง Process (Multi-Process)": "more than one RIP process",
    "การยืนยันตัวตนด้วยรหัสผ่านของ line — ระบบไม่แปลงรหัสผ่าน กรุณาตั้งค่าการยืนยันตัวตนเองบนอุปกรณ์ปลายทาง":
        "password authentication on lines — passwords are never converted; configure authentication on the target",
    "VTY ที่ไม่มีการยืนยันตัวตนไม่ปลอดภัย กรุณาตั้งค่าเองบนอุปกรณ์ปลายทาง":
        "VTY without authentication is insecure; configure it on the target device",
    "การยืนยันตัวตน RIP (Authentication)": "RIP authentication",
    "คำสั่งปรับจังหวะเวลา RIP (Timers)": "RIP timers",
    "การนำ ACL ไปใช้กับ Policy อื่น (ACL บน VTY)": "ACL used by other policies (ACL on VTY)",
    "RIPv1 (ระบบรองรับเฉพาะ RIPv2)": "RIPv1 (only RIPv2 is supported)",
    "EtherChannel แบบ PAgP หรือ LACP passive (รองรับเฉพาะ mode active และ mode on)":
        "PAgP or LACP passive EtherChannel (only mode active and mode on are supported)",
    "การกรองเส้นทาง BGP (Route Filtering)": "BGP route filtering",
    "Address Family อื่นนอกจาก IPv4 Unicast": "address families other than IPv4 unicast",
    "BGP มากกว่าหนึ่ง AS (ระบบรองรับ AS เดียว)": "BGP with more than one AS (single AS only)",
    "ACL ชั้นที่ 2 หรือ ACL ที่ไม่ใช่ IPv4 (Layer 2 / non-IPv4 ACL)": "Layer 2 / non-IPv4 ACLs",
    "match-order auto (ลำดับการตรวจกฎอัตโนมัติ)": "match-order auto",
    "ช่วงหมายเลข ACL นี้ของ Huawei ไม่มีช่วงหมายเลขที่ตรงกันฝั่ง Cisco "
    "(Huawei 2800–2999, 3800–3999 และ 2099 อยู่นอกช่วงของ Cisco ซึ่งแคบกว่า) — เป็นข้อกำหนดของผู้ผลิต":
        "this Huawei ACL number range has no Cisco equivalent (Huawei 2800–2999, 3800–3999 and 2099 fall outside "
        "Cisco's narrower ranges) — a vendor constraint",
    "ACL นี้มีบางกฎที่แปลงไม่ได้ จึงไม่แปลงทั้งชุด เพราะการตัดกฎบางข้อออกจะทำให้ผลการกรองเปลี่ยนโดยไม่มีอะไรเตือน":
        "some rules of this ACL cannot be converted, so the whole ACL is left unconverted — dropping entries "
        "would silently change what it filters",
    "ACL ที่ผูกไว้ไม่ได้ถูกแปลง จึงไม่แปลงคำสั่งผูกนี้ เพื่อไม่ให้ผูกกับ ACL ที่ไม่มีอยู่หรือไม่ครบ":
        "the bound ACL was not converted, so this binding is not converted either (it would reference a "
        "missing or incomplete ACL)",
}

_PHRASES.update({
    engine.AI_FAILURE_LABELS["auth"]: "invalid API key or no permission (auth error)",
    engine.AI_FAILURE_LABELS["model"]: "model name not found or not supported (invalid model name)",
    engine.AI_FAILURE_LABELS["rate_limit"]: "quota exceeded or too many requests (rate limit)",
    engine.AI_FAILURE_LABELS["timeout"]: "no answer within the time limit (timeout)",
    engine.AI_FAILURE_LABELS["network"]: "cannot connect to the AI service (network error)",
    engine.AI_FAILURE_LABELS["server"]: "the AI provider had an internal error (server error)",
    engine.AI_FAILURE_LABELS["bad_request"]: "the provider rejected the request (bad request)",
    engine.AI_FAILURE_LABELS["bad_answer"]: "the AI answer was not in a usable format (unusable answer)",
})

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile("^" + re.escape(engine.NOTICE_AI_FAILED_REASON_PREFIX.strip()) + r" (?P<x>.+?) — (?P<y>.*)$", re.S),
     "AI failure reason: {x} — {y}"),
    (re.compile(r"^อยู่นอกขอบเขตของระบบ \((?P<x>.+)\) — ต้องตรวจสอบและตั้งค่าเอง$"),
     "Out of scope ({x}) — review and configure manually"),
    (re.compile(r"^ยังไม่รองรับ: (?P<x>.+) — ต้องตรวจสอบและตั้งค่าเอง$"),
     "Not supported: {x} — review and configure manually"),
    (re.compile(r"^ระบบตั้งใจไม่แปลงคำสั่งนี้: (?P<x>.+)$", re.S), "Intentionally not converted: {x}"),
    (re.compile(r"^VLAN (?P<x>\d+): ชื่อมีช่องว่าง ซึ่ง Cisco อาจไม่รับ กรุณาตรวจสอบ$"),
     "VLAN {x}: the name contains spaces, which Cisco may reject; please check"),
    (re.compile(r"^Cisco มี RIP ได้ Process เดียวและไม่มีหมายเลข — หมายเลข Process (?P<x>\d+) ของ Huawei จะไม่ถูกใช้$"),
     "Cisco has a single, unnumbered RIP process — Huawei process number {x} is not used"),
    (re.compile(r"^(?P<x>\S+): หมายเลขสล็อต (?P<y>\S+) ไม่ใช่ 0 — ระบบไม่แปลงหมายเลขพอร์ต กรุณาตรวจสอบว่าพอร์ตนี้มีอยู่จริงบนอุปกรณ์ปลายทาง$"),
     "{x}: slot number {y} is not 0 — port numbers are never translated; verify this port exists on the target"),
    (re.compile(r"^(?P<x>\S+): ต้นทางไม่ได้ระบุโปรโตคอลของพอร์ต Serial — .*$"),
     "{x}: serial link protocol not stated — Cisco defaults to HDLC, Huawei to PPP. The system does not guess; "
     "cross-vendor links must use PPP on both ends"),
    (re.compile(r"^(?P<x>\S+): HDLC ของ Cisco กับ HDLC ของ Huawei ทำงานร่วมกันไม่ได้ .*$"),
     "{x}: Cisco HDLC and Huawei HDLC are not interoperable — cross-vendor links must use PPP on both ends"),
    (re.compile(r"^(?P<x>\S+): พอร์ต trunk ไม่ได้ระบุรายการ VLAN — .*$"),
     "{x}: trunk port lists no VLANs — Cisco allows all VLANs but Huawei only VLAN 1. "
     "The system does not guess; list the VLANs explicitly"),
    (re.compile(r"^Cisco ปฏิเสธแพ็กเก็ตที่ไม่ตรงกฎใดเลย \(implicit deny\) .*$"),
     "Cisco denies packets matching no rule (implicit deny) but a Huawei traffic-filter forwards them — "
     "add a final deny rule to keep the original behaviour"),
    (re.compile(r"^traffic-filter ของ Huawei ปล่อยแพ็กเก็ตที่ไม่ตรงกฎใดเลยผ่าน .*$"),
     "A Huawei traffic-filter forwards packets matching no rule but Cisco denies them (implicit deny) — "
     "add a final permit to keep the original behaviour"),
    (re.compile(r"^ไม่รู้จักชื่อพอร์ต (?P<x>\S+) — กรุณาใช้หมายเลขพอร์ต$"),
     "Unknown port name {x} — please use the port number"),
]


def _one(part: str) -> str:
    part = part.strip()
    if part in _EXACT:
        return _EXACT[part]
    for pattern, template in _PATTERNS:
        m = pattern.match(part)
        if m:
            return template.format(**{k: _PHRASES.get(v, v) for k, v in m.groupdict().items()})
    return _PHRASES.get(part, part)


def translate_message(message: Optional[str], lang: str) -> str:
    """English for a Thai engine message when lang == 'en'; unknown text is returned as-is."""
    if not message:
        return message or ""
    if normalize_lang(lang) == "th":
        return message
    return " | ".join(_one(p) for p in message.split(" | "))
