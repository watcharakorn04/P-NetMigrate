# Frontend: คู่มือแก้ไขหน้าเว็บ

โฟลเดอร์นี้มีเฉพาะไฟล์หน้าเว็บ (HTML, JavaScript และไฟล์ตัวอย่าง) ไม่มีโค้ด Python
Backend (`backend/`) จะ render เทมเพลตด้วย Jinja2 และให้บริการไฟล์ใน `static/` ที่ URL `/static/...`
จึงยังรันด้วยเซิร์ฟเวอร์ตัวเดียวเหมือนเดิม:

```powershell
.venv\Scripts\python -m uvicorn backend.main:app --reload
```

แก้ไฟล์ `.html` แล้วกดรีเฟรชเบราว์เซอร์ได้ทันที ไม่ต้องรีสตาร์ตเซิร์ฟเวอร์

## จะแก้อะไร ต้องไปที่ไฟล์ไหน

| ต้องการแก้ | ไฟล์ |
|---|---|
| สี ปุ่ม การ์ด ตาราง และ class กลาง (`nm-card`, `nm-btn`, `nm-input` …) ฟอนต์ และ Tailwind config | `templates/partials/styles.html` |
| แถบด้านบน (โลโก้, ป้ายสถานะ API, ปุ่ม TH/EN, ปุ่มสลับธีม) | `templates/partials/header.html` |
| เมนูด้านซ้าย 8 โมดูล (หน้าตา) | `templates/partials/sidenav.html` |
| ส่วนท้ายหน้า | `templates/partials/footer.html` |
| การโหลดธีม Light/Dark ก่อนหน้าแสดงผล | `templates/partials/theme_init.html` |
| โครงหน้าหลักที่ทุกหน้าใช้ร่วมกัน | `templates/base.html` |
| เนื้อหาของแต่ละหน้า | `templates/<หน้า>.html` (เช่น `convert_single.html` = หน้าแปลงไฟล์เดี่ยว) |
| การทำงานของปุ่ม/ฟอร์มในแต่ละหน้า | `static/js/<หน้า>.js` (`app.js` ใช้ร่วมทุกหน้า: ธีม, ภาษา, เมนูมือถือ, สถานะ API) |
| ไฟล์ตัวอย่างที่ปุ่ม "ตัวอย่าง" โหลด | `static/samples/` |

## สิ่งที่ยังอยู่ฝั่ง Backend

- **ข้อความบนหน้าเว็บ (ไทย/อังกฤษ):** `backend/i18n.py` และ `backend/i18n_pages.py`
  ทุก key ต้องมีทั้งสองภาษา ในเทมเพลตเรียกใช้ด้วย `{{ t('key') }}` และใน JS ใช้ `window.NM_I18N`
- **รายการเมนู (ชื่อ ลิงก์ ไอคอน):** `NAV_MODULES` ใน `backend/web.py`
- **ข้อมูลที่ส่งให้เทมเพลต:** `render_page()` ใน `backend/web.py` และ route ของแต่ละหน้าใน `backend/routes/`

## ข้อควรระวัง

- ให้วาง `{% include "partials/....html" %}` ใน `base.html` ไว้ที่คอลัมน์แรกเสมอ
  เพราะไฟล์ partial มีการย่อหน้าของตัวเองอยู่แล้ว ถ้าย่อหน้าบรรทัด include ด้วย HTML ที่ได้จะมีช่องว่างซ้อน
  (ไม่ทำให้หน้าเว็บพัง แต่ HTML จะไม่ตรงกับเดิม)
- ห้ามลบ id/attribute ที่ JavaScript ใช้งาน: ใน `header.html` คือ `nav-open`, `health-badge`, `health-dot`,
  `health-text`, `theme-toggle`, `data-lang-link` และใน `sidenav.html` คือ `nav-backdrop`, `sidenav`, `data-nav`
  (แต่ละหน้าก็มี id ที่ `static/js/<หน้า>.js` ใช้เช่นกัน)
- ทุกหน้าต้องใช้งานได้ทั้งธีม Light และ Dark (ใช้ class `dark:` ของ Tailwind)
- ถ้าแก้ไฟล์ใน `static/` ให้เพิ่มเลข `ASSET_VERSION` ใน `backend/web.py`
  เพื่อให้เบราว์เซอร์โหลดไฟล์ใหม่แทนไฟล์ใน cache
- รัน `.venv\Scripts\python -m pytest -q` หลังแก้ทุกครั้ง (มี test ตรวจหน้าเว็บและ partial ใน `tests/test_web_ui.py`,
  `tests/test_ui_samples.py`, `tests/test_frontend_layout.py`)
