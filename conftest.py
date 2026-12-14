import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def make_user(db):
    def _make(username="alice", role=User.Role.USER, password="Str0ngPass!"):
        return User.objects.create_user(username=username, password=password, role=role)

    return _make


@pytest.fixture
def auth_client(make_user):
    def _client(user=None):
        user = user or make_user()
        client = APIClient()
        client.force_authenticate(user)
        return client

    return _client
