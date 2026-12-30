from django.contrib import admin

from .models import (
    BankingConversation,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeDocumentVersion,
    KnowledgeIngestionJob,
    KnowledgeSourceReference,
)


class VersionInline(admin.TabularInline):
    model = KnowledgeDocumentVersion
    extra = 0
    readonly_fields = ('ingested_at', 'checksum', 'ingested_by')


@admin.register(KnowledgeDocument)
class KnowledgeDocumentAdmin(admin.ModelAdmin):
    list_display = ('title', 'doc_type', 'source', 'is_active', 'updated_at')
    list_filter = ('doc_type', 'is_active')
    search_fields = ('title', 'source')
    inlines = [VersionInline]


@admin.register(KnowledgeChunk)
class KnowledgeChunkAdmin(admin.ModelAdmin):
    list_display = ('document', 'chunk_index', 'char_count', 'created_at')
    list_filter = ('document__doc_type',)
    search_fields = ('text',)
    readonly_fields = ('embedding', 'char_count', 'created_at')


@admin.register(KnowledgeIngestionJob)
class KnowledgeIngestionJobAdmin(admin.ModelAdmin):
    list_display = ('status', 'documents_processed', 'chunks_created', 'started_at')
    readonly_fields = [field.name for field in KnowledgeIngestionJob._meta.fields]


@admin.register(BankingConversation)
class BankingConversationAdmin(admin.ModelAdmin):
    list_display = ('user', 'question', 'answered_from_knowledge', 'created_at')
    list_filter = ('answered_from_knowledge',)
    readonly_fields = [field.name for field in BankingConversation._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(KnowledgeSourceReference)
class KnowledgeSourceReferenceAdmin(admin.ModelAdmin):
    list_display = ('document_title', 'document_version', 'score', 'conversation')
    readonly_fields = [field.name for field in KnowledgeSourceReference._meta.fields]
