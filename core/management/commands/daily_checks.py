"""Run once a day (e.g. Windows Task Scheduler or cron at 06:00): sends expiry, overdue and stock alerts."""
import datetime

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from core.models import Notification, Role, SchoolSetting, User


def notify(roles, title, body, link=""):
    for u in User.objects.filter(role__in=roles, is_active=True):
        if not Notification.objects.filter(user=u, title=title, created__date=timezone.localdate()).exists():
            Notification.objects.create(user=u, title=title, body=body, link=link)


class Command(BaseCommand):
    help = "Send daily alerts: expiring staff documents and vehicle papers, service due, overdue exeats and books, low stock."

    def handle(self, *args, **opts):
        from boarding.models import Exeat
        from hr.models import StaffDocument
        from operations.models import Loan, StoreItem
        from transport.models import Vehicle

        today = timezone.localdate()
        days = int(SchoolSetting.get("DOC_EXPIRY_ALERT_DAYS", "30"))
        soon = today + datetime.timedelta(days=days)
        count = 0

        docs = StaffDocument.objects.filter(expires_on__isnull=False, expires_on__lte=soon, staff__active=True).select_related("staff")
        if docs:
            body = "; ".join(f"{d.staff.full_name} {d.get_doc_type_display()} {d.expires_on:%d %b %Y}" for d in docs[:20])
            notify([Role.HR, Role.PRINCIPAL], f"{docs.count()} staff document(s) expiring or expired", body, "/hr/documents/")
            driver_docs = docs.filter(doc_type__in=["LICENCE", "PSV"])
            if driver_docs:
                notify([Role.TRANSPORT], f"{driver_docs.count()} driver licence/PSV badge(s) expiring",
                       "; ".join(f"{d.staff.full_name} {d.get_doc_type_display()} {d.expires_on:%d %b}" for d in driver_docs),
                       "/hr/documents/")
            count += 1

        vehicles = Vehicle.objects.filter(active=True).filter(Q(insurance_expiry__lte=soon) | Q(inspection_expiry__lte=soon))
        if vehicles:
            notify([Role.TRANSPORT, Role.PRINCIPAL, Role.BURSAR], f"{vehicles.count()} vehicle(s): insurance or inspection due",
                   "; ".join(f"{v.reg_no} insurance {v.insurance_expiry or '—'}, inspection {v.inspection_expiry or '—'}" for v in vehicles),
                   "/transport/")
            count += 1
        due = [v for v in Vehicle.objects.filter(active=True) if v.service_due]
        if due:
            notify([Role.TRANSPORT], f"{len(due)} vehicle(s) due for service",
                   "; ".join(f"{v.reg_no} at {v.odometer_km} km (service at {v.next_service_km})" for v in due), "/transport/")
            count += 1

        overdue = [e for e in Exeat.objects.filter(status="OUT").select_related("student") if e.overdue]
        if overdue:
            notify([Role.DEPUTY, Role.PRINCIPAL, Role.MATRON], f"{len(overdue)} student(s) overdue from exeat",
                   "; ".join(f"{e.student} due back {timezone.localtime(e.return_by):%d %b %H:%M}" for e in overdue),
                   "/boarding/")
            count += 1

        late = Loan.objects.filter(returned_on__isnull=True, due_on__lt=today).count()
        if late:
            notify([Role.LIBRARIAN], f"{late} library book(s) overdue", "", "/admin/operations/loan/?returned_on__isempty=1")
            count += 1

        low = [i for i in StoreItem.objects.all() if i.below_reorder]
        if low:
            notify([Role.STORE, Role.BURSAR], f"{len(low)} store item(s) at or below reorder level",
                   "; ".join(f"{i.name}: {i.quantity} {i.unit}" for i in low[:20]), "/admin/operations/storeitem/")
            count += 1

        self.stdout.write(self.style.SUCCESS(f"Daily checks done: {count} alert group(s) sent."))
