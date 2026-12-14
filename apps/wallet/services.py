import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.common.exceptions import BusinessError
from apps.wallet.models import Recharge, Wallet, WalletTransaction


class InsufficientBalance(BusinessError):
    default_detail = "Insufficient wallet balance."
    default_code = "insufficient_balance"


def _validate_amount(amount):
    amount = Decimal(amount)
    if amount <= 0:
        raise BusinessError("Amount must be greater than zero.", code="invalid_amount")
    return amount


def _locked_wallet(user):
    wallet, _ = Wallet.objects.get_or_create(user=user)
    return Wallet.objects.select_for_update().get(pk=wallet.pk)


@transaction.atomic
def credit(user, amount, description=""):
    amount = _validate_amount(amount)
    wallet = _locked_wallet(user)
    wallet.balance += amount
    wallet.save(update_fields=["balance", "updated_at"])
    WalletTransaction.objects.create(
        wallet=wallet,
        txn_type=WalletTransaction.Type.CREDIT,
        amount=amount,
        balance_after=wallet.balance,
        description=description,
    )
    return wallet


@transaction.atomic
def debit(user, amount, description=""):
    amount = _validate_amount(amount)
    wallet = _locked_wallet(user)
    if wallet.balance < amount:
        raise InsufficientBalance()
    wallet.balance -= amount
    wallet.save(update_fields=["balance", "updated_at"])
    WalletTransaction.objects.create(
        wallet=wallet,
        txn_type=WalletTransaction.Type.DEBIT,
        amount=amount,
        balance_after=wallet.balance,
        description=description,
    )
    return wallet


def initiate_recharge(user, amount, idempotency_key=None):
    """Returns (recharge, created). A repeated idempotency key returns the original."""
    amount = _validate_amount(amount)

    if idempotency_key:
        existing = Recharge.objects.filter(user=user, idempotency_key=idempotency_key).first()
        if existing:
            return _replay(existing, amount), False

    try:
        with transaction.atomic():
            recharge = Recharge.objects.create(
                user=user,
                amount=amount,
                idempotency_key=idempotency_key or None,
                reference=f"RCH-{uuid.uuid4().hex[:16].upper()}",
            )
    except IntegrityError:
        # Two requests with the same key raced; the other one won.
        existing = Recharge.objects.get(user=user, idempotency_key=idempotency_key)
        return _replay(existing, amount), False
    return recharge, True


def _replay(recharge, amount):
    if recharge.amount != amount:
        raise BusinessError(
            "Idempotency-Key was already used with a different amount.",
            code="idempotency_key_mismatch",
        )
    return recharge


def expire_pending_recharges(reference=None, now=None):
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=settings.RECHARGE_EXPIRY_MINUTES)
    stale = Recharge.objects.filter(status=Recharge.Status.PENDING, created_at__lt=cutoff)
    if reference:
        stale = stale.filter(reference=reference)
    # A single conditional UPDATE: a recharge that a callback is completing
    # right now is no longer pending once its lock is released, so it is skipped.
    return stale.update(status=Recharge.Status.FAILED, completed_at=now)


def process_recharge_callback(reference, status):
    expire_pending_recharges(reference=reference)

    with transaction.atomic():
        try:
            recharge = Recharge.objects.select_for_update().get(reference=reference)
        except Recharge.DoesNotExist:
            raise BusinessError("Unknown recharge reference.", code="recharge_not_found")

        # Gateways retry callbacks. Only a pending recharge can change state,
        # so a repeated success never credits the wallet twice.
        if recharge.status != Recharge.Status.PENDING:
            if recharge.status != status:
                raise BusinessError(
                    f"Recharge is already {recharge.status}.", code="recharge_already_processed"
                )
            return recharge

        if status == Recharge.Status.SUCCESS:
            credit(recharge.user, recharge.amount, f"Recharge {recharge.reference}")

        recharge.status = status
        recharge.completed_at = timezone.now()
        recharge.save(update_fields=["status", "completed_at"])
        return recharge
