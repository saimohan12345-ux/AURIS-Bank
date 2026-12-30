# Testing

## How to run

```bash
# Full suite
python manage.py test

# One app
python manage.py test banking
python manage.py test loans
python manage.py test rag
python manage.py test security
python manage.py test users
python manage.py test voice_assistant

# Verbose
python manage.py test -v 2
```

Tests use a temporary SQLite database, an isolated media directory and a fast password
hasher (MD5) for speed. The deterministic `hashing` embedding provider is used for RAG
tests, so no model download or network access is required.

## Current result

```
Ran 149 tests

OK
```

| Module | Tests | What is covered |
|---|---:|---|
| `banking` | 37 | Account creation, beneficiaries, transfer preparation, limits, OTP confirmation, idempotency, ledger balance invariants, statements, ownership isolation, JSON endpoints, dispute opening, OTP-gated reversal, support review, support queue permissions |
| `security` | 10 | OTP hashing/expiry/attempts/resend, transaction binding, hash iteration, rate-limit windows, audit logging, fraud signals |
| `users` | 11 | Registration, duplicate email, pending-account refusal, password login, login OTP completion, admin login restrictions, staff activation |
| `rag` | 22 | Ingestion and versioning, chunking, metadata filters, retrieval relevance, grounded answers with citations, unsupported-question disclosure, prompt-injection sanitisation, conversation isolation, endpoint auth, Telugu answers, multilingual memory, dispute routing from the chat |
| `voice_assistant` | 56 | Intent classification (English, Hindi, Telugu), balance/transaction read intents, transfer preparation, confirmation, clarification, OTP errors, rate limits, speech helpers, language switching, server transcription and speech endpoints, conversation memory, dispute flow in chat |
| `loans` | 13 | EMI maths, eligibility pass/fail reasons, repayment schedule balance, application validation, ownership isolation, officer permission enforcement, document-gated approval, disbursement and schedule creation, rejection reason |

## Important invariants asserted

- A transfer never debits before OTP verification.
- A confirmed transfer posts exactly once; replaying confirmation is idempotent.
- Ledger debits and credits always balance and agree with `BankAccount.balance`.
- Customers cannot read or confirm another customer's transactions or applications.
- OTPs are single-use, expire, lock after repeated failures and are bound to their purpose
  (and to a transaction when applicable).
- Approval is impossible without the required documents and the correct permission.
- Disbursement credits the account through the ledger and creates the full EMI schedule.
- RAG answers below the similarity threshold are disclosed as unsupported with no sources.
- Instruction-like text retrieved from documents is not executed or echoed as an answer.

## Manual verification checklist

1. Register a customer with a profile image and numeric Telegram ID.
2. Log in as an administrator, activate the account and confirm the success message.
3. Log in as the customer; with no bot token, use the development OTP shown on the page.
4. Make a transfer, confirm it with the OTP, and check history + statement.
5. Ask the help centre a policy question (expect citations) and an unrelated question
   (expect a "could not find" answer).
6. Use the voice page with the browser's microphone permission; verify spoken replies.
7. Switch the assistant language to తెలుగు: type "నా బ్యాలెన్స్ ఎంత?" (expect a Telugu
   reply), ask a policy question in Telugu (expect a grounded Telugu answer with sources),
   and use the microphone - the browser has no Telugu recogniser, so the recording is
   transcribed on the server.
8. Ask a follow-up question ("and the documents?") and confirm the answer keeps the
   earlier context, then reload the page and confirm the transcript is still there.
9. Report a transaction: type "I want to report a transaction" in the chat, pick a
   transaction, pick a reason, enter the code that arrives on Telegram and check that
   the amount is revoked from the credited account and the dispute shows under Disputes.
10. Apply for a loan, upload the required documents, approve and disburse as an officer.
11. Confirm at 390 px width that the sidebar drawer opens/closes and pages do not scroll
    horizontally.

## UI smoke checks

The templates were exercised through headless Chrome at 1440 px and 390 px widths:

- No horizontal overflow (`scrollWidth == clientWidth`).
- Custom CSS and fonts load; no broken images.
- Mobile sidebar opens and closes with the backdrop/Escape key.
- Static favicon resolves (no 404).
