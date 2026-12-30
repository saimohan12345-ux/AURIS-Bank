"""Expose the customer's account summary to every template (fail-safe)."""


def banking_context(request):
    context = {
        'nav_account': None,
        'nav_available_balance': None,
        'nav_ledger_balance': None,
        'nav_pending_notifications': 0,
        'nav_is_staff': False,
    }
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return context

    context['nav_is_staff'] = bool(user.is_staff)
    profile = getattr(user, 'banking_profile', None)
    if profile is None:
        return context

    try:
        from .services import ensure_account, get_available_balance

        account = ensure_account(user)
        context.update({
            'nav_account': account,
            'nav_available_balance': get_available_balance(user, account),
            'nav_ledger_balance': account.balance,
        })
        if user.is_staff:
            from telegram_notifications.models import NotificationOutbox, OutboxStatus

            context['nav_pending_notifications'] = NotificationOutbox.objects.filter(
                status__in=(OutboxStatus.PENDING, OutboxStatus.FAILED)
            ).count()
            try:
                from loans.models import LoanApplication, OPEN_STATUSES

                context['open_loan_count'] = LoanApplication.objects.filter(
                    status__in=OPEN_STATUSES
                ).count()
            except Exception:
                context['open_loan_count'] = 0
    except Exception:
        # A context processor must never break page rendering.
        pass
    return context
