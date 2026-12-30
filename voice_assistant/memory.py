"""Conversation memory for the assistant.

Every turn (typed or spoken) is stored in ``rag.BankingConversation`` so the
chat survives a page reload, a new browser session and a return visit.  The
most recent turns are replayed to the language model, which is what allows a
follow-up such as "and which documents?" to be answered in the context of the
earlier question instead of being treated as a brand new topic.

Only the question and the answer are stored - never account numbers,
balances or secrets.
"""

from rag.models import BankingConversation, KnowledgeSourceReference

MEMORY_TURNS = 6        # turns replayed to the language model
PAGE_TURNS = 20         # turns rendered on the chat pages
MAX_TEXT = 500


def record_turn(user, question, answer, *, intent='', grounded=False, used=None):
    """Store one question/answer turn.  Never raises."""
    if not getattr(user, 'is_authenticated', False):
        return None
    question = (question or '').strip()[:MAX_TEXT]
    answer = (answer or '').strip()
    if not question and not answer:
        return None
    try:
        conversation = BankingConversation.objects.create(
            user=user,
            question=question,
            answer=answer,
            intent=(intent or '')[:40],
            answered_from_knowledge=bool(grounded),
        )
    except Exception:
        return None

    if used:
        try:
            KnowledgeSourceReference.objects.bulk_create([
                KnowledgeSourceReference(
                    conversation=conversation,
                    chunk=passage.chunk,
                    document_title=passage.title,
                    document_version=passage.version,
                    passage=passage.chunk.text[:500],
                    score=passage.score,
                )
                for passage in used
            ])
        except Exception:
            pass
    return conversation


def recent_turns(user, limit=MEMORY_TURNS):
    """Return the last ``limit`` turns, oldest first."""
    if not getattr(user, 'is_authenticated', False):
        return []
    try:
        rows = BankingConversation.objects.filter(user=user).order_by('-created_at')[:limit]
    except Exception:
        return []
    return [
        {
            'question': row.question,
            'answer': row.answer,
            'intent': row.intent,
            'grounded': row.answered_from_knowledge,
        }
        for row in reversed(list(rows))
    ]


def previous_question(user, limit=MEMORY_TURNS):
    """The last question the customer asked (empty string when there is none)."""
    for turn in reversed(recent_turns(user, limit)):
        if turn['question']:
            return turn['question']
    return ''


def history_for_prompt(user, limit=MEMORY_TURNS):
    """Compact transcript of earlier turns for the language model prompt."""
    turns = recent_turns(user, limit)
    if not turns:
        return ''
    lines = []
    for turn in turns:
        if turn['question']:
            lines.append(f"Customer: {turn['question']}")
        if turn['answer']:
            lines.append(f"Assistant: {turn['answer']}")
    return '\n'.join(lines)


def page_history(user, limit=PAGE_TURNS):
    """Turns rendered as chat bubbles on the assistant pages."""
    if not getattr(user, 'is_authenticated', False):
        return []
    try:
        rows = BankingConversation.objects.filter(user=user).prefetch_related(
            'sources'
        ).order_by('-created_at')[:limit]
    except Exception:
        return []
    return list(reversed(list(rows)))
