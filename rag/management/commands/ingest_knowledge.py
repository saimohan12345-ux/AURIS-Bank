from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from rag.ingestion import ingest_directory


class Command(BaseCommand):
    help = 'Ingest approved banking markdown documents into the RAG vector store.'

    def add_arguments(self, parser):
        parser.add_argument('--path', default=str(settings.BASE_DIR / 'knowledge_base'),
                            help='Directory containing .md/.txt knowledge documents.')

    def handle(self, *args, **options):
        directory = Path(options['path'])
        if not directory.is_dir():
            raise CommandError(f'Knowledge directory not found: {directory}')
        job = ingest_directory(directory)
        if job.status == 'SUCCESS':
            self.stdout.write(self.style.SUCCESS(
                f'{job.documents_processed} document(s), {job.chunks_created} chunk(s) ingested.'
            ))
        else:
            raise CommandError(f'Ingestion failed: {job.message}')
