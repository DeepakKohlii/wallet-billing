from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        USER = "USER", "User"
        PROVIDER = "PROVIDER", "Provider"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.USER)
    per_minute_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Only used for providers.",
    )

    class Meta(AbstractUser.Meta):
        constraints = [
            models.CheckConstraint(
                condition=models.Q(per_minute_rate__isnull=True)
                | models.Q(per_minute_rate__gt=0),
                name="user_rate_positive",
            ),
        ]

    @property
    def is_provider(self):
        return self.role == self.Role.PROVIDER

    @property
    def is_consumer(self):
        return self.role == self.Role.USER
