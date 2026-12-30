# Architecture

## 1. Design principles

1. **The AI interprets; the bank decides.** Voice and text assistants only call a small
   whitelist of service-layer functions. They cannot write balances, approve loans or
   change permissions.
2. **One service layer for money.** Every transfer path (manual UI, JSON API, voice) calls
   `banking.services.prepare_transfer` and `banking.services.confirm_transfer`.
3. **The browser is untrusted.** Amounts, beneficiary IDs, transaction references and
   identity are re-validated server-side.
4. **Post exactly once.** Transfers use an idempotency key and an atomic double-entry
   posting; a unique ledger constraint makes duplicate postings impossible.
5. **Grounded answers only.** RAG answers cite approved documents and disclose when no
   approved answer exists.

## 2. Layers

```
Templates / static UI
        │
Django views  ── authentication, permissions, request/response shaping
        │
Service layer ── banking.services, security.otp_service, rag.answer_service,
        │        voice_assistant.conversation_service, loans.eligibility
        │
Models / ORM  ── accounts, transactions, OTP challenges, events, loans, RAG
        │
SQLite / PostgreSQL
```

`banking.ledger` is the only module that posts debit/credit pairs. `security` owns OTP
challenges, rate limits and audit events. `telegram_notifications` owns delivery through a
retryable outbox so a Telegram outage can never roll back a committed transfer.

## 3. Applications

| App | Responsibility |
|---|---|
| `users` | Registration, login + OTP, profile/password/Telegram settings, dashboards, seeding, roles |
| `banking` | Bank accounts, beneficiaries, transactions, ledger entries, statements, transfer APIs |
| `security` | Hashed OTP challenges, rate limits, risk assessments, security events, admin audit |
| `telegram_notifications` | Preferences, outbox, retry/backoff, delivery attempts, admin visibility |
| `voice_assistant` | Intent classification, conversation state, transfer confirmation, speech I/O |
| `rag` | Document ingestion/versioning, chunk embeddings, retrieval, grounded answers, citations |
| `loans` | Products, policies, applications, documents, review notes, decisions, disbursement, schedule |

## 4. Data model (selected)

```
User (django.contrib.auth) 1──1 RegisteredUser (profile, Telegram id, KYC image)
User 1──* BankAccount 1──* LedgerEntry
User 1──* Beneficiary ──> BankAccount (linked simulated account)
BankTransaction *──1 BankAccount (source) / *──1 BankAccount (destination)
BankTransaction 1──* LedgerEntry, 1──* TransactionAuditLog
OTPChallenge (purpose, salted digest, expiry, attempts, session/transaction binding)
SecurityEvent (type, severity, metadata, IP/user agent)
RiskAssessment 1──1 BankTransaction
NotificationOutbox 1──* NotificationDeliveryAttempt
KnowledgeDocument 1──* KnowledgeDocumentVersion 1──* KnowledgeChunk
KnowledgeDocument 1──* KnowledgeSourceReference ──> BankingConversation
LoanProduct 1──1 LoanPolicy, 1──* LoanApplication
LoanApplication 1──* LoanDocument, LoanReview, LoanRepaymentSchedule
LoanApplication 1──1 LoanDisbursement
```

Balances are denormalised on `BankAccount` for fast reads, but every balance change also
writes a balanced ledger entry pair. `BankAccount.balance` is updated inside the same
database transaction as the entries.

## 5. Transfer flow

```
Customer submits amount + beneficiary
        │
        ▼
prepare_transfer()
  ├─ ownership + account status
  ├─ amount limits and daily limit
  ├─ beneficiary resolution (unique or 409 with candidates)
  ├─ available balance (ledger balance minus pending)
  ├─ fraud/risk scoring
  ├─ create BankTransaction(status=AWAITING_OTP)
  ├─ create hashed OTP challenge bound to the transaction
  └─ enqueue Telegram OTP
        │  (no money has moved)
        ▼
confirm_transfer(otp)
  ├─ verify OTP (expiry, attempts, binding)
  ├─ atomic ledger posting: debit source, credit destination
  ├─ mark transaction SUCCESSFUL
  ├─ audit event + outbox notifications
  └─ return outcome; retries are idempotent
```

Failure paths set `EXPIRED`, `FAILED` or `CANCELLED`; the ledger is never partially
updated. An OTP from one transaction cannot confirm another.

## 6. Login flow

1. Customer submits identifier + password.
2. Rate-limit check; Django `authenticate` verifies the password hash.
3. Inactive accounts are refused with an approval message.
4. A login OTP challenge is created and sent to Telegram (DEBUG fallback displays it).
5. The pending user id is stored in the session; no authenticated session exists yet.
6. Correct OTP creates the authenticated session, records login metadata and sends an alert.

## 7. Voice assistant

```
text/audio ──> browser STT (English, Hindi)
           ──> /voice/transcribe/ ──> Whisper (Telugu and any other language)
           ──> intent_classifier (deterministic rules + optional LLM refinement)
           ──> conversation_service
                  ├─ language resolution (script of the message wins)
                  ├─ read-only intents -> banking.services reads
                  ├─ transfer intent   -> prepare_transfer + awaiting OTP state
                  ├─ clarification     -> candidate list
                  ├─ memory            -> earlier turns replayed, turn stored
                  └─ OTP confirmation  -> confirm_transfer
           ──> JSON reply + speech text (+ lang)
           ──> browser SpeechSynthesis, or /voice/speak/ for a server voice
```

Intents are limited to balance, transactions, transfer, loan eligibility/policy and
help. The classifier never emits executable code or SQL, and all financial actions call
the same service functions as the UI.

Language handling:

- `languages.resolve_language` looks at the script of the message first (Telugu →
  `te`, Devanagari → `hi`), so a Telugu question is answered in Telugu regardless of the
  page language; the UI language is the fallback and is stored in the session.
- Replies are rendered from the `MESSAGES` registry in `voice_assistant/languages.py`;
  every user-facing string of the assistant exists in English, Hindi and Telugu.
- The browser recogniser only supports the languages Google ships a model for. Telugu is
  recorded with `MediaRecorder`, uploaded to `/voice/transcribe/` and transcribed by
  Whisper with the language as a hint.
- Spoken output uses the device voice when one exists for the language; otherwise the
  server renders the audio with a neural voice.

### 7.1 Transaction disputes (fraud and mistake reports)

`banking/disputes.py` is the service layer for a customer report about one of their own
transactions. The assistant may only *prepare* it.

```
chat: "TXN-3BA9E0CF is fraudulent" / "I sent money by mistake"
   │
   ├─ intent_classifier -> REPORT_DISPUTE (reason + reference)
   │
   ├─ disputes.open_dispute
   │     ├─ ownership, completed status, dispute window, one open case per
   │     │  transaction, daily rate limit
   │     ├─ TransactionDispute row (AWAITING_OTP)
   │     ├─ OTP challenge (purpose DISPUTE) bound to the transaction
   │     └─ code sent to Telegram
   │
   ├─ chat: the customer types the code
   │     └─ disputes.confirm_dispute
   │           ├─ credit received in error -> ledger.post_reversal
   │           │     (debit the credited account, credit the sender)
   │           └─ payment the customer made -> UNDER_REVIEW for support
   │
   └─ support queue: review_dispute (approve -> post_reversal, reject)
```

`banking.ledger.post_reversal` is the only place a reversal is posted: it locks the
accounts, writes the paired `DEBIT`/`CREDIT` entries (or a single debit when the money
came from outside the simulated bank) and marks the original transaction `REVERSED`.
The original transaction is never edited in place.

## 8. RAG pipeline
1. `ingest_knowledge` reads approved `.md`/`.txt` documents from `knowledge_base/`.
2. Text is chunked with overlap, embedded (hashing by default) and stored in
   `KnowledgeChunk` with a document version and content hash.
3. Re-ingestion creates a new version and marks it current; old chunks remain for audit.
4. `retrieve(question)` scores chunks, filters by document type/status and returns the
   top-k passages above `RAG_MIN_SCORE`.
5. `answer_question` builds a grounded answer from retrieved text (or an optional LLM with
   a strict grounded prompt). Unsupported questions return an explicit "could not find"
   response with no citations.
6. Conversations and source references are stored per user; history is ownership-scoped.
7. Multilingual questions are put into English before retrieval (`rag.translation`:
   model translation when a provider is configured, plus an offline bilingual term
   bridge) and the answer is written back in the customer's language.
8. The stored turns are the assistant's memory: `voice_assistant.memory` replays the
   last turns to the model and expands a short follow-up question with the earlier
   question, so "and the documents?" is answered in context.

Retrieved content is treated as data. Instruction-like lines are stripped before they can
reach an answer, mitigating prompt injection in the corpus.

## 9. Loans

- `LoanProduct` defines amount/tenure/rate bounds.
- `LoanPolicy` (one per product) defines income, employment, age, DTI, loan multiple,
  allowed employment types and required documents.
- `eligibility.assess` produces an **indicative** result and check-by-check reasons.
- Applications are submitted by customers; documents are uploaded with type/size checks.
- Only staff holding `loans.approve_loan`/`loans.reject` can decide. Approval requires all
  required documents and re-checks the amount bounds.
- Disbursement requires `loans.disburse_loan`, is recorded once, credits the customer's
  simulated account through the ledger and builds an EMI schedule.

## 10. Roles

`setup_roles` creates: **Customer**, **Support Administrator**, **Loan Reviewer**,
**Loan Approver**, **System Administrator**. Views enforce permissions server-side;
templates only hide actions for convenience.

## 11. Failure handling

- Telegram failures are retried through the outbox with backoff; the committed banking
  operation is unaffected.
- LLM/embedding failures fall back to deterministic extractive answers.
- Speech-to-text failures return a browser-fallback signal.
- Database errors during posting mark the transaction failed and record an audit event.
- Notifications are best-effort and never raise into financial code paths.
