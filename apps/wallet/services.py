from decimal import Decimal

from django.db import transaction

from apps.common.exceptions import BusinessError
from apps.wallet.models import Wallet, WalletTransaction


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
