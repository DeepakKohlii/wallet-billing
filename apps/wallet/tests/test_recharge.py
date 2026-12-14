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
    recharge, _ = services.initiate_recharge(user, Decimal("500"))

    res = callback(api_client, recharge.reference)

    assert res.status_code == 200
    assert res.data["status"] == "success"
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("500.00")


def test_duplicate_success_callback_credits_only_once(api_client, make_user):
    user = make_user()
    recharge, _ = services.initiate_recharge(user, Decimal("500"))

    first = callback(api_client, recharge.reference)
    second = callback(api_client, recharge.reference)

    assert first.status_code == 200
    assert second.status_code == 200
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("500.00")
    assert user.wallet.transactions.count() == 1


def test_failed_callback_does_not_credit(api_client, make_user):
    user = make_user()
    recharge, _ = services.initiate_recharge(user, Decimal("500"))

    res = callback(api_client, recharge.reference, status="failed")

    assert res.data["status"] == "failed"
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("0.00")


def test_success_after_failed_is_rejected(api_client, make_user):
    user = make_user()
    recharge, _ = services.initiate_recharge(user, Decimal("500"))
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
    recharge, _ = services.initiate_recharge(make_user(), Decimal("500"))

    res = callback(api_client, recharge.reference, headers={"HTTP_X_WEBHOOK_SECRET": "nope"})

    assert res.status_code == 403
    recharge.refresh_from_db()
    assert recharge.status == Recharge.Status.PENDING


def test_list_shows_only_own_recharges(auth_client, make_user):
    alice = make_user("alice")
    services.initiate_recharge(alice, Decimal("100"))
    services.initiate_recharge(make_user("bob"), Decimal("200"))

    res = auth_client(alice).get(reverse("recharges"))

    assert res.data["count"] == 1
    assert res.data["results"][0]["amount"] == "100.00"


def initiate(client, amount, key=None):
    headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
    return client.post(reverse("recharges"), {"amount": amount}, format="json", **headers)


def test_same_idempotency_key_returns_original(auth_client, make_user):
    user = make_user()
    client = auth_client(user)

    first = initiate(client, "500", key="abc-123")
    retry = initiate(client, "500", key="abc-123")

    assert first.status_code == 201
    assert retry.status_code == 200
    assert retry.data["reference"] == first.data["reference"]
    assert Recharge.objects.filter(user=user).count() == 1


def test_idempotency_key_reused_with_different_amount(auth_client):
    client = auth_client()
    initiate(client, "500", key="abc-123")

    res = initiate(client, "900", key="abc-123")

    assert res.status_code == 400
    assert "different amount" in res.data["detail"]


def test_without_key_each_request_creates_recharge(auth_client, make_user):
    user = make_user()
    client = auth_client(user)
    initiate(client, "500")
    initiate(client, "500")
    assert Recharge.objects.filter(user=user).count() == 2


def test_idempotency_key_is_scoped_per_user(auth_client, make_user):
    alice, bob = make_user("alice"), make_user("bob")

    a = initiate(auth_client(alice), "500", key="same-key")
    b = initiate(auth_client(bob), "500", key="same-key")

    assert a.status_code == b.status_code == 201
    assert a.data["reference"] != b.data["reference"]


def test_service_recovers_from_key_race(make_user, monkeypatch):
    user = make_user()
    original, _ = services.initiate_recharge(user, Decimal("500"), idempotency_key="k1")

    # Simulate the race: the lookup misses, then the insert hits the unique constraint.
    real_filter = Recharge.objects.filter

    def filter_missing_key(*args, **kwargs):
        if "idempotency_key" in kwargs:
            return Recharge.objects.none()
        return real_filter(*args, **kwargs)

    monkeypatch.setattr(Recharge.objects, "filter", filter_missing_key)

    recharge, created = services.initiate_recharge(user, Decimal("500"), idempotency_key="k1")

    assert not created
    assert recharge.pk == original.pk
