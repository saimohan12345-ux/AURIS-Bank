"""Customer banking UI and JSON endpoints.

The views only orchestrate: validation and money movement live in
``banking.services`` / ``banking.ledger``.
"""

import json

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from security.permissions import api_customer_required, customer_required, permission_required_any

from . import disputes as dispute_service
from . import services
from .exceptions import AmbiguousBeneficiary, BankingError, InsufficientFunds
from .forms import BeneficiaryForm, ManualTransferForm, StatementFilterForm
from .models import BankTransaction, DisputeStatus, TransactionDispute, TransactionStatus
from .utils import money


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _json_body(request):
    if request.content_type == 'application/json' and request.body:
        try:
            return json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST


def _error_response(exc, status=400):
    payload = {
        'ok': False,
        'error': exc.code,
        'message': exc.message,
    }
    if isinstance(exc, AmbiguousBeneficiary):
        payload['candidates'] = exc.candidates
        status = 409
    elif isinstance(exc, InsufficientFunds):
        status = 409
    return JsonResponse(payload, status=status)


def _transaction_payload(transaction):
    return {
        'reference': transaction.reference,
        'status': transaction.status,
        'status_display': transaction.get_status_display(),
        'amount': str(transaction.amount),
        'amount_display': money(transaction.amount),
        'currency': transaction.currency,
        'beneficiary_name': transaction.beneficiary_name,
        'beneficiary_account_masked': 'XXXX' + (transaction.beneficiary_account_number or '')[-4:],
        'risk_level': transaction.risk_level,
        'created_at': transaction.created_at.isoformat(),
        'completed_at': transaction.completed_at.isoformat() if transaction.completed_at else None,
        'failure_reason': transaction.failure_reason,
    }


def _owned_transaction(user, reference):
    return get_object_or_404(
        BankTransaction.objects.select_related(
            'source_account', 'destination_account', 'beneficiary'
        ),
        reference=reference,
        initiated_by=user,
    )


# ---------------------------------------------------------------------------
# Manual transfer
# ---------------------------------------------------------------------------
@customer_required
def manual_transfer(request):
    profile = request.user.banking_profile
    account = services.ensure_account(request.user)

    if request.method == 'POST':
        form = ManualTransferForm(request.POST, user=request.user)
        if form.is_valid():
            request.session.save()
            try:
                prepared = services.prepare_transfer(
                    request.user,
                    beneficiary=form.cleaned_data['beneficiary'],
                    amount=form.cleaned_data['amount'],
                    remarks=form.cleaned_data['remarks'],
                    idempotency_key=form.cleaned_data['idempotency_token'],
                    account=account,
                    session_key=request.session.session_key or '',
                    source='manual',
                )
            except BankingError as exc:
                messages.error(request, exc.message)
            else:
                request.session[f'debug_otp_{prepared.transaction.reference}'] = prepared.debug_otp
                request.session[f'debug_otp1_{prepared.transaction.reference}'] = prepared.debug_otp1
                request.session[f'debug_otp2_{prepared.transaction.reference}'] = prepared.debug_otp2
                if prepared.duplicate:
                    messages.info(request, 'This transfer was already prepared; no duplicate was created.')
                if prepared.requires_pin:
                    messages.info(request, 'Enter your Transaction PIN to confirm this transfer.')
                elif prepared.requires_two_step:
                    messages.warning(
                        request,
                        f'Huge transaction: amount exceeds your transfer limit of ₹{account.per_transaction_limit:,.2f}. '
                        'Two-step verification has been initiated. Two separate OTPs were sent to your email address.'
                    )
                elif prepared.otp_sent:
                    messages.info(request, 'A transaction verification code was sent to your email address.')
                elif prepared.debug_otp:
                    messages.info(
                        request,
                        'Verification code dispatched. Please check your email inbox.',
                    )
                else:
                    messages.warning(request, f'Verification code delivery failed: {prepared.otp_error}')
                return redirect('transfer_otp', reference=prepared.transaction.reference)
    else:
        form = ManualTransferForm(user=request.user)

    return render(request, 'users/manual_transfer.html', {
        'form': form,
        'profile': profile,
        'account': account,
        'available_balance': services.get_available_balance(request.user, account),
        'beneficiaries': request.user.beneficiaries.filter(is_active=True),
        'per_transaction_limit': account.per_transaction_limit,
        'daily_limit': account.daily_transfer_limit,
        'transferred_today': services.daily_transferred_today(account),
    })


@customer_required
def transfer_otp(request, reference):
    transaction = _owned_transaction(request.user, reference)

    if transaction.status != TransactionStatus.AWAITING_OTP:
        messages.info(request, 'This transfer is no longer awaiting verification.')
        return redirect('transaction_detail', reference=reference)

    if request.method == 'POST':
        if request.POST.get('cancel'):
            try:
                services.cancel_pending_transfer(request.user, transaction.pk)
                messages.success(request, 'The pending transfer was cancelled. No money was debited.')
            except BankingError as exc:
                messages.error(request, exc.message)
            return redirect('transaction_history')

        otp = (request.POST.get('otp') or '').strip()
        otp2 = (request.POST.get('otp2') or '').strip()
        outcome = services.confirm_transfer(
            request.user, transaction.pk, otp,
            session_key=request.session.session_key or '',
            otp2=otp2 or None,
        )
        if outcome.ok:
            request.session.pop(f'debug_otp_{reference}', None)
            request.session.pop(f'debug_otp1_{reference}', None)
            request.session.pop(f'debug_otp2_{reference}', None)
            messages.success(
                request,
                f'Transfer completed. Reference {outcome.transaction.reference}. '
                f'Available balance {money(outcome.transaction.source_account.balance)}.',
            )
            return redirect('transaction_detail', reference=reference)
        messages.error(request, outcome.message)

    from security.models import OTPChallenge, OTPPurpose
    profile = getattr(request.user, 'banking_profile', None)
    has_otp_challenge = OTPChallenge.objects.filter(
        user=request.user, transaction=transaction,
        purpose__in=(OTPPurpose.TRANSACTION, OTPPurpose.TRANSACTION_STEP2),
    ).exists()
    use_pin = bool(profile and profile.has_transaction_pin and not has_otp_challenge)

    debug_otp = request.session.get(f'debug_otp_{reference}', '')
    debug_otp1 = request.session.get(f'debug_otp1_{reference}', '')
    debug_otp2 = request.session.get(f'debug_otp2_{reference}', '')
    return render(request, 'users/transfer_otp.html', {
        'transaction': transaction,
        'use_pin': use_pin,
        'debug_otp': debug_otp,
        'debug_otp1': debug_otp1,
        'debug_otp2': debug_otp2,
        'available_balance': services.get_available_balance(request.user),
    })


@customer_required
def transaction_detail(request, reference):
    transaction = _owned_transaction(request.user, reference)
    return render(request, 'users/transaction_detail.html', {
        'transaction': transaction,
        'entries': transaction.entries.select_related('account'),
        'audit_logs': transaction.audit_logs.select_related('actor'),
        'risk_signals': [
            signal for assessment in transaction.risk_assessments.all()
            for signal in (assessment.signals or [])
        ],
    })


@customer_required
@require_POST
def cancel_transfer(request, reference):
    transaction = _owned_transaction(request.user, reference)
    try:
        services.cancel_pending_transfer(request.user, transaction.pk)
        messages.success(request, 'Pending transfer cancelled. No money was debited.')
    except BankingError as exc:
        messages.error(request, exc.message)
    return redirect('transaction_detail', reference=reference)


# ---------------------------------------------------------------------------
# History and statement
# ---------------------------------------------------------------------------
@customer_required
def transaction_history(request):
    account = services.ensure_account(request.user)
    queryset = BankTransaction.objects.filter(
        Q(source_account=account) | Q(destination_account=account)
    ).select_related('source_account', 'destination_account')

    status = request.GET.get('status')
    if status in TransactionStatus.values:
        queryset = queryset.filter(status=status)
    search = (request.GET.get('q') or '').strip()
    if search:
        queryset = queryset.filter(
            Q(reference__icontains=search) | Q(beneficiary_name__icontains=search)
        )

    paginator = Paginator(queryset, 20)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'users/transaction_history.html', {
        'page_obj': page,
        'account': account,
        'status_choices': TransactionStatus.choices,
        'current_status': status or '',
        'query': search,
    })


@customer_required
def account_statement(request):
    account = services.ensure_account(request.user)
    form = StatementFilterForm(request.GET or None)
    start = end = None
    if form.is_valid():
        start = form.cleaned_data.get('start')
        end = form.cleaned_data.get('end')

    entries = services.get_account_statement(
        request.user, account=account, start=start, end=end, limit=500
    )
    return render(request, 'users/account_statement.html', {
        'form': form,
        'account': account,
        'entries': entries,
        'available_balance': services.get_available_balance(request.user, account),
    })


@customer_required
@require_POST
def account_statement_telegram(request):
    """Send the current statement filter to the customer's Telegram chat."""
    account = services.ensure_account(request.user)
    form = StatementFilterForm(request.POST or None)
    start = end = None
    if form.is_valid():
        start = form.cleaned_data.get('start')
        end = form.cleaned_data.get('end')

    entries = list(services.get_account_statement(
        request.user, account=account, start=start, end=end, limit=500
    ))

    from telegram_notifications import services as notifier
    outbox = notifier.send_account_statement_notification(
        request.user, account, entries, start=start, end=end,
    )

    if outbox.status == notifier.OutboxStatus.SENT:
        messages.success(request, 'Your statement was sent to your Telegram account.')
    elif outbox.status == notifier.OutboxStatus.SKIPPED:
        messages.warning(request, outbox.last_error or 'Statement could not be sent to Telegram.')
    else:
        messages.error(request, outbox.last_error or 'Statement delivery failed.')
    return redirect('account_statement')


@customer_required
def add_beneficiary(request):
    form = BeneficiaryForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            beneficiary = services.add_beneficiary(
                request.user,
                name=form.cleaned_data['name'],
                account_number=form.cleaned_data['account_number'],
                bank_name=form.cleaned_data['bank_name'],
                nickname=form.cleaned_data['nickname'],
            )
        except BankingError as exc:
            messages.error(request, exc.message)
        else:
            if beneficiary.linked_account is None:
                messages.warning(
                    request,
                    'Beneficiary saved, but the account is outside the simulated bank. '
                    'Transfers to it will not be possible.',
                )
            else:
                messages.success(request, 'Beneficiary added.')
            return redirect('manual_transfer')

    return render(request, 'users/add_beneficiary.html', {
        'form': form,
        'beneficiaries': request.user.beneficiaries.filter(is_active=True),
    })


# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------
@api_customer_required
@require_GET
def api_balance(request):
    account = services.ensure_account(request.user)
    available = services.get_available_balance(request.user, account)
    return JsonResponse({
        'ok': True,
        'account': {
            'masked_number': account.masked_number,
            'account_type': account.get_account_type_display(),
            'currency': account.currency,
        },
        'available_balance': str(available),
        'available_balance_display': money(available),
        'ledger_balance': str(account.balance),
        'ledger_balance_display': money(account.balance),
    })


@api_customer_required
@require_GET
def api_transactions(request):
    try:
        limit = min(max(int(request.GET.get('limit', 10)), 1), 50)
    except (TypeError, ValueError):
        limit = 10
    items = [_transaction_payload(txn)
             for txn in services.recent_transactions(request.user, limit=limit)]
    return JsonResponse({'ok': True, 'transactions': items})


@api_customer_required
@require_POST
def api_prepare_transfer(request):
    limit = services.rate_limit_voice_transfer(request.user)
    if not limit.allowed:
        return JsonResponse({
            'ok': False, 'error': 'rate_limited',
            'message': 'Too many transfer attempts. Please wait a few minutes.',
        }, status=429)

    data = _json_body(request)
    request.session.save()
    try:
        prepared = services.prepare_transfer(
            request.user,
            amount=data.get('amount'),
            beneficiary_id=data.get('beneficiary_id') or None,
            beneficiary_name=data.get('beneficiary_name') or data.get('beneficiary') or '',
            remarks=data.get('remarks') or '',
            idempotency_key=data.get('idempotency_key') or None,
            session_key=request.session.session_key or '',
            source='api',
        )
    except BankingError as exc:
        return _error_response(exc)

    payload = _transaction_payload(prepared.transaction)
    payload.update({
        'ok': True,
        'requires_otp': True,
        'otp_sent': prepared.otp_sent,
        'otp_error': prepared.otp_error,
        'risk': prepared.risk,
        'duplicate': prepared.duplicate,
        'message': (
            f'Transfer of {money(prepared.transaction.amount)} to '
            f'{prepared.transaction.beneficiary_name} is ready. '
            'Enter the verification code to confirm.'
        ),
    })
    if prepared.debug_otp:
        payload['debug_otp'] = prepared.debug_otp
    return JsonResponse(payload, status=201)


@api_customer_required
@require_POST
def api_confirm_transfer(request):
    data = _json_body(request)
    reference = (data.get('reference') or '').strip()
    transaction_id = data.get('transaction_id') or None
    if transaction_id:
        transaction = BankTransaction.objects.filter(
            pk=transaction_id, initiated_by=request.user
        ).first()
    else:
        transaction = BankTransaction.objects.filter(
            reference=reference, initiated_by=request.user
        ).first()

    if transaction is None:
        return JsonResponse(
            {'ok': False, 'error': 'not_found', 'message': 'Transaction not found.'},
            status=404,
        )

    outcome = services.confirm_transfer(
        request.user, transaction.pk, (data.get('otp') or '').strip(),
        session_key=request.session.session_key or '',
    )
    transaction.refresh_from_db()
    payload = _transaction_payload(transaction)
    payload.update({
        'ok': outcome.ok,
        'message': outcome.message,
    })
    if outcome.ok:
        account = transaction.source_account
        payload['available_balance'] = str(
            services.get_available_balance(request.user, account)
        )
        payload['available_balance_display'] = money(
            services.get_available_balance(request.user, account)
        )
    return JsonResponse(payload, status=200 if outcome.ok else 409)


@api_customer_required
@require_GET
def api_transaction_status(request, reference):
    transaction = BankTransaction.objects.filter(
        reference=reference, initiated_by=request.user
    ).first()
    if transaction is None:
        return JsonResponse(
            {'ok': False, 'error': 'not_found', 'message': 'Transaction not found.'},
            status=404,
        )
    return JsonResponse({'ok': True, 'transaction': _transaction_payload(transaction)})


@api_customer_required
@require_POST
def api_cancel_transfer(request, reference):
    transaction = BankTransaction.objects.filter(
        reference=reference, initiated_by=request.user
    ).first()
    if transaction is None:
        return JsonResponse(
            {'ok': False, 'error': 'not_found', 'message': 'Transaction not found.'},
            status=404,
        )
    try:
        services.cancel_pending_transfer(request.user, transaction.pk)
    except BankingError as exc:
        return _error_response(exc)
    transaction.refresh_from_db()
    return JsonResponse({
        'ok': True,
        'message': f'Transfer {transaction.reference} was cancelled. No money was debited.',
        'transaction': _transaction_payload(transaction),
    })


# ---------------------------------------------------------------------------
# Transaction disputes (fraud / mistake reports)
# ---------------------------------------------------------------------------
@customer_required
def dispute_list(request):
    """The customer's own dispute requests."""
    rows = dispute_service.list_disputes(request.user, limit=50)
    return render(request, 'users/dispute_list.html', {
        'disputes': rows,
        'dispute_window_days': dispute_service.dispute_window_days(),
    })


@customer_required
def dispute_detail(request, reference):
    """One dispute of the customer, with the transaction it is about."""
    dispute = get_object_or_404(
        TransactionDispute.objects.select_related('transaction', 'reversal_transaction'),
        reference=reference, user=request.user,
    )
    return render(request, 'users/dispute_detail.html', {
        'dispute': dispute,
        'transaction': dispute.transaction,
        'reversal': dispute.reversal_transaction,
    })


@permission_required_any('banking.review_dispute')
def admin_dispute_queue(request):
    """Support queue: every open dispute, newest first."""
    status_filter = (request.GET.get('status') or '').strip().upper()
    rows = TransactionDispute.objects.select_related(
        'transaction', 'user', 'reviewed_by'
    ).order_by('-created_at')
    if status_filter in DisputeStatus.values:
        rows = rows.filter(status=status_filter)
    else:
        rows = rows.filter(status__in=[
            DisputeStatus.OPEN, DisputeStatus.AWAITING_OTP,
            DisputeStatus.CONFIRMED, DisputeStatus.UNDER_REVIEW,
        ])
    rows = rows[:200]
    counts = {
        'open': TransactionDispute.objects.filter(status__in=[
            DisputeStatus.OPEN, DisputeStatus.AWAITING_OTP,
            DisputeStatus.CONFIRMED, DisputeStatus.UNDER_REVIEW,
        ]).count(),
        'review': TransactionDispute.objects.filter(
            status=DisputeStatus.UNDER_REVIEW).count(),
        'reversed': TransactionDispute.objects.filter(
            status=DisputeStatus.REVERSED).count(),
        'rejected': TransactionDispute.objects.filter(
            status=DisputeStatus.REJECTED).count(),
    }
    return render(request, 'admin/dispute_queue.html', {
        'disputes': rows,
        'counts': counts,
        'status_filter': status_filter,
        'statuses': DisputeStatus.choices,
    })


@permission_required_any('banking.review_dispute')
@require_POST
def admin_dispute_decide(request, reference):
    """Support decision: approve the recovery or reject the dispute."""
    dispute = get_object_or_404(TransactionDispute, reference=reference)
    decision = (request.POST.get('decision') or '').strip().lower()
    notes = (request.POST.get('notes') or '').strip()
    try:
        dispute_service.review_dispute(request.user, dispute, decision, notes)
    except BankingError as exc:
        messages.error(request, exc.message)
        return redirect('admin_dispute_queue')
    except Exception as exc:  # pragma: no cover - defensive
        messages.error(request, f'The dispute could not be decided: {exc}')
        return redirect('admin_dispute_queue')
    if decision == 'approve':
        messages.success(request, f'Dispute {dispute.reference} approved and the amount recovered.')
    else:
        messages.success(request, f'Dispute {dispute.reference} rejected.')
    return redirect('admin_dispute_queue')
