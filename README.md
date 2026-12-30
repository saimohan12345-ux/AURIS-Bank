# AURIS Bank — Enterprise-Grade AI Voice Banking & Ledger Platform

A comprehensive, simulated core banking platform built with **Django 6**, featuring **trilingual AI voice banking (Telugu, Hindi, English)**, an **immutable double-entry ledger**, a **grounded RAG (Retrieval-Augmented Generation) knowledge assistant**, **Telegram 2FA OTP security**, an **end-to-end loan management lifecycle**, and a **Bank Admin Operations & Deposit Desk**.

> **Academic & Architectural Demonstration Notice:** All accounts, balances, transactions, and credit cards in this project are simulated. No real currency or external financial clearing houses are connected.

---

## Table of Contents
1. [Core Philosophy & Architecture](#1-core-philosophy--architecture)
2. [Dual Portals & User Roles](#2-dual-portals--user-roles)
3. [The 8 Core Project Utilities](#3-the-8-core-project-utilities)
4. [Trilingual Speech & Indic NLP Engine](#4-trilingual-speech--indic-nlp-engine)
5. [Double-Entry Ledger & Financial Invariants](#5-double-entry-ledger--financial-invariants)
6. [Security, Privacy & Telegram 2FA](#6-security-privacy--telegram-2fa)
7. [Installation & Setup Guide](#7-installation--setup-guide)
8. [Configuration & Environment Variables](#8-configuration--environment-variables)
9. [Project Directory Layout](#9-project-directory-layout)
10. [Automated Testing & Verification](#10-automated-testing--verification)

---

## 1. Core Philosophy & Architecture

The fundamental architectural principle governing this system is:
> **"The AI interprets; the bank decides."**

Language models and voice transcription models are treated as **untrusted user interfaces**. They can interpret natural speech, translate intent, and query grounded knowledge, but they are strictly barred from:
- Directly writing or mutating account balances.
- Bypassing transaction limits or identity verification.
- Approving loans or modifying double-entry ledger entries.
- Directly executing database queries.

```mermaid
flowchart TD
    subgraph UI ["User & Speech Interfaces"]
        BrowserVoice["🎙️ Voice Banking (Browser / Hands-Free)"]
        BrowserWeb["💻 Customer Web Dashboard"]
        AdminWeb["🏛️ Bank Admin Console"]
    end

    subgraph Intelligence ["NLP & Intelligence Layer"]
        WhisperSTT["Server Whisper STT (Telugu / Audio)"]
        IndicParser["Trilingual Intent & Number Parser"]
        RAGCorpus["Grounded Vector RAG Engine"]
        NeuralTTS["Neural Voice Synthesis (Edge-TTS / gTTS)"]
    end

    subgraph ServiceLayer ["Deterministic Banking Core"]
        AuthBoundary["Role & Permission Boundary"]
        BankingService["banking.services (Limits & Ownership)"]
        OTPService["security.otp_service (Hashed 2FA)"]
        LedgerCore["banking.ledger (Atomic Double-Entry)"]
    end

    subgraph Storage ["Audited Persistence & Notifications"]
        SQLDB[("PostgreSQL / SQLite Ledger")]
        AuditTrail[("Admin & Security Event Audit Logs")]
        TelegramWorker["Telegram Outbox Worker (Async 2FA)"]
    end

    BrowserVoice --> WhisperSTT --> IndicParser
    BrowserVoice --> IndicParser
    BrowserWeb --> BankingService
    AdminWeb --> AuthBoundary

    IndicParser --> BankingService
    IndicParser --> RAGCorpus
    RAGCorpus --> NeuralTTS --> BrowserVoice

    AuthBoundary --> BankingService
    BankingService --> OTPService
    OTPService --> TelegramWorker
    OTPService --> LedgerCore
    BankingService --> LedgerCore
    LedgerCore --> SQLDB
    LedgerCore --> AuditTrail
```

Every transfer undergoes a two-step state machine:
1. **Preparation:** Limits, beneficiary status, cooling-off periods, and balances are validated. An idempotency key and challenge are created; no money moves.
2. **Confirmation:** The customer provides a single-use Telegram OTP code. The double-entry ledger atomically posts simultaneous debit and credit entries inside an isolated database transaction.

---

## 2. Dual Portals & User Roles

AURIS Bank provides two purpose-built, role-segregated portals accessible from the home page ([`http://127.0.0.1:8000/`](http://127.0.0.1:8000/)):

### A. Customer Banking Portal (`/user-homepage/`, `/user-login/`)
Tailored for individual account holders:
- **Balance Card:** Real-time Available Balance (accounting for prepared transfer holds) and Ledger Balance.
- **"Add Money" Deposit Request Feature:** Customers can request funds to be deposited into their simulated account by clicking **Add Money**. A modal (`#addMoneyModal`) with 1-click quick amount chips (`+ ₹1,000`, `+ ₹2,000`, `+ ₹5,000`, `+ ₹10,000`) submits a formal deposit request (`DEP-...`) to the Bank Administrator and tracks status live (**Pending**, **Approved**, **Rejected**).
- **Manual Fund Transfers:** Peer-to-peer transfers with recipient search, daily limit tracking, and OTP verification.
- **Hands-Free AI Assistant:** Built-in microphone with real-time speech wave animation and voice responses.
- **Statement & Passbook:** Printable transaction history with running balances.
- **Dispute Filing:** 1-click reporting of unrecognized or fraudulent transactions from chat or history.

### B. Bank Administrator Control Console (`/admin-home/`, `/admin-dashboard/`, `/bank-login/`)
Restricted to authorized staff (`is_staff=True`):
- **Default Staff Credentials:** Username: `bank` | Password: `bank` (Superuser / Bank Administrator).
- **Bank Admin Money Deposit & Credit Desk (`/admin-home/#deposit-desk`):**
  - **Direct Account Deposit:** Select any registered customer from a live dropdown, enter amount and remarks, and immediately credit the account in the ledger.
  - **Customer Deposit Authorization Queue:** Live table of all user-submitted deposit requests with 1-click **Approve & Credit** and **Reject** buttons.
  - **Deposit History Log:** Timestamped audit trail of all processed deposit requests.
- **Customer Management Desk (`/admin-dashboard/`):**
  - Review and approve pending registrations (KYC approval).
  - Activate or deactivate accounts with automated Telegram notification dispatch.
  - **Slide-Out Deposit Drawer (`#addAmountDrawer`):** A modern Bootstrap 5 Offcanvas drawer sliding in from the right edge, featuring quick-amount preset chips (`+ ₹1,000` to `+ ₹50,000`), autofocus, and a **real-time live projected balance calculator** (*"Projected Balance: ₹XX,XXX.XX"*).
- **Loan Decision Queue (`/loans/admin/`):** Review uploaded documents, verify credit risk scores, and record formal approval, rejection, or simulated disbursement.
- **Platform Integrations:** Real-time Telegram Bot token entry and NVIDIA/LLM provider API key configuration with masked display.

---

## 3. The 8 Core Project Utilities

The system provides 8 distinct functional modules, accessible directly from the home page utilities hub:

| # | Utility | Route | Key Capabilities |
|---|---|---|---|
| **1** | **🎙️ AI Voice Banking Assistant** | `/voice/` | Multilingual speech recognition (Telugu, Hindi, English), hands-free audio listening, balance checks, voice transfers, and neural speech synthesis. |
| **2** | **🏦 Bank Admin Deposit Desk** | `/admin-home/#deposit-desk` | Authorized credit terminal for direct customer deposits and 1-click authorization of user deposit requests. |
| **3** | **💸 Instant P2P Fund Transfer** | `/banking/transfer/` | Double-entry ledger transfers, payee cooling-off enforcement, per-transaction and daily limits, and Telegram OTP verification. |
| **4** | **👥 Customer Management Desk** | `/admin-dashboard/` | Registration approvals, account lifecycle control, and the slide-out drawer for instant credits with live balance calculation. |
| **5** | **❓ Grounded RAG Doubt Centre** | `/assistant/doubt-center/` | Vector-search Q&A over official policy documents citing exact source chunks and section numbers with zero hallucination. |
| **6** | **📊 Loans Portal & EMI Calculator** | `/loans/` | 5 loan products (Personal, Home, Vehicle, Education, Gold), dynamic EMI sliders, document uploads, and staff approval workflow. |
| **7** | **📑 Account Statements & Passbook** | `/banking/statement/` | Immutable ledger history with unique references, timestamps, running balances, and print-ready layout. |
| **8** | **📲 Telegram Security Bot & Alerts** | `/account/telegram/` | Asynchronous retryable outbox delivering single-use OTP codes, login alerts, balance change receipts, and security warnings. |

---

## 4. Trilingual Speech & Indic NLP Engine

AURIS Bank features a dedicated Indic natural language understanding pipeline designed specifically for English, Devanagari Hindi, and Telugu (both native Telugu script and Latin transliteration).

```
Customer Input: "రవికి 500 వేయి" / "Ravi ki 500 transfer cheyyi" / "रवि को 500 भेजो"
                        │
                        ▼
            Script & Language Detector
                        │
      ┌─────────────────┼─────────────────┐
      ▼                 ▼                 ▼
   Telugu             Hindi            English
(Native & Latin)   (Devanagari)        (ASCII)
      │                 │                 │
      └─────────────────┼─────────────────┘
                        ▼
               Grammar & Intent Parser
      ├─ Disambiguate verbs vs numbers (e.g., 'వేయి' verb vs 1000 scale)
      ├─ Strip dative particles ('ki', 'ku', 'gariki', 'కో', 'to')
      ├─ Filter conversational stopwords ('pampu', 'cheyyi', 'bhejo')
      └─ Extract: Beneficiary = "RAVI", Amount = 500.00
                        │
                        ▼
             banking.services.prepare_transfer()
```

### Key Linguistic Challenges Solved:
1. **Telugu Number vs. Verb Disambiguation:**
   - In Telugu, the word `"వేయి"` (*vēyi*) can mean either the integer `1,000` or the imperative verb *"put/deposit"*.
   - If a customer spoke `"రవికి 500 వేయి"`, a naive grammar parser parsed `500 * 1000 = ₹5,00,000`.
   - The parser now checks preceding tokens: if `current >= 100` and the token is `'వేయి'`, it treats it as the imperative verb, accurately capturing **₹500.00**.
2. **Latin/Transliterated Telugu Support:**
   - Handles Latin transliterated commands like `"Ravi ki 500 pampinchu"`, `"Raviki 500 pampu"`, and `"Ravi ki 500 transfer cheyyi"`.
   - Recognizes attached dative suffixes (`Raviki` $\to$ `Ravi`) and isolates beneficiary names from colloquial action verbs (`pampu`, `cheyyi`, `kottu`).
3. **Indic Unicode Regex Boundaries:**
   - Standard ASCII regex word boundaries (`\b`) fail on Indic Unicode characters.
   - Limit checks and intent triggers use Unicode-safe pattern matching (`re.search(r'(?:\blimit\b|పరిమితి|లిమిట్|सीमा)', text)`).
4. **Speech-to-Text Pipeline (STT):**
   - **English & Hindi:** Native browser Web Speech API with instantaneous transcription.
   - **Telugu:** Recorded via `MediaRecorder` audio blobs and transcribed server-side using Whisper (`faster-whisper` / `openai-whisper`) with language hinting (`language="te"`).
5. **Text-to-Speech Synthesis (TTS):**
   - Microsoft Neural Swara voice (`te-IN-SwaraNeural`) via `edge-tts` provides human-like Telugu voice feedback, with fallback to `gTTS`.
6. **Hands-Free Continuous Listening:**
   - Dedicated hands-free mode keeps the microphone listening after each response, indicated by an animated green pulse badge (`.hands-free-active`).

---

## 5. Double-Entry Ledger & Financial Invariants

The financial core strictly adheres to double-entry accounting. Money cannot appear or disappear; every movement is a balanced zero-sum transaction across ledger entries.

### Ledger Data Structure
- `BankAccount`: Represents a customer's savings or current account. `balance` is a denormalized projection verified against ledger entries.
- `BankTransaction`: The parent record holding reference (`TXN-...`), state, initiated user, and timestamps.
- `LedgerEntry`: Immutable records containing:
  - `account`: Foreign key to `BankAccount`.
  - `direction`: `CREDIT` (increase) or `DEBIT` (decrease).
  - `amount`: Positive decimal quantised to `0.01`.
  - `balance_after`: Balance projection after entry posting.

$$\text{Ledger Balance} = \sum \text{Credits} - \sum \text{Debits}$$

### Transaction Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> DRAFT : prepare_transfer()
    DRAFT --> AWAITING_OTP : Challenge Created
    AWAITING_OTP --> PROCESSING : Valid 6-Digit OTP Supplied
    AWAITING_OTP --> EXPIRED : 5 min Timeout
    AWAITING_OTP --> CANCELLED : Customer Cancels / Max Retries
    PROCESSING --> SUCCESSFUL : Atomic Ledger Posting
    PROCESSING --> FAILED : Ledger Lock Invariant Violated
    SUCCESSFUL --> REVERSED : Dispute Confirmed & Authorized
```

### Idempotency & Concurrency Guarantees
- Every transaction carries a unique `idempotency_key` (`IDEM-...`). Duplicate submissions return the existing transaction record rather than executing a duplicate debit.
- Concurrent updates use `select_for_update()` in deterministic primary-key order to eliminate database deadlocks.

---

## 6. Security, Privacy & Telegram 2FA

1. **Password Security:** Stored on Django's `auth.User` using PBKDF2 with SHA-256 password hashing.
2. **Cryptographic OTP Challenges:** OTP codes are never stored in plaintext. The database stores `SHA-256(code + salt)` along with expiration timestamps (300 seconds), maximum retry counters (5 attempts), and transfer reference bindings.
3. **UI Shoulder-Surfing Protection:** On verification screens, active OTPs are masked using asterisks (`******`) to prevent observation by third parties before the notification reaches the user's phone.
4. **Asynchronous Telegram Outbox:** Security codes and alerts are queued in `NotificationOutbox` and processed through a resilient delivery worker. Telegram outages cannot roll back committed ledger transactions.
5. **Role-Based Access Control (RBAC):**
   - `Customer`: Scoped strictly to their own accounts and beneficiaries.
   - `Staff Administrator` (`bank`): Account approvals, direct deposits, loan queue decisions.
6. **Immutable Audit Logging:** All state-changing operations trigger an audit record in `AdminAuditLog` and `SecurityEvent`.

---

## 7. Installation & Setup Guide

### Prerequisites
- Python 3.11 or higher
- Conda or Python `venv`
- Windows, macOS, or Linux

### Quick Setup

```bash
# 1. Clone repository & enter workspace
cd "sai"

# 2. Create and activate a virtual environment
conda create -n saibank python=3.13 -y
conda activate saibank
# or: python -m venv venv && source venv/bin/activate (on Windows: venv\Scripts\activate)

# 3. Install dependencies
pip install -r requirements.txt

# 4. Optional: Install neural speech synthesis for realistic Telugu audio
pip install edge-tts gtts

# 5. Apply database migrations
python manage.py migrate

# 6. Seed demo users, roles, and loan products
python manage.py seed_demo --create-admin

# 7. Ingest markdown banking policies into RAG vector corpus
python manage.py ingest_knowledge

# 8. Start the development server
python manage.py runserver
```

Open **[`http://127.0.0.1:8000/`](http://127.0.0.1:8000/)** in your browser.

### Pre-Configured Demo Accounts

| Role | Username / Identifier | Password | Access Capabilities |
|---|---|---|---|
| **Bank Administrator** | `bank` | `bank` | Superuser, Bank Admin Console (`/admin-home/`), Money Deposit Desk, Customer Approvals, Loan Queue. |
| **Demo Customer 1** | `ravi@example.com` | `DemoPass#2026` | Savings Account, Voice Banking, Transfers, Statements, Deposit Requests. |
| **Demo Customer 2** | `priya@example.com` | `DemoPass#2026` | Savings Account, Pre-registered Beneficiary for Ravi. |

---

## 8. Configuration & Environment Variables

Create a `.env` file in the project root to customize platform behavior:

| Variable | Description | Default |
|---|---|---|
| `DJANGO_DEBUG` | Enable debug mode | `True` |
| `DJANGO_SECRET_KEY` | Django secret key (must be set in production) | Dev fallback key |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated list of allowed hostnames | `127.0.0.1,localhost` |
| `CSRF_TRUSTED_ORIGINS` | Trusted origins (must include scheme `http://` or `https://`) | `http://127.0.0.1:8000,http://localhost:8000` |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot token for live OTP & alert dispatching | `""` |
| `LLM_PROVIDER` | AI provider (`nvidia`, `openai`, `groq`, `openrouter`) | `nvidia` |
| `LLM_API_KEY` | API key for LLM conversational phrasing | `""` |
| `LLM_MODEL` | Chat model ID | `nvidia/nemotron-3-ultra-550b-a55b` |
| `EMBEDDING_PROVIDER` | Vector embedding engine (`hashing` or `sentence-transformers`) | `hashing` |
| `DEFAULT_PER_TRANSACTION_LIMIT` | Per-transfer limit (₹) | `50000.00` |
| `DEFAULT_DAILY_TRANSFER_LIMIT` | Daily transfer limit (₹) | `200000.00` |
| `OTP_VALIDITY_SECONDS` | Lifetime of 6-digit verification code | `300` |
| `OTP_MAX_ATTEMPTS` | Maximum wrong-code attempts before invalidation | `5` |
| `STT_ENGINE` | Server speech-to-text engine (`whisper`) | `whisper` |
| `TTS_ENGINE` | Speech synthesis engine (`edge`, `gtts`, `sapi`) | `edge` |

---

## 9. Project Directory Layout

```
sai/
├── manage.py                          # Django administrative controller
├── requirements.txt                   # Platform dependencies
├── .env.example                       # Reference environment variables
│
├── sai/                               # Project core configuration
│   ├── settings.py                    # Django configuration (apps, middleware, auth)
│   ├── urls.py                        # Root URL routing hub
│   └── wsgi.py                        # WSGI entry point
│
├── banking/                           # Financial core & double-entry engine
│   ├── models.py                      # BankAccount, BankTransaction, LedgerEntry, DepositRequest
│   ├── ledger.py                      # Atomic double-entry postings (credit_account, post_transfer)
│   ├── services.py                    # Business logic for transfers, balances, statements
│   ├── indic.py                       # Telugu & Hindi number/currency word parsers
│   ├── templatetags/ui.py             # UI filters (inr currency, status_class, initials)
│   └── tests.py                       # Ledger invariants & deposit workflow tests
│
├── voice_assistant/                   # Voice banking & natural language interface
│   ├── views.py                       # Audio streaming, transcription, and command dispatch
│   ├── parser.py                      # Deterministic multilingual intent classifier
│   ├── languages.py                   # Indic script detection & dative particle rules
│   ├── speech.py                      # Whisper STT & Edge-TTS neural voice synthesis
│   └── conversation.py                # Multi-turn conversation state & intent memory
│
├── rag/                               # Retrieval-Augmented Generation help centre
│   ├── retrieval.py                   # Vector similarity matching over knowledge corpus
│   ├── answer_service.py              # Grounded answer synthesis with citation mapping
│   ├── models.py                      # KnowledgeDocument, KnowledgeChunk, BankingConversation
│   └── management/commands/           # ingest_knowledge command for policy corpus
│
├── loans/                             # Loan application & decision engine
│   ├── models.py                      # LoanProduct, LoanApplication, LoanDocument, Repayment
│   ├── eligibility.py                 # Multi-parameter underwriting & risk assessment
│   └── views.py                       # EMI calculator, document upload, admin queue
│
├── security/                          # Identity, fraud detection & 2FA
│   ├── otp_service.py                 # Salted cryptographic OTP challenge generation
│   ├── fraud_detection.py             # Risk scoring, anomaly detection, rate limiters
│   └── audit.py                       # Structured administrative audit logging
│
├── telegram_notifications/            # Outbox notification queue
│   ├── services.py                    # Notification enqueuing & template formatting
│   ├── models.py                      # NotificationOutbox & OutboxStatus tracking
│   └── management/commands/           # process_notifications outbox drainer
│
├── users/                             # Authentication, portals & dashboards
│   ├── views.py                       # User login, admin home, admin dashboard, deposit desk
│   ├── models.py                      # RegisteredUser profile, TelegramConfig, AIConfig
│   └── auth_backends.py               # Flexible identifier backend (Email, Name, Username)
│
├── knowledge_base/                    # Approved banking policy markdown corpus
│   ├── 01-accounts-and-balances.md    # Product terms, charges, deposit desk policy
│   ├── 02-fund-transfers.md           # Transfer limits, cooling periods, cut-offs
│   ├── 03-loans-and-credit.md         # Product terms, interest rates, eligibility
│   ├── 04-security-and-fraud.md       # 2FA guidelines, phishing protection
│   ├── 05-customer-service.md         # Grievance redressal, escalation matrix
│   └── 06-digital-banking-and-ai.md   # Voice assistant capabilities & boundaries
│
├── static/                            # Static assets
│   ├── css/app.css                    # Design system (glassmorphism, modals, responsive)
│   └── js/app.js                      # DOM relocation, modal stacking fix, hands-free audio
│
└── templates/                         # HTML templates
    ├── home.html                      # Landing page with Logins & Utilities Hub
    ├── base.html                      # Public shell with persistent Login headers
    ├── admin_home.html                # Bank Admin Console & Deposit Desk
    ├── admin_dashboard.html           # Customer Accounts Desk & Slide-Out Drawer
    ├── admin/admin_base.html          # Staff base layout with modal blocks
    └── users/
        ├── user_homepage.html         # Customer Dashboard with "Add Money" modal
        └── user_base.html             # Customer base shell
```

---

## 10. Automated Testing & Verification

The project includes an exhaustive automated test suite covering all layers of the application. Tests run against an isolated SQLite test database with deterministic mocks for external LLM APIs and Telegram endpoints.

### Running the Test Suite

```bash
# Run all tests across the entire platform (167 tests)
python manage.py test

# Run tests for specific applications
python manage.py test banking.tests
python manage.py test voice_assistant.tests
python manage.py test rag.tests
python manage.py test users.tests
python manage.py test loans.tests
python manage.py test security.tests

# Run specific deposit request tests
python manage.py test banking.tests.DepositRequestTests
```

### Test Coverage Highlights
- **Ledger Invariants:** Tests ensuring atomic double-entry balance updates, prevention of negative balances, deadlock resistance, and single-use idempotency.
- **Deposit Workflows:** End-to-end testing of customer deposit requests, bank admin approvals, direct credits, rejection handling, and Telegram notifications.
- **Speech & Indic Parsing:** Verification of Telugu script parsing, Latin transliteration (`"Ravi ki 500 pampu"`), scale vs. verb disambiguation (`"వేయి"`), and Devanagari Hindi commands.
- **RAG Grounding:** Validates that answers cite specific source sections and that questions outside the approved corpus return transparent limitation disclosures rather than hallucinated facts.
- **Disputes & Reversals:** Verifies that disputes require valid OTP codes, fall within 30-day windows, and trigger correct debit reversals.
- **Current Status:** **167 tests passed** with 0 errors and 0 failures.

---

## 11. Academic Disclaimer

This project is created for **academic demonstration and educational research** in AI-driven voice interfaces, Indic language processing, and resilient financial systems. No real banking accounts, live payment gateways, or financial institutions are connected. All currency symbols (`₹` / INR) represent simulated demo tokens.
