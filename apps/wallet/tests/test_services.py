from decimal import Decimal

import pytest
from django.db import IntegrityError

from apps.common.exceptions import BusinessError
from apps.wallet import services
from apps.wallet.models import Wallet, WalletTransaction
from apps.wallet.services import InsufficientBalance

pytestmark = pytest.mark.django_db


def test_wallet_created_for_new_user(make_user):
    user = make_user()
    assert user.wallet.balance == Decimal("0.00")


def test_credit_increases_balance_and_records_txn(make_user):
    user = make_user()
    wallet = services.credit(user, Decimal("500"), "test credit")

    assert wallet.balance == Decimal("500.00")
    txn = WalletTransaction.objects.get(wallet=wallet)
    assert txn.txn_type == WalletTransaction.Type.CREDIT
    assert txn.balance_after == Decimal("500.00")


def test_debit_decreases_balance(make_user):
    user = make_user()
    services.credit(user, Decimal("500"))
    wallet = services.debit(user, Decimal("120.50"))

    assert wallet.balance == Decimal("379.50")
    assert wallet.transactions.count() == 2


def test_debit_more_than_balance_fails_and_keeps_balance(make_user):
    user = make_user()
    services.credit(user, Decimal("40"))

    with pytest.raises(InsufficientBalance):
        services.debit(user, Decimal("50"))

    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("40.00")
    assert user.wallet.transactions.count() == 1


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-10")])
def test_non_positive_amounts_rejected(make_user, amount):
    user = make_user()
    with pytest.raises(BusinessError):
        services.credit(user, amount)
    with pytest.raises(BusinessError):
        services.debit(user, amount)


def test_db_rejects_negative_balance(make_user):
    user = make_user()
    with pytest.raises(IntegrityError):
        Wallet.objects.filter(pk=user.wallet.pk).update(balance=Decimal("-1"))
