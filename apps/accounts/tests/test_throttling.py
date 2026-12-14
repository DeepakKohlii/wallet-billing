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


def failed_login(api_client, ip):
    return api_client.post(
        reverse("login"),
        {"username": "x", "password": "y"},
        format="json",
        HTTP_X_FORWARDED_FOR=ip,
        REMOTE_ADDR="10.0.0.2",
    ).status_code


def test_clients_behind_proxy_are_limited_separately(api_client, settings):
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}

    for _ in range(10):
        failed_login(api_client, "203.0.113.1")

    assert failed_login(api_client, "203.0.113.1") == 429
    assert failed_login(api_client, "203.0.113.2") == 401


def test_forwarded_header_ignored_without_proxy(api_client):
    for i in range(10):
        failed_login(api_client, f"198.51.100.{i}")

    assert failed_login(api_client, "198.51.100.99") == 429


@pytest.mark.django_db(transaction=True)
def test_database_cache_shares_throttle_counts(api_client, settings):
    from django.core.cache import caches
    from django.core.management import call_command

    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache",
            "LOCATION": "test_cache_table",
        }
    }
    call_command("createcachetable")
    caches["default"].clear()

    for _ in range(10):
        failed_login(api_client, "203.0.113.9")

    assert failed_login(api_client, "203.0.113.9") == 429
