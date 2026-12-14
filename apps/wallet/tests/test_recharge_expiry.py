from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.wallet import services
from apps.wallet.models import Recharge

pytestmark = pytest.mark.django_db

T0 = timezone.make_aware(timezone.datetime(2026, 12, 14, 10, 0, 0))


def at(minutes):
    return freeze_time(T0 + timedelta(minutes=minutes))


def callback(api_client, reference, status="success"):
    return api_client.post(
        reverse("recharge-callback"),
        {"reference": reference, "status": status},
        format="json",
        HTTP_X_WEBHOOK_SECRET="dev-webhook-secret",
    )


def test_recharge_exposes_expiry(auth_client):
    with at(0):
        res = auth_client().post(reverse("recharges"), {"amount": "100"}, format="json")
    assert res.data["expires_at"].startswith("2026-12-14T10:30:00")


def test_callback_within_window_succeeds(api_client, make_user):
    user = make_user()
    with at(0):
        recharge, _ = services.initiate_recharge(user, Decimal("500"))
    with at(29):
        res = callback(api_client, recharge.reference)
    assert res.data["status"] == "success"
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("500.00")


def test_success_callback_after_expiry_is_rejected(api_client, make_user):
    user = make_user()
    with at(0):
        recharge, _ = services.initiate_recharge(user, Decimal("500"))
    with at(31):
        res = callback(api_client, recharge.reference)

    assert res.status_code == 400
    assert res.data["detail"] == "Recharge is already failed."
    recharge.refresh_from_db()
    assert recharge.status == Recharge.Status.FAILED
    user.wallet.refresh_from_db()
    assert user.wallet.balance == Decimal("0.00")


def test_command_expires_only_stale_pending(make_user):
    user = make_user()
    with at(0):
        stale, _ = services.initiate_recharge(user, Decimal("100"))
        paid, _ = services.initiate_recharge(user, Decimal("200"))
        services.process_recharge_callback(paid.reference, Recharge.Status.SUCCESS)
    with at(20):
        fresh, _ = services.initiate_recharge(user, Decimal("300"))

    out = StringIO()
    with at(35):
        call_command("expire_pending_recharges", stdout=out)

    assert "Expired 1" in out.getvalue()
    statuses = {r.pk: r.status for r in Recharge.objects.all()}
    assert statuses[stale.pk] == Recharge.Status.FAILED
    assert statuses[paid.pk] == Recharge.Status.SUCCESS
    assert statuses[fresh.pk] == Recharge.Status.PENDING
