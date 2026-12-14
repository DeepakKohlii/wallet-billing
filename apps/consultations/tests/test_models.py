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
