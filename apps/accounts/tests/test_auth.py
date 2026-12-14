import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_register_and_login(api_client):
    res = api_client.post(
        reverse("register"),
        {"username": "alice", "password": "Str0ngPass!", "role": "PROVIDER"},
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
    assert "password" in res.data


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
