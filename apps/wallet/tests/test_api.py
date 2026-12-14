from decimal import Decimal

import pytest
from django.urls import reverse

from apps.wallet import services

pytestmark = pytest.mark.django_db


def test_wallet_requires_auth(api_client):
    assert api_client.get(reverse("wallet")).status_code == 401


def test_get_balance(auth_client, make_user):
    user = make_user()
    services.credit(user, Decimal("250"))

    res = auth_client(user).get(reverse("wallet"))

    assert res.status_code == 200
    assert res.data["balance"] == "250.00"


def test_transactions_only_show_own(auth_client, make_user):
    alice = make_user("alice")
    bob = make_user("bob")
    services.credit(alice, Decimal("100"))
    services.credit(bob, Decimal("200"))

    res = auth_client(alice).get(reverse("wallet-transactions"))

    assert res.status_code == 200
    assert res.data["count"] == 1
    assert res.data["results"][0]["amount"] == "100.00"


def test_transactions_are_paginated(auth_client, make_user):
    user = make_user()
    for _ in range(25):
        services.credit(user, Decimal("10"))
    client = auth_client(user)

    first = client.get(reverse("wallet-transactions"))
    assert first.data["count"] == 25
    assert len(first.data["results"]) == 20
    assert first.data["next"] is not None

    second = client.get(reverse("wallet-transactions"), {"page": 2})
    assert len(second.data["results"]) == 5
    assert second.data["next"] is None

    custom = client.get(reverse("wallet-transactions"), {"page_size": 5})
    assert len(custom.data["results"]) == 5

    capped = client.get(reverse("wallet-transactions"), {"page_size": 1000})
    assert len(capped.data["results"]) == 25
