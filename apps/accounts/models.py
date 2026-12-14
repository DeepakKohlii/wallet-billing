from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        USER = "USER", "User"
        PROVIDER = "PROVIDER", "Provider"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.USER)

    @property
    def is_provider(self):
        return self.role == self.Role.PROVIDER

    @property
    def is_consumer(self):
        return self.role == self.Role.USER
