from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from rag.models import BankingConversation


class Command(BaseCommand):
    help = 'Delete banking assistant conversations older than the retention window.'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=90)

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=options['days'])
        deleted, _ = BankingConversation.objects.filter(created_at__lt=cutoff).delete()
        self.stdout.write(self.style.SUCCESS(
            f'Deleted {deleted} conversation record(s) older than {options["days"]} days.'
        ))
