from decimal import Decimal

import pytest
from django.urls import reverse

from apps.consultations.models import Consultation
from apps.wallet import services as wallet_services

pytestmark = pytest.mark.django_db


def url(name, pk=None):
    return reverse(f"consultation-{name}", args=[pk] if pk else None)


@pytest.fixture
def user_api(auth_client, funded_user):
    return auth_client(funded_user)


@pytest.fixture
def provider_api(auth_client, provider):
    return auth_client(provider)


@pytest.fixture
def accepted(user_api, provider_api, provider):
    pk = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    provider_api.post(url("accept", pk))
    return pk


def test_full_lifecycle(user_api, provider_api, provider):
    res = user_api.post(url("list"))
    assert res.status_code == 201
    assert res.data["status"] == "unassigned"
    pk = res.data["id"]

    res = user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    assert res.data["status"] == "assigned"

    res = provider_api.post(url("accept", pk))
    assert res.data["status"] == "accepted_by_provider"

    res = user_api.post(url("start", pk))
    assert res.data["status"] == "in_progress"
    assert res.data["per_minute_rate"] == "50.00"

    res = user_api.post(url("end", pk))
    assert res.status_code == 200
    assert res.data["status"] == "completed"
    assert res.data["ended_by"] == "user"
    assert res.data["end_reason"] == "user_ended"


def test_provider_can_end_session(user_api, provider_api, accepted):
    user_api.post(url("start", accepted))
    res = provider_api.post(url("end", accepted))
    assert res.data["status"] == "completed"
    assert res.data["ended_by"] == "provider"


def test_end_before_start_returns_400(user_api, accepted):
    res = user_api.post(url("end", accepted))
    assert res.status_code == 400
    assert "Cannot end" in res.data["detail"]
    assert Consultation.objects.get(pk=accepted).status == "accepted_by_provider"


def test_start_before_accept_returns_400(user_api, provider):
    pk = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    assert user_api.post(url("start", pk)).status_code == 400


def test_cannot_accept_twice(provider_api, accepted):
    assert provider_api.post(url("accept", accepted)).status_code == 400


def test_cannot_restart_completed_session(user_api, accepted):
    user_api.post(url("start", accepted))
    user_api.post(url("end", accepted))
    assert user_api.post(url("start", accepted)).status_code == 400


def test_insufficient_balance_cannot_start(auth_client, make_user, provider):
    user = make_user("poor_user")
    wallet_services.credit(user, Decimal("249"))
    api = auth_client(user)
    pk = api.post(url("list")).data["id"]
    api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    auth_client(provider).post(url("accept", pk))

    res = api.post(url("start", pk))

    assert res.status_code == 400
    assert "Minimum balance" in res.data["detail"]
    assert Consultation.objects.get(pk=pk).status == "accepted_by_provider"


def test_exactly_minimum_balance_can_start(auth_client, make_user, provider):
    user = make_user("just_enough")
    wallet_services.credit(user, Decimal("250"))
    api = auth_client(user)
    pk = api.post(url("list")).data["id"]
    api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    auth_client(provider).post(url("accept", pk))

    assert api.post(url("start", pk)).status_code == 200


def test_only_one_session_in_progress(user_api, provider_api, provider, accepted):
    user_api.post(url("start", accepted))

    second = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", second), {"provider_id": provider.pk}, format="json")
    provider_api.post(url("accept", second))
    res = user_api.post(url("start", second))

    assert res.status_code == 400
    assert "already have a consultation in progress" in res.data["detail"]


def test_rate_is_locked_at_start(user_api, provider, accepted):
    user_api.post(url("start", accepted))
    provider.per_minute_rate = Decimal("80")
    provider.save()

    consultation = Consultation.objects.get(pk=accepted)
    assert consultation.per_minute_rate == Decimal("50.00")


def test_rate_change_before_start_is_used(user_api, provider, accepted):
    provider.per_minute_rate = Decimal("60")
    provider.save()
    res = user_api.post(url("start", accepted))
    assert res.data["per_minute_rate"] == "60.00"


def test_cancel_before_start(user_api, provider_api, accepted):
    res = provider_api.post(url("cancel", accepted))
    assert res.data["status"] == "cancelled"
    assert res.data["ended_by"] == "provider"
    assert user_api.post(url("start", accepted)).status_code == 400


def test_cannot_cancel_in_progress(user_api, accepted):
    user_api.post(url("start", accepted))
    assert user_api.post(url("cancel", accepted)).status_code == 400


def test_assign_requires_valid_provider(user_api, make_user):
    other_user = make_user("not_a_provider")
    pk = user_api.post(url("list")).data["id"]
    res = user_api.post(url("assign", pk), {"provider_id": other_user.pk}, format="json")
    assert res.status_code == 400
    assert Consultation.objects.get(pk=pk).status == "unassigned"


def test_provider_cannot_create_or_start(provider_api, accepted):
    assert provider_api.post(url("list")).status_code == 403
    assert provider_api.post(url("start", accepted)).status_code == 403


def test_user_cannot_accept(user_api, provider):
    pk = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    assert user_api.post(url("accept", pk)).status_code == 403


def test_other_provider_cannot_accept(auth_client, make_user, user_api, provider):
    other = make_user("dr_other", role="PROVIDER")
    pk = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    assert auth_client(other).post(url("accept", pk)).status_code == 404


def test_outsiders_cannot_see_consultation(auth_client, make_user, accepted):
    outsider = make_user("eve")
    assert auth_client(outsider).get(url("detail", accepted)).status_code == 404


def test_provider_cannot_be_in_two_sessions(
    auth_client, make_user, provider, provider_api, user_api, accepted
):
    user_api.post(url("start", accepted))

    other = make_user("bob")
    wallet_services.credit(other, Decimal("1000"))
    other_api = auth_client(other)
    pk = other_api.post(url("list")).data["id"]
    other_api.post(url("assign", pk), {"provider_id": provider.pk}, format="json")
    provider_api.post(url("accept", pk))

    res = other_api.post(url("start", pk))
    assert res.status_code == 400
    assert res.data["code"] == "provider_busy"

    user_api.post(url("end", accepted))
    assert other_api.post(url("start", pk)).status_code == 200


def test_provider_can_accept_while_busy(user_api, provider_api, provider, accepted):
    user_api.post(url("start", accepted))
    second = user_api.post(url("list")).data["id"]
    user_api.post(url("assign", second), {"provider_id": provider.pk}, format="json")
    assert provider_api.post(url("accept", second)).status_code == 200
