"""Optional Celery integration for the notification outbox.

The project works without Celery: ``manage.py process_notifications`` drains
the outbox.  When a Celery app is configured (Redis broker), this task can be
scheduled every minute.
"""

from .services import process_pending

try:
    from celery import shared_task

    @shared_task(name='telegram_notifications.process_outbox')
    def process_notification_outbox(limit=50):
        return process_pending(limit=limit)

except Exception:  # Celery not installed/configured
    def process_notification_outbox(limit=50):
        return process_pending(limit=limit)
