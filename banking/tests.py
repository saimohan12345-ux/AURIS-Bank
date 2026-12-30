"""Banking tests: ledger integrity, transfer authorization, idempotency, limits."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from banking import disputes, ledger, services
from banking.exceptions import (
    AccountNotAvailable,
    AmbiguousBeneficiary,
    InsufficientFunds,
    InvalidTransactionState,
    UnknownBeneficiary,
    ValidationError,
)
from banking.models import (
    BankTransaction,
    Beneficiary,
    DepositRequest,
    DepositRequestStatus,
    DisputeStatus,
    LedgerEntry,
    LedgerDirection,
    TransactionDispute,
    TransactionStatus,
    TransactionType,
)
from security import otp_service
from security.models import OTPPurpose, OTPChallenge
from users.models import RegisteredUser

User = get_user_model()


def make_customer(email, name, telegram_id=''):
    user = User.objects.create_user(
        username=email, email=email, password='Str0ngPass!234',
        first_name=name, is_active=True,
    )
    RegisteredUser.objects.create(
        auth_user=user, name=name, email=email, mobile='9000000000',
        telegram_id=telegram_id, is_active=True,
    )
    account = services.ensure_account(user)
    return user, account


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    OTP_HASH_ITERATIONS=2,
    TELEGRAM_MAX_ATTEMPTS=2,
)
class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.alice_account = make_customer('alice@example.com', 'Alice')
        cls.bob, cls.bob_account = make_customer('bob@example.com', 'Bob', '111222333')
        cls.carol, cls.carol_account = make_customer('carol@example.com', 'Carol')
        cls.ravi = Beneficiary.objects.create(
            owner=cls.alice, name='Ravi Kumar',
            account_number=cls.bob_account.account_number,
            bank_name='AURIS Bank', linked_account=cls.bob_account,
        )

    # -- helpers ---------------------------------------------------------
    def prepare(self, amount='500', name='Ravi Kumar', user=None, **kwargs):
        user = user or self.alice
        prepared = services.prepare_transfer(
            user, amount=amount, beneficiary_name=name, **kwargs
        )
        throwaway, code = otp_service.create_challenge(
            user, OTPPurpose.TRANSACTION, transaction=prepared.transaction,
        )
        return prepared.transaction, code

    # -- preparation -----------------------------------------------------
    def test_valid_preparation_creates_pending_transaction_without_ledger(self):
        txn, code = self.prepare()
        self.assertEqual(txn.status, TransactionStatus.AWAITING_OTP)
        self.assertEqual(txn.entries.count(), 0)
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('25000.00'))
        self.assertEqual(
            services.get_available_balance(self.alice, self.alice_account),
            Decimal('24500.00'),
        )

    def test_insufficient_balance_is_rejected(self):
        with self.assertRaises(InsufficientFunds):
            services.prepare_transfer(self.alice, amount='30000', beneficiary_name='Ravi Kumar')
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.alice,
                                           status=TransactionStatus.AWAITING_OTP).exists()
        )

    def test_pending_transfers_cannot_overcommit_balance(self):
        self.prepare(amount='20000')
        with self.assertRaises(InsufficientFunds):
            self.prepare(amount='10000')

    @override_settings(DEBUG=True)
    def test_per_transaction_limit_triggers_two_step(self):
        self.alice_account.per_transaction_limit = Decimal('100.00')
        self.alice_account.save(update_fields=['per_transaction_limit'])
        prepared = services.prepare_transfer(
            self.alice, amount='500', beneficiary_name='Ravi Kumar'
        )
        self.assertTrue(prepared.requires_two_step)
        self.assertTrue(prepared.transaction.requires_two_step)
        self.assertTrue(bool(prepared.debug_otp1))
        self.assertTrue(bool(prepared.debug_otp2))

        # Confirming with single OTP fails
        fail_outcome = services.confirm_transfer(self.alice, prepared.transaction.pk, prepared.debug_otp1)
        self.assertFalse(fail_outcome.ok)

        # Confirming with both OTPs succeeds
        ok_outcome = services.confirm_transfer(
            self.alice, prepared.transaction.pk, prepared.debug_otp1, otp2=prepared.debug_otp2
        )
        self.assertTrue(ok_outcome.ok)

    def test_daily_limit_is_enforced(self):
        self.alice_account.daily_transfer_limit = Decimal('1000.00')
        self.alice_account.save(update_fields=['daily_transfer_limit'])
        with self.assertRaises(ValidationError):
            self.prepare(amount='1500')

    def test_unknown_beneficiary_is_rejected(self):
        with self.assertRaises(UnknownBeneficiary):
            self.prepare(name='Nobody At All')

    def test_ambiguous_beneficiary_requires_clarification(self):
        Beneficiary.objects.create(
            owner=self.alice, name='Ravi Kumar',
            account_number=self.carol_account.account_number,
            linked_account=self.carol_account,
        )
        with self.assertRaises(AmbiguousBeneficiary) as context:
            services.prepare_transfer(self.alice, amount='500', beneficiary_name='Ravi')
        self.assertEqual(len(context.exception.candidates), 2)

    def test_external_beneficiary_is_rejected(self):
        Beneficiary.objects.create(
            owner=self.alice, name='External Person',
            account_number='999999999999', linked_account=None,
        )
        with self.assertRaises(AccountNotAvailable):
            self.prepare(name='External Person')

    def test_self_transfer_is_rejected(self):
        Beneficiary.objects.create(
            owner=self.alice, name='My Own Account',
            account_number=self.alice_account.account_number,
            linked_account=self.alice_account,
        )
        with self.assertRaises(ValidationError):
            self.prepare(name='My Own Account')

    # -- confirmation ----------------------------------------------------
    def test_wrong_otp_does_not_move_money(self):
        txn, code = self.prepare()
        wrong = '000000' if code != '000000' else '111111'
        outcome = services.confirm_transfer(self.alice, txn.pk, wrong)
        self.assertFalse(outcome.ok)
        self.assertEqual(txn.entries.count(), 0)
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.AWAITING_OTP)
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('25000.00'))

    def test_expired_otp_does_not_move_money(self):
        txn, code = self.prepare()
        from security.models import OTPChallenge

        OTPChallenge.objects.filter(transaction=txn).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        outcome = services.confirm_transfer(self.alice, txn.pk, code)
        self.assertFalse(outcome.ok)
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.EXPIRED)
        self.assertEqual(txn.entries.count(), 0)
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('25000.00'))

    def test_correct_otp_posts_atomic_debit_and_credit(self):
        txn, code = self.prepare()
        outcome = services.confirm_transfer(self.alice, txn.pk, code)
        self.assertTrue(outcome.ok)
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.SUCCESSFUL)
        self.assertEqual(txn.entries.count(), 2)
        debit = txn.entries.get(direction=LedgerDirection.DEBIT)
        credit = txn.entries.get(direction=LedgerDirection.CREDIT)
        self.assertEqual(debit.amount, credit.amount)
        self.assertEqual(debit.account_id, self.alice_account.pk)
        self.assertEqual(credit.account_id, self.bob_account.pk)
        self.alice_account.refresh_from_db()
        self.bob_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('24500.00'))
        self.assertEqual(self.bob_account.balance, Decimal('25500.00'))
        self.assertEqual(self.alice_account.computed_ledger_balance(),
                         self.alice_account.balance)
        self.assertEqual(self.bob_account.computed_ledger_balance(),
                         self.bob_account.balance)

    def test_otp_is_bound_to_the_transaction(self):
        txn, code = self.prepare(amount='100')
        other_txn, _ = self.prepare(amount='200')
        outcome = services.confirm_transfer(self.alice, other_txn.pk, code)
        self.assertFalse(outcome.ok)
        other_txn.refresh_from_db()
        self.assertEqual(other_txn.status, TransactionStatus.AWAITING_OTP)
        self.assertEqual(other_txn.entries.count(), 0)

    def test_confirming_twice_does_not_duplicate_debit(self):
        txn, code = self.prepare()
        first = services.confirm_transfer(self.alice, txn.pk, code)
        second = services.confirm_transfer(self.alice, txn.pk, code)
        self.assertTrue(first.ok)
        self.assertTrue(second.ok)
        self.assertTrue(second.duplicate)
        self.assertEqual(LedgerEntry.objects.filter(transaction=txn).count(), 2)
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('24500.00'))

    def test_duplicate_prepare_returns_same_transaction(self):
        first = services.prepare_transfer(
            self.alice, amount='500', beneficiary_name='Ravi Kumar',
            idempotency_key='fixed-key-001',
        )
        second = services.prepare_transfer(
            self.alice, amount='500', beneficiary_name='Ravi Kumar',
            idempotency_key='fixed-key-001',
        )
        self.assertTrue(second.duplicate)
        self.assertEqual(first.transaction.pk, second.transaction.pk)
        self.assertEqual(
            BankTransaction.objects.filter(idempotency_key='fixed-key-001').count(), 1
        )

    def test_ledger_posting_is_idempotent(self):
        txn, code = self.prepare()
        services.confirm_transfer(self.alice, txn.pk, code)
        ledger.post_transfer(txn.pk, actor=self.alice)
        self.assertEqual(LedgerEntry.objects.filter(transaction=txn).count(), 2)
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('24500.00'))

    def test_cross_user_confirmation_is_denied(self):
        txn, code = self.prepare()
        outcome = services.confirm_transfer(self.bob, txn.pk, code)
        self.assertFalse(outcome.ok)
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.AWAITING_OTP)
        self.assertEqual(txn.entries.count(), 0)

    # -- cancellation ----------------------------------------------------
    def test_cancel_pending_transfer(self):
        txn, code = self.prepare()
        services.cancel_pending_transfer(self.alice, txn.pk)
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.CANCELLED)
        outcome = services.confirm_transfer(self.alice, txn.pk, code)
        self.assertFalse(outcome.ok)
        self.assertEqual(txn.entries.count(), 0)

    def test_completed_transfer_cannot_be_cancelled(self):
        txn, code = self.prepare()
        services.confirm_transfer(self.alice, txn.pk, code)
        with self.assertRaises(InvalidTransactionState):
            services.cancel_pending_transfer(self.alice, txn.pk)

    # -- HTTP / CSRF -----------------------------------------------------
    def test_balance_api_requires_login(self):
        response = Client().get('/banking/api/balance/')
        self.assertEqual(response.status_code, 401)
        self.assertFalse(response.json()['ok'])

    def test_other_users_transaction_is_not_visible(self):
        txn, code = self.prepare()
        client = Client()
        client.force_login(self.bob)
        response = client.get(f'/banking/transfers/{txn.reference}/')
        self.assertEqual(response.status_code, 404)

    def test_csrf_is_enforced_on_transfer_api(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.alice)
        response = client.post(
            '/banking/api/transfers/prepare/',
            data='{"beneficiary_name": "Ravi Kumar", "amount": "100"}',
            content_type='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            BankTransaction.objects.filter(initiated_by=self.alice,
                                           status=TransactionStatus.AWAITING_OTP).exists()
        )

    def test_customer_cannot_reach_admin_dashboard(self):
        client = Client()
        client.force_login(self.alice)
        response = client.get('/admin-dashboard/')
        self.assertIn(response.status_code, (302, 403))


@override_settings(
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    OTP_HASH_ITERATIONS=2,
    TELEGRAM_MAX_ATTEMPTS=2,
    DISPUTE_WINDOW_DAYS=30,
    DISPUTE_MAX_PER_DAY=100,
)
class DisputeTests(TestCase):
    """Fraud / mistake reports raised from the chat and confirmed with a code."""

    @classmethod
    def setUpTestData(cls):
        cls.alice, cls.alice_account = make_customer('alice@example.com', 'Alice')
        cls.bob, cls.bob_account = make_customer('bob@example.com', 'Bob', '111222333')
        cls.carol, cls.carol_account = make_customer('carol@example.com', 'Carol')
        cls.ravi = Beneficiary.objects.create(
            owner=cls.alice, name='Ravi Kumar',
            account_number=cls.bob_account.account_number,
            bank_name='AURIS Bank', linked_account=cls.bob_account,
        )
        Beneficiary.objects.create(
            owner=cls.alice, name='Carol Singh',
            account_number=cls.carol_account.account_number,
            bank_name='AURIS Bank', linked_account=cls.carol_account,
        )
        cls.staff = User.objects.create_user(
            username='support@example.com', email='support@example.com',
            password='Str0ngPass!234', is_staff=True, is_active=True,
        )

    # -- helpers ---------------------------------------------------------
    def credit_alice(self, amount='1000'):
        """Alice receives money (a completed incoming credit)."""
        return ledger.credit_account(
            self.alice_account, amount, actor=self.bob,
            transaction_type=TransactionType.TRANSFER, remarks='Credit from Bob',
            reference_prefix='TXN',
        )

    def outgoing(self, amount='500'):
        """Alice pays Bob (a completed outgoing transfer)."""
        prepared = services.prepare_transfer(
            self.alice, amount=amount, beneficiary_name='Ravi Kumar',
        )
        throwaway, code = otp_service.create_challenge(
            self.alice, OTPPurpose.TRANSACTION, transaction=prepared.transaction,
        )
        services.confirm_transfer(self.alice, prepared.transaction.pk, code)
        prepared.transaction.refresh_from_db()
        return prepared.transaction

    def open_with_code(self, user, txn, reason='FRAUD', details=''):
        """Open a dispute and capture the code that is sent to Telegram."""
        captured = {}

        def capture(_user, dispute, _transaction, code, _expires_at):
            captured['code'] = code
            return True, ''

        with patch('telegram_notifications.services.send_dispute_otp', side_effect=capture):
            prepared = disputes.open_dispute(user, txn, reason=reason, details=details)
        return prepared, captured.get('code', '')

    # -- opening ---------------------------------------------------------
    def test_dispute_can_be_opened_and_the_code_is_sent(self):
        txn = self.credit_alice('1000')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')
        self.assertEqual(prepared.dispute.status, DisputeStatus.AWAITING_OTP)
        self.assertEqual(prepared.dispute.amount, Decimal('1000.00'))
        self.assertTrue(code)
        self.assertTrue(
            OTPChallenge.objects.filter(
                user=self.alice, purpose=OTPPurpose.DISPUTE,
                transaction=txn,
            ).exists()
        )

    def test_dispute_on_a_foreign_transaction_is_refused(self):
        prepared = services.prepare_transfer(
            self.alice, amount='500', beneficiary_name='Carol Singh',
        )
        throwaway, code = otp_service.create_challenge(
            self.alice, OTPPurpose.TRANSACTION, transaction=prepared.transaction,
        )
        services.confirm_transfer(self.alice, prepared.transaction.pk, code)
        prepared.transaction.refresh_from_db()
        with self.assertRaises(ValidationError):
            disputes.open_dispute(self.bob, prepared.transaction, reason='FRAUD')

    def test_dispute_outside_the_window_is_refused(self):
        txn = self.credit_alice('1000')
        with override_settings(DISPUTE_WINDOW_DAYS=0):
            with self.assertRaises(ValidationError):
                disputes.open_dispute(self.alice, txn, reason='FRAUD')

    def test_a_second_dispute_is_not_opened(self):
        txn = self.credit_alice('1000')
        first = disputes.open_dispute(self.alice, txn, reason='FRAUD')
        second = disputes.open_dispute(self.alice, txn, reason='FRAUD')
        self.assertTrue(second.duplicate)
        self.assertEqual(first.dispute.reference, second.dispute.reference)
        self.assertEqual(TransactionDispute.objects.filter(user=self.alice).count(), 1)

    # -- confirmation ----------------------------------------------------
    def test_confirmed_dispute_reverses_the_credited_amount(self):
        txn = self.credit_alice('1000')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')

        outcome = disputes.confirm_dispute(self.alice, prepared.dispute.reference, code)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.status, DisputeStatus.REVERSED)
        self.assertEqual(outcome.reversed_amount, Decimal('1000.00'))

        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('25000.00'))
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.REVERSED)
        # The credit came from outside the simulated bank, so the reversal is
        # a single debit against the credited account.
        dispute = TransactionDispute.objects.get(reference=prepared.dispute.reference)
        reversal = dispute.reversal_transaction
        self.assertIsNotNone(reversal)
        self.assertEqual(reversal.entries.count(), 1)
        self.assertEqual(
            reversal.entries.filter(direction=LedgerDirection.DEBIT).count(), 1
        )

    def test_without_the_code_nothing_is_reversed(self):
        txn = self.credit_alice('1000')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')
        wrong = '000000' if code != '000000' else '111111'
        outcome = disputes.confirm_dispute(self.alice, prepared.dispute.reference, wrong)
        self.assertFalse(outcome.ok)
        self.assertEqual(outcome.status, 'invalid')
        self.alice_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('26000.00'))
        txn.refresh_from_db()
        self.assertEqual(txn.status, TransactionStatus.SUCCESSFUL)

    def test_outgoing_dispute_goes_to_support_review(self):
        txn = self.outgoing('500')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')
        outcome = disputes.confirm_dispute(self.alice, prepared.dispute.reference, code)
        self.assertTrue(outcome.ok)
        self.assertEqual(outcome.status, DisputeStatus.UNDER_REVIEW)
        # No money moved: the beneficiary still has the amount.
        self.bob_account.refresh_from_db()
        self.assertEqual(self.bob_account.balance, Decimal('25500.00'))

    # -- support ---------------------------------------------------------
    def test_support_can_approve_an_outgoing_dispute(self):
        txn = self.outgoing('500')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')
        disputes.confirm_dispute(self.alice, prepared.dispute.reference, code)

        dispute = TransactionDispute.objects.get(reference=prepared.dispute.reference)
        disputes.review_dispute(self.staff, dispute, 'approve', 'Verified with the customer.')
        dispute.refresh_from_db()
        self.assertEqual(dispute.status, DisputeStatus.REVERSED)
        self.assertEqual(dispute.amount_reversed, Decimal('500.00'))
        self.alice_account.refresh_from_db()
        self.bob_account.refresh_from_db()
        self.assertEqual(self.alice_account.balance, Decimal('25000.00'))
        self.assertEqual(self.bob_account.balance, Decimal('25000.00'))

    def test_support_can_reject_a_dispute(self):
        txn = self.outgoing('500')
        prepared, code = self.open_with_code(self.alice, txn, reason='MISTAKE')
        disputes.confirm_dispute(self.alice, prepared.dispute.reference, code)

        dispute = TransactionDispute.objects.get(reference=prepared.dispute.reference)
        disputes.review_dispute(self.staff, dispute, 'reject', 'Outside the policy.')
        dispute.refresh_from_db()
        self.assertEqual(dispute.status, DisputeStatus.REJECTED)
        self.bob_account.refresh_from_db()
        self.assertEqual(self.bob_account.balance, Decimal('25500.00'))

    # -- HTTP ------------------------------------------------------------
    def test_dispute_pages_require_login(self):
        self.assertEqual(Client().get('/banking/disputes/').status_code, 302)

    def test_customer_sees_only_their_own_disputes(self):
        txn = self.credit_alice('1000')
        disputes.open_dispute(self.alice, txn, reason='FRAUD')
        client = Client()
        client.force_login(self.bob)
        response = client.get('/banking/disputes/')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.alice.email)

    def test_customer_cannot_reach_the_support_queue(self):
        client = Client()
        client.force_login(self.alice)
        response = client.get('/banking/admin/disputes/')
        self.assertIn(response.status_code, (302, 403))

    def test_support_queue_needs_the_review_permission(self):
        client = Client()
        client.force_login(self.staff)
        response = client.get('/banking/admin/disputes/')
        self.assertIn(response.status_code, (302, 403))

        permission = Permission.objects.get(
            content_type__app_label='banking', codename='review_dispute'
        )
        self.staff.user_permissions.add(permission)
        self.staff = User.objects.get(pk=self.staff.pk)
        client = Client()
        client.force_login(self.staff)
        response = client.get('/banking/admin/disputes/')
        self.assertEqual(response.status_code, 200)

    def test_support_decision_from_the_queue(self):
        txn = self.outgoing('500')
        prepared, code = self.open_with_code(self.alice, txn, reason='FRAUD')
        disputes.confirm_dispute(self.alice, prepared.dispute.reference, code)

        permission = Permission.objects.get(
            content_type__app_label='banking', codename='review_dispute'
        )
        self.staff.user_permissions.add(permission)
        self.staff = User.objects.get(pk=self.staff.pk)

        client = Client()
        client.force_login(self.staff)
        response = client.post(
            f'/banking/admin/disputes/{prepared.dispute.reference}/decision/',
            {'decision': 'approve', 'notes': 'Verified.'},
        )
        self.assertEqual(response.status_code, 302)
        dispute = TransactionDispute.objects.get(reference=prepared.dispute.reference)
        self.assertEqual(dispute.status, DisputeStatus.REVERSED)


class DepositRequestTests(TestCase):
    def setUp(self):
        self.user, _ = User.objects.get_or_create(
            username='cust@example.com', defaults={'email': 'cust@example.com'}
        )
        self.user.set_password('password123')
        self.user.save()
        self.profile, _ = RegisteredUser.objects.get_or_create(
            auth_user=self.user,
            defaults={'name': 'Customer User', 'email': self.user.email, 'is_active': True},
        )
        self.account = services.ensure_account(self.user)
        self.account.balance = Decimal('1000.00')
        self.account.save(update_fields=['balance'])
        self.admin = User.objects.filter(username='bank').first()
        if not self.admin:
            self.admin = User.objects.create_superuser(
                username='bank', email='admin@example.com', password='bank'
            )
        else:
            self.admin.is_staff = True
            self.admin.is_superuser = True
            self.admin.save(update_fields=['is_staff', 'is_superuser'])

    def test_user_can_submit_deposit_request(self):
        client = Client()
        client.force_login(self.user)
        response = client.post(
            '/user-homepage/',
            {'action': 'request_deposit', 'amount': '5000.00', 'remarks': 'Salary deposit'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        req = DepositRequest.objects.filter(user=self.user).first()
        self.assertIsNotNone(req)
        self.assertEqual(req.amount, Decimal('5000.00'))
        self.assertEqual(req.status, DepositRequestStatus.PENDING)

    def test_admin_can_approve_deposit_request(self):
        req = DepositRequest.objects.create(
            reference='DEP-TEST-01',
            user=self.user,
            account=self.account,
            amount=Decimal('2000.00'),
            remarks='Test credit',
            status=DepositRequestStatus.PENDING,
        )
        admin_client = Client()
        admin_client.force_login(self.admin)
        response = admin_client.post(
            '/admin-home/',
            {'form_type': 'approve_deposit', 'request_id': req.id},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        req.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(req.status, DepositRequestStatus.APPROVED)
        self.assertEqual(self.account.balance, Decimal('3000.00'))
        self.assertIsNotNone(req.transaction)

    def test_admin_can_reject_deposit_request(self):
        req = DepositRequest.objects.create(
            reference='DEP-TEST-02',
            user=self.user,
            account=self.account,
            amount=Decimal('500.00'),
            remarks='Rejected credit',
            status=DepositRequestStatus.PENDING,
        )
        admin_client = Client()
        admin_client.force_login(self.admin)
        response = admin_client.post(
            '/admin-home/',
            {'form_type': 'reject_deposit', 'request_id': req.id, 'rejection_reason': 'Unverified'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        req.refresh_from_db()
        self.account.refresh_from_db()
        self.assertEqual(req.status, DepositRequestStatus.REJECTED)
        self.assertEqual(self.account.balance, Decimal('1000.00'))

    def test_admin_can_directly_deposit(self):
        admin_client = Client()
        admin_client.force_login(self.admin)
        response = admin_client.post(
            '/admin-home/',
            {'form_type': 'add_amount', 'user_id': self.profile.id, 'amount': '1500.00', 'remarks': 'Direct cash'},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.account.refresh_from_db()
        self.assertEqual(self.account.balance, Decimal('2500.00'))

