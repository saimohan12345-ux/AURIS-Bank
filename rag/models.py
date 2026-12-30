"""Knowledge base, retrieval chunks and privacy-conscious conversation history."""

from django.conf import settings
from django.db import models


class DocumentType(models.TextChoices):
    POLICY = 'POLICY', 'Bank policy'
    PRODUCT = 'PRODUCT', 'Product rules'
    LOAN = 'LOAN', 'Loan policy'
    KYC = 'KYC', 'KYC and compliance'
    SECURITY = 'SECURITY', 'Security guidance'
    FAQ = 'FAQ', 'Frequently asked questions'
    COMPLAINT = 'COMPLAINT', 'Complaints and disputes'


class KnowledgeDocument(models.Model):
    title = models.CharField(max_length=200, unique=True)
    doc_type = models.CharField(max_length=16, choices=DocumentType.choices,
                                default=DocumentType.POLICY)
    source = models.CharField(max_length=255, blank=True, default='',
                              help_text='Approved source / owner of the document.')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['title']

    def __str__(self):
        return self.title


class KnowledgeDocumentVersion(models.Model):
    document = models.ForeignKey(
        KnowledgeDocument, on_delete=models.CASCADE, related_name='versions'
    )
    version = models.CharField(max_length=20, default='1.0')
    content = models.TextField()
    checksum = models.CharField(max_length=64, blank=True, default='')
    effective_date = models.DateField(null=True, blank=True)
    is_current = models.BooleanField(default=True)
    ingested_at = models.DateTimeField(auto_now_add=True)
    ingested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )

    class Meta:
        ordering = ['-ingested_at']
        constraints = [
            models.UniqueConstraint(fields=['document', 'version'],
                                    name='uniq_document_version'),
        ]

    def __str__(self):
        return f'{self.document.title} v{self.version}'


class KnowledgeChunk(models.Model):
    document = models.ForeignKey(
        KnowledgeDocument, on_delete=models.CASCADE, related_name='chunks'
    )
    version = models.ForeignKey(
        KnowledgeDocumentVersion, on_delete=models.CASCADE, related_name='chunks'
    )
    chunk_index = models.PositiveIntegerField()
    text = models.TextField()
    embedding = models.JSONField(default=list, blank=True)
    char_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['document_id', 'chunk_index']
        constraints = [
            models.UniqueConstraint(fields=['version', 'chunk_index'],
                                    name='uniq_chunk_per_version'),
        ]
        indexes = [models.Index(fields=['document'])]

    def __str__(self):
        return f'{self.document.title} #{self.chunk_index}'


class IngestionJobStatus(models.TextChoices):
    RUNNING = 'RUNNING', 'Running'
    SUCCESS = 'SUCCESS', 'Success'
    FAILED = 'FAILED', 'Failed'


class KnowledgeIngestionJob(models.Model):
    status = models.CharField(max_length=10, choices=IngestionJobStatus.choices,
                              default=IngestionJobStatus.RUNNING)
    documents_processed = models.PositiveIntegerField(default=0)
    chunks_created = models.PositiveIntegerField(default=0)
    message = models.TextField(blank=True, default='')
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f'Ingestion {self.started_at:%Y-%m-%d %H:%M} ({self.status})'


class BankingConversation(models.Model):
    """Question/answer log.  Stores no account numbers, balances or secrets."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='banking_conversations'
    )
    question = models.CharField(max_length=500)
    answer = models.TextField()
    intent = models.CharField(max_length=40, blank=True, default='')
    answered_from_knowledge = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', '-created_at'])]

    def __str__(self):
        return f'{self.user_id}: {self.question[:40]}'


class KnowledgeSourceReference(models.Model):
    conversation = models.ForeignKey(
        BankingConversation, on_delete=models.CASCADE, related_name='sources'
    )
    chunk = models.ForeignKey(KnowledgeChunk, on_delete=models.SET_NULL, null=True, blank=True)
    document_title = models.CharField(max_length=200)
    document_version = models.CharField(max_length=20, blank=True, default='')
    passage = models.TextField()
    score = models.FloatField(default=0)

    class Meta:
        ordering = ['-score']

    def __str__(self):
        return f'{self.document_title} ({self.score:.2f})'
