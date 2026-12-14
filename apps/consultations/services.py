from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.common.exceptions import BusinessError
from apps.consultations.models import BillingCharge, Consultation
from apps.wallet import services as wallet_services
from apps.wallet.models import Wallet
from apps.wallet.services import InsufficientBalance

Status = Consultation.Status
EndedBy = Consultation.EndedBy
EndReason = Consultation.EndReason

MIN_BALANCE_MINUTES = 5

TRANSITIONS = {
    "assign": ({Status.UNASSIGNED}, Status.ASSIGNED),
    "accept": ({Status.ASSIGNED}, Status.ACCEPTED_BY_PROVIDER),
    "start": ({Status.ACCEPTED_BY_PROVIDER}, Status.IN_PROGRESS),
    "end": ({Status.IN_PROGRESS}, Status.COMPLETED),
    "cancel": (
        {Status.UNASSIGNED, Status.ASSIGNED, Status.ACCEPTED_BY_PROVIDER},
        Status.CANCELLED,
    ),
}


class InvalidTransition(BusinessError):
    default_code = "invalid_transition"


def _lock(consultation):
    return Consultation.objects.select_for_update().get(pk=consultation.pk)


def _move(consultation, action):
    allowed_from, target = TRANSITIONS[action]
    if consultation.status not in allowed_from:
        raise InvalidTransition(
            f"Cannot {action} a consultation that is {consultation.status}."
        )
    consultation.status = target


def _require_user(consultation, actor):
    if actor.pk != consultation.user_id:
        raise PermissionDenied("Only the user who booked this consultation can do this.")


def _require_provider(consultation, actor):
    if actor.pk != consultation.provider_id:
        raise PermissionDenied("Only the assigned provider can do this.")


def create_consultation(user):
    return Consultation.objects.create(user=user)


@transaction.atomic
def assign(consultation, actor, provider_id):
    consultation = _lock(consultation)
    _require_user(consultation, actor)
    _move(consultation, "assign")

    provider = User.objects.filter(
        pk=provider_id, role=User.Role.PROVIDER, is_active=True, per_minute_rate__isnull=False
    ).first()
    if provider is None:
        raise BusinessError("Provider not found.", code="provider_not_found")

    consultation.provider = provider
    consultation.save(update_fields=["status", "provider", "updated_at"])
    return consultation


@transaction.atomic
def accept(consultation, actor):
    consultation = _lock(consultation)
    _require_provider(consultation, actor)
    _move(consultation, "accept")
    consultation.save(update_fields=["status", "updated_at"])
    return consultation


def _ensure_not_busy(consultation):
    active = Consultation.objects.filter(status=Status.IN_PROGRESS).exclude(pk=consultation.pk)
    if active.filter(user_id=consultation.user_id).exists():
        raise BusinessError(
            "You already have a consultation in progress.", code="consultation_in_progress"
        )
    if active.filter(provider_id=consultation.provider_id).exists():
        raise BusinessError(
            "This provider is already in another consultation.", code="provider_busy"
        )


@transaction.atomic
def start(consultation, actor):
    consultation = _lock(consultation)
    _require_user(consultation, actor)
    _move(consultation, "start")
    _ensure_not_busy(consultation)

    rate = consultation.provider.per_minute_rate
    wallet = Wallet.objects.select_for_update().get(user=actor)
    required = rate * MIN_BALANCE_MINUTES
    if wallet.balance < required:
        raise BusinessError(
            f"Minimum balance of {required} ({MIN_BALANCE_MINUTES} minutes) "
            f"is required to start. Current balance is {wallet.balance}.",
            code="insufficient_balance",
        )

    consultation.per_minute_rate = rate
    consultation.started_at = timezone.now()
    try:
        with transaction.atomic():
            consultation.save(
                update_fields=["status", "per_minute_rate", "started_at", "updated_at"]
            )
    except IntegrityError:
        # Another session started at the same moment; the partial unique
        # indexes caught it, so report which side is busy.
        _ensure_not_busy(consultation)
        raise
    return consultation


def _finish(consultation, action, ended_by, reason, now=None):
    _move(consultation, action)
    consultation.ended_at = now or timezone.now()
    consultation.ended_by = ended_by
    consultation.end_reason = reason
    if consultation.started_at:
        consultation.duration_seconds = int(
            (consultation.ended_at - consultation.started_at).total_seconds()
        )
    consultation.save(
        update_fields=[
            "status", "ended_at", "ended_by", "end_reason", "duration_seconds", "updated_at",
        ]
    )
    return consultation


def _elapsed_minutes(consultation, now):
    return int((now - consultation.started_at).total_seconds() // 60)


def _bill(consultation, now):
    rate = consultation.per_minute_rate
    target = _elapsed_minutes(consultation, now)

    for minute in range(consultation.billed_minutes + 1, target + 1):
        try:
            wallet_services.debit(
                consultation.user, rate, f"Consultation #{consultation.pk} minute {minute}"
            )
        except InsufficientBalance:
            break
        BillingCharge.objects.create(
            consultation=consultation, minute_number=minute, amount=rate
        )
        consultation.billed_minutes = minute
        consultation.total_billed += rate

    consultation.save(update_fields=["billed_minutes", "total_billed", "updated_at"])

    # The wallet can't pay for the minute that is running now, so stop the
    # session instead of letting the user talk for free.
    balance = Wallet.objects.get(user_id=consultation.user_id).balance
    if balance < rate:
        _finish(consultation, "end", EndedBy.SYSTEM, EndReason.INSUFFICIENT_BALANCE, now)
    return consultation


@transaction.atomic
def bill(consultation, now=None):
    consultation = _lock(consultation)
    if consultation.status != Status.IN_PROGRESS:
        raise InvalidTransition(
            f"Cannot bill a consultation that is {consultation.status}."
        )
    return _bill(consultation, now or timezone.now())


@transaction.atomic
def end(consultation, actor):
    consultation = _lock(consultation)
    if actor.pk == consultation.user_id:
        ended_by, reason = EndedBy.USER, EndReason.USER_ENDED
    elif actor.pk == consultation.provider_id:
        ended_by, reason = EndedBy.PROVIDER, EndReason.PROVIDER_ENDED
    else:
        raise PermissionDenied("You are not part of this consultation.")

    if consultation.status != Status.IN_PROGRESS:
        _move(consultation, "end")

    now = timezone.now()
    _bill(consultation, now)
    if consultation.status == Status.COMPLETED:
        return consultation
    return _finish(consultation, "end", ended_by, reason, now)


@transaction.atomic
def cancel(consultation, actor):
    consultation = _lock(consultation)
    if actor.pk == consultation.user_id:
        ended_by = EndedBy.USER
    elif actor.pk == consultation.provider_id:
        ended_by = EndedBy.PROVIDER
    else:
        raise PermissionDenied("You are not part of this consultation.")
    return _finish(consultation, "cancel", ended_by, EndReason.CANCELLED)
