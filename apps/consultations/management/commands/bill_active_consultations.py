from django.core.management.base import BaseCommand

from apps.consultations import services
from apps.consultations.models import Consultation


class Command(BaseCommand):
    help = "Bill all in-progress consultations. Meant to be run every minute (e.g. cron)."

    def handle(self, *args, **options):
        consultations = list(
            Consultation.objects.filter(status=Consultation.Status.IN_PROGRESS)
        )
        ended = 0
        for consultation in consultations:
            try:
                result = services.bill(consultation)
            except services.InvalidTransition:
                continue
            if result.status == Consultation.Status.COMPLETED:
                ended += 1
        self.stdout.write(f"Billed {len(consultations)} consultations, {ended} ended.")
