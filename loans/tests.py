"""Loan eligibility, application workflow and administrator decision tests."""

import tempfile
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from banking.models import BankAccount
from loans import eligibility
from loans.models import (
    LoanApplication,
    LoanDisbursement,
    LoanDocument,
    LoanPolicy,
    LoanProduct,
    LoanRepaymentSchedule,
    LoanStatus,
)
from users.models import RegisteredUser

User = get_user_model()
MEDIA_ROOT = tempfile.mkdtemp(prefix='sai-loan-tests-')


@override_settings(
    MEDIA_ROOT=MEDIA_ROOT,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    DEMO_OPENING_BALANCE='5000.00',
)
class LoanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            username='borrower@example.com', email='borrower@example.com',
            password='Str0ngPass!234', is_active=True,
        )
        RegisteredUser.objects.create(
            auth_user=cls.customer, name='Borrower', email='borrower@example.com',
            mobile='9111111111', date_of_birth=date(1992, 5, 20), is_active=True,
        )
        cls.other = User.objects.create_user(
            username='other@example.com', email='other@example.com',
            password='Str0ngPass!234', is_active=True,
        )
        RegisteredUser.objects.create(
            auth_user=cls.other, name='Other', email='other@example.com',
            mobile='9222222222', is_active=True,
        )
        cls.officer = User.objects.create_user(
            username='officer@example.com', email='officer@example.com',
            password='Str0ngPass!234', is_staff=True, is_active=True,
        )
        for codename in ('review_loan', 'approve_loan', 'disburse_loan',
                         'manage_loan_policy'):
            cls.officer.user_permissions.add(
                Permission.objects.get(codename=codename, content_type__app_label='loans')
            )
        RegisteredUser.objects.create(
            auth_user=cls.officer, name='Officer', email='officer@example.com',
            mobile='9333333333', is_active=True,
        )

        cls.product = LoanProduct.objects.create(
            code='PERSONAL', name='Personal Loan',
            description='Simulated personal loan.',
            min_amount=Decimal('50000.00'), max_amount=Decimal('500000.00'),
            min_tenure_months=12, max_tenure_months=36,
            annual_interest_rate=Decimal('12.00'),
        )
        cls.policy = LoanPolicy.objects.create(
            product=cls.product,
            min_monthly_income=Decimal('15000.00'),
            min_employment_months=6,
            max_dti_ratio=Decimal('0.50'),
            min_age=21, max_age=60,
            max_loan_multiple=Decimal('30.00'),
            required_documents=['Identity proof', 'Income proof'],
        )

    def _application(self, applicant=None, status=LoanStatus.SUBMITTED, **overrides):
        values = {
            'reference': 'LOAN-TEST-0001',
            'applicant': applicant or self.customer,
            'product': self.product,
            'requested_amount': Decimal('100000.00'),
            'tenure_months': 12,
            'monthly_income': Decimal('50000.00'),
            'employment_type': 'SALARIED',
            'employment_months': 24,
            'existing_monthly_obligations': Decimal('0.00'),
            'purpose': 'Home renovation',
            'status': status,
            'declarations_accepted': True,
        }
        values.update(overrides)
        return LoanApplication.objects.create(**values)

    def _documents(self, application):
        for document_type in ('Identity proof', 'Income proof'):
            LoanDocument.objects.create(
                application=application, document_type=document_type,
                file=f'loan_documents/{document_type.replace(" ", "_")}.pdf',
                original_name='proof.pdf',
            )

    # -- calculations ----------------------------------------------------
    def test_emi_calculation(self):
        self.assertEqual(eligibility.calculate_emi(100000, 12, 12), Decimal('8884.88'))
        self.assertEqual(eligibility.calculate_emi(0, 12, 12), Decimal('0.00'))
        self.assertEqual(eligibility.calculate_emi(120000, 0, 12), Decimal('10000.00'))

    def test_eligibility_pass_and_fail(self):
        good = eligibility.assess(
            self.product, self.policy, amount=100000, tenure_months=12,
            monthly_income=50000, employment_type='SALARIED',
            employment_months=24, existing_obligations=0, age=34,
        )
        self.assertTrue(good.eligible, good.reasons)
        self.assertGreater(good.emi, 0)
        self.assertTrue(all(check['passed'] for check in good.checks))

        poor = eligibility.assess(
            self.product, self.policy, amount=400000, tenure_months=12,
            monthly_income=12000, employment_type='SALARIED',
            employment_months=2, existing_obligations=0, age=17,
        )
        self.assertFalse(poor.eligible)
        failed = {check['name'] for check in poor.checks if not check['passed']}
        self.assertIn('income', failed)
        self.assertIn('employment_duration', failed)
        self.assertIn('debt_to_income', failed)

    def test_repayment_schedule_balances(self):
        rows = eligibility.build_repayment_schedule(100000, 12, 12)
        self.assertEqual(len(rows), 12)
        self.assertEqual(sum(row['principal'] for row in rows), Decimal('100000.00'))

    # -- customer portal -------------------------------------------------
    def test_portal_requires_login(self):
        response = Client().get(reverse('loan_portal'))
        self.assertEqual(response.status_code, 302)

    def test_customer_can_submit_application(self):
        client = Client()
        client.force_login(self.customer)
        response = client.post(reverse('loan_apply'), {
            'product': self.product.code,
            'requested_amount': '100000',
            'tenure_months': '12',
            'monthly_income': '50000',
            'employment_type': 'SALARIED',
            'employment_months': '24',
            'existing_monthly_obligations': '0',
            'purpose': 'Home renovation',
            'declarations_accepted': 'on',
        })
        self.assertEqual(response.status_code, 302)
        application = LoanApplication.objects.get(applicant=self.customer)
        self.assertEqual(application.status, LoanStatus.SUBMITTED)
        self.assertTrue(application.indicative_eligible)
        self.assertIsNotNone(application.indicative_emi)

    def test_declaration_is_required(self):
        client = Client()
        client.force_login(self.customer)
        response = client.post(reverse('loan_apply'), {
            'product': self.product.code,
            'requested_amount': '100000',
            'tenure_months': '12',
            'monthly_income': '50000',
            'employment_type': 'SALARIED',
            'employment_months': '24',
            'existing_monthly_obligations': '0',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(LoanApplication.objects.filter(applicant=self.customer).exists())

    def test_out_of_range_amount_is_rejected(self):
        client = Client()
        client.force_login(self.customer)
        response = client.post(reverse('loan_apply'), {
            'product': self.product.code,
            'requested_amount': '9999999',
            'tenure_months': '12',
            'monthly_income': '50000',
            'employment_type': 'SALARIED',
            'employment_months': '24',
            'existing_monthly_obligations': '0',
            'declarations_accepted': 'on',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(LoanApplication.objects.filter(applicant=self.customer).exists())

    def test_another_customer_cannot_view_application(self):
        application = self._application()
        client = Client()
        client.force_login(self.other)
        response = client.get(
            reverse('loan_application_detail', args=[application.reference])
        )
        self.assertEqual(response.status_code, 404)

    def test_emi_calculator(self):
        client = Client()
        client.force_login(self.customer)
        response = client.get(reverse('loan_emi_calculator'), {
            'product': self.product.code, 'amount': '100000', 'tenure': '12',
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['indicative_emi'], '8884.88')

    # -- administrator ---------------------------------------------------
    def test_officer_role_is_enforced(self):
        staff_without_perms = User.objects.create_user(
            username='staff@example.com', password='Str0ngPass!234',
            is_staff=True, is_active=True,
        )
        client = Client()
        client.force_login(staff_without_perms)
        response = client.get(reverse('admin_loan_dashboard'))
        self.assertEqual(response.status_code, 302)

        client.force_login(self.customer)
        response = client.get(reverse('admin_loan_dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_approval_requires_documents(self):
        application = self._application()
        client = Client()
        client.force_login(self.officer)
        response = client.post(
            reverse('admin_loan_decide', args=[application.reference]),
            {'action': 'approve', 'approved_amount': '100000', 'reason': 'Good profile'},
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.status, LoanStatus.SUBMITTED)

    def test_approval_and_disbursement(self):
        application = self._application()
        self._documents(application)
        client = Client()
        client.force_login(self.officer)

        response = client.post(
            reverse('admin_loan_decide', args=[application.reference]),
            {'action': 'approve', 'approved_amount': '100000', 'reason': 'Verified'},
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.status, LoanStatus.APPROVED)
        self.assertEqual(application.decided_by, self.officer)

        response = client.post(
            reverse('admin_loan_disburse', args=[application.reference])
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.status, LoanStatus.DISBURSED)
        self.assertTrue(LoanDisbursement.objects.filter(application=application).exists())
        self.assertEqual(
            LoanRepaymentSchedule.objects.filter(application=application).count(), 12
        )
        account = BankAccount.objects.get(user=self.customer)
        self.assertEqual(account.balance, Decimal('105000.00'))

    def test_rejection_requires_reason(self):
        application = self._application()
        client = Client()
        client.force_login(self.officer)
        response = client.post(
            reverse('admin_loan_decide', args=[application.reference]),
            {'action': 'reject'},
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.status, LoanStatus.SUBMITTED)

        client.post(
            reverse('admin_loan_decide', args=[application.reference]),
            {'action': 'reject', 'reason': 'Income could not be verified.'},
        )
        application.refresh_from_db()
        self.assertEqual(application.status, LoanStatus.REJECTED)
