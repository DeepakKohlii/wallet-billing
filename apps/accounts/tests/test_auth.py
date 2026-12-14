import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_register_and_login(api_client):
    res = api_client.post(
        reverse("register"),
        {
            "username": "alice",
            "password": "Str0ngPass!",
            "role": "PROVIDER",
            "per_minute_rate": "50",
        },
        format="json",
    )
    assert res.status_code == 201
    assert res.data["role"] == "PROVIDER"
    assert "password" not in res.data

    res = api_client.post(
        reverse("login"), {"username": "alice", "password": "Str0ngPass!"}, format="json"
    )
    assert res.status_code == 200
    assert {"access", "refresh"} <= res.data.keys()


def test_register_rejects_weak_password(api_client):
    res = api_client.post(
        reverse("register"), {"username": "alice", "password": "123"}, format="json"
    )
    assert res.status_code == 400
    assert "password" in res.data["errors"]


def test_me_requires_token(api_client):
    assert api_client.get(reverse("me")).status_code == 401


def test_me_with_token(api_client, make_user):
    make_user()
    token = api_client.post(
        reverse("login"), {"username": "alice", "password": "Str0ngPass!"}, format="json"
    ).data["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    res = api_client.get(reverse("me"))
    assert res.status_code == 200
    assert res.data["username"] == "alice"
    assert res.data["role"] == "USER"


def test_provider_must_have_rate(api_client):
    res = api_client.post(
        reverse("register"),
        {"username": "dr_bob", "password": "Str0ngPass!", "role": "PROVIDER"},
        format="json",
    )
    assert res.status_code == 400
    assert "per_minute_rate" in res.data["errors"]


def test_user_cannot_have_rate(api_client):
    res = api_client.post(
        reverse("register"),
        {"username": "alice", "password": "Str0ngPass!", "per_minute_rate": "50"},
        format="json",
    )
    assert res.status_code == 400


def test_provider_can_update_rate(auth_client, make_user):
    provider = make_user("dr_bob", role="PROVIDER")
    res = auth_client(provider).patch(reverse("me"), {"per_minute_rate": "75"}, format="json")
    assert res.status_code == 200
    assert res.data["per_minute_rate"] == "75.00"


def test_user_cannot_update_rate(auth_client):
    res = auth_client().patch(reverse("me"), {"per_minute_rate": "75"}, format="json")
    assert res.status_code == 400


def test_list_providers(auth_client, make_user):
    make_user("dr_bob", role="PROVIDER")
    res = auth_client().get(reverse("providers"))
    assert res.status_code == 200
    assert [p["username"] for p in res.data["results"]] == ["dr_bob"]
