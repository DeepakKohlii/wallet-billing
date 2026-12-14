import uuid
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.common.exceptions import BusinessError
from apps.wallet.models import Recharge, Wallet, WalletTransaction


class InsufficientBalance(BusinessError):
    default_detail = "Insufficient wallet balance."
    default_code = "insufficient_balance"


def _validate_amount(amount):
    amount = Decimal(amount)
    if amount <= 0:
        raise BusinessError("Amount must be greater than zero.")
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


def initiate_recharge(user, amount):
    amount = _validate_amount(amount)
    return Recharge.objects.create(
        user=user, amount=amount, reference=f"RCH-{uuid.uuid4().hex[:16].upper()}"
    )


@transaction.atomic
def process_recharge_callback(reference, status):
    try:
        recharge = Recharge.objects.select_for_update().get(reference=reference)
    except Recharge.DoesNotExist:
        raise BusinessError("Unknown recharge reference.")

    # Gateways retry callbacks. Only a pending recharge can change state,
    # so a repeated success never credits the wallet twice.
    if recharge.status != Recharge.Status.PENDING:
        if recharge.status != status:
            raise BusinessError(f"Recharge is already {recharge.status}.")
        return recharge

    if status == Recharge.Status.SUCCESS:
        credit(recharge.user, recharge.amount, f"Recharge {recharge.reference}")

    recharge.status = status
    recharge.completed_at = timezone.now()
    recharge.save(update_fields=["status", "completed_at"])
    return recharge
