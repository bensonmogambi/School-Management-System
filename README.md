<h1 align="center">🏫 School Management System</h1>

<p align="center">
  <b>One system for one school with three institutions: Kindergarten, Junior Secondary and Girls' High School</b><br/>
  Students · Attendance · Report cards · Fees & M-Pesa · Accounting · HR & Payroll · Boarding · Transport · Gate safety · Parent portal
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Django-5.2-092E20?style=for-the-badge&logo=django&logoColor=white" alt="Django 5.2" />
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/PostgreSQL-Production-4169E1?style=for-the-badge&logo=postgresql&logoColor=white" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/SQLite-Dev-003B57?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/M--Pesa-Daraja-00A651?style=for-the-badge" alt="M-Pesa Daraja" />
  <img src="https://img.shields.io/badge/SMS-Africa's%20Talking-F7931E?style=for-the-badge" alt="Africa's Talking" />
  <img src="https://img.shields.io/badge/Offline-Ready-5A0FC8?style=for-the-badge" alt="Offline ready" />
</p>

---

## 📖 Overview

A complete web system that runs the whole school, from admissions and class registers to the double-entry ledger, payroll, the school bus and the gate.

Built with **Django 5.2** and **Python 3.11**. It runs on **SQLite** out of the box; use **PostgreSQL** in production.

<!-- Add screenshots: save them in docs/screenshots/ and uncomment -->
<!--
<p align="center">
  <img src="docs/screenshots/dashboard.png" width="48%" />
  <img src="docs/screenshots/report-card.png" width="48%" />
</p>
-->

## ✨ Highlights

| | |
|---|---|
| 💰 **Automatic double-entry accounting** | Every invoice, payment, voucher, payroll run and pocket-money movement posts a balanced journal entry |
| 📲 **M-Pesa Paybill & STK push** | Parents pay with the admission number and receipts are automatic. Lunch top-ups go to a separate account. |
| 🧒 **Kindergarten safety** | A child is only released to someone on their authorised pickup list, on the bus and at the gate |
| 🍽️ **Prepaid daily lunch** | Charged only for students present that day, with low-balance SMS alerts to parents |
| 🎓 **CBC & 8-4-4 grading** | Editable CBC 4-level, CBC 8-level and 8-4-4 12-point scales, with ranking and report cards |
| 🧾 **Kenyan payroll** | NSSF, SHIF, Housing Levy, PAYE bands and personal relief, with TSC teachers excluded |
| 🚌 **Transport with GPS** | Routes, bus check-in, missed-bus alerts, fuel and maintenance, profitability and a live map |
| 📶 **Works offline** | Attendance and mark entry keep working without internet and sync when the connection returns |
| ✅ **Approval workflow** | Spending above set limits needs Principal or Director approval |
| 🇰🇪 **Data Protection Act** | Parental consent tracking and a termly data-retention job |

## 📑 Contents

- [Quick start](#-run-it-locally)
- [How it is organised](#-how-it-is-organised)
- [Rules worth knowing](#-rules-worth-knowing)
- [Integrations](#-integrations)
- [Offline mode](#-offline-mode)
- [Scheduled jobs](#-scheduled-jobs)
- [Going live checklist](#-going-live-checklist)

---

## 🚀 Run It Locally

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # then edit .env
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py setup_school
.\.venv\Scripts\python manage.py createsuperuser
.\.venv\Scripts\python manage.py runserver
```

Open **http://127.0.0.1:8000**.

<details>
<summary>🐧 <b>On macOS / Linux</b></summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then edit .env
python manage.py migrate
python manage.py setup_school
python manage.py createsuperuser
python manage.py runserver
```

</details>

### 🎭 Try it with demo data

On an empty database, run `manage.py load_demo` instead of `createsuperuser`. **Every demo password is `demo1234`.**

| Area | Demo users |
|---|---|
| Leadership | `director`, `principal`, `deputy_kg`, `deputy_jss`, `deputy_ghs` |
| Finance & HR | `bursar`, `hr` |
| Teaching | `teacher1` – `teacher8` |
| Operations | `matron`, `gate`, `transport`, `nurse`, `store`, `librarian` |
| Parents | `parent1` – `parent3` |

At the **clock-in kiosk**, use staff numbers `ST001`… with PIN `1234`.

**Demo mode for sales demos:** set `DEMO_MODE=true` in `.env` to put one-click sign-in buttons for each role on the login page. Never turn it on at a real school: it shows the usernames and signs in with the shared demo password.

### 🧪 Tests

```bash
python manage.py test tests
```

---

## 🧱 How It Is Organised

| App | What it holds |
| --- | --- |
| 🏛️ `core` | Institutions, users and roles, terms, grading scales, audit log, SMS log, notifications, devices, dashboards |
| 👩‍🎓 `students` | Profiles, guardians, classes and streams, subjects, admissions, transfers, leaving certificates, discipline, sick bay |
| ✅ `attendance` | Class attendance, boarding roll call |
| 📚 `academics` | Teacher allocation, timetable, substitution, exams and marks, ranking, report cards, homework |
| 💳 `fees` | Fee structures, invoices, payments, M-Pesa, scholarships and sponsors, arrears |
| 📒 `finance` | Double-entry ledger, reports, budgets, petty cash, suppliers, approval workflow |
| 👔 `hr` | Staff, documents, attendance (biometric, QR, PIN), payroll, leave, appraisals |
| 🛏️ `boarding` | Dorms and beds, exeats, visiting days, travel lists, pocket money |
| 🚌 `transport` | Vehicles, routes and stops, bus check-in, fuel and maintenance, profitability, trips, GPS |
| 🚪 `gate` | Visitor log, gate passes, kindergarten authorised pickup |
| 📦 `operations` | Store and inventory, library |
| 👪 `portal` | Parent portal |

Day-to-day screens are in the main app, with a **sidebar that changes by role**. Records without a dedicated screen are managed in the back office at `/admin/`. Each role sees only what it is allowed to see there.

---

## 📌 Rules Worth Knowing

<details open>
<summary><b>🔒 Access</b></summary>

- Deputies and teachers see only their own institution.
- Discipline records are visible to deputies and the Principal only; the Director is excluded, as specified.
- Parents see only their own children.

</details>

<details>
<summary><b>📒 Ledger</b></summary>

Every invoice, waiver, payment, bill, voucher, expense, fuel and maintenance entry, pocket-money movement and payroll run posts a balanced journal entry automatically. Posted entries are corrected with a new manual journal, not edited.

</details>

<details>
<summary><b>🎓 Scholarships</b></summary>

- Waivers are invoice lines recorded against the sponsor, covering the fee categories set on the scholarship type.
- **"Run renewal review"** flags awards whose holders miss the type's average or discipline conditions.

</details>

<details>
<summary><b>✅ Approvals</b></summary>

Bills, petty cash vouchers and direct expenses at or above the lowest approval limit need an approved spend request.

| Amount | Approval needed |
|---|---|
| From **KES 20,000** | Principal |
| From **KES 100,000** | Principal **and** Director |

Change these defaults under **Approval rules**.

</details>

<details>
<summary><b>🧒 Kindergarten safety</b></summary>

On the evening bus run, a KG child can only be marked dropped off to someone on the child's **authorised pickup list**. Otherwise the attendant holds the child and the parent gets an SMS. The gate uses the same list.

</details>

<details>
<summary><b>🚌 Missed bus</b></summary>

Ending a morning trip marks riders who did not board as absent with a **missed-bus** flag on the class register. A teacher who sees the child in class can change it to present.

</details>

<details>
<summary><b>🍽️ Daily lunch</b></summary>

Lunch is not on the termly invoice. Each student marked "takes lunch" has a **prepaid lunch account** that parents top up by M-Pesa or cash.

- **Charging:** one lunch is charged per school day, only for students marked present or late on the class register, and at most once a day.
- **Prices:** set the daily price per institution under **Lunch prices**. A new price applies from its start date.
- **Credit:** with `LUNCH_ALLOW_CREDIT=1` (the default, under School settings) children are always fed and the balance can go negative. Set it to `0` to refuse lunch on an empty account.
- **Parent alerts:** parents get an SMS for each top-up and when the balance drops below two days of lunch.
- **Accounting:** money topped up is held as a liability (**2110**) until lunch is eaten, then moves to lunch sales (**4030**).
- **The "Daily lunch" screen** charges a class, serves or undoes one child, and takes cash top-ups.

</details>

<details>
<summary><b>🧾 Payroll</b></summary>

- Only BOM/school-employed staff are paid; **TSC teachers are excluded**.
- NSSF, SHIF, Housing Levy, PAYE bands and personal relief are settings under HR.

> ⚠️ The defaults reflect rates as understood in late 2025. **Check them against current KRA, NSSF and SHA notices before the first live payroll.**

</details>

<details>
<summary><b>📊 Grading</b></summary>

The **CBC 4-level**, **CBC 8-level** and **8-4-4 12-point** scales are editable under **Grading scales**. Confirm the bands with the academic office.

</details>

---

## 🔌 Integrations

<details>
<summary><b>📩 SMS (Africa's Talking)</b></summary>

In `.env`, set `SMS_BACKEND=africastalking`, `AT_USERNAME`, `AT_API_KEY` and optionally `AT_SENDER_ID`. Until then, messages are only logged (**Records → SMS messages**).

</details>

<details>
<summary><b>📲 M-Pesa Paybill (Daraja)</b></summary>

1. Fill in the `MPESA_*` values in `.env`.
2. Run `manage.py register_mpesa_urls` once.

| Paying for | Account number | Example |
|---|---|---|
| Fees | Child's admission number | `GHS/2003` |
| Lunch | `LUNCH` + admission number | `LUNCH GHS/2003` |

- Payments are receipted automatically. Lunch money goes to the lunch account, not fees.
- Unmatched payments wait under **"Unmatched M-Pesa"**.
- The portal's **"Pay"** button sends an STK push for fees or for lunch.

</details>

<details>
<summary><b>🖐️ Biometric clocks</b></summary>

1. Add a Device of kind **"Biometric"** in the admin and give its token to the device.
2. Set each staff member's biometric ID on their record.
3. The device posts to `/hr/api/biometric/` with header `X-Device-Token`:

```json
{ "biometric_id": "...", "timestamp": "..." }
```

</details>

<details>
<summary><b>📍 GPS</b></summary>

1. Add a Device of kind **"GPS tracker"** linked to a vehicle.
2. The tracker or the driver's phone posts to `/transport/api/gps/` with header `X-Device-Token`:

```json
{ "lat": 0.0, "lng": 0.0, "speed": 0.0 }
```

The live map needs internet access to load the OpenStreetMap tiles.

</details>

---

## 📶 Offline Mode

Attendance and mark-entry pages **work offline** once a teacher has opened them on that device.

- Opening **"Take class attendance"** while online caches every register listed there.
- Work saved offline is kept on the device and **sent automatically** when the connection returns; the page shows how many items are waiting.
- If the session has expired by then, the teacher signs in again and the items are sent.

---

## ⏰ Scheduled Jobs

Schedule these with Windows Task Scheduler or cron:

| Command | When | What it does |
| --- | --- | --- |
| `manage.py daily_checks` | Every morning | Alerts for expiring staff documents, driver licences and PSV badges, vehicle insurance, inspection and service, overdue exeats and library books, and low stock |
| `manage.py charge_lunch` | Every school day, after the morning register (for example 11:00) | Charges lunch to every lunch-taker marked present. Safe to run more than once; add `--date YYYY-MM-DD` to catch up a missed day |
| `manage.py apply_retention --dry-run`, then without `--dry-run` | Once a term | Applies the data retention policy (Kenya Data Protection Act) to former students and old logs |

---

## 🚢 Going Live Checklist

- [ ] Set `DJANGO_DEBUG=false`, a long `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` and HTTPS.
- [ ] Use PostgreSQL (set the `SCHOOL_DB_*` values in `.env`) and schedule daily backups.
- [ ] Run `manage.py collectstatic` and serve `staticfiles/` and `media/` from the web server.
- [ ] Review grading scales, statutory rates, approval limits and retention periods.
- [ ] Record parental data consent for every student. The dashboard counts students without it.

---

## 👨‍💻 Developer

**Benson Mogambi**, Full-Stack Software Engineer

[![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=flat-square&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/benson-mogambi-a5b201213)
[![GitHub](https://img.shields.io/badge/GitHub-181717?style=flat-square&logo=github)](https://github.com/bensonmogambi)
[![Email](https://img.shields.io/badge/Email-EA4335?style=flat-square&logo=gmail&logoColor=white)](mailto:mogambibenson2@gmail.com)
