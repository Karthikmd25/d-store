from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from shop.models import Order


class Command(BaseCommand):
    help = "Cancel online-payment orders that were never paid, and put their items back into stock."

    def add_arguments(self, parser):
        parser.add_argument("--minutes", type=int, default=60, help="age of the unpaid order (default 60)")

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(minutes=options["minutes"])
        old = Order.objects.filter(payment_method="RZP", paid=False, created__lt=cutoff).exclude(status="cancelled")
        count = 0
        for o in old:
            with transaction.atomic():
                o = Order.objects.select_for_update().get(pk=o.pk)
                if o.paid or o.status == "cancelled":
                    continue
                o.cancel()
                count += 1
        self.stdout.write(f"Cancelled {count} unpaid order(s) and returned the items to stock.")