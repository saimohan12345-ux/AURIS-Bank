"""Knowledge base ingestion: parse, chunk, embed and version documents."""

import hashlib
import re
from datetime import date, datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from .embeddings import embed_texts
from .models import (
    DocumentType,
    IngestionJobStatus,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeIngestionJob,
)

FRONT_MATTER_RE = re.compile(r'^---\s*\n(.*?)\n---\s*\n', re.DOTALL)
DOC_TYPES = {choice for choice, _ in DocumentType.choices}


def parse_document(path):
    path = Path(path)
    raw = path.read_text(encoding='utf-8')
    metadata = {}
    match = FRONT_MATTER_RE.match(raw)
    if match:
        for line in match.group(1).splitlines():
            if ':' in line:
                key, value = line.split(':', 1)
                metadata[key.strip().lower()] = value.strip().strip('"\'')
        content = raw[match.end():]
    else:
        content = raw

    title = metadata.get('title') or path.stem.replace('-', ' ').replace('_', ' ').title()
    doc_type = metadata.get('doc_type', 'POLICY').upper()
    if doc_type not in DOC_TYPES:
        doc_type = 'POLICY'
    effective = metadata.get('effective_date')
    if effective:
        try:
            effective = datetime.strptime(effective, '%Y-%m-%d').date()
        except ValueError:
            effective = None
    return {
        'title': title,
        'doc_type': doc_type,
        'source': metadata.get('source', path.name),
        'version': metadata.get('version', '1.0'),
        'effective_date': effective,
        'content': content.strip(),
    }


def _word_tail(text, max_chars):
    """Return the last complete sentence (or word boundary tail) up to max_chars."""
    text = (text or '').strip()
    if not text or max_chars <= 0:
        return ''
    if len(text) <= max_chars:
        return text
    tail = text[-max_chars:]
    # Prefer starting after a sentence or paragraph boundary.
    for sep in ('\n\n', '. ', '\n', '; '):
        idx = tail.find(sep)
        if idx != -1 and idx + len(sep) < len(tail) - 12:
            return tail[idx + len(sep):].strip()
    # Otherwise snap forward to the next space so we NEVER slice a word in half.
    space = tail.find(' ')
    if space != -1 and space + 1 < len(tail):
        return tail[space + 1:].strip()
    return ''


def _split_clean(text, size):
    """Split an oversized paragraph on sentence/word boundaries."""
    parts = []
    remaining = text.strip()
    while len(remaining) > size:
        window = remaining[:size]
        cut = max(window.rfind('. '), window.rfind('\n'), window.rfind(' '))
        if cut < size // 3:
            cut = size
        parts.append(remaining[:cut + 1].strip())
        remaining = remaining[cut + 1:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def chunk_text(text, size=None, overlap=None):
    size = size or settings.RAG_CHUNK_CHARS
    overlap = overlap if overlap is not None else settings.RAG_CHUNK_OVERLAP
    text = re.sub(r'\r\n', '\n', str(text or '')).strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]

    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    chunks = []
    current = ''
    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 2 <= size:
            current = f'{current}\n\n{paragraph}'.strip()
        else:
            if current:
                chunks.append(current)
            if len(paragraph) > size:
                pieces = _split_clean(paragraph, size)
                chunks.extend(pieces[:-1])
                current = pieces[-1]
            else:
                current = paragraph
    if current:
        chunks.append(current)

    # Add word/sentence-aligned overlap so passages never begin mid-word.
    if overlap and len(chunks) > 1:
        stitched = []
        for index, chunk in enumerate(chunks):
            prefix = _word_tail(chunks[index - 1], overlap) if index else ''
            stitched.append((prefix + '\n\n' + chunk).strip() if prefix else chunk)
        chunks = stitched
    return chunks


def ingest_document(*, title, content, doc_type='POLICY', source='', version='1.0',
                    effective_date=None, ingested_by=None):
    """Create or replace one document version.  Returns (document, chunk_count)."""
    document, _ = KnowledgeDocument.objects.get_or_create(
        title=title,
        defaults={'doc_type': doc_type, 'source': source, 'is_active': True},
    )
    document.doc_type = doc_type
    document.source = source
    document.is_active = True
    document.save(update_fields=['doc_type', 'source', 'is_active', 'updated_at'])

    checksum = hashlib.sha256(content.encode('utf-8')).hexdigest()
    version_obj, _ = KnowledgeDocumentVersion.objects.get_or_create(
        document=document, version=version,
        defaults={'content': content, 'checksum': checksum},
    )
    version_obj.content = content
    version_obj.checksum = checksum
    version_obj.effective_date = effective_date
    version_obj.is_current = True
    version_obj.ingested_by = ingested_by if getattr(ingested_by, 'pk', None) else None
    version_obj.save()

    document.versions.exclude(pk=version_obj.pk).update(is_current=False)
    version_obj.chunks.all().delete()

    pieces = chunk_text(content)
    vectors = embed_texts(pieces) if pieces else []
    KnowledgeChunk.objects.bulk_create([
        KnowledgeChunk(
            document=document,
            version=version_obj,
            chunk_index=index,
            text=piece,
            embedding=vector,
            char_count=len(piece),
        )
        for index, (piece, vector) in enumerate(zip(pieces, vectors))
    ])
    return document, len(pieces)


def ingest_directory(directory, ingested_by=None):
    directory = Path(directory)
    job = KnowledgeIngestionJob.objects.create(status=IngestionJobStatus.RUNNING)
    processed = 0
    chunks = 0
    try:
        files = sorted(
            [p for p in directory.iterdir() if p.suffix.lower() in ('.md', '.txt')]
        )
        for path in files:
            data = parse_document(path)
            if not data['content']:
                continue
            ingest_document(
                title=data['title'],
                content=data['content'],
                doc_type=data['doc_type'],
                source=data['source'],
                version=data['version'],
                effective_date=data['effective_date'] or date.today(),
                ingested_by=ingested_by,
            )
            processed += 1
            chunks += KnowledgeChunk.objects.filter(
                document__title=data['title'], version__is_current=True
            ).count()
        job.status = IngestionJobStatus.SUCCESS
        job.message = f'Ingested {processed} document(s) from {directory}.'
    except Exception as exc:
        job.status = IngestionJobStatus.FAILED
        job.message = str(exc)
    finally:
        job.documents_processed = processed
        job.chunks_created = chunks
        job.finished_at = timezone.now()
        job.save()
    return job
