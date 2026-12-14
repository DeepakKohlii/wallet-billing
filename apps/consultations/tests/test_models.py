import pytest
from django.db import IntegrityError

from apps.consultations.models import Consultation

pytestmark = pytest.mark.django_db


def test_db_allows_only_one_in_progress_per_user(make_user):
    user = make_user()
    Consultation.objects.create(user=user, status=Consultation.Status.IN_PROGRESS)
    Consultation.objects.create(user=user, status=Consultation.Status.COMPLETED)

    with pytest.raises(IntegrityError):
        Consultation.objects.create(user=user, status=Consultation.Status.IN_PROGRESS)


def test_db_allows_only_one_in_progress_per_provider(make_user):
    provider = make_user("dr_bob", role="PROVIDER")
    alice, bob = make_user("alice"), make_user("bob")
    Consultation.objects.create(
        user=alice, provider=provider, status=Consultation.Status.IN_PROGRESS
    )

    with pytest.raises(IntegrityError):
        Consultation.objects.create(
            user=bob, provider=provider, status=Consultation.Status.IN_PROGRESS
        )
