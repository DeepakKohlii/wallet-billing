from decimal import Decimal

import pytest
from django.urls import reverse

from apps.wallet import services
from apps.wallet.models import Recharge

pytestmark = pytest.mark.django_db

SECRET = {"HTTP_X_WEBHOOK_SECRET": "dev-webhook-secret"}


def callback(api_client, reference, status="success", headers=SECRET):
    return api_client.post(
        reverse("recharge-callback"),
        {"reference": reference, "status": status},
        format="json",
        **headers,
    )


def test_initiate_recharge_is_pending(auth_client, make_user):
    user = make_user()
    res = auth_client(user).post(reverse("recharges"), {"amount": "500"}, format="json")

    assert res.status_code == 201
    assert res.data["status"] == "pending"
    assert res.data["reference"].startswith("RCH-")
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("0.00")


@pytest.mark.parametrize("amount", ["0", "-5", "100001"])
def test_initiate_recharge_rejects_invalid_amount(auth_client, amount):
    res = auth_client().post(reverse("recharges"), {"amount": amount}, format="json")
    assert res.status_code == 400


def test_success_callback_credits_wallet(api_client, make_user):
    user = make_user()
    recharge = services.initiate_recharge(user, Decimal("500"))

    res = callback(api_client, recharge.reference)

    assert res.status_code == 200
    assert res.data["status"] == "success"
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("500.00")


def test_duplicate_success_callback_credits_only_once(api_client, make_user):
    user = make_user()
    recharge = services.initiate_recharge(user, Decimal("500"))

    first = callback(api_client, recharge.reference)
    second = callback(api_client, recharge.reference)

    assert first.status_code == 200
    assert second.status_code == 200
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("500.00")
    assert user.wallet.transactions.count() == 1


def test_failed_callback_does_not_credit(api_client, make_user):
    user = make_user()
    recharge = services.initiate_recharge(user, Decimal("500"))

    res = callback(api_client, recharge.reference, status="failed")

    assert res.data["status"] == "failed"
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("0.00")


def test_success_after_failed_is_rejected(api_client, make_user):
    user = make_user()
    recharge = services.initiate_recharge(user, Decimal("500"))
    callback(api_client, recharge.reference, status="failed")

    res = callback(api_client, recharge.reference, status="success")

    assert res.status_code == 400
    recharge.refresh_from_db()
    assert recharge.status == Recharge.Status.FAILED
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("0.00")


def test_callback_with_unknown_reference(api_client):
    assert callback(api_client, "RCH-DOESNOTEXIST").status_code == 400


def test_callback_with_wrong_secret(api_client, make_user):
    recharge = services.initiate_recharge(make_user(), Decimal("500"))

    res = callback(api_client, recharge.reference, headers={"HTTP_X_WEBHOOK_SECRET": "nope"})

    assert res.status_code == 403
    recharge.refresh_from_db()
    assert recharge.status == Recharge.Status.PENDING


def test_list_shows_only_own_recharges(auth_client, make_user):
    alice = make_user("alice")
    services.initiate_recharge(alice, Decimal("100"))
    services.initiate_recharge(make_user("bob"), Decimal("200"))

    res = auth_client(alice).get(reverse("recharges"))

    assert len(res.data) == 1
    assert res.data[0]["amount"] == "100.00"
