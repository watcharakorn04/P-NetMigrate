# Frontend: สถาปัตยกรรมและคู่มือแก้ไขหน้าเว็บ (`v0.6.19`)

โฟลเดอร์นี้มีเฉพาะไฟล์หน้าเว็บ (เทมเพลต HTML, JavaScript และไฟล์ตัวอย่าง) **ไม่มีโค้ด Python**
Backend (`backend/`) render เทมเพลตด้วย Jinja2 และให้บริการไฟล์ใน `static/` ที่ URL `/static/...`
จึงรันด้วยเซิร์ฟเวอร์ตัวเดียว:

```powershell
.venv\Scripts\python -m uvicorn backend.main:app --reload
```

แก้ไฟล์ `.html` แล้วรีเฟรชเบราว์เซอร์ได้ทันที ไม่ต้องรีสตาร์ตเซิร์ฟเวอร์

---

## 1. สถาปัตยกรรมฝั่ง Frontend

| ส่วน | เทคโนโลยี | รายละเอียด |
|---|---|---|
| เทมเพลต | **Jinja2** | `templates/base.html` เป็นโครงหน้าหลัก ทุกหน้าสืบทอดและเติม block `title` / `content` / `scripts` ชิ้นส่วนที่ใช้ร่วมกันอยู่ใน `templates/partials/` |
| สไตล์ | **Tailwind CSS 3.4.16** (CDN) | โหลดและตั้งค่าใน `partials/styles.html` (`darkMode: "class"`) รวม class กลาง `nm-*` เช่น `nm-card`, `nm-btn`, `nm-input` |
| JavaScript | **Vanilla JS แยกตามหน้า** (ไม่มี framework / bundler) | `static/js/app.js` ใช้ร่วมทุกหน้า แต่ละหน้ามีสคริปต์ของตัวเอง เช่น `convert.js`, `batch.js`, `deploy.js` |
| ฟอนต์ | **Inter** + **IBM Plex Sans Thai** + **JetBrains Mono** (Google Fonts) | Inter สำหรับข้อความภาษาอังกฤษ, IBM Plex Sans Thai สำหรับภาษาไทย, JetBrains Mono สำหรับคำสั่ง config และตัวเลขเวอร์ชัน |
| ข้อความ UI | `backend/i18n.py`, `backend/i18n_pages.py` | ทุก key ต้องมีทั้งภาษาไทยและอังกฤษ เทมเพลตเรียกด้วย `{{ t('key') }}` และ JS อ่านจาก `window.NM_I18N` |

### จะแก้อะไร ต้องไปที่ไฟล์ไหน

| ต้องการแก้ | ไฟล์ |
|---|---|
| สี ปุ่ม การ์ด ตาราง class กลาง ฟอนต์ Tailwind config และแอนิเมชัน | `templates/partials/styles.html` |
| แถบด้านบน (ปุ่มเปิด/ย่อ Sidebar, โลโก้, ป้ายเวอร์ชัน, ป้าย `AI ready`, ปุ่ม `EN \| TH`, ปุ่มสลับธีม) | `templates/partials/header.html` |
| เมนูด้านซ้าย 8 โมดูล (หน้าตา) | `templates/partials/sidenav.html` |
| ส่วนท้ายหน้า | `templates/partials/footer.html` |
| การโหลดธีมและสถานะ Sidebar ก่อนหน้าแสดงผล | `templates/partials/theme_init.html` |
| พื้นที่ข้อความแจ้งเตือน (toast) มุมขวาล่าง | `templates/partials/toasts.html` |
| แท็บสลับ Single / Batch | `templates/partials/convert_tabs.html` |
| ขั้นตอนแนะนำ 3 ขั้นเมื่อยังไม่มีข้อมูล (macro `guided_steps`) | `templates/partials/guided_empty.html` |
| โครงหน้าหลักที่ทุกหน้าใช้ร่วมกัน | `templates/base.html` |
| เนื้อหาของแต่ละหน้า | `templates/<หน้า>.html` (เช่น `convert_single.html` = หน้าแปลงไฟล์เดี่ยว) |
| การทำงานของปุ่ม/ฟอร์มในแต่ละหน้า | `static/js/<หน้า>.js` |
| ไฟล์ตัวอย่างที่ปุ่ม "ตัวอย่าง" โหลด | `static/samples/` (ชุด Batch อยู่ใน `static/samples/batch/`) |

### สิ่งที่อยู่ฝั่ง Backend

- **รายการเมนู (ชื่อ ลิงก์ ไอคอน กลุ่ม):** `NAV_MODULES` ใน `backend/web.py`
  (กลุ่ม: การย้ายระบบ 1–2, การปฏิบัติงาน 3–5, การวิเคราะห์และระบบ 6–8)
- **ข้อมูลที่ส่งให้เทมเพลต:** `render_page()` ใน `backend/web.py` และ route ของแต่ละหน้าใน `backend/routes/`
- **เลขเวอร์ชันของไฟล์ static:** `ASSET_VERSION` ใน `backend/web.py` (ดูหัวข้อ 3)

---

## 2. ระบบ UI/UX Design System

### 2.1 Sidebar แบบพับเก็บได้

- **ตั้งแต่ `lg` (1024px) ขึ้นไป:** Sidebar ติดด้านซ้าย กว้าง `w-64` (และ `xl:w-72` บนจอใหญ่)
  กดปุ่ม `#nav-open` บนแถบด้านบนเพื่อย่อเหลือ **แถบไอคอน `w-16`** ซึ่งแสดงเฉพาะไอคอนและใช้ `title` ของลิงก์เป็น tooltip
  สถานะถูกบันทึกใน `localStorage["nm_sidebar_collapsed"]` และคืนค่าก่อนแสดงผลครั้งแรกเป็น `<html class="nm-sidebar-collapsed">`
  (ใน `theme_init.html`) จึงไม่กะพริบ
- **ต่ำกว่า `lg`:** Sidebar เป็น **Slide-over Drawer** กว้างเต็ม (`w-72`, ไม่เกิน `85vw`) พร้อมพื้นหลังมืด `#nav-backdrop`
  ปิดได้ด้วยการกดพื้นหลัง กด `Esc` หรือเลือกลิงก์
- **ปุ่ม `#nav-open` เป็นตัวควบคุมเดียว** ตั้งแต่ `v0.6.18` ไม่มีปุ่มค้นหาคำสั่ง ไม่มีคีย์ลัด `Ctrl+K` / `Ctrl+B`
  และไม่มีข้อความแนะนำคีย์ลัดท้าย Sidebar เพื่อไม่ให้ชนกับคีย์ลัดมาตรฐานของเบราว์เซอร์
- ลิงก์ใน Sidebar มีเพียง **เลขโมดูล + ไอคอน + ชื่อ** ห้ามเพิ่ม badge ตัวนับ หรือ element อื่น และ JS ห้ามแก้ไขลิงก์เหล่านี้
- เรียกใช้จากสคริปต์ได้ผ่าน `window.NMSidebar` (`toggle`, `setOpen`, `setCollapsed`, `isOpen`, `isCollapsed`)

### 2.2 ระบบแอนิเมชัน

- ใช้เส้นโค้งเดียวทั้งระบบ: `--nm-ease: cubic-bezier(0.22, 1, 0.36, 1)` (ประกาศใน `partials/styles.html`)
  พร้อมระยะเวลา `--nm-dur-fast` (200ms), `--nm-dur-label` (250ms), `--nm-dur-backdrop` (250ms), `--nm-dur-toast-in` (280ms),
  `--nm-dur-toast-out` (240ms), `--nm-dur-shell` (340ms), `--nm-dur-page` (380ms), `--nm-dur-stagger` (420ms)
- Sidebar ใช้ `transition-all duration-[340ms] ease-[cubic-bezier(0.22,1,0.36,1)]` และเลข/ชื่อเมนู/หัวข้อกลุ่มค่อย ๆ จาง
  และเลื่อนออกใน 250ms (mini rail ไม่ใช้ `display: none` อีกต่อไป), พื้นหลัง Drawer จาง opacity และ blur เข้าใน 250ms
- `#main-content` มี `nm-page-enter` (380ms, `translateY(14px) scale(0.992)`) และ `nm-stagger` ที่ทำให้ `> div` / `> section` /
  `> form` ชั้นบนสุดไล่ปรากฏทีละชิ้น (420ms); `app.js` ลบ `nm-stagger` หลังโหลดเสร็จ (900ms) เพื่อให้แผงที่แสดงภายหลังไม่เล่นซ้ำ
- toast เลื่อนเข้าจาก `translateY(16px) scale(0.95)` ใน 280ms และได้ class `.nm-toast-leaving` (240ms) ก่อนถูกลบ
- ปุ่ม `.nm-btn*` และลิงก์ Sidebar มี `active:scale-[0.98]`, ลิงก์ Sidebar ขยับ `hover:translate-x-0.5`, การ์ด KPI
  (`.nm-kpi` และ `dl[id$="-summary"] > div`) ยกตัว `hover:-translate-y-0.5 hover:shadow-md`
- สถานะเปิด/ปิดยังใช้ class `hidden` เหมือนเดิม
- **รองรับ `prefers-reduced-motion: reduce`:** ปิด keyframe ทั้งหมด transition เหลือ 0.01ms และลบ toast ทันที
  (spinner ยังหมุนเพื่อบอกว่ากำลังโหลด)

### 2.3 ฟังก์ชันกลางใน `app.js`

| ฟังก์ชัน | หน้าที่ |
|---|---|
| `window.showToast(message, kind, timeout)` | แสดงข้อความแจ้งเตือนมุมขวาล่างใน `#nm-toasts` (`kind`: `success` / `info` / `error`) เก็บได้สูงสุด 4 รายการ ใส่ข้อความด้วย `textContent` เสมอ (ป้องกัน XSS) |
| `NM.copy(text, btn)` | คัดลอกข้อความไปยัง clipboard แสดง toast "คัดลอกไปยังคลิปบอร์ดแล้ว" และเปลี่ยนข้อความปุ่มชั่วคราว (มี fallback เมื่อไม่ใช่ secure context) |
| `NM.api(url, opts)` | เรียก API แบบ `fetch` (`opts.json` แปลงเป็น JSON ให้) และโยน error พร้อมข้อความจาก server |
| `NM.download(name, text, type)` | ดาวน์โหลดข้อความหรือ Blob เป็นไฟล์ |
| `NM.el(tag, cls, text)` | สร้าง element พร้อม class และข้อความ (`textContent`) |

นอกจากนี้ `app.js` ยังดูแลปุ่มสลับธีม ลิงก์เปลี่ยนภาษา (ส่ง event `nm:before-lang-switch` เพื่อให้หน้าแปลงบันทึกข้อความที่พิมพ์ไว้)
และป้าย `AI ready` (`#health-badge`) ที่ตรวจ `/api/health` ทุก 30 วินาที

### 2.4 ธีม Light / Dark และ 2 ภาษา

- ทุกหน้าต้องใช้งานได้ทั้งธีม Light และ Dark (ใช้ class `dark:` ของ Tailwind) ธีมถูกบันทึกใน `localStorage["netmigrate-theme"]`
- ทุกข้อความบนหน้าเว็บต้องมีทั้งภาษาไทยและอังกฤษใน `backend/i18n.py` / `backend/i18n_pages.py` ห้ามเขียนข้อความตายตัวในเทมเพลตหรือ JS

---

## 3. `ASSET_VERSION` สำหรับล้างแคช

ไฟล์ static ทุกไฟล์ถูกอ้างอิงพร้อม `?v={{ asset_v }}` (เช่น `/static/js/app.js?v=0.6.19`) และเลขเดียวกันแสดงในป้าย `#app-version`
บนแถบด้านบน **ทุกครั้งที่แก้ UI หรือ JS ให้เพิ่มเลข `ASSET_VERSION` ใน `backend/web.py`** เพื่อให้เบราว์เซอร์โหลดไฟล์ใหม่แทนไฟล์ใน cache
และอัปเดตการตรวจเลขเวอร์ชันใน `tests/` ให้ตรงกัน (ปัจจุบัน `0.6.19`)

---

## 4. กฎการรักษา DOM `id` และ `data-*` attributes

ชุดทดสอบ Node.js (`tests/js/*_harness.js`) รันสคริปต์หน้าเว็บจริงกับ DOM จำลอง และชุดทดสอบ `pytest` ตรวจ HTML ที่ render แล้ว
ทั้งสองชุดอ้างอิง `id` และ `data-*` ตามชื่อ ดังนั้น:

- **ห้ามลบหรือเปลี่ยนชื่อ `id` / `data-*` ที่ JavaScript ใช้งาน** เช่น
  - `header.html`: `nav-open` (`data-sidebar-toggle`, `data-label-*`), `app-version`, `health-badge`, `health-pulse`,
    `health-dot`, `health-text`, `theme-toggle`, `data-lang-link`
  - `sidenav.html`: `nav-backdrop`, `sidenav`, `data-nav`, `data-nav-group`
  - `base.html` / `toasts.html`: `main-content`, `nm-toasts`
  - แต่ละหน้า: id ที่ `static/js/<หน้า>.js` ใช้ (เช่น `hw-form` กับ `data-preselect`, `hw-conversion` ในหน้า Hardware)
- ถ้าจำเป็นต้องเปลี่ยนโครงสร้าง ให้คง `id` / `data-*` เดิมไว้ และแก้ harness กับ test ที่เกี่ยวข้องพร้อมกัน
- Harness ที่มี: `convert`, `align`, `batch`, `inventory`, `deploy`, `history`, `settings`, `hardware`, `topology`, `shell`
  (การทดสอบเหล่านี้ถูกข้ามอัตโนมัติถ้าไม่ได้ติดตั้ง Node.js)

---

## 5. ข้อควรระวังอื่น ๆ

- วาง `{% include "partials/....html" %}` ใน `base.html` ไว้ที่**คอลัมน์แรกเสมอ** เพราะไฟล์ partial มีการย่อหน้าของตัวเองอยู่แล้ว
  ถ้าย่อหน้าบรรทัด include ด้วย HTML ที่ได้จะมีช่องว่างซ้อน
- ข้อความจาก server ต้องใส่ด้วย `textContent` เสมอ ห้ามใช้ `innerHTML` กับข้อมูลที่มาจากผู้ใช้หรือ server
- รัน `.venv\Scripts\python -m pytest -q` หลังแก้ทุกครั้ง (ปัจจุบันผ่านทั้งหมด **2063 รายการ**)
  มี test ตรวจหน้าเว็บและ partial ใน `tests/test_web_ui.py`, `tests/test_frontend_layout.py`, `tests/test_*_ui.py`,
  `tests/test_responsive_shell.py`, `tests/test_saas_shell_polish.py` และ `tests/test_ui_motion.py`
