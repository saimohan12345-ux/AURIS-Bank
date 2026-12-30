# Production readiness

This project is an **academic simulation**. It is safe to demonstrate, but it is not a
bank and must not hold real customer funds. The items below separate “works well in a
demo” from “ready for regulated production”.

## 1. Already implemented

- Django password hashing and session authentication; no plaintext passwords.
- DB-backed OTP challenges stored as salted digests, with expiry, attempt limits, resend
  cooldowns and purpose/transaction binding.
- Rate limits and temporary lockouts for login, OTP, voice and assistant endpoints.
- Server-side authorization on every customer and administrator view; ownership filters.
- Atomic double-entry ledger with idempotent transfer confirmation.
- Fraud signals, security events and administrator audit trail.
- Retryable Telegram outbox with delivery attempts and per-user preferences.
- Grounded RAG answers with source citations and unsupported-question disclosure.
- Loan policies, document requirements and permission-gated officer decisions.
- Security headers (`X-Frame-Options`, nosniff, referrer policy, COOP) and secure cookies
  when `DEBUG=False`.
- Test suite covering the critical financial and authorization invariants.

## 2. Required before any real deployment

| Area | Gap | Action |
|---|---|---|
| Secrets | Local `.env` may contain real tokens | Use a secret manager; rotate any exposed bot/SMTP keys; never commit `.env` |
| TLS | `SECURE_SSL_REDIRECT` defaults off | Terminate TLS, enable redirect, HSTS and secure proxy headers |
| Database | SQLite by default | Use PostgreSQL (`DATABASE_URL`), managed backups, PITR and connection pooling |
| Cache | LocMem cache is per-process | Set `REDIS_URL` so rate limits/OTP throttles are shared across workers |
| Background jobs | Outbox must be drained by a worker/cron | Run `process_notifications` continuously (Celery beat or systemd timer) |
| Static/media | Dev server serves files | Use object storage + CDN; serve media privately with signed URLs |
| Web server | `runserver` is not production | Run Gunicorn/Uvicorn behind Nginx; set worker/timeout limits |
| Admin security | Password-only staff login | Add SSO/MFA, restrict `/admin/`, least-privilege roles, IP allow-list |
| Monitoring | No APM or alerting | Add structured logs, error tracking, ledger reconciliation alerts, uptime checks |
| Backups | No automated backup | Encrypted DB backups, restore drills, documented RPO/RTO |
| Retention | Conversation purge exists but is manual | Schedule `purge_conversations`; define retention for KYC, audit and notifications |
| Email | Console backend without SMTP credentials | Configure a transactional email provider and SPF/DKIM/DMARC |
| LLM | Optional external provider | Review data-processing terms; never send PII or balances without consent |
| Compliance | No KYC/AML integration | This is a simulation; real banking requires licensing, KYC, AML and audit obligations |

## 3. Operational checklist

- [ ] `DJANGO_DEBUG=False` and a strong `DJANGO_SECRET_KEY`
- [ ] `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` set to real domains
- [ ] PostgreSQL + Redis configured and tested under load
- [ ] Migration plan and rollback rehearsed
- [ ] Notification worker running and monitored
- [ ] Scheduler for conversation/OTP retention
- [ ] Backups encrypted, restores tested
- [ ] Centralised logs with PII redaction
- [ ] Alerts on failed postings, OTP lock spikes and outbox dead letters
- [ ] Dependency and container image scanning in CI
- [ ] Penetration test of auth, transfer and loan workflows
- [ ] Rate-limit values reviewed for expected traffic
- [ ] Privacy notice and data-processing agreements in place

## 4. Deliberate simulation boundaries

- No real payment rails, cards, UPI, SWIFT or settlement.
- Balances are synthetic and the “bank” has no treasury or reconciliation with an
  external institution.
- Loan decisions are rules-based demonstrations; they are not credit decisions.
- Telegram is a notification channel, not an authenticated hardware token. A production
  system should use a dedicated authenticator or passkey with phishing resistance.
- AI output is advisory text only; it cannot approve, disburse or move money.
