from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from freezegun import freeze_time

from apps.consultations.models import BillingCharge, Consultation
from apps.wallet import services as wallet_services

pytestmark = pytest.mark.django_db

START = timezone.make_aware(timezone.datetime(2026, 12, 14, 10, 0, 0))


def url(name, pk=None):
    return reverse(f"consultation-{name}", args=[pk] if pk else None)


def at(minutes, seconds=0):
    return freeze_time(START + timedelta(minutes=minutes, seconds=seconds))


@pytest.fixture
def start_session(auth_client, make_user, provider):
    def _start(balance):
        user = make_user("caller")
        wallet_services.credit(user, Decimal(balance), "test funds")
        user_api = auth_client(user)
        pk = user_api.post(url("list")).data["id"]
        user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
        auth_client(provider).post(url("accept", pk))
        with at(0):
            assert user_api.post(url("start", pk)).status_code == 200
        return user, user_api, pk

    return _start


def balance(user):
    user.wallet.refresh_from_db()
    return user.wallet.balance


def test_happy_path_recharge_to_end(api_client, auth_client, make_user, provider):
    user = make_user("caller")
    user_api = auth_client(user)

    reference = user_api.post(reverse("recharges"), {"amount": "500"}, format="json").data[
        "reference"
    ]
    api_client.post(
        reverse("recharge-callback"),
        {"reference": reference, "status": "success"},
        format="json",
        HTTP_X_WEBHOOK_SECRET="dev-webhook-secret",
    )
    assert balance(user) == Decimal("500.00")

    pk = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    auth_client(provider).post(url("accept", pk))
    with at(0):
        user_api.post(url("start", pk))

    with at(1, 5):
        user_api.post(url("bill", pk))
    with at(2, 5):
        res = user_api.post(url("bill", pk))
    assert res.data["billed_minutes"] == 2
    assert balance(user) == Decimal("400.00")

    with at(2, 40):
        res = user_api.post(url("end", pk))

    assert res.data["status"] == "completed"
    assert res.data["ended_by"] == "user"
    assert res.data["billed_minutes"] == 2
    assert res.data["total_billed"] == "100.00"
    assert res.data["duration_seconds"] == 160
    assert balance(user) == Decimal("400.00")


def test_only_full_minutes_are_billed(start_session):
    user, api, pk = start_session("500")
    with at(0, 59):
        res = api.post(url("bill", pk))
    assert res.data["billed_minutes"] == 0
    assert balance(user) == Decimal("500.00")


def test_duplicate_billing_same_minute_charges_once(start_session):
    user, api, pk = start_session("500")

    with at(2, 10):
        api.post(url("bill", pk))
        api.post(url("bill", pk))
    with at(2, 50):
        res = api.post(url("bill", pk))

    assert res.data["billed_minutes"] == 2
    assert balance(user) == Decimal("400.00")
    assert BillingCharge.objects.filter(consultation_id=pk).count() == 2


def test_late_billing_catches_up_missed_minutes(start_session):
    user, api, pk = start_session("500")
    with at(3, 30):
        res = api.post(url("bill", pk))
    assert res.data["billed_minutes"] == 3
    assert balance(user) == Decimal("350.00")
    assert list(
        BillingCharge.objects.filter(consultation_id=pk).values_list("minute_number", flat=True)
    ) == [1, 2, 3]


def test_balance_runs_out_ends_session(start_session):
    user, api, pk = start_session("290")

    with at(5, 1):
        res = api.post(url("bill", pk))

    assert res.data["status"] == "completed"
    assert res.data["ended_by"] == "system"
    assert res.data["end_reason"] == "insufficient_balance"
    assert res.data["billed_minutes"] == 5
    assert res.data["total_billed"] == "250.00"
    assert res.data["duration_seconds"] == 301
    assert balance(user) == Decimal("40.00")


def test_wallet_never_negative_when_billing_is_late(start_session):
    user, api, pk = start_session("260")

    with at(9):
        res = api.post(url("bill", pk))

    assert res.data["end_reason"] == "insufficient_balance"
    assert res.data["billed_minutes"] == 5
    assert balance(user) == Decimal("10.00")


def test_bill_after_session_ended_returns_400(start_session):
    user, api, pk = start_session("290")
    with at(5, 1):
        api.post(url("bill", pk))
    with at(6, 1):
        res = api.post(url("bill", pk))
    assert res.status_code == 400
    assert balance(user) == Decimal("40.00")


def test_end_charges_remaining_full_minutes(start_session):
    user, api, pk = start_session("500")
    with at(3, 20):
        res = api.post(url("end", pk))
    assert res.data["billed_minutes"] == 3
    assert balance(user) == Decimal("350.00")


def test_end_when_balance_runs_out_is_recorded_as_system(start_session):
    user, api, pk = start_session("290")
    with at(7):
        res = api.post(url("end", pk))
    assert res.data["ended_by"] == "system"
    assert res.data["end_reason"] == "insufficient_balance"
    assert balance(user) == Decimal("40.00")


def test_billing_uses_rate_locked_at_start(start_session, provider):
    user, api, pk = start_session("500")
    provider.per_minute_rate = Decimal("100")
    provider.save()

    with at(2):
        api.post(url("bill", pk))

    assert balance(user) == Decimal("400.00")


def test_management_command_bills_active_sessions(start_session):
    user, api, pk = start_session("290")
    out = StringIO()

    with at(5, 1):
        call_command("bill_active_consultations", stdout=out)

    assert "1 ended" in out.getvalue()
    assert Consultation.objects.get(pk=pk).end_reason == "insufficient_balance"
    assert balance(user) == Decimal("40.00")
