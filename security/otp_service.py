"""OTP lifecycle: generation, hashing, expiry, attempts and single use."""

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction as db_transaction
from django.utils import timezone

from .models import OTPChallenge, OTPPurpose

__all__ = [
    'OTPPurpose', 'OTPResult', 'create_challenge', 'verify_challenge',
    'latest_active', 'invalidate_challenges', 'resend_available_in',
]


def generate_code(length=6):
    """Cryptographically secure numeric code (no ``random`` module)."""
    upper = 10 ** length
    return str(secrets.randbelow(upper)).zfill(length)


def _hash_code(code, salt):
    return hashlib.pbkdf2_hmac(
        'sha256', str(code).encode('utf-8'), salt.encode('utf-8'),
        settings.OTP_HASH_ITERATIONS,
    ).hex()


@dataclass
class OTPResult:
    ok: bool
    status: str          # ok | invalid | expired | locked | missing
    message: str = ''
    challenge: OTPChallenge = None


def invalidate_challenges(user, purpose, transaction=None):
    qs = OTPChallenge.objects.filter(
        user=user, purpose=purpose, consumed_at__isnull=True
    )
    if transaction is not None:
        qs = qs.filter(transaction=transaction)
    return qs.update(consumed_at=timezone.now())


def create_challenge(user, purpose, *, session_key='', context=None, transaction=None,
                     ttl_seconds=None, max_attempts=None, extra_attempts=0):
    """Create (and return) a new challenge plus the plaintext code.

    Any previous unconsumed code for the same purpose is invalidated first, so
    an old code can never be used after a resend.
    """
    ttl_seconds = ttl_seconds or settings.OTP_VALIDITY_SECONDS
    max_attempts = max_attempts or settings.OTP_MAX_ATTEMPTS

    invalidate_challenges(user, purpose, transaction=transaction)

    code = generate_code()
    salt = secrets.token_hex(16)
    challenge = OTPChallenge.objects.create(
        user=user,
        purpose=purpose,
        code_hash=_hash_code(code, salt),
        salt=salt,
        session_key=session_key or '',
        transaction=transaction,
        context=context or {},
        max_attempts=max_attempts,
        expires_at=timezone.now() + timedelta(seconds=ttl_seconds),
    )
    return challenge, code


@db_transaction.atomic
def verify_challenge(user, purpose, code, *, session_key='', transaction=None):
    """Verify and consume a challenge.  Never raises for a wrong code."""
    code = (code or '').strip()
    qs = OTPChallenge.objects.select_for_update().filter(
        user=user, purpose=purpose, consumed_at__isnull=True
    )
    if transaction is not None:
        qs = qs.filter(transaction=transaction)
    challenge = qs.order_by('-created_at').first()

    if challenge is None:
        return OTPResult(False, 'missing', 'No active code was found. Please request a new one.')

    if session_key and challenge.session_key and challenge.session_key != session_key:
        return OTPResult(False, 'missing', 'This code does not belong to the current session.')

    if challenge.is_expired:
        challenge.consumed_at = timezone.now()
        challenge.save(update_fields=['consumed_at'])
        return OTPResult(False, 'expired', 'The code has expired. Please request a new one.')

    if challenge.attempts >= challenge.max_attempts:
        challenge.consumed_at = timezone.now()
        challenge.save(update_fields=['consumed_at'])
        return OTPResult(False, 'locked', 'Too many incorrect attempts. Please request a new code.')

    challenge.attempts += 1
    expected = _hash_code(code, challenge.salt)
    if not hmac.compare_digest(expected, challenge.code_hash):
        challenge.save(update_fields=['attempts'])
        remaining = max(challenge.max_attempts - challenge.attempts, 0)
        return OTPResult(False, 'invalid', f'Incorrect code. {remaining} attempt(s) remaining.',
                         challenge=challenge)

    challenge.consumed_at = timezone.now()
    challenge.save(update_fields=['attempts', 'consumed_at'])
    return OTPResult(True, 'ok', 'Code verified.', challenge=challenge)


def latest_active(user, purpose):
    challenge = OTPChallenge.objects.filter(
        user=user, purpose=purpose, consumed_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).order_by('-created_at').first()
    return challenge


def resend_available_in(user, purpose):
    challenge = OTPChallenge.objects.filter(user=user, purpose=purpose).order_by('-created_at').first()
    if not challenge:
        return 0
    ready_at = challenge.created_at + timedelta(seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)
    remaining = (ready_at - timezone.now()).total_seconds()
    return max(int(remaining), 0)
