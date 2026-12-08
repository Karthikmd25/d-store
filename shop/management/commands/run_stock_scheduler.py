
import time
import logging
from shop.jobs import daily_stock_summary, monthly_business_summary
from django.core.management.base import BaseCommand
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from django.utils import timezone

from shop.jobs import daily_stock_summary


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Run D STORE daily stock summary scheduler"

    def handle(self, *args, **options):
        scheduler = BlockingScheduler(
            timezone=timezone.get_current_timezone()
        )

        scheduler.add_job(
    monthly_business_summary,
    trigger=CronTrigger(day=1, hour=9, minute=0),
    id="monthly_business_summary",
    replace_existing=True,
)

        self.stdout.write(
            self.style.SUCCESS(
                "D stock scheduler started. "
                "Daily report scheduled for 9:00 AM."
            )
        )

        try:
            scheduler.start()
        except KeyboardInterrupt:
            scheduler.shutdown()
            self.stdout.write("Stock scheduler stopped.")
