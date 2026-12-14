import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_login_is_rate_limited(api_client, make_user):
    make_user()
    creds = {"username": "alice", "password": "wrong-password"}

    statuses = [
        api_client.post(reverse("login"), creds, format="json").status_code
        for _ in range(11)
    ]

    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429


def test_register_is_rate_limited(api_client):
    statuses = [
        api_client.post(
            reverse("register"),
            {"username": f"user{i}", "password": "Str0ngPass!"},
            format="json",
        ).status_code
        for i in range(11)
    ]

    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429


def test_other_endpoints_are_not_throttled(auth_client):
    client = auth_client()
    statuses = {client.get(reverse("wallet")).status_code for _ in range(15)}
    assert statuses == {200}
