import datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from academics.models import Homework, Mark
from academics.pdf import pdf_filename, report_cards_pdf
from academics.views import pdf_response
from academics.services import term_report
from attendance.models import ClassAttendance
from core.models import Role, Term
from core.permissions import role_required
from fees import mpesa
from fees.services import student_balance
from students.models import Student
from transport.models import BusCheck

parent_required = role_required(Role.PARENT)


def _children(user):
    return Student.objects.filter(guardians__user=user).select_related("institution", "stream__grade").distinct()


def _child(user, pk):
    child = _children(user).filter(pk=pk).first()
    if not child:
        raise PermissionDenied
    return child


@parent_required
def portal_home(request):
    today = timezone.localdate()
    kids = []
    for c in _children(request.user):
        att = ClassAttendance.objects.filter(student=c, date=today).first()
        bus = BusCheck.objects.filter(student=c, trip__date=today).select_related("trip").order_by("-at").first()
        kids.append({"c": c, "att": att, "balance": student_balance(c), "bus": bus,
                     "pocket": getattr(c, "pocket_money", None), "lunch": getattr(c, "lunch_account", None)})
    return render(request, "portal/home.html", {"title": "My children", "kids": kids, "today": today,
                                                "notes": request.user.notifications.all()[:8]})


@parent_required
def child(request, pk):
    c = _child(request.user, pk)
    since = timezone.localdate() - datetime.timedelta(days=30)
    attendance = ClassAttendance.objects.filter(student=c, date__gte=since).order_by("-date")
    terms = Term.objects.filter(exams__marks__student=c).distinct()
    homework = Homework.objects.filter(stream=c.stream, due_on__gte=timezone.localdate()).select_related("subject") if c.stream_id else []
    return render(request, "portal/child.html", {
        "title": c.full_name, "c": c, "attendance": attendance, "terms": terms, "homework": homework,
        "balance": student_balance(c), "present": attendance.filter(status__in=["P", "L"]).count(),
        "bus_today": BusCheck.objects.filter(student=c, trip__date=timezone.localdate()).select_related("trip__route"),
        "transport": c.transport.filter(active=True).select_related("route", "stop").first(),
        "pocket": getattr(c, "pocket_money", None), "payments": c.payments.all()[:10],
        "lunch": getattr(c, "lunch_account", None),
        "lunch_history": c.lunch_account.transactions.all()[:15] if hasattr(c, "lunch_account") else []})


@parent_required
def report(request, pk, term_id):
    c = _child(request.user, pk)
    term = get_object_or_404(Term, pk=term_id)
    return render(request, "portal/report.html", {"title": f"Report card: {term}", "r": term_report(c, term)})


@parent_required
def report_pdf(request, pk, term_id):
    c = _child(request.user, pk)
    term = get_object_or_404(Term, pk=term_id)
    return pdf_response(report_cards_pdf([term_report(c, term)], title=f"Report card: {c.full_name}, {term}"),
                        pdf_filename("report", c.admission_no, c.full_name, term))


@parent_required
def pay(request, pk):
    c = _child(request.user, pk)
    balance = student_balance(c)
    if request.method == "POST":
        if not mpesa.configured():
            messages.error(request, "Online payment is not set up yet. Please use the Paybill instructions below.")
            return redirect("portal_pay", pk)
        try:
            amount = Decimal(request.POST.get("amount", ""))
            purpose = "LUNCH" if request.POST.get("purpose") == "LUNCH" else "FEES"
            req = mpesa.stk_push(c, request.POST.get("phone", ""), amount, purpose)
            if req.status == "sent":
                messages.success(request, "Check your phone and enter your M-Pesa PIN to complete the payment. "
                                          "The receipt will appear here and by SMS.")
            else:
                messages.error(request, "M-Pesa did not accept the request. Please try again or use Paybill.")
        except (InvalidOperation, ValueError) as e:
            messages.error(request, str(e) or "Enter a valid amount.")
        except Exception:
            messages.error(request, "Could not reach M-Pesa. Please try again or use Paybill.")
        return redirect("portal_pay", pk)
    guardian = c.guardians.filter(user=request.user).first()
    return render(request, "portal/pay.html", {"title": f"Pay fees: {c.first_name}", "c": c, "balance": balance,
                                               "online": mpesa.configured(), "shortcode": settings.MPESA_SHORTCODE,
                                               "phone": guardian.phone if guardian else "",
                                               "lunch": getattr(c, "lunch_account", None),
                                               "purpose": request.GET.get("for", "FEES")})
