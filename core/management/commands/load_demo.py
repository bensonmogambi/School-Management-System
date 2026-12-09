"""Load a small demo school so every screen has something to show. Do not run on the live database."""
import datetime
import io
import random
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

PASSWORD = "demo1234"
FIRST_F = ["Achieng", "Wanjiru", "Akinyi", "Njeri", "Chebet", "Wambui", "Atieno", "Mumbua", "Nafula", "Kerubo", "Amani",
           "Imani", "Zawadi", "Faith", "Mercy", "Joy", "Grace", "Neema", "Shiru", "Makena"]
FIRST_M = ["Otieno", "Kamau", "Kiprop", "Mutua", "Omondi", "Kipchoge", "Baraka", "Brian", "Kevin", "Juma", "Wafula",
           "Mwangi", "Ochieng", "Kibet", "Tumaini", "Daudi", "Ian", "Collins"]
LAST = ["Odhiambo", "Kariuki", "Mwangi", "Wekesa", "Cheruiyot", "Njoroge", "Onyango", "Mutiso", "Kiplagat", "Ndungu",
        "Wairimu", "Barasa", "Owino", "Kimani", "Rotich", "Nyambura", "Makau", "Were", "Koech", "Gitau"]


def png(colour=(120, 140, 170)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (120, 120), colour).save(buf, "PNG")
    return ContentFile(buf.getvalue(), "photo.png")


class Command(BaseCommand):
    help = "Load demo data (users, students, fees, marks, transport...). All demo passwords are 'demo1234'."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Load even if students already exist")

    @transaction.atomic
    def handle(self, *args, force=False, **opts):
        from academics.models import Exam, Mark, Period, TeacherAllocation, TimetableSlot
        from attendance.services import save_class_attendance
        from boarding.models import Bed, BedAllocation, Dorm, PocketMoneyAccount, PocketMoneyTransaction
        from core.models import AcademicYear, Institution, Role, Term, User
        from fees.models import FeeItem, FeeStructure, FeeStructureLine, MpesaTransaction, Scholarship, ScholarshipType, Sponsor
        from fees.services import generate_invoices, record_payment
        from finance.models import Account, Department, PettyCashFund, Supplier
        from gate.models import AuthorizedPickup
        from hr.models import PayItem, Staff, StaffDocument
        from operations.models import Book, StockMovement, StoreItem
        from students.models import Grade, Guardian, Stream, Student, Subject
        from transport.models import Route, Stop, StudentTransport, Vehicle

        from students.models import Student as S
        if S.objects.exists() and not force:
            raise CommandError("Students already exist. This command is for an empty demo database (use --force to add anyway).")
        call_command("setup_school")
        rnd = random.Random(42)
        today = timezone.localdate()

        year, _ = AcademicYear.objects.get_or_create(year=today.year, defaults={"is_current": True})
        year.is_current = True
        year.save()
        term, _ = Term.objects.get_or_create(year=year, number=3, defaults={
            "opens": today - datetime.timedelta(days=60), "closes": today + datetime.timedelta(days=30), "is_current": True})
        term.is_current = True
        term.save()

        KG, JSS, GHS = (Institution.objects.get(code=c) for c in ("KG", "JSS", "GHS"))

        def user(username, first, last, role, inst=None):
            u, _ = User.objects.get_or_create(username=username, defaults={
                "first_name": first, "last_name": last, "role": role, "institution": inst,
                "password": make_password(PASSWORD), "phone": f"07{rnd.randint(10000000, 99999999)}"})
            return u

        director = user("director", "Grace", "Wanjiku", Role.DIRECTOR)
        principal = user("principal", "Peter", "Otieno", Role.PRINCIPAL)
        deputies = {i: user(f"deputy_{i.code.lower()}", rnd.choice(FIRST_F), rnd.choice(LAST), Role.DEPUTY, i) for i in (KG, JSS, GHS)}
        for i, d in deputies.items():
            i.deputy = d
            i.save()
        bursar = user("bursar", "Mary", "Kamau", Role.BURSAR)
        user("hr", "Joseph", "Mutua", Role.HR)
        matron = user("matron", "Rose", "Akinyi", Role.MATRON, GHS)
        user("gate", "Samuel", "Kiprop", Role.GATE)
        attendant_user = user("transport", "Lucy", "Wekesa", Role.TRANSPORT)
        user("nurse", "Esther", "Njeri", Role.NURSE)
        user("store", "David", "Omondi", Role.STORE)
        user("librarian", "Ann", "Chebet", Role.LIBRARIAN)

        teachers = []
        for n, inst in enumerate([KG, KG, JSS, JSS, JSS, GHS, GHS, GHS], start=1):
            teachers.append(user(f"teacher{n}", rnd.choice(FIRST_F + FIRST_M), rnd.choice(LAST), Role.TEACHER, inst))

        # Classes and subjects
        layout = {KG: [("PP1", ["Sunflower"]), ("PP2", ["Daisy"])],
                  JSS: [("Grade 7", ["East", "West"]), ("Grade 8", ["East"]), ("Grade 9", ["East"])],
                  GHS: [("Form 3", ["Blue"]), ("Form 4", ["Blue"])]}
        subjects = {KG: ["Language Activities", "Mathematical Activities", "Environmental Activities", "Creative Activities"],
                    JSS: ["English", "Kiswahili", "Mathematics", "Integrated Science", "Social Studies", "Pre-Technical Studies",
                          "Agriculture", "CRE"],
                    GHS: ["English", "Kiswahili", "Mathematics", "Biology", "Chemistry", "Physics", "History", "Business Studies"]}
        subj_objs = {}
        for inst, names in subjects.items():
            subj_objs[inst] = [Subject.objects.get_or_create(institution=inst, code=n[:4].upper().replace(" ", "") + str(k),
                                                             defaults={"name": n})[0] for k, n in enumerate(names)]
        streams = []
        t_iter = {KG: iter(teachers[0:2] * 3), JSS: iter(teachers[2:5] * 3), GHS: iter(teachers[5:8] * 3)}
        for inst, grades in layout.items():
            for order, (gname, snames) in enumerate(grades):
                g, _ = Grade.objects.get_or_create(institution=inst, name=gname, defaults={"order": order})
                for sn in snames:
                    st, _ = Stream.objects.get_or_create(grade=g, name=sn, defaults={"class_teacher": next(t_iter[inst])})
                    streams.append(st)

        # Periods and timetable (Mon–Fri, 6 lessons + a break)
        for inst in (KG, JSS, GHS):
            t = datetime.datetime(2000, 1, 1, 8, 0)
            for p in range(1, 8):
                is_break = p == 3
                dur = 20 if is_break else (30 if inst == KG else 40)
                Period.objects.get_or_create(institution=inst, number=p, defaults={
                    "start": t.time(), "end": (t + datetime.timedelta(minutes=dur)).time(), "is_break": is_break,
                    "label": "Break" if is_break else ""})
                t += datetime.timedelta(minutes=dur)

        inst_teachers = {KG: teachers[0:2], JSS: teachers[2:5], GHS: teachers[5:8]}
        for st in streams:
            inst = st.grade.institution
            subs = subj_objs[inst]
            for k, sub in enumerate(subs):
                TeacherAllocation.objects.get_or_create(year=year, subject=sub, stream=st,
                                                        defaults={"teacher": inst_teachers[inst][k % len(inst_teachers[inst])]})
        for st in streams:
            inst = st.grade.institution
            periods = list(Period.objects.filter(institution=inst, is_break=False))
            allocs = list(TeacherAllocation.objects.filter(stream=st, year=year))
            for day in range(1, 6):
                for pi, period in enumerate(periods):
                    a = allocs[(day + pi) % len(allocs)]
                    if TimetableSlot.objects.filter(term=term, teacher=a.teacher, day=day, period=period).exists():
                        continue
                    TimetableSlot.objects.get_or_create(term=term, stream=st, day=day, period=period,
                                                        defaults={"subject": a.subject, "teacher": a.teacher})

        # Students and guardians
        parents = []
        adm = {KG: 100, JSS: 500, GHS: 2000}
        all_students = []
        for st in streams:
            inst = st.grade.institution
            for n in range(8):
                gender = "F" if inst == GHS else rnd.choice("FM")
                first = rnd.choice(FIRST_F if gender == "F" else FIRST_M)
                last = rnd.choice(LAST)
                adm[inst] += 1
                residence = "BOARDER" if inst == GHS and n < 6 else "DAY"
                s = Student.objects.create(
                    admission_no=f"{inst.code}/{adm[inst]}", upi=f"{rnd.randint(1000000, 9999999)}", first_name=first,
                    last_name=last, gender=gender, institution=inst, stream=st, residence=residence,
                    date_of_birth=today - datetime.timedelta(days=365 * {"KG": 5, "JSS": 13, "GHS": 17}[inst.code] + rnd.randint(0, 300)),
                    data_consent=n != 7, consent_date=today - datetime.timedelta(days=90) if n != 7 else None,
                    consent_given_by="Parent" if n != 7 else "")
                s.subjects.set(subj_objs[inst])
                g = Guardian.objects.create(name=f"{rnd.choice(FIRST_F + FIRST_M)} {last}", relationship=rnd.choice(["Mother", "Father"]),
                                            phone=f"07{rnd.randint(10000000, 99999999)}")
                g.students.add(s)
                all_students.append(s)
                if len(parents) < 3 and n == 0:
                    pu = user(f"parent{len(parents) + 1}", g.name.split()[0], last, Role.PARENT)
                    g.user = pu
                    g.save()
                    parents.append(pu)

        # Staff records (teachers + subordinate workers)
        sn = 0

        def staff(first, last, category, employer, job, inst=None, salary=0, user=None, gender="F"):
            nonlocal sn
            sn += 1
            s = Staff.objects.create(staff_no=f"ST{sn:03d}", first_name=first, last_name=last, gender=gender, category=category,
                                     employer=employer, job_title=job, institution=inst, basic_salary=Decimal(salary),
                                     user=user, phone=f"07{rnd.randint(10000000, 99999999)}", biometric_id=str(sn),
                                     clock_pin=make_password("1234"), kra_pin=f"A{rnd.randint(100000000, 999999999)}Z")
            StaffDocument.objects.create(staff=s, doc_type="GOOD_CONDUCT", number=f"GC{sn}",
                                         expires_on=today + datetime.timedelta(days=rnd.choice([20, 200, 400])))
            return s

        for k, t in enumerate(teachers):
            tsc = k % 2 == 0
            st = staff(t.first_name, t.last_name, "TEACHER", "TSC" if tsc else "BOM", "teacher", t.institution,
                       0 if tsc else 38000, t)
            StaffDocument.objects.create(staff=st, doc_type="TSC", number=f"TSC{rnd.randint(100000, 999999)}")
        cook = staff("Jane", "Atieno", "SUBORDINATE", "BOM", "cook", None, 18000)
        PayItem.objects.create(staff=cook, name="House allowance", kind="EARNING", amount=3000)
        staff("John", "Barasa", "SUBORDINATE", "BOM", "guard", None, 16000, gender="M")
        staff("Ruth", "Mutiso", "SUBORDINATE", "BOM", "cleaner", None, 14000)
        staff("Paul", "Koech", "SUBORDINATE", "BOM", "groundsman", None, 14000, gender="M")
        driver = staff("Moses", "Kiplagat", "SUBORDINATE", "BOM", "driver", None, 25000, gender="M")
        StaffDocument.objects.create(staff=driver, doc_type="LICENCE", number="DL123456", expires_on=today + datetime.timedelta(days=400))
        StaffDocument.objects.create(staff=driver, doc_type="PSV", number="PSV7788", expires_on=today + datetime.timedelta(days=12))
        attendant = staff("Lucy", "Wekesa", "SUBORDINATE", "BOM", "attendant", None, 15000, attendant_user)
        staff("Mary", "Kamau", "ADMIN", "BOM", "bursar", None, 55000, bursar)

        # Transport
        bus = Vehicle.objects.create(reg_no="KDA 123A", make_model="Isuzu NQR 33-seater", capacity=33, insurer="Jubilee",
                                     insurance_expiry=today + datetime.timedelta(days=21),
                                     inspection_expiry=today + datetime.timedelta(days=150), odometer_km=48200,
                                     last_service_km=43500, service_interval_km=5000)
        route = Route.objects.create(name="Route A: Kasarani", vehicle=bus, driver=driver, attendant=attendant,
                                     attendant_user=attendant_user, fee_two_way=Decimal("9000"), fee_one_way=Decimal("5500"))
        stops = [Stop.objects.create(route=route, name=n, order=i, morning_time=datetime.time(6, 30 + i * 8),
                                     evening_time=datetime.time(16, 30 + i * 8)) for i, n in enumerate(["Mwiki", "Kasarani", "Roysambu"])]
        day_kids = [s for s in all_students if s.residence == "DAY"]
        for k, s in enumerate(day_kids[:14]):
            StudentTransport.objects.create(student=s, route=route, stop=stops[k % 3], service="TWO_WAY" if k % 4 else "AM")
            if s.institution == KG:
                g = s.guardians.first()
                AuthorizedPickup.objects.create(student=s, name=g.name, relationship=g.relationship, phone=g.phone,
                                                id_number=str(rnd.randint(20000000, 39999999)), photo=png())

        # Fees
        items = {i.name: i for i in FeeItem.objects.all()}
        fees = {KG: [("Tuition", 18000), ("Activity", 1500)],
                JSS: [("Tuition", 22000), ("Activity", 2000)],
                GHS: [("Tuition", 26000), ("Activity", 2500), ("Development", 3000)]}
        for inst, lines in fees.items():
            fs = FeeStructure.objects.create(institution=inst, term=term, residence="ALL", due_date=term.opens + datetime.timedelta(days=14))
            for name, amt in lines:
                FeeStructureLine.objects.create(structure=fs, item=items[name], amount=Decimal(amt))
        fs = FeeStructure.objects.create(institution=GHS, term=term, residence="BOARDER", due_date=term.opens + datetime.timedelta(days=14))
        FeeStructureLine.objects.create(structure=fs, item=items["Boarding"], amount=Decimal("24000"))

        director_sponsor = Sponsor.objects.create(name="Director's Fund", kind="DIRECTOR")
        school_sponsor = Sponsor.objects.create(name="School Sports Fund", kind="SCHOOL")
        bank_sponsor = Sponsor.objects.create(name="Equity Wings to Fly (example)", kind="COMPANY")
        ghs_students = [s for s in all_students if s.institution == GHS]
        Scholarship.objects.create(student=ghs_students[0], type=ScholarshipType.objects.get(code="ACADEMIC"), sponsor=bank_sponsor, start_term=term)
        Scholarship.objects.create(student=ghs_students[1], type=ScholarshipType.objects.get(code="SPORTS"), sponsor=school_sponsor, start_term=term)
        Scholarship.objects.create(student=day_kids[1], type=ScholarshipType.objects.get(code="DIRECTOR"), sponsor=director_sponsor, start_term=term)

        generate_invoices(term)
        for s in all_students:
            r = rnd.random()
            if r < 0.8:
                inv = s.invoices.first()
                amount = (inv.total * Decimal(rnd.choice(["1", "0.5", "0.75"]))).quantize(Decimal("1")) if inv else 0
                if amount > 0:
                    record_payment(s, amount, rnd.choice(["MPESA", "BANK", "CASH"]), f"DEMO{s.pk:05d}{rnd.randint(100, 999)}",
                                   date=term.opens + datetime.timedelta(days=rnd.randint(0, 40)), notify=False)
        MpesaTransaction.objects.create(trans_id="SKL0DEMO1", amount=Decimal("5000"), bill_ref="GHS 2O03",
                                        msisdn="254712345678", payer_name="UNKNOWN PAYER", trans_time=timezone.now(), raw={})

        # Exams and marks
        for inst in (KG, JSS, GHS):
            for name, kind, weight, offset in [("Opener", "CAT", 30, 50), ("End of term", "END", 70, 5)]:
                ex = Exam.objects.create(name=name, kind=kind, term=term, institution=inst, out_of=100, weight=weight,
                                         starts=today - datetime.timedelta(days=offset))
                ex.grades.set(inst.grades.all())
                for s in [x for x in all_students if x.institution == inst]:
                    ability = 40 + (hash(s.admission_no) % 45)
                    for sub in subj_objs[inst]:
                        score = max(5, min(99, int(rnd.gauss(ability, 12))))
                        Mark.objects.create(exam=ex, student=s, subject=sub, score=Decimal(score), entered_by=teachers[0])

        # Attendance for today (most streams) with a couple of absences
        for st in streams[:-1]:
            kids = list(Student.objects.filter(stream=st))
            statuses = {k.pk: ("A" if i == 0 else "L" if i == 1 else "P") for i, k in enumerate(kids)}
            save_class_attendance(st, today, statuses, st.class_teacher, send_sms=False)

        # Daily lunch for day scholars in kindergarten and junior school
        from fees.lunch import charge, topup
        from fees.models import LunchPrice
        LunchPrice.objects.create(institution=KG, daily_price=Decimal("80"), effective_from=term.opens)
        LunchPrice.objects.create(institution=JSS, daily_price=Decimal("100"), effective_from=term.opens)
        lunchers = [s for s in all_students if s.residence == "DAY" and s.institution in (KG, JSS)]
        for k, s in enumerate(lunchers):
            if k % 5 == 4:
                continue  # some bring packed lunch
            s.takes_lunch = True
            s.save(update_fields=["takes_lunch"])
            topup(s, Decimal(rnd.choice([500, 1000, 2000])), rnd.choice(["MPESA", "CASH"]), f"LDEMO{s.pk:05d}",
                  date=today - datetime.timedelta(days=7), notify=False)
            for back in range(1, 6):
                d = today - datetime.timedelta(days=back)
                if d.weekday() < 5:
                    charge(s, d)

        # Boarding
        dorm = Dorm.objects.create(name="Nyayo House", institution=GHS, gender="F", matron=matron)
        boarders = [s for s in all_students if s.residence == "BOARDER"]
        for i in range(1, len(boarders) + 5):
            Bed.objects.create(dorm=dorm, number=str(i), position="LOWER" if i % 2 else "UPPER")
        for bed, s in zip(dorm.beds.all(), boarders):
            BedAllocation.objects.create(bed=bed, student=s)
            acct = PocketMoneyAccount.objects.create(student=s)
            PocketMoneyTransaction.objects.create(account=acct, kind="DEPOSIT", amount=Decimal(rnd.choice([500, 1000, 1500])),
                                                  description="Deposit at opening", recorded_by=bursar)

        # Finance setup
        for name, inst in [("Kitchen", None), ("Science department", GHS), ("Sports", None), ("Administration", None)]:
            Department.objects.create(name=name, institution=inst)
        Supplier.objects.create(name="Mama Mboga Fresh Produce", phone="0722000111")
        Supplier.objects.create(name="Text Book Centre", kra_pin="P000000000A")
        PettyCashFund.objects.create(name="Office petty cash", custodian=bursar, account=Account.objects.get(code="1030"),
                                     float_amount=Decimal("20000"))
        from finance.posting import post
        post(today - datetime.timedelta(days=55), "Petty cash float from bank", [("1030", 20000, 0), ("1010", 0, 20000)], source="manual")
        post(today - datetime.timedelta(days=60), "Opening bank balance", [("1010", 1500000, 0), ("3000", 0, 1500000)], source="manual")

        # Store and library
        rice = StoreItem.objects.create(name="Rice", category="FOOD", unit="kg", reorder_level=100, unit_cost=Decimal("150"))
        StockMovement.objects.create(item=rice, kind="IN", quantity=Decimal("500"), unit_cost=Decimal("150"), reference="DN-001")
        StockMovement.objects.create(item=rice, kind="OUT", quantity=Decimal("420"), issued_to="Kitchen")
        StoreItem.objects.create(name="School sweater", category="UNIFORM", unit="piece", reorder_level=20, unit_cost=Decimal("900"),
                                 selling_price=Decimal("1200"))
        for k, title in enumerate(["Blossoms of the Savannah", "A Doll's House", "Kidagaa Kimemwozea", "KLB Biology Form 3"]):
            Book.objects.create(accession_no=f"LIB{k + 1:04d}", title=title)

        self.stdout.write(self.style.SUCCESS(
            f"Demo school loaded: {len(all_students)} students, {len(teachers)} teachers.\n"
            f"Sign in with any of: director, principal, deputy_kg, deputy_jss, deputy_ghs, bursar, hr, teacher1–teacher8, "
            f"matron, gate, transport, nurse, store, librarian, parent1–parent3. Password: {PASSWORD}\n"
            f"Kiosk: staff numbers ST001… with PIN 1234."))
