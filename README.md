# School Management System

A web system for one school with three institutions (Kindergarten, Junior Secondary, Girls' High School). It covers students, attendance, academics and report cards, scholarships, fees and M-Pesa, accounting, HR and payroll, boarding, transport, gate safety, the store, the library and a parent portal.

Built with Django 5.2 and Python 3.11. It runs on SQLite out of the box; use PostgreSQL in production.

## Run it locally

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # then edit .env
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py setup_school
.\.venv\Scripts\python manage.py createsuperuser
.\.venv\Scripts\python manage.py runserver
```

Open http://127.0.0.1:8000.

To try it with sample data on an empty database, run `manage.py load_demo` instead of `createsuperuser`. Demo users are `director`, `principal`, `deputy_kg`, `deputy_jss`, `deputy_ghs`, `bursar`, `hr`, `teacher1`–`teacher8`, `matron`, `gate`, `transport`, `nurse`, `store`, `librarian` and `parent1`–`parent3`. Every demo password is `demo1234`. At the clock-in kiosk, use staff numbers `ST001`… with PIN `1234`.

Run the tests with `manage.py test tests`.

## How it is organised

| App | What it holds |
| --- | --- |
| `core` | Institutions, users and roles, terms, grading scales, audit log, SMS log, notifications, devices, dashboards |
| `students` | Profiles, guardians, classes and streams, subjects, admissions, transfers, leaving certificates, discipline, sick bay |
| `attendance` | Class attendance, boarding roll call |
| `academics` | Teacher allocation, timetable, substitution, exams and marks, ranking, report cards, homework |
| `fees` | Fee structures, invoices, payments, M-Pesa, scholarships and sponsors, arrears |
| `finance` | Double-entry ledger, reports, budgets, petty cash, suppliers, approval workflow |
| `hr` | Staff, documents, attendance (biometric, QR, PIN), payroll, leave, appraisals |
| `boarding` | Dorms and beds, exeats, visiting days, travel lists, pocket money |
| `transport` | Vehicles, routes and stops, bus check-in, fuel and maintenance, profitability, trips, GPS |
| `gate` | Visitor log, gate passes, kindergarten authorised pickup |
| `operations` | Store and inventory, library |
| `portal` | Parent portal |

Day-to-day screens are in the main app, with a sidebar that changes by role. Records without a dedicated screen are managed in the back office at `/admin/`. Each role sees only what it is allowed to see there.

## Rules worth knowing

- **Access.** Deputies and teachers see only their own institution. Discipline records are visible to deputies and the Principal only; the Director is excluded, as specified. Parents see only their own children.
- **Ledger.** Every invoice, waiver, payment, bill, voucher, expense, fuel and maintenance entry, pocket-money movement and payroll run posts a balanced journal entry automatically. Posted entries are corrected with a new manual journal, not edited.
- **Scholarships.** Waivers are invoice lines recorded against the sponsor, covering the fee categories set on the scholarship type. "Run renewal review" flags awards whose holders miss the type's average or discipline conditions.
- **Approvals.** Bills, petty cash vouchers and direct expenses at or above the lowest approval limit need an approved spend request. Defaults: from KES 20,000 the Principal approves; from KES 100,000 the Director also approves. Change them under Approval rules.
- **Kindergarten safety.** On the evening bus run, a KG child can only be marked dropped off to someone on the child's authorised pickup list. Otherwise the attendant holds the child and the parent gets an SMS. The gate uses the same list.
- **Missed bus.** Ending a morning trip marks riders who did not board as absent with a missed-bus flag on the class register. A teacher who sees the child in class can change it to present.
- **Daily lunch.** Lunch is not on the termly invoice. Each student marked "takes lunch" has a prepaid lunch account that parents top up by M-Pesa or cash. One lunch is charged per school day, only for students marked present or late on the class register, and at most once a day. Set the daily price per institution under Lunch prices; a new price applies from its start date. With `LUNCH_ALLOW_CREDIT=1` (the default, under School settings) children are always fed and the balance can go negative; set it to `0` to refuse lunch on an empty account. Parents get an SMS for each top-up and when the balance drops below two days of lunch. Money topped up is held as a liability (2110) until lunch is eaten, then moves to lunch sales (4030). The "Daily lunch" screen charges a class, serves or undoes one child, and takes cash top-ups.
- **Payroll.** Only BOM/school-employed staff are paid; TSC teachers are excluded. NSSF, SHIF, Housing Levy, PAYE bands and personal relief are settings under HR. The defaults reflect rates as understood in late 2025; **check them against current KRA, NSSF and SHA notices before the first live payroll.**
- **Grading.** The CBC 4-level, CBC 8-level and 8-4-4 12-point scales are editable under Grading scales. Confirm the bands with the academic office.

## Integrations

| Integration | How to switch it on |
| --- | --- |
| SMS (Africa's Talking) | In `.env`, set `SMS_BACKEND=africastalking`, `AT_USERNAME`, `AT_API_KEY` and optionally `AT_SENDER_ID`. Until then, messages are only logged (Records → SMS messages). |
| M-Pesa Paybill (Daraja) | Fill in the `MPESA_*` values, then run `manage.py register_mpesa_urls` once. Parents pay with their child's admission number as the account number, and payments are receipted automatically. For lunch, they use `LUNCH` followed by the admission number (for example `LUNCH GHS/2003`), and the money goes to the lunch account, not fees. Unmatched payments wait under "Unmatched M-Pesa". The portal's "Pay" button sends an STK push for fees or for lunch. |
| Biometric clocks | Add a Device of kind "Biometric" in the admin and give its token to the device. The device posts `{"biometric_id": "...", "timestamp": "..."}` to `/hr/api/biometric/` with header `X-Device-Token`. Set each staff member's biometric ID on their record. |
| GPS | Add a Device of kind "GPS tracker" linked to a vehicle. The tracker or the driver's phone posts `{"lat": .., "lng": .., "speed": ..}` to `/transport/api/gps/` with header `X-Device-Token`. The live map needs internet access to load the OpenStreetMap tiles. |

## Offline mode

Attendance and mark-entry pages work offline once a teacher has opened them on that device. Opening "Take class attendance" while online caches every register listed there. Work saved offline is kept on the device and sent automatically when the connection returns; the page shows how many items are waiting. If the session has expired by then, the teacher signs in again and the items are sent.

## Scheduled jobs

Schedule these with Windows Task Scheduler or cron:

| Command | When | What it does |
| --- | --- | --- |
| `manage.py daily_checks` | Every morning | Alerts for expiring staff documents, driver licences and PSV badges, vehicle insurance, inspection and service, overdue exeats and library books, and low stock |
| `manage.py charge_lunch` | Every school day, after the morning register (for example 11:00) | Charges lunch to every lunch-taker marked present. Safe to run more than once; add `--date YYYY-MM-DD` to catch up a missed day |
| `manage.py apply_retention --dry-run`, then without `--dry-run` | Once a term | Applies the data retention policy (Kenya Data Protection Act) to former students and old logs |

## Going live checklist

1. Set `DJANGO_DEBUG=false`, a long `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` and HTTPS.
2. Use PostgreSQL (set the `SCHOOL_DB_*` values in `.env`) and schedule daily backups.
3. Run `manage.py collectstatic` and serve `staticfiles/` and `media/` from the web server.
4. Review grading scales, statutory rates, approval limits and retention periods.
5. Record parental data consent for every student. The dashboard counts students without it.
