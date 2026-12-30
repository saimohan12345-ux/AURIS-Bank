"""Loan portal, application workflow and administrator decisions."""

from datetime import date
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.db import transaction as db_transaction
from django.db.models import Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from banking import services as banking_services
from banking.models import BankTransaction, TransactionType
from banking.utils import money as money_display, new_reference
from security.audit import log_admin_action, record_event
from security.models import SecurityEventType, Severity
from security.permissions import customer_required, permission_required_any

from . import eligibility
from .forms import LoanApplicationForm, LoanDecisionForm, LoanDocumentForm, LoanPolicyForm
from .models import (
    DocumentStatus,
    EmploymentType,
    LoanApplication,
    LoanDisbursement,
    LoanDocument,
    LoanPolicy,
    LoanProduct,
    LoanRepaymentSchedule,
    LoanReview,
    LoanStatus,
    OPEN_STATUSES,
)
from telegram_notifications import services as notifications


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _policy_for(product):
    return getattr(product, 'policy', None) or LoanPolicy(product=product)


def _required_documents(application):
    policy = _policy_for(application.product)
    required = policy.required_documents or [
        'Identity proof', 'Address proof', 'Income proof',
    ]
    uploaded = set(application.documents.values_list('document_type', flat=True))
    return [
        {'name': name, 'uploaded': name in uploaded}
        for name in required
    ]


def _new_loan_reference():
    for _ in range(20):
        reference = new_reference('LOAN')
        if not LoanApplication.objects.filter(reference=reference).exists():
            return reference
    raise RuntimeError('Could not allocate a loan reference.')


def _customer_application(user, reference):
    return get_object_or_404(
        LoanApplication.objects.select_related('product', 'decided_by', 'applicant'),
        reference=reference, applicant=user,
    )


# ---------------------------------------------------------------------------
# Customer portal
# ---------------------------------------------------------------------------
@customer_required
def loan_portal(request):
    products = LoanProduct.objects.filter(is_active=True).select_related('policy')
    applications = LoanApplication.objects.filter(
        applicant=request.user
    ).select_related('product')
    return render(request, 'users/loan_portal.html', {
        'products': products,
        'applications': applications,
        'profile': request.user.banking_profile,
    })


@customer_required
def loan_apply(request):
    code = request.GET.get('product') or request.POST.get('product')
    product = LoanProduct.objects.filter(code=code, is_active=True).first() if code else None
    if product is None:
        product = LoanProduct.objects.filter(is_active=True).first()
    if product is None:
        messages.error(request, 'No loan products are available right now.')
        return redirect('loan_portal')

    policy = _policy_for(product)
    profile = request.user.banking_profile

    initial = {
        'requested_amount': request.GET.get('amount') or product.min_amount,
        'tenure_months': product.min_tenure_months,
        'employment_type': EmploymentType.SALARIED,
    }
    form = LoanApplicationForm(request.POST or None, product=product, initial=initial)

    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        age = eligibility.age_from_dob(profile.date_of_birth)
        result = eligibility.assess(
            product, policy,
            amount=data['requested_amount'],
            tenure_months=data['tenure_months'],
            monthly_income=data['monthly_income'],
            employment_type=data['employment_type'],
            employment_months=data['employment_months'],
            existing_obligations=data['existing_monthly_obligations'],
            age=age,
        )
        with db_transaction.atomic():
            application = LoanApplication.objects.create(
                reference=_new_loan_reference(),
                applicant=request.user,
                product=product,
                requested_amount=data['requested_amount'],
                tenure_months=data['tenure_months'],
                monthly_income=data['monthly_income'],
                employment_type=data['employment_type'],
                employment_months=data['employment_months'],
                existing_monthly_obligations=data['existing_monthly_obligations'],
                purpose=data['purpose'],
                status=LoanStatus.SUBMITTED,
                indicative_eligible=result.eligible,
                indicative_emi=result.emi,
                eligibility_reasons=result.checks,
                declarations_accepted=True,
                submitted_at=timezone.now(),
            )
            LoanReview.objects.create(
                application=application, reviewer=request.user,
                action='SUBMITTED', notes='Application submitted by customer.',
            )
        record_event(
            user=request.user, event_type=SecurityEventType.LOAN_SUBMITTED,
            severity=Severity.INFO, description=f'Loan application {application.reference} submitted',
            metadata={'reference': application.reference, 'product': product.code},
        )
        notifications.send_loan_application_notification(request.user, application)
        messages.success(
            request,
            f'Application {application.reference} submitted. '
            'Indicative eligibility is shown for information only; an authorised officer decides.',
        )
        return redirect('loan_application_detail', reference=application.reference)

    return render(request, 'users/loan_application_form.html', {
        'form': form,
        'product': product,
        'policy': policy,
        'products': LoanProduct.objects.filter(is_active=True),
        'required_documents': policy.required_documents,
    })


@customer_required
def loan_application_detail(request, reference):
    application = _customer_application(request.user, reference)
    documents = application.documents.all()
    reviews = application.reviews.select_related('reviewer').order_by('created_at')
    schedule = application.repayment_schedule.all()[:12]
    disbursement = getattr(application, 'disbursement', None)
    return render(request, 'users/loan_application_detail.html', {
        'application': application,
        'documents': documents,
        'documents_checklist': _required_documents(application),
        'reviews': [review for review in reviews if review.action != 'INTERNAL_NOTE'],
        'schedule': schedule,
        'disbursement': disbursement,
        'document_form': LoanDocumentForm(
            document_types=[item['name'] for item in _required_documents(application)]
        ),
    })


@customer_required
@require_POST
def loan_document_upload(request, reference):
    application = _customer_application(request.user, reference)
    if application.status not in OPEN_STATUSES:
        messages.error(request, 'Documents cannot be added to this application now.')
        return redirect('loan_application_detail', reference=reference)

    document_types = [item['name'] for item in _required_documents(application)]
    form = LoanDocumentForm(request.POST, request.FILES, document_types=document_types)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect('loan_application_detail', reference=reference)

    upload = form.cleaned_data['file']
    LoanDocument.objects.create(
        application=application,
        document_type=form.cleaned_data['document_type'],
        file=upload,
        original_name=(upload.name or '')[:255],
        status=DocumentStatus.UPLOADED,
    )
    LoanReview.objects.create(
        application=application, reviewer=request.user, action='DOCUMENT_UPLOADED',
        notes=form.cleaned_data['document_type'],
    )
    notifications.enqueue(
        request.user, 'LOAN_SUBMITTED',
        f'AURIS Bank - Document received\n\nWe received your '
        f'{form.cleaned_data["document_type"]} for application {application.reference}. '
        'An authorised officer will review it.',
        dedupe_key=f'loan-doc-{application.reference}-{timezone.now():%Y%m%d%H%M%S}',
    )
    messages.success(request, 'Document uploaded securely.')
    return redirect('loan_application_detail', reference=reference)


@customer_required
@require_GET
def loan_document_download(request, document_id):
    document = get_object_or_404(LoanDocument.objects.select_related('application'), pk=document_id)
    if document.application.applicant_id != request.user.pk:
        raise Http404('Document not found.')
    try:
        handle = document.file.open('rb')
    except FileNotFoundError:
        raise Http404('The document file is missing.')
    return FileResponse(
        handle, as_attachment=True,
        filename=document.original_name or document.file.name.split('/')[-1],
    )


@customer_required
@require_GET
def loan_emi_calculator(request):
    code = request.GET.get('product')
    product = LoanProduct.objects.filter(code=code, is_active=True).first()
    if product is None:
        return JsonResponse({'ok': False, 'error': 'unknown_product'}, status=404)
    try:
        amount = Decimal(str(request.GET.get('amount') or product.min_amount))
        tenure = int(request.GET.get('tenure') or product.min_tenure_months)
    except (ValueError, TypeError):
        return JsonResponse({'ok': False, 'error': 'invalid_parameters'}, status=400)
    if tenure <= 0 or amount <= 0:
        return JsonResponse({'ok': False, 'error': 'invalid_parameters'}, status=400)
    emi = eligibility.calculate_emi(amount, product.annual_interest_rate, tenure)
    return JsonResponse({
        'ok': True,
        'product': product.code,
        'amount': str(amount),
        'tenure_months': tenure,
        'annual_interest_rate': str(product.annual_interest_rate),
        'indicative_emi': str(emi),
        'indicative_emi_display': money_display(emi),
        'total_payable': str(emi * tenure),
        'disclaimer': 'Indicative only. Final terms are set by an authorised bank officer.',
    })


# ---------------------------------------------------------------------------
# Administrator loan portal
# ---------------------------------------------------------------------------
ADMIN_LOAN_PERMS = ('loans.review_loan', 'loans.approve_loan', 'loans.manage_loan_policy',
                    'loans.disburse_loan')


@permission_required_any(*ADMIN_LOAN_PERMS)
def admin_loan_dashboard(request):
    applications = LoanApplication.objects.select_related('product', 'applicant').all()

    status = request.GET.get('status')
    if status in LoanStatus.values:
        applications = applications.filter(status=status)
    product_code = request.GET.get('product')
    if product_code:
        applications = applications.filter(product__code=product_code)
    query = (request.GET.get('q') or '').strip()
    if query:
        applications = applications.filter(
            Q(reference__icontains=query) |
            Q(applicant__username__icontains=query) |
            Q(applicant__email__icontains=query)
        )

    stats = {
        'open': LoanApplication.objects.filter(status__in=OPEN_STATUSES).count(),
        'approved': LoanApplication.objects.filter(status=LoanStatus.APPROVED).count(),
        'rejected': LoanApplication.objects.filter(status=LoanStatus.REJECTED).count(),
        'disbursed': LoanApplication.objects.filter(status=LoanStatus.DISBURSED).count(),
    }
    return render(request, 'admin/loan_dashboard.html', {
        'applications': applications[:200],
        'products': LoanProduct.objects.all(),
        'status_choices': LoanStatus.choices,
        'current_status': status or '',
        'current_product': product_code or '',
        'query': query,
        'stats': stats,
        'can_approve': request.user.has_perm('loans.approve_loan') or request.user.is_superuser,
        'can_disburse': request.user.has_perm('loans.disburse_loan') or request.user.is_superuser,
        'can_manage_policy': request.user.has_perm('loans.manage_loan_policy') or request.user.is_superuser,
    })


@permission_required_any(*ADMIN_LOAN_PERMS)
def admin_loan_detail(request, reference):
    application = get_object_or_404(
        LoanApplication.objects.select_related('product', 'applicant', 'decided_by'),
        reference=reference,
    )
    return render(request, 'admin/loan_application_detail.html', {
        'application': application,
        'documents': application.documents.all(),
        'documents_checklist': _required_documents(application),
        'reviews': application.reviews.select_related('reviewer').order_by('-created_at'),
        'schedule': application.repayment_schedule.all()[:18],
        'disbursement': getattr(application, 'disbursement', None),
        'decision_form': LoanDecisionForm(application=application),
        'can_approve': request.user.has_perm('loans.approve_loan') or request.user.is_superuser,
        'can_disburse': request.user.has_perm('loans.disburse_loan') or request.user.is_superuser,
        'bank_transactions': BankTransaction.objects.filter(
            loan_disbursements__application=application
        ),
    })


@permission_required_any('loans.approve_loan')
@require_POST
def admin_loan_decide(request, reference):
    application = get_object_or_404(LoanApplication, reference=reference)
    form = LoanDecisionForm(request.POST, application=application)
    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect('admin_loan_detail', reference=reference)

    action = form.cleaned_data['action']
    reason = (form.cleaned_data.get('reason') or '').strip()
    notes = (form.cleaned_data.get('notes') or '').strip()

    with db_transaction.atomic():
        application = LoanApplication.objects.select_for_update().select_related(
            'product'
        ).get(pk=application.pk)

        if action == 'note':
            LoanReview.objects.create(application=application, reviewer=request.user,
                                      action='INTERNAL_NOTE', notes=notes or reason)
            log_admin_action(actor=request.user, action='LOAN_INTERNAL_NOTE',
                             target=application, details={'note': notes[:200]}, request=request)
            messages.success(request, 'Internal note recorded.')
            return redirect('admin_loan_detail', reference=reference)

        if application.status not in OPEN_STATUSES:
            messages.error(
                request,
                f'This application is {application.get_status_display().lower()} '
                'and cannot be changed.',
            )
            return redirect('admin_loan_detail', reference=reference)

        if action == 'request_documents':
            application.status = LoanStatus.DOCUMENTS_PENDING
            application.decision_reason = reason or 'Additional documents required.'
            application.save(update_fields=['status', 'decision_reason', 'updated_at'])
            LoanReview.objects.create(application=application, reviewer=request.user,
                                      action='DOCUMENTS_REQUESTED',
                                      notes=notes or reason)
            log_admin_action(actor=request.user, action='LOAN_DOCUMENTS_REQUESTED',
                             target=application, details={'reason': reason}, request=request)
            db_transaction.on_commit(
                lambda: notifications.enqueue(
                    application.applicant, 'LOAN_DECISION',
                    'AURIS Bank - Additional Documents Required\n\n'
                    f'Application reference: {application.reference}\n'
                    f'Please log in to review the request: {reason or "additional documents"}',
                    dedupe_key=f'loan-docs-request-{application.reference}-{timezone.now():%Y%m%d%H%M%S}',
                )
            )
            messages.success(request, 'Additional documents requested.')
            return redirect('admin_loan_detail', reference=reference)

        if action == 'reject':
            application.status = LoanStatus.REJECTED
            application.decision_reason = reason
            application.decided_by = request.user
            application.decided_at = timezone.now()
            application.save(update_fields=[
                'status', 'decision_reason', 'decided_by', 'decided_at', 'updated_at',
            ])
            LoanReview.objects.create(application=application, reviewer=request.user,
                                      action='REJECTED', notes=reason)
            record_event(
                user=application.applicant, event_type=SecurityEventType.LOAN_DECIDED,
                severity=Severity.INFO,
                description=f'Loan {application.reference} rejected',
                metadata={'reference': application.reference, 'decision': 'REJECTED'},
            )
            log_admin_action(actor=request.user, action='LOAN_REJECTED', target=application,
                             details={'reason': reason}, request=request)
            db_transaction.on_commit(
                lambda: notifications.send_loan_decision_notification(
                    application.applicant, application
                )
            )
            messages.success(request, 'Loan application rejected and the customer notified.')
            return redirect('admin_loan_detail', reference=reference)

        # action == approve
        missing = [item['name'] for item in _required_documents(application)
                   if not item['uploaded']]
        if missing:
            messages.error(
                request,
                'Cannot approve: required documents are missing (' + ', '.join(missing) + ').',
            )
            return redirect('admin_loan_detail', reference=reference)

        approved_amount = form.cleaned_data.get('approved_amount') or application.requested_amount
        if approved_amount > application.requested_amount:
            messages.error(request, 'Approved amount cannot exceed the requested amount.')
            return redirect('admin_loan_detail', reference=reference)
        if not (application.product.min_amount <= approved_amount <= application.product.max_amount):
            messages.error(request, 'Approved amount is outside the product limits.')
            return redirect('admin_loan_detail', reference=reference)

        application.status = LoanStatus.APPROVED
        application.approved_amount = approved_amount
        application.decision_reason = reason or 'Approved subject to recorded terms.'
        application.decided_by = request.user
        application.decided_at = timezone.now()
        application.indicative_emi = eligibility.calculate_emi(
            approved_amount, application.product.annual_interest_rate,
            application.tenure_months,
        )
        application.save(update_fields=[
            'status', 'approved_amount', 'decision_reason', 'decided_by', 'decided_at',
            'indicative_emi', 'updated_at',
        ])
        LoanReview.objects.create(application=application, reviewer=request.user,
                                  action='APPROVED', notes=reason or 'Approved')
        record_event(
            user=application.applicant, event_type=SecurityEventType.LOAN_DECIDED,
            severity=Severity.INFO,
            description=f'Loan {application.reference} approved',
            metadata={'reference': application.reference, 'decision': 'APPROVED'},
        )
        log_admin_action(actor=request.user, action='LOAN_APPROVED', target=application,
                         details={'approved_amount': str(approved_amount)}, request=request)
        db_transaction.on_commit(
            lambda: notifications.send_loan_decision_notification(
                application.applicant, application
            )
        )
        messages.success(request, 'Loan approved. The customer has been notified.')
        return redirect('admin_loan_detail', reference=reference)


@permission_required_any('loans.disburse_loan')
@require_POST
def admin_loan_disburse(request, reference):
    with db_transaction.atomic():
        application = LoanApplication.objects.select_for_update().select_related(
            'product', 'applicant'
        ).filter(reference=reference).first()
        if application is None:
            raise Http404('Application not found.')
        if application.status != LoanStatus.APPROVED:
            messages.error(request, 'Only an approved application can be disbursed.')
            return redirect('admin_loan_detail', reference=reference)
        if hasattr(application, 'disbursement'):
            messages.error(request, 'This application has already been disbursed.')
            return redirect('admin_loan_detail', reference=reference)

        amount = application.approved_amount or application.requested_amount
        try:
            account = banking_services.ensure_account(application.applicant)
            transaction = banking_services.ledger.credit_account(
                account, amount, actor=request.user,
                transaction_type=TransactionType.LOAN_DISBURSEMENT,
                remarks=f'Simulated disbursement for {application.reference}',
                reference_prefix='DISB',
            )
        except Exception as exc:
            messages.error(request, f'Disbursement failed: {exc}')
            return redirect('admin_loan_detail', reference=reference)

        disbursement = LoanDisbursement.objects.create(
            application=application,
            amount=amount,
            reference=new_reference('LND'),
            disbursed_by=request.user,
            bank_transaction=transaction,
            note='Simulated disbursement - no real funds were transferred.',
        )
        schedule_rows = eligibility.build_repayment_schedule(
            amount, application.product.annual_interest_rate,
            application.tenure_months, start_date=date.today(),
        )
        LoanRepaymentSchedule.objects.bulk_create([
            LoanRepaymentSchedule(
                application=application,
                installment_number=row['installment_number'],
                due_date=row['due_date'],
                principal=row['principal'],
                interest=row['interest'],
                total=row['total'],
            )
            for row in schedule_rows
        ])
        application.status = LoanStatus.DISBURSED
        application.save(update_fields=['status', 'updated_at'])
        LoanReview.objects.create(application=application, reviewer=request.user,
                                  action='DISBURSED',
                                  notes=f'Simulated disbursement {disbursement.reference}')
        log_admin_action(actor=request.user, action='LOAN_DISBURSED', target=application,
                         details={'amount': str(amount), 'disbursement': disbursement.reference},
                         request=request)
        db_transaction.on_commit(
            lambda: notifications.send_loan_disbursement_notification(
                application.applicant, application, disbursement
            )
        )

    messages.success(request, 'Simulated disbursement recorded and credited to the customer account.')
    return redirect('admin_loan_detail', reference=reference)


@permission_required_any('loans.manage_loan_policy')
def admin_loan_policy(request):
    products = list(LoanProduct.objects.select_related('policy').all())

    if request.method == 'POST':
        product = get_object_or_404(LoanProduct, pk=request.POST.get('product_id'))
        form = LoanPolicyForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            policy = _policy_for(product)
            old = {
                'rate': str(product.annual_interest_rate),
                'min_amount': str(product.min_amount),
                'max_amount': str(product.max_amount),
            }
            product.annual_interest_rate = data['annual_interest_rate']
            product.min_amount = data['min_amount']
            product.max_amount = data['max_amount']
            product.min_tenure_months = data['min_tenure_months']
            product.max_tenure_months = data['max_tenure_months']
            product.save()

            policy.product = product
            policy.min_monthly_income = data['min_monthly_income']
            policy.min_employment_months = data['min_employment_months']
            policy.max_dti_ratio = data['max_dti_ratio']
            policy.min_age = data['min_age']
            policy.max_age = data['max_age']
            policy.max_loan_multiple = data['max_loan_multiple']
            policy.updated_by = request.user
            policy.save()

            log_admin_action(
                actor=request.user, action='LOAN_POLICY_UPDATED', target=policy,
                details={'product': product.code, 'old': old,
                         'new_rate': str(product.annual_interest_rate)},
                request=request,
            )
            messages.success(request, f'Policy for {product.name} updated.')
        else:
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
        return redirect('admin_loan_policy')

    forms = []
    for product in products:
        policy = _policy_for(product)
        forms.append({
            'product': product,
            'policy': policy,
            'form': LoanPolicyForm(initial={
                'annual_interest_rate': product.annual_interest_rate,
                'min_amount': product.min_amount,
                'max_amount': product.max_amount,
                'min_tenure_months': product.min_tenure_months,
                'max_tenure_months': product.max_tenure_months,
                'min_monthly_income': policy.min_monthly_income,
                'min_employment_months': policy.min_employment_months,
                'max_dti_ratio': policy.max_dti_ratio,
                'min_age': policy.min_age,
                'max_age': policy.max_age,
                'max_loan_multiple': policy.max_loan_multiple,
            }),
        })

    return render(request, 'admin/loan_policy_management.html', {'policy_forms': forms})


@permission_required_any(*ADMIN_LOAN_PERMS)
@require_GET
def admin_loan_document_download(request, document_id):
    document = get_object_or_404(LoanDocument.objects.select_related('application'), pk=document_id)
    try:
        handle = document.file.open('rb')
    except FileNotFoundError:
        raise Http404('The document file is missing.')
    log_admin_action(actor=request.user, action='LOAN_DOCUMENT_VIEWED',
                     target=document.application,
                     details={'document_type': document.document_type}, request=request)
    return FileResponse(
        handle, as_attachment=True,
        filename=document.original_name or document.file.name.split('/')[-1],
    )
