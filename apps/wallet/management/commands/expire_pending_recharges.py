from django.core.management.base import BaseCommand

from apps.wallet.services import expire_pending_recharges


class Command(BaseCommand):
    help = "Mark recharges that stayed pending past RECHARGE_EXPIRY_MINUTES as failed."

    def handle(self, *args, **options):
        count = expire_pending_recharges()
        self.stdout.write(f"Expired {count} pending recharges.")
