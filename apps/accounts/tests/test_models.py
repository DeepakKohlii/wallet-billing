from apps.accounts.models import User


def test_user_role_defaults_to_user(make_user):
    user = make_user()
    assert user.role == User.Role.USER
    assert user.is_consumer
    assert not user.is_provider


def test_provider_role(make_user):
    provider = make_user("dr_bob", role=User.Role.PROVIDER)
    assert provider.is_provider
    assert not provider.is_consumer
