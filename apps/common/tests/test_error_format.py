from decimal import Decimal

import pytest
from django.urls import reverse

from apps.wallet import services as wallet_services

pytestmark = pytest.mark.django_db


def test_validation_error_shape(api_client):
    res = api_client.post(reverse("register"), {"username": "", "password": "1"}, format="json")

    assert res.status_code == 400
    assert res.data["code"] == "invalid"
    assert res.data["detail"] == "Invalid input."
    assert {"username", "password"} <= res.data["errors"].keys()


def test_object_level_validation_error_shape(api_client):
    res = api_client.post(
        reverse("register"),
        {"username": "dr_x", "password": "Str0ngPass!", "role": "PROVIDER"},
        format="json",
    )
    assert res.data["code"] == "invalid"
    assert "per_minute_rate" in res.data["errors"]


def test_business_error_has_specific_code(auth_client, make_user, provider):
    user = make_user()
    wallet_services.credit(user, Decimal("100"))
    client = auth_client(user)
    pk = client.post(reverse("consultation-list")).data["id"]

    res = client.post(reverse("consultation-end", args=[pk]))

    assert res.status_code == 400
    assert res.data == {
        "detail": "Cannot end a consultation that is unassigned.",
        "code": "invalid_transition",
    }


def test_not_authenticated_shape(api_client):
    res = api_client.get(reverse("wallet"))
    assert res.status_code == 401
    assert res.data["code"] == "not_authenticated"


def test_invalid_token_shape(api_client):
    api_client.credentials(HTTP_AUTHORIZATION="Bearer garbage")
    res = api_client.get(reverse("wallet"))
    assert res.status_code == 401
    assert res.data["code"] == "token_not_valid"
    assert set(res.data) == {"detail", "code"}


def test_permission_denied_shape(auth_client, provider):
    res = auth_client(provider).post(reverse("consultation-list"))
    assert res.status_code == 403
    assert res.data["code"] == "permission_denied"


def test_not_found_shape(auth_client):
    res = auth_client().get(reverse("consultation-detail", args=[999999]))
    assert res.status_code == 404
    assert res.data["code"] == "not_found"


def test_throttled_shape(api_client):
    for _ in range(10):
        api_client.post(reverse("login"), {"username": "x", "password": "y"}, format="json")
    res = api_client.post(reverse("login"), {"username": "x", "password": "y"}, format="json")
    assert res.status_code == 429
    assert res.data["code"] == "throttled"
    assert "Retry-After" in res.headers


def test_minimum_balance_error_code(auth_client, make_user, provider):
    user = make_user()
    wallet_services.credit(user, Decimal("100"))
    client = auth_client(user)
    pk = client.post(reverse("consultation-list")).data["id"]
    client.post(reverse("consultation-assign", args=[pk]), {"provider_id": provider.pk})
    auth_client(provider).post(reverse("consultation-accept", args=[pk]))

    res = client.post(reverse("consultation-start", args=[pk]))

    assert res.status_code == 400
    assert res.data["code"] == "insufficient_balance"


def test_duplicate_recharge_conflict_code(api_client, make_user):
    recharge, _ = wallet_services.initiate_recharge(make_user(), Decimal("100"))
    url = reverse("recharge-callback")
    headers = {"HTTP_X_WEBHOOK_SECRET": "dev-webhook-secret"}
    api_client.post(url, {"reference": recharge.reference, "status": "failed"}, **headers)

    res = api_client.post(url, {"reference": recharge.reference, "status": "success"}, **headers)

    assert res.data["code"] == "recharge_already_processed"


def test_root_redirects_to_docs(client):
    res = client.get("/")
    assert res.status_code == 302
    assert res.url == "/api/docs/"
