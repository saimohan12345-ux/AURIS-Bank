"""Authentication, registration and administrator tests."""

import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from security import otp_service
from security.models import OTPPurpose
from users.models import RegisteredUser

User = get_user_model()
MEDIA_ROOT = tempfile.mkdtemp(prefix='sai-user-tests-')

PNG_BYTES = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
    b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


@override_settings(
    MEDIA_ROOT=MEDIA_ROOT,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class AuthFlowTests(TestCase):
    def _profile(self, **overrides):
        values = {
            'username': 'customer@example.com',
            'email': 'customer@example.com',
            'password': 'Str0ngPass!234',
            'is_active': True,
        }
        values.update({k: v for k, v in overrides.items() if k in (
            'username', 'email', 'password', 'is_active')})
        user = User.objects.create_user(**values)
        RegisteredUser.objects.create(
            auth_user=user,
            name=overrides.get('name', 'Customer One'),
            email=values['email'],
            mobile=overrides.get('mobile', '9876543210'),
            telegram_id=overrides.get('telegram_id', '123456789'),
            is_active=overrides.get('profile_active', True),
        )
        return user

    # -- public pages ----------------------------------------------------
    def test_home_page_renders(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'AURIS Bank')

    def test_registration_creates_inactive_account_and_bank_account(self):
        response = self.client.post(reverse('register'), {
            'name': 'New Customer',
            'email': 'new@example.com',
            'mobile': '9876500000',
            'password': 'Str0ngPass!234',
            'password_confirm': 'Str0ngPass!234',
            'mpin': '2580',
            'mpin_confirm': '2580',
            'date_of_birth': '1995-04-12',
            'image': SimpleUploadedFile('avatar.png', PNG_BYTES, content_type='image/png'),
        })
        self.assertRedirects(response, reverse('verify_registration_otp'))
        user = User.objects.get(email='new@example.com')
        self.assertFalse(user.is_active)
        self.assertFalse(user.banking_profile.is_active)
        self.assertTrue(user.banking_profile.check_transaction_pin('2580'))
        self.assertTrue(user.accounts.exists())
        self.assertTrue(user.check_password('Str0ngPass!234'))

    def test_registration_rejects_duplicate_email(self):
        self._profile()
        response = self.client.post(reverse('register'), {
            'name': 'Another Person',
            'email': 'customer@example.com',
            'mobile': '9876500001',
            'telegram_id': '555000112',
            'password': 'Str0ngPass!234',
            'password_confirm': 'Str0ngPass!234',
            'image': SimpleUploadedFile('avatar.png', PNG_BYTES, content_type='image/png'),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email='customer@example.com').count(), 1)

    # -- login -----------------------------------------------------------
    def test_wrong_password_is_rejected(self):
        self._profile()
        response = self.client.post(reverse('user_login'), {
            'identifier': 'customer@example.com', 'password': 'wrong-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Invalid credentials')

    def test_pending_account_cannot_log_in(self):
        self._profile(is_active=False, profile_active=False)
        response = self.client.post(reverse('user_login'), {
            'identifier': 'customer@example.com', 'password': 'Str0ngPass!234',
        })
        self.assertContains(response, 'awaiting administrator approval')

    def test_valid_credentials_log_in_directly(self):
        user = self._profile()
        response = self.client.post(reverse('user_login'), {
            'login_mode': 'password',
            'identifier': 'customer@example.com', 'password': 'Str0ngPass!234',
        })
        self.assertRedirects(response, reverse('user_homepage'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    def test_mpin_login_completes_authentication_instantly(self):
        user = self._profile()
        profile = user.banking_profile
        profile.set_transaction_pin('4321')
        profile.save(update_fields=['transaction_pin_hash', 'transaction_pin_updated_at'])

        bad = self.client.post(reverse('user_login'), {
            'login_mode': 'mpin', 'identifier': 'customer@example.com', 'mpin': '0000',
        })
        self.assertContains(bad, 'Incorrect MPIN')

        good = self.client.post(reverse('user_login'), {
            'login_mode': 'mpin', 'identifier': 'customer@example.com', 'mpin': '4321',
        })
        self.assertRedirects(good, reverse('user_homepage'))
        self.assertEqual(int(self.client.session['_auth_user_id']), user.pk)

    # -- administrator ---------------------------------------------------
    def test_customer_cannot_open_admin_login_area(self):
        user = self._profile()
        self.client.force_login(user)
        response = self.client.get(reverse('admin_dashboard'))
        self.assertEqual(response.status_code, 302)

    def test_customer_cannot_use_admin_login(self):
        self._profile()
        response = self.client.post(reverse('admin_login'), {
            'username': 'customer@example.com', 'password': 'Str0ngPass!234',
        })
        self.assertContains(response, 'does not have administrator access')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_staff_can_activate_a_pending_customer(self):
        staff = User.objects.create_user(
            username='admin@example.com', email='admin@example.com',
            password='Str0ngPass!234', is_staff=True, is_active=True,
        )
        RegisteredUser.objects.create(
            auth_user=staff, name='Admin', email='admin@example.com',
            mobile='9000000000', is_active=True,
        )
        pending = self._profile(is_active=False, profile_active=False,
                                username='pending@example.com', email='pending@example.com',
                                name='Pending Customer', telegram_id='777000111')

        client = Client()
        client.force_login(staff)
        response = client.post(reverse('admin_dashboard'), {
            'action': 'activate', 'user_id': pending.banking_profile.pk,
        })
        self.assertRedirects(response, reverse('admin_dashboard'))
        pending.refresh_from_db()
        pending.banking_profile.refresh_from_db()
        self.assertTrue(pending.is_active)
        self.assertTrue(pending.banking_profile.is_active)

    def test_staff_home_renders(self):
        staff = User.objects.create_user(
            username='admin2@example.com', password='Str0ngPass!234',
            is_staff=True, is_active=True,
        )
        RegisteredUser.objects.create(
            auth_user=staff, name='Admin Two', email='admin2@example.com',
            mobile='9000000001', is_active=True,
        )
        client = Client()
        client.force_login(staff)
        response = client.get(reverse('admin_home'))
        self.assertEqual(response.status_code, 200)

    def test_bank_login_with_bank_credentials(self):
        bank_user = User.objects.filter(username='bank').first()
        self.assertIsNotNone(bank_user)
        self.assertTrue(bank_user.is_staff)

        client = Client()
        response = client.post(reverse('bank_login'), {
            'username': 'bank',
            'password': 'bank',
        })
        self.assertRedirects(response, reverse('admin_dashboard'))

    def test_bank_admin_add_amount_to_user(self):
        from decimal import Decimal
        from banking import services as banking_services
        from banking.models import LedgerEntry, LedgerDirection

        bank_user = User.objects.filter(username='bank').first()
        customer = User.objects.create_user(
            username='cust@example.com', password='Str0ngPass!234', is_active=True
        )
        profile = RegisteredUser.objects.create(
            auth_user=customer, name='Test Customer', email='cust@example.com',
            mobile='9888888888', is_active=True, telegram_id='123456789'
        )
        account = banking_services.ensure_account(customer)
        initial_balance = account.balance

        client = Client()
        client.force_login(bank_user)
        response = client.post(reverse('admin_dashboard'), {
            'action': 'add_amount',
            'user_id': profile.pk,
            'amount': '1500.00',
            'remarks': 'Salary Bonus',
        })
        self.assertRedirects(response, reverse('admin_dashboard'))

        account.refresh_from_db()
        self.assertEqual(account.balance, initial_balance + Decimal('1500.00'))
        self.assertTrue(
            LedgerEntry.objects.filter(
                account=account, direction=LedgerDirection.CREDIT, amount=Decimal('1500.00')
            ).exists()
        )

    def test_user_updates_transfer_limit_in_security_settings(self):
        from decimal import Decimal
        from banking import services as banking_services

        customer = User.objects.create_user(
            username='limittest@example.com', password='Str0ngPass!234', is_active=True
        )
        RegisteredUser.objects.create(
            auth_user=customer, name='Limit User', email='limittest@example.com',
            mobile='9777777777', is_active=True
        )
        account = banking_services.ensure_account(customer)
        self.assertEqual(account.per_transaction_limit, Decimal('500.00'))

        client = Client()
        client.force_login(customer)
        response = client.post(reverse('security_settings'), {
            'action': 'update_limit',
            'per_transaction_limit': '750.00',
        })
        self.assertRedirects(response, reverse('security_settings'))
        account.refresh_from_db()
        self.assertEqual(account.per_transaction_limit, Decimal('750.00'))
