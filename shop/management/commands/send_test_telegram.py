from django.core.management.base import BaseCommand

from shop import notify


class Command(BaseCommand):
    help = "Send a test message to Telegram to check the bot token and chat id."

    def handle(self, *args, **options):
        ok, reason = notify.post_message("✅ D STORE: Telegram alerts are working!")
        if ok:
            self.stdout.write(self.style.SUCCESS("Sent! Check Telegram."))
        else:
            self.stdout.write(self.style.ERROR(f"Not sent: {reason}"))