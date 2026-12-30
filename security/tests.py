"""Security layer tests: OTP lifecycle, throttling and audit logging."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone

from security import otp_service, rate_limits
from security.audit import log_admin_action
from security.fraud_detection import record_login_failure
from security.models import AdminAuditLog, OTPChallenge, OTPPurpose, SecurityEvent

User = get_user_model()


@override_settings(
    OTP_HASH_ITERATIONS=2,
    OTP_VALIDITY_SECONDS=300,
    OTP_MAX_ATTEMPTS=3,
    PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
)
class OTPServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username='otp@example.com', email='otp@example.com',
                                            password='Str0ngPass!234')
        cls.other = User.objects.create_user(username='other@example.com',
                                             email='other@example.com',
                                             password='Str0ngPass!234')

    def setUp(self):
        cache.clear()

    def test_code_is_not_stored_in_plaintext(self):
        challenge, code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        self.assertEqual(len(code), 6)
        self.assertNotIn(code, challenge.code_hash)
        self.assertTrue(challenge.is_active)

    def test_single_use(self):
        challenge, code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        first = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, code)
        self.assertTrue(first.ok)
        second = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, code)
        self.assertFalse(second.ok)
        self.assertEqual(second.status, 'missing')

    def test_wrong_code_then_lock(self):
        challenge, code = otp_service.create_challenge(
            self.user, OTPPurpose.LOGIN, max_attempts=3
        )
        wrong = '000000' if code != '000000' else '111111'
        for _ in range(3):
            result = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, wrong)
            self.assertFalse(result.ok)
        locked = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, code)
        self.assertFalse(locked.ok)
        self.assertIn(locked.status, ('locked', 'missing'))

    def test_expired_code_is_rejected(self):
        challenge, code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        OTPChallenge.objects.filter(pk=challenge.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        result = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, code)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, 'expired')

    def test_cross_user_verification_is_rejected(self):
        challenge, code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        result = otp_service.verify_challenge(self.other, OTPPurpose.LOGIN, code)
        self.assertFalse(result.ok)
        self.assertEqual(result.status, 'missing')

    def test_resend_invalidates_previous_code(self):
        _, old_code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        _, new_code = otp_service.create_challenge(self.user, OTPPurpose.LOGIN)
        old_result = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, old_code)
        self.assertFalse(old_result.ok)
        new_result = otp_service.verify_challenge(self.user, OTPPurpose.LOGIN, new_code)
        self.assertTrue(new_result.ok)

    def test_session_binding(self):
        challenge, code = otp_service.create_challenge(
            self.user, OTPPurpose.LOGIN, session_key='session-a'
        )
        result = otp_service.verify_challenge(
            self.user, OTPPurpose.LOGIN, code, session_key='session-b'
        )
        self.assertFalse(result.ok)


@override_settings(LOGIN_FAILURE_LIMIT=3, LOGIN_FAILURE_WINDOW_SECONDS=60,
                   LOGIN_LOCKOUT_SECONDS=60)
class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_repeated_login_failures_lock_identifier(self):
        for _ in range(3):
            record_login_failure('brute-force-user', None)
        self.assertTrue(rate_limits.is_locked('login', 'brute-force-user'))
        self.assertTrue(
            SecurityEvent.objects.filter(event_type='LOGIN_FAILED').exists()
        )
        self.assertTrue(
            SecurityEvent.objects.filter(event_type='LOGIN_LOCKED').exists()
        )

    def test_counter_increments(self):
        first = rate_limits.hit('scope', 'id', 3, 60)
        second = rate_limits.hit('scope', 'id', 3, 60)
        self.assertTrue(first.allowed)
        self.assertEqual(second.count, 2)


class AuditTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(username='auditor@example.com',
                                             email='auditor@example.com',
                                             password='Str0ngPass!234', is_staff=True)

    def test_admin_action_is_recorded(self):
        log_admin_action(actor=self.staff, action='TEST_ACTION',
                         details={'key': 'value'})
        entry = AdminAuditLog.objects.get(action='TEST_ACTION')
        self.assertEqual(entry.actor, self.staff)
        self.assertEqual(entry.details['key'], 'value')
