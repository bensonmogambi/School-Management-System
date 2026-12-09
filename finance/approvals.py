"""Approval workflow: spending at or above the lowest approval limit needs an approved spend request."""
from django.core.exceptions import ValidationError
from django.utils import timezone

from core.models import Notification, Role, User

from .models import ApprovalDecision, ApprovalRule


def approval_threshold():
    rule = ApprovalRule.objects.order_by("min_amount").first()
    return rule.min_amount if rule else None


def require_approval(amount, spend_request, what="This payment"):
    """Raise ValidationError if this amount needs approval and does not have it."""
    threshold = approval_threshold()
    if threshold is None or amount is None or amount < threshold:
        return
    if spend_request is None:
        raise ValidationError(f"{what} is {amount}, at or above the approval limit of {threshold}. "
                              f"Attach an approved spend request.")
    if spend_request.status not in ("APPROVED", "SPENT"):
        raise ValidationError(f"Spend request '{spend_request}' is not approved yet.")
    if amount > spend_request.amount:
        raise ValidationError(f"Amount {amount} is more than the approved {spend_request.amount}.")


def notify_next_approver(req):
    rule = req.next_rule()
    if not rule:
        return
    for u in User.objects.filter(role=rule.approver_role, is_active=True):
        Notification.objects.create(user=u, title="Spending approval needed",
                                    body=f"{req.description}: {req.amount} (requested by {req.requested_by})",
                                    link="/finance/approvals/")


def decide(req, user, approved, comment=""):
    rule = req.next_rule()
    if rule is None:
        raise ValidationError("Nothing left to approve on this request.")
    if not (user.is_superuser or user.role == rule.approver_role or user.role == Role.ADMIN):
        raise ValidationError(f"Level {rule.level} must be decided by {Role(rule.approver_role).label}.")
    if req.requested_by_id == user.pk and not user.is_superuser:
        raise ValidationError("You cannot approve your own request.")
    ApprovalDecision.objects.create(request=req, level=rule.level, decided_by=user, approved=approved, comment=comment)
    if not approved:
        req.status = "REJECTED"
    elif req.next_rule() is None:
        req.status = "APPROVED"
    req.save(update_fields=["status"])
    if req.status == "PENDING":
        notify_next_approver(req)
    else:
        Notification.objects.create(user=req.requested_by, title=f"Spend request {req.get_status_display().lower()}",
                                    body=f"{req.description}: {req.amount}. {comment}".strip())
    return req
