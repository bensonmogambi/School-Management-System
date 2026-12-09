"""Post money records to the ledger as soon as they are saved, wherever they are entered from."""
from django.db import transaction
from django.db.models.signals import post_save

from . import posting


def _hook(model, fn):
    def handler(sender, instance, created, **kwargs):
        if getattr(instance, "posted", True):
            return
        transaction.on_commit(lambda: fn(type(instance).objects.get(pk=instance.pk)))
    post_save.connect(handler, sender=model, weak=False, dispatch_uid=f"post_{model.__name__}")


def _mark_spent(sender, instance, **kwargs):
    req = getattr(instance, "spend_request", None)
    if req and req.status == "APPROVED":
        type(req).objects.filter(pk=req.pk).update(status="SPENT")


def _vehicle_odometer(sender, instance, **kwargs):
    v = instance.vehicle
    changed = []
    if instance.odometer_km and instance.odometer_km > v.odometer_km:
        v.odometer_km = instance.odometer_km
        changed.append("odometer_km")
    if getattr(instance, "kind", None) == "SERVICE":
        v.last_service_date, v.last_service_km = instance.date, instance.odometer_km
        changed += ["last_service_date", "last_service_km"]
    if changed:
        v.save(update_fields=changed)


def connect():
    from boarding.models import PocketMoneyTransaction
    from fees.models import LunchTransaction, Payment
    from transport.models import FuelLog, MaintenanceLog

    from .models import DirectExpense, OtherIncome, PettyCashVoucher, SupplierBill, SupplierPayment

    _hook(Payment, posting.post_payment)
    _hook(SupplierBill, posting.post_supplier_bill)
    _hook(SupplierPayment, posting.post_supplier_payment)
    _hook(PettyCashVoucher, posting.post_petty_voucher)
    _hook(OtherIncome, posting.post_other_income)
    _hook(DirectExpense, posting.post_direct_expense)
    _hook(FuelLog, posting.post_fuel)
    _hook(MaintenanceLog, posting.post_maintenance)
    _hook(PocketMoneyTransaction, posting.post_pocket_money)
    _hook(LunchTransaction, posting.post_lunch)
    for m in (SupplierBill, PettyCashVoucher, DirectExpense):
        post_save.connect(_mark_spent, sender=m, weak=False, dispatch_uid=f"spent_{m.__name__}")
    for m in (FuelLog, MaintenanceLog):
        post_save.connect(_vehicle_odometer, sender=m, weak=False, dispatch_uid=f"odo_{m.__name__}")
