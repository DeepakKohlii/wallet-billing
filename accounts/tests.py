import pytest

from accounts.models import User


@pytest.mark.django_db
def test_user_role_defaults_to_user():
    user = User.objects.create_user(username="alice", password="pass12345")
    assert user.role == User.Role.USER
    assert user.is_consumer
    assert not user.is_provider


@pytest.mark.django_db
def test_provider_role():
    provider = User.objects.create_user(
        username="dr_bob", password="pass12345", role=User.Role.PROVIDER
    )
    assert provider.is_provider
    assert not provider.is_consumer
