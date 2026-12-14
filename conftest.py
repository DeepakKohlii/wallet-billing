from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User


@pytest.fixture(autouse=True)
def reset_throttling():
    cache.clear()


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def make_user(db):
    def _make(username="alice", role=User.Role.USER, password="Str0ngPass!", **extra):
        if role == User.Role.PROVIDER:
            extra.setdefault("per_minute_rate", Decimal("50"))
        return User.objects.create_user(
            username=username, password=password, role=role, **extra
        )

    return _make


@pytest.fixture
def auth_client(make_user):
    def _client(user=None):
        user = user or make_user()
        client = APIClient()
        client.force_authenticate(user)
        return client

    return _client


@pytest.fixture
def provider(make_user):
    return make_user("dr_bob", role=User.Role.PROVIDER, per_minute_rate=Decimal("50"))


@pytest.fixture
def funded_user(make_user):
    from apps.wallet import services as wallet_services

    user = make_user("alice")
    wallet_services.credit(user, Decimal("1000"), "test funds")
    return user
