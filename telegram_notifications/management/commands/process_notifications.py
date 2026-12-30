from django.core.management.base import BaseCommand

from telegram_notifications.services import process_pending


class Command(BaseCommand):
    help = 'Deliver pending/retryable Telegram notifications from the outbox.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=50)

    def handle(self, *args, **options):
        counts = process_pending(limit=options['limit'])
        self.stdout.write(
            f"sent={counts['sent']} retryable={counts['failed']} dead={counts['dead']}"
        )
