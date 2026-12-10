import datetime
import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from core.models import AcademicYear, AuditLog, Device, Institution, Role, SmsMessage, Term, User
from students.models import DisciplineRecord, Grade, Guardian, Stream, Student, Subject


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_school", verbosity=0)
        today = timezone.localdate()
        cls.year = AcademicYear.objects.create(year=today.year, is_current=True)
        cls.term = Term.objects.create(year=cls.year, number=1, opens=today - datetime.timedelta(days=30),
                                       closes=today + datetime.timedelta(days=30), is_current=True)
        cls.kg = Institution.objects.get(code="KG")
        cls.ghs = Institution.objects.get(code="GHS")
        cls.kg_grade = Grade.objects.create(institution=cls.kg, name="PP1")
        cls.kg_stream = Stream.objects.create(grade=cls.kg_grade, name="A")
        cls.f3 = Grade.objects.create(institution=cls.ghs, name="Form 3")
        cls.f3_stream = Stream.objects.create(grade=cls.f3, name="Blue")
        cls.principal = User.objects.create_user("principal", password="x", role=Role.PRINCIPAL)
        cls.director = User.objects.create_user("director", password="x", role=Role.DIRECTOR)
        cls.bursar = User.objects.create_user("bursar", password="x", role=Role.BURSAR)
        cls.teacher = User.objects.create_user("teacher", password="x", role=Role.TEACHER, institution=cls.ghs)
        cls.f3_stream.class_teacher = cls.teacher
        cls.f3_stream.save()

    def student(self, adm, stream=None, residence="DAY", inst=None):
        stream = stream or self.f3_stream
        s = Student.objects.create(admission_no=adm, first_name="Amani", last_name=adm.replace("/", ""), gender="F",
                                   institution=inst or stream.grade.institution, stream=stream, residence=residence)
        g = Guardian.objects.create(name="Parent " + adm, relationship="Mother", phone="0712345678")
        g.students.add(s)
        return s


class PayrollTests(Base):
    def test_statutory_deductions_on_50000(self):
        from hr.models import Staff
        from hr.payroll import compute
        s = Staff.objects.create(staff_no="S1", first_name="A", last_name="B", gender="F", category="ADMIN",
                                 employer="BOM", job_title="secretary", basic_salary=Decimal("50000"))
        r = compute(s)
        self.assertEqual(r["nssf"], Decimal("3000.00"))
        self.assertEqual(r["shif"], Decimal("1375.00"))
        self.assertEqual(r["housing_levy"], Decimal("750.00"))
        self.assertEqual(r["taxable_pay"], Decimal("44875.00"))
        self.assertEqual(r["paye"], Decimal("5845.85"))
        self.assertEqual(r["net"], Decimal("39029.15"))

    def test_tsc_teachers_not_on_school_payroll(self):
        from hr.models import PayrollRun, Staff
        from hr.payroll import generate
        Staff.objects.create(staff_no="T1", first_name="T", last_name="S", gender="F", category="TEACHER", employer="TSC",
                             job_title="teacher", basic_salary=Decimal("60000"))
        Staff.objects.create(staff_no="C1", first_name="C", last_name="K", gender="F", category="SUBORDINATE", employer="BOM",
                             job_title="cook", basic_salary=Decimal("15000"))
        run = PayrollRun.objects.create(year=2026, month=1)
        self.assertEqual(generate(run), 1)

    def test_payroll_posting_balances(self):
        from finance.reports import trial_balance
        from hr.models import PayrollRun, Staff
        from hr.payroll import approve_and_post, generate
        Staff.objects.create(staff_no="C2", first_name="C", last_name="K", gender="F", category="SUBORDINATE", employer="BOM",
                             job_title="cook", basic_salary=Decimal("23456.78"))
        run = PayrollRun.objects.create(year=2026, month=2)
        generate(run)
        approve_and_post(run, self.principal)
        self.assertTrue(trial_balance(timezone.localdate().replace(year=2027))["balanced"])


class FeesTests(Base):
    def setUp(self):
        from fees.models import FeeItem, FeeStructure, FeeStructureLine
        fs = FeeStructure.objects.create(institution=self.ghs, term=self.term, residence="ALL", due_date=self.term.opens)
        FeeStructureLine.objects.create(structure=fs, item=FeeItem.objects.get(name="Tuition"), amount=Decimal("20000"))
        FeeStructureLine.objects.create(structure=fs, item=FeeItem.objects.get(name="Activity"), amount=Decimal("2000"))
        fb = FeeStructure.objects.create(institution=self.ghs, term=self.term, residence="BOARDER", due_date=self.term.opens)
        FeeStructureLine.objects.create(structure=fb, item=FeeItem.objects.get(name="Boarding"), amount=Decimal("15000"))

    def test_invoice_with_academic_scholarship_waives_tuition_and_boarding_only(self):
        from fees.models import ScholarshipType, Scholarship, Sponsor
        from fees.services import build_invoice, student_balance
        from finance.reports import trial_balance
        s = self.student("GHS/1", residence="BOARDER")
        Scholarship.objects.create(student=s, type=ScholarshipType.objects.get(code="ACADEMIC"),
                                   sponsor=Sponsor.objects.create(name="Bank Foundation"), start_term=self.term)
        inv = build_invoice(s, self.term)
        self.assertEqual(inv.gross, Decimal("37000"))
        self.assertEqual(inv.waivers, Decimal("35000"))  # tuition + boarding, not activity
        self.assertEqual(student_balance(s), Decimal("2000"))
        self.assertTrue(inv.lines.filter(amount__lt=0, scholarship__sponsor__name="Bank Foundation").exists())
        self.assertTrue(trial_balance(timezone.localdate())["balanced"])
        self.assertIsNone(build_invoice(s, self.term), "a second invoice for the same term must not be created")

    def test_sports_scholarship_half_tuition(self):
        from fees.models import ScholarshipType, Scholarship, Sponsor
        from fees.services import build_invoice
        s = self.student("GHS/2")
        Scholarship.objects.create(student=s, type=ScholarshipType.objects.get(code="SPORTS"),
                                   sponsor=Sponsor.objects.create(name="Sports Fund"), start_term=self.term)
        inv = build_invoice(s, self.term)
        self.assertEqual(inv.total, Decimal("12000"))  # 20000 * 50% waived + 2000 activity

    def test_mpesa_confirmation_matches_admission_number_loosely_and_is_idempotent(self):
        from fees.models import MpesaTransaction, Payment
        s = self.student("GHS/2001")
        payload = {"TransID": "SKL1ABC", "TransAmount": "5000.00", "BillRefNumber": "ghs 2001", "MSISDN": "254712345678",
                   "FirstName": "JANE", "TransTime": "20261201093000"}
        c = Client()
        with self.captureOnCommitCallbacks(execute=True):
            r = c.post("/fees/mpesa/confirmation/", json.dumps(payload), content_type="application/json")
        self.assertEqual(r.json()["ResultCode"], 0)
        c.post("/fees/mpesa/confirmation/", json.dumps(payload), content_type="application/json")
        self.assertEqual(Payment.objects.filter(student=s).count(), 1)
        self.assertEqual(MpesaTransaction.objects.get(trans_id="SKL1ABC").payment.amount, Decimal("5000"))
        self.assertTrue(SmsMessage.objects.filter(purpose="fee_receipt").exists())

    def test_unmatched_mpesa_is_kept_for_the_bursar(self):
        from fees.models import MpesaTransaction
        Client().post("/fees/mpesa/confirmation/", json.dumps({"TransID": "X1", "TransAmount": "100", "BillRefNumber": "nobody"}),
                      content_type="application/json")
        t = MpesaTransaction.objects.get(trans_id="X1")
        self.assertIsNone(t.payment)

    @override_settings(MPESA_CALLBACK_TOKEN="secret")
    def test_mpesa_callback_requires_token_when_set(self):
        r = Client().post("/fees/mpesa/confirmation/", "{}", content_type="application/json")
        self.assertEqual(r.status_code, 403)

    def test_arrears_aging_applies_payments_to_oldest_invoice(self):
        from fees.models import FeeItem, Invoice, InvoiceLine
        from fees.services import aging_report, record_payment
        s = self.student("GHS/3")
        today = timezone.localdate()
        old = Invoice.objects.create(number="I1", student=s, term=Term.objects.create(
            year=self.year, number=2, opens=today, closes=today), due_on=today - datetime.timedelta(days=100))
        InvoiceLine.objects.create(invoice=old, item=FeeItem.objects.get(name="Tuition"), amount=Decimal("10000"))
        new = Invoice.objects.create(number="I2", student=s, term=self.term, due_on=today - datetime.timedelta(days=10))
        InvoiceLine.objects.create(invoice=new, item=FeeItem.objects.get(name="Tuition"), amount=Decimal("8000"))
        record_payment(s, Decimal("12000"), "CASH", "C1", notify=False)
        row = aging_report()["rows"][0]
        labels = aging_report()["labels"]
        self.assertEqual(row["total"], Decimal("6000"))
        self.assertEqual(row["buckets"][labels.index("1–30 days")], Decimal("6000"))
        self.assertEqual(row["buckets"][labels.index("Over 90 days")], Decimal("0"))


class TransportTests(Base):
    def setUp(self):
        from gate.models import AuthorizedPickup
        from transport.models import Route, Stop, StudentTransport, Vehicle
        self.attendant = User.objects.create_user("att", password="x", role=Role.TRANSPORT)
        v = Vehicle.objects.create(reg_no="KAA1", make_model="Bus", capacity=30)
        self.route = Route.objects.create(name="R1", vehicle=v, fee_two_way=9000, fee_one_way=5000)
        stop = Stop.objects.create(route=self.route, name="Stop", order=1)
        self.kid = self.student("KG/1", stream=self.kg_stream)
        self.other_kid = self.student("KG/2", stream=self.kg_stream)
        for k in (self.kid, self.other_kid):
            StudentTransport.objects.create(student=k, route=self.route, stop=stop)
        self.mum = AuthorizedPickup.objects.create(student=self.kid, name="Mum", relationship="Mother", phone="0711111111",
                                                   id_number="1", photo="pickups/x.png")
        self.stranger = AuthorizedPickup.objects.create(student=self.other_kid, name="Other", relationship="Uncle",
                                                        phone="0722222222", id_number="2", photo="pickups/y.png")

    def test_kindergarten_child_released_only_to_authorised_adult(self):
        from transport.services import check, start_trip
        trip = start_trip(self.route, "PM")
        check(trip, self.kid, "BOARDED", self.attendant)
        with self.assertRaises(ValidationError):
            check(trip, self.kid, "DROPPED", self.attendant)
        with self.assertRaises(ValidationError):
            check(trip, self.kid, "DROPPED", self.attendant, pickup=self.stranger)
        check(trip, self.kid, "DROPPED", self.attendant, pickup=self.mum)
        self.assertTrue(self.kid.releases.filter(pickup=self.mum, place="BUS").exists())
        self.assertTrue(SmsMessage.objects.filter(purpose="bus", body__contains="Mum").exists())

    def test_ending_morning_trip_flags_missed_bus_in_class_attendance(self):
        from attendance.models import ClassAttendance
        from transport.services import check, end_trip, start_trip
        trip = start_trip(self.route, "AM")
        check(trip, self.kid, "BOARDED", self.attendant)
        flagged = end_trip(trip)
        self.assertEqual(flagged, [self.other_kid])
        att = ClassAttendance.objects.get(student=self.other_kid, date=timezone.localdate())
        self.assertTrue(att.missed_bus)
        self.assertFalse(ClassAttendance.objects.filter(student=self.kid).exists())

    def test_transport_fee_added_to_invoice(self):
        from fees.services import build_invoice
        inv = build_invoice(self.kid, self.term)
        self.assertEqual(inv.lines.get(route=self.route).amount, Decimal("9000"))

    def test_gps_ping_requires_device_token(self):
        c = Client()
        self.assertEqual(c.post("/transport/api/gps/", json.dumps({"lat": -1.2, "lng": 36.8}),
                                content_type="application/json").status_code, 403)
        d = Device.objects.create(name="Tracker", kind="gps", vehicle=self.route.vehicle)
        r = c.post("/transport/api/gps/", json.dumps({"lat": -1.2, "lng": 36.8, "speed": 30}),
                   content_type="application/json", HTTP_X_DEVICE_TOKEN=d.token)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.route.vehicle.pings.count(), 1)


class ApprovalTests(Base):
    def test_bill_above_limit_needs_approved_request_and_two_levels(self):
        from finance.approvals import decide
        from finance.models import Account, SpendRequest, Supplier, SupplierBill
        expense = Account.objects.get(code="5300")
        sup = Supplier.objects.create(name="Grocer")
        bill = SupplierBill(supplier=sup, bill_no="B1", description="Food", amount=Decimal("150000"), account=expense)
        with self.assertRaises(ValidationError):
            bill.full_clean()
        req = SpendRequest.objects.create(requested_by=self.bursar, description="Food", amount=Decimal("150000"), account=expense)
        with self.assertRaises(ValidationError):
            decide(req, self.director, True)  # level 1 belongs to the Principal
        decide(req, self.principal, True)
        req.refresh_from_db()
        self.assertEqual(req.status, "PENDING")  # 150k also needs the Director
        decide(req, self.director, True)
        req.refresh_from_db()
        self.assertEqual(req.status, "APPROVED")
        bill.spend_request = req
        bill.full_clean()

    def test_cannot_approve_own_request(self):
        from finance.approvals import decide
        from finance.models import Account, SpendRequest
        req = SpendRequest.objects.create(requested_by=self.principal, description="X", amount=Decimal("30000"),
                                          account=Account.objects.get(code="5900"))
        with self.assertRaises(ValidationError):
            decide(req, self.principal, True)


class AccessTests(Base):
    def test_discipline_visible_to_principal_and_deputy_only(self):
        s = self.student("GHS/9")
        DisciplineRecord.objects.create(student=s, category="Lateness", description="Late")
        deputy = User.objects.create_user("dep", password="x", role=Role.DEPUTY, institution=self.ghs)
        for u, code in [(self.principal, 200), (deputy, 200), (self.director, 403), (self.teacher, 403), (self.bursar, 403)]:
            c = Client()
            c.force_login(u)
            self.assertEqual(c.get("/admin/students/disciplinerecord/").status_code, code, u.username)

    def test_money_records_need_the_role_permission(self):
        """Read-only money screens once skipped the role check: any staff member could list the ledger."""
        from core.roles import setup_groups, sync_user
        setup_groups()
        for role, name in [(Role.GATE, "gate1"), (Role.STORE, "store1"), (Role.TEACHER, "teach2")]:
            u = User.objects.create_user(name, password="x", role=role, is_staff=True, institution=self.ghs)
            sync_user(u)
            c = Client()
            c.force_login(u)
            for url in ["/admin/finance/journalentry/", "/admin/finance/journalentry/add/",
                        "/admin/boarding/pocketmoneytransaction/", "/admin/fees/lunchtransaction/", "/admin/fees/payment/"]:
                self.assertEqual(c.get(url).status_code, 403, f"{name} {url}")
        sync_user(self.bursar)
        c = Client()
        c.force_login(self.bursar)
        self.assertEqual(c.get("/admin/finance/journalentry/").status_code, 200)

    def test_links_and_buttons_shown_only_to_people_they_work_for(self):
        from core.permissions import can_open
        from core.roles import setup_groups, sync_user
        from hr.models import PayrollRun
        setup_groups()
        hr = User.objects.create_user("hr2", password="x", role=Role.HR, is_staff=True)
        deputy = User.objects.create_user("dep2", password="x", role=Role.DEPUTY, is_staff=True, institution=self.ghs)
        for u in (hr, deputy, self.bursar):
            sync_user(u)
        self.assertTrue(can_open(self.bursar, "/fees/pay/"))
        self.assertFalse(can_open(deputy, "/fees/pay/"))
        self.assertFalse(can_open(deputy, "/admin/fees/mpesatransaction/?payment__isempty=1"))
        self.assertTrue(can_open(deputy, "/admin/hr/leaverequest/add/"))
        self.assertFalse(can_open(deputy, "/admin/finance/spendrequest/add/"))
        # Payroll: HR generates, the bursar approves; each sees only their own button.
        run = PayrollRun.objects.create(year=2026, month=1)
        c = Client()
        c.force_login(hr)
        page = c.get(f"/hr/payroll/{run.pk}/").content.decode()
        self.assertIn('value="generate"', page)
        c.force_login(self.bursar)
        page = c.get(f"/hr/payroll/{run.pk}/").content.decode()
        self.assertNotIn('value="generate"', page)
        # A deputy's fees page has no "Record a payment" button they could not use.
        c.force_login(deputy)
        self.assertNotContains(c.get("/fees/"), "Record a payment")

    def test_demo_sign_in_buttons_only_in_demo_mode(self):
        from django.test import override_settings
        User.objects.filter(pk=self.principal.pk).update(password="")
        self.principal.set_password("demo1234")
        self.principal.save()
        with override_settings(DEMO_MODE=False):
            r = Client().get("/accounts/login/")
            self.assertNotContains(r, "Try it as")
            self.assertNotContains(r, 'value="principal"')
        with override_settings(DEMO_MODE=True):
            c = Client()
            r = c.get("/accounts/login/")
            self.assertContains(r, "Try it as")
            self.assertContains(r, 'value="principal"')
            r = c.post("/accounts/login/", {"username": "principal", "password": "demo1234"})
            self.assertRedirects(r, "/", fetch_redirect_response=False)
            self.assertNotContains(c.get("/"), "Try it as")

    def test_admit_student_directly(self):
        from students.models import Subject
        Subject.objects.create(institution=self.ghs, name="English", code="ENG", compulsory=True)
        c = Client()
        c.force_login(self.principal)
        self.assertEqual(c.get("/students/admit/").status_code, 200)
        data = {"first_name": "Neema", "last_name": "Achieng", "gender": "F", "stream": self.f3_stream.pk,
                "residence": "DAY", "takes_lunch": "on", "admitted_on": "2026-01-06", "guardian_name": "Mary Achieng",
                "guardian_relationship": "Mother", "guardian_phone": "0722000111", "data_consent": "on"}
        r = c.post("/students/admit/", data)
        s = Student.objects.get(first_name="Neema")
        self.assertRedirects(r, f"/students/{s.pk}/")
        self.assertEqual(s.institution, self.ghs)
        self.assertTrue(s.admission_no.startswith("GHS/"))
        self.assertEqual(list(s.subjects.values_list("code", flat=True)), ["ENG"])
        self.assertTrue(hasattr(s, "lunch_account"))
        self.assertEqual(s.consent_given_by, "Mary Achieng")
        # A sibling with the same parent phone shares the guardian; a chosen admission number is kept.
        r = c.post("/students/admit/", {**data, "first_name": "Baraka", "gender": "M", "admission_no": "GHS/777"})
        sib = Student.objects.get(admission_no="GHS/777")
        self.assertEqual(sib.guardians.get(), s.guardians.get())
        # Duplicate admission numbers are refused.
        r = c.post("/students/admit/", {**data, "first_name": "Imani", "admission_no": "ghs/777"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Student.objects.filter(first_name="Imani").exists())
        # A deputy admits only into their own institution; teachers cannot admit.
        deputy = User.objects.create_user("dep_kg", password="x", role=Role.DEPUTY, institution=self.kg)
        c.force_login(deputy)
        r = c.post("/students/admit/", {**data, "first_name": "Zuri"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Student.objects.filter(first_name="Zuri").exists())
        r = c.post("/students/admit/", {**data, "first_name": "Zuri", "stream": self.kg_stream.pk})
        self.assertEqual(Student.objects.get(first_name="Zuri").institution, self.kg)
        c.force_login(self.teacher)
        self.assertEqual(c.get("/students/admit/").status_code, 403)

    def test_hr_adds_staff_and_logins_but_cannot_promote_anyone(self):
        from core.roles import setup_groups, sync_user
        from hr.models import Staff
        setup_groups()
        hr = User.objects.create_user("hr", password="x", role=Role.HR, is_staff=True)
        sync_user(hr)
        sync_user(self.director)
        c = Client()
        c.force_login(hr)
        r = c.post("/admin/hr/staff/add/", {
            "staff_no": "ST900", "first_name": "Wanjiru", "last_name": "Otieno", "gender": "F", "category": "SUBORDINATE",
            "employer": "BOM", "job_title": "cook", "new_pin": "4321", "active": "on", "basic_salary": "18000",
            "date_joined": "2026-01-05",
            "documents-TOTAL_FORMS": 0, "documents-INITIAL_FORMS": 0, "pay_items-TOTAL_FORMS": 0, "pay_items-INITIAL_FORMS": 0})
        self.assertEqual(r.status_code, 302, r.context and [r.context["adminform"].form.errors, [(f.formset.prefix, f.formset.non_form_errors(), f.formset.errors) for f in r.context["inline_admin_formsets"]]])
        self.assertTrue(Staff.objects.filter(staff_no="ST900").exists())

        form = c.get("/admin/core/user/add/").content.decode()
        self.assertNotIn('value="DIRECTOR"', form)
        self.assertNotIn("is_superuser", form)
        r = c.post("/admin/core/user/add/", {"username": "cook1", "password1": "Strong-pass-123", "password2": "Strong-pass-123",
                                             "role": "TEACHER", "usable_password": "true"})
        self.assertEqual(r.status_code, 302)
        r = c.post("/admin/core/user/add/", {"username": "boss", "password1": "Strong-pass-123", "password2": "Strong-pass-123",
                                             "role": "DIRECTOR", "usable_password": "true"})
        self.assertEqual(r.status_code, 200)  # form error: not an allowed role
        self.assertFalse(User.objects.filter(username="boss").exists())
        # HR cannot edit, reset or delete leadership accounts, nor make itself a superuser.
        self.assertEqual(c.post(f"/admin/core/user/{self.director.pk}/password/",
                                {"password1": "Hijack-123!", "password2": "Hijack-123!"}).status_code, 403)
        self.assertEqual(c.post(f"/admin/core/user/{self.director.pk}/delete/", {"post": "yes"}).status_code, 403)
        c.post(f"/admin/core/user/{hr.pk}/change/", {"username": "hr", "role": "HR", "is_superuser": "on", "is_active": "on",
                                                     "date_joined_0": "2026-01-01", "date_joined_1": "00:00:00"})
        hr.refresh_from_db()
        self.assertFalse(hr.is_superuser)

    def test_parent_sees_only_own_children(self):
        mine, other = self.student("GHS/10"), self.student("GHS/11")
        parent = User.objects.create_user("p", password="x", role=Role.PARENT)
        g = mine.guardians.first()
        g.user = parent
        g.save()
        c = Client()
        c.force_login(parent)
        self.assertEqual(c.get(f"/fees/statement/{mine.pk}/").status_code, 200)
        self.assertEqual(c.get(f"/fees/statement/{other.pk}/").status_code, 403)
        self.assertEqual(c.get(f"/portal/child/{other.pk}/").status_code, 403)
        self.assertEqual(c.get("/admin/").status_code, 302)  # parents have no back-office access

    def test_deputy_cannot_open_other_institutions_student(self):
        kg_kid = self.student("KG/50", stream=self.kg_stream)
        deputy = User.objects.create_user("dep2", password="x", role=Role.DEPUTY, institution=self.ghs)
        c = Client()
        c.force_login(deputy)
        self.assertEqual(c.get(f"/students/{kg_kid.pk}/").status_code, 403)

    def test_audit_log_records_who_changed_what(self):
        s = self.student("GHS/12")
        c = Client()
        c.force_login(self.principal)
        from core.middleware import _state
        _state.user = self.principal
        s.residence = "BOARDER"
        s.save()
        _state.user = None
        entry = AuditLog.objects.filter(model="students.Student", action="update", object_id=str(s.pk)).latest("timestamp")
        self.assertEqual(entry.user, self.principal)
        self.assertEqual(entry.changes["residence"], ["DAY", "BOARDER"])


class AttendanceAndAcademicsTests(Base):
    def test_absence_sms_sent_once_per_day(self):
        from attendance.services import save_class_attendance
        s = self.student("GHS/20")
        save_class_attendance(self.f3_stream, timezone.localdate(), {s.pk: "A"}, self.teacher)
        save_class_attendance(self.f3_stream, timezone.localdate(), {s.pk: "A"}, self.teacher)
        self.assertEqual(SmsMessage.objects.filter(purpose="absence").count(), 1)

    def test_ranking_and_grading(self):
        from academics.models import Exam, Mark
        from academics.services import exam_results, rank
        self.assertEqual(rank({"a": 90, "b": 80, "c": 80, "d": 70}), {"a": 1, "b": 2, "c": 2, "d": 4})
        subj = Subject.objects.create(institution=self.ghs, code="MAT", name="Mathematics")
        ex = Exam.objects.create(name="End", term=self.term, institution=self.ghs, out_of=100)
        ex.grades.add(self.f3)
        a, b = self.student("GHS/30"), self.student("GHS/31")
        Mark.objects.create(exam=ex, student=a, subject=subj, score=Decimal("82"))
        Mark.objects.create(exam=ex, student=b, subject=subj, score=Decimal("55"))
        rows = exam_results(ex, [a, b])
        self.assertEqual([r["student"] for r in rows], [a, b])
        self.assertEqual(rows[0]["grade"].label, "A")
        self.assertEqual(rows[1]["grade"].label, "C+")

    def test_teacher_cannot_enter_marks_for_unallocated_subject(self):
        from academics.models import Exam, TeacherAllocation
        subj = Subject.objects.create(institution=self.ghs, code="BIO", name="Biology")
        ex = Exam.objects.create(name="End", term=self.term, institution=self.ghs)
        c = Client()
        c.force_login(self.teacher)
        url = f"/academics/marks/{ex.pk}/{self.f3_stream.pk}/{subj.pk}/"
        self.assertEqual(c.get(url).status_code, 403)
        TeacherAllocation.objects.create(year=self.year, teacher=self.teacher, subject=subj, stream=self.f3_stream)
        self.assertEqual(c.get(url).status_code, 200)

    def test_report_card_renders(self):
        s = self.student("GHS/40")
        c = Client()
        c.force_login(self.teacher)
        r = c.get(f"/academics/reports/{self.term.pk}/{self.f3_stream.pk}/")
        self.assertContains(r, s.full_name)

    def test_report_cards_download_as_pdf(self):
        s, other = self.student("GHS/41"), self.student("GHS/42")
        c = Client()
        c.force_login(self.teacher)
        base = f"/academics/reports/{self.term.pk}/{self.f3_stream.pk}/"
        r = c.get(base + "pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "application/pdf")
        self.assertIn("attachment;", r["Content-Disposition"])
        self.assertTrue(r.content.startswith(b"%PDF"))
        r = c.get(f"{base}{s.pk}/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("ghs41", r["Content-Disposition"])
        # A teacher from another institution cannot download this class.
        outsider = User.objects.create_user("kgteacher", password="x", role=Role.TEACHER, institution=self.kg)
        c.force_login(outsider)
        self.assertEqual(c.get(base + "pdf/").status_code, 403)
        # Parents download only their own child's card.
        parent = User.objects.create_user("p", password="x", role=Role.PARENT)
        g = s.guardians.first()
        g.user = parent
        g.save()
        c.force_login(parent)
        r = c.get(f"/portal/child/{s.pk}/report/{self.term.pk}/pdf/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(c.get(f"/portal/child/{other.pk}/report/{self.term.pk}/pdf/").status_code, 403)


class BoardingAndHrTests(Base):
    def test_pocket_money_cannot_overdraw_or_exceed_daily_limit(self):
        from boarding.models import PocketMoneyAccount, PocketMoneyTransaction
        s = self.student("GHS/50", residence="BOARDER")
        acct = PocketMoneyAccount.objects.create(student=s, daily_limit=Decimal("300"))
        PocketMoneyTransaction.objects.create(account=acct, kind="DEPOSIT", amount=Decimal("500"))
        with self.assertRaises(ValidationError):
            PocketMoneyTransaction(account=acct, kind="WITHDRAWAL", amount=Decimal("600")).full_clean()
        with self.assertRaises(ValidationError):
            PocketMoneyTransaction(account=acct, kind="WITHDRAWAL", amount=Decimal("350")).full_clean()
        PocketMoneyTransaction(account=acct, kind="WITHDRAWAL", amount=Decimal("200")).full_clean()

    def test_biometric_clock_in_then_out(self):
        from hr.models import Staff, StaffAttendance
        Staff.objects.create(staff_no="G1", first_name="G", last_name="D", gender="M", category="SUBORDINATE",
                             employer="BOM", job_title="guard", biometric_id="77")
        d = Device.objects.create(name="Gate clock", kind="biometric")
        c = Client()
        self.assertEqual(c.post("/hr/api/biometric/", "{}", content_type="application/json").status_code, 403)
        now = timezone.localtime()
        for t in (now.replace(hour=7, minute=0), now.replace(hour=17, minute=0)):
            r = c.post("/hr/api/biometric/", json.dumps({"biometric_id": "77", "timestamp": t.isoformat()}),
                       content_type="application/json", HTTP_X_DEVICE_TOKEN=d.token)
            self.assertEqual(r.status_code, 200)
        a = StaffAttendance.objects.get()
        self.assertEqual(timezone.localtime(a.clock_in).hour, 7)
        self.assertEqual(timezone.localtime(a.clock_out).hour, 17)

    def test_exeat_approval_issues_gate_pass(self):
        from boarding.models import Exeat
        from boarding.services import approve_exeat
        s = self.student("GHS/60", residence="BOARDER")
        now = timezone.now()
        e = Exeat.objects.create(student=s, reason="Medical", leave_at=now, return_by=now + datetime.timedelta(days=1))
        approve_exeat(e, self.principal)
        self.assertTrue(e.gate_pass.is_valid_now)

    def test_retention_dry_run_changes_nothing(self):
        s = self.student("GHS/70")
        s.status, s.left_on, s.medical_notes = "LEFT", datetime.date(2015, 1, 1), "Asthma"
        s.save()
        call_command("apply_retention", "--dry-run", verbosity=0)
        s.refresh_from_db()
        self.assertEqual(s.medical_notes, "Asthma")
        call_command("apply_retention", verbosity=0)
        s.refresh_from_db()
        self.assertEqual(s.medical_notes, "")


class LunchTests(Base):
    def setUp(self):
        from fees.models import LunchPrice
        LunchPrice.objects.create(institution=self.kg, daily_price=Decimal("100"), effective_from=self.term.opens)
        self.kid = self.student("KG/1", stream=self.kg_stream)
        self.kid.takes_lunch = True
        self.kid.save()

    def test_lunch_charged_once_per_day_and_ledger_balances(self):
        from fees.lunch import charge, reverse, topup
        from finance.models import Account, JournalLine
        from finance.reports import trial_balance
        today = timezone.localdate()
        with self.captureOnCommitCallbacks(execute=True):
            topup(self.kid, 1000, "CASH", "C1", notify=False)
            self.assertIsNotNone(charge(self.kid, today))
            self.assertIsNone(charge(self.kid, today))  # a second serving the same day is not charged
        self.assertEqual(self.kid.lunch_account.balance, Decimal("900"))
        with self.captureOnCommitCallbacks(execute=True):
            reverse(self.kid, today)
        self.assertEqual(self.kid.lunch_account.balance, Decimal("1000"))
        held = Account.objects.get(code="2110")
        lines = JournalLine.objects.filter(account=held)
        self.assertEqual(sum(l.credit - l.debit for l in lines), Decimal("1000"))
        self.assertTrue(trial_balance(today)["balanced"])

    def test_only_students_marked_present_are_charged(self):
        from attendance.models import ClassAttendance
        from fees.lunch import charge_present, lunch_students
        absent = self.student("KG/2", stream=self.kg_stream)
        absent.takes_lunch = True
        absent.save()
        packed = self.student("KG/3", stream=self.kg_stream)  # brings packed lunch
        today = timezone.localdate()
        for s, st in [(self.kid, "P"), (absent, "A"), (packed, "P")]:
            ClassAttendance.objects.create(student=s, stream=self.kg_stream, date=today, status=st)
        self.assertEqual(charge_present(lunch_students(Student.objects.all()), today), 1)
        self.assertEqual(self.kid.lunch_account.balance, Decimal("-100"))
        self.assertFalse(hasattr(Student.objects.get(pk=absent.pk), "lunch_account"))

    def test_no_credit_setting_refuses_lunch_on_empty_account(self):
        from core.models import SchoolSetting
        from fees.lunch import charge
        SchoolSetting.objects.filter(key="LUNCH_ALLOW_CREDIT").update(value="0")
        with self.assertRaises(ValueError):
            charge(self.kid)

    def test_mpesa_with_lunch_account_goes_to_lunch_not_fees(self):
        from fees.models import MpesaTransaction, Payment
        payload = {"TransID": "LUN1", "TransAmount": "500.00", "BillRefNumber": "lunch kg1", "MSISDN": "254712345678",
                   "TransTime": "20261201093000"}
        with self.captureOnCommitCallbacks(execute=True):
            Client().post("/fees/mpesa/confirmation/", json.dumps(payload), content_type="application/json")
        t = MpesaTransaction.objects.get(trans_id="LUN1")
        self.assertIsNone(t.payment)
        self.assertEqual(t.lunch_topup.amount, Decimal("500"))
        self.assertFalse(Payment.objects.filter(student=self.kid).exists())
        self.assertEqual(self.kid.lunch_account.balance, Decimal("500"))

    def test_low_balance_sms_sent_once_when_crossing_two_days(self):
        from fees.lunch import charge, topup
        topup(self.kid, 300, "CASH", notify=False)
        d = timezone.localdate()
        charge(self.kid, d - datetime.timedelta(days=2))  # 300 -> 200: not yet below two days
        charge(self.kid, d - datetime.timedelta(days=1))  # 200 -> 100: below, SMS
        charge(self.kid, d)  # 100 -> 0: already below, no repeat
        self.assertEqual(SmsMessage.objects.filter(purpose="lunch_low").count(), 1)

    def test_lunch_page_serve_and_parent_portal(self):
        from fees.lunch import topup
        topup(self.kid, 500, "CASH", notify=False)
        c = Client()
        c.force_login(self.bursar)
        r = c.get("/fees/lunch/")
        self.assertEqual(r.status_code, 200)
        parent = User.objects.create_user("p", password="x", role=Role.PARENT)
        g = self.kid.guardians.first()
        g.user = parent
        g.save()
        c.force_login(parent)
        r = c.get(f"/portal/child/{self.kid.pk}/")
        self.assertContains(r, "Lunch account")
        self.assertContains(c.get(f"/portal/child/{self.kid.pk}/pay/?for=LUNCH"), "LUNCH KG/1")
