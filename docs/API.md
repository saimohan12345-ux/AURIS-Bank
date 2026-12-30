# JSON API

All endpoints are session-authenticated and CSRF-protected. Send
`X-CSRFToken` (or the `csrfmiddlewaretoken` form field) with POST requests.

- `Content-Type: application/json` is supported for POST bodies.
- Unauthenticated requests return `401 {"ok": false, "error": "authentication_required"}`.
- Inactive/unapproved customers return `403 {"ok": false, "error": "account_inactive"}`.
- Errors use `{"ok": false, "error": "<code>", "message": "<human text>"}`.

Amounts are decimal strings in INR (e.g. `"500.00"`). Never send floats.

---

## Banking

### `GET /banking/api/balance/`

```json
{
  "ok": true,
  "account": {"masked_number": "XXXX1234", "account_type": "Savings", "currency": "INR"},
  "available_balance": "24500.00",
  "available_balance_display": "₹24,500.00",
  "ledger_balance": "24500.00",
  "ledger_balance_display": "₹24,500.00"
}
```

`available_balance` subtracts pending (unconfirmed) transfers from the ledger balance.

### `GET /banking/api/transactions/?limit=10`

`limit` is clamped to 1–50. Returns `{"ok": true, "transactions": [...]}` where each item
contains `reference`, `status`, `status_display`, `amount`, `amount_display`, `currency`,
`beneficiary_name`, `beneficiary_account_masked`, `risk_level`, `created_at`,
`completed_at` and `failure_reason`.

### `POST /banking/api/transfers/prepare/`

Request:

```json
{
  "amount": "500.00",
  "beneficiary_id": 3,
  "remarks": "Lunch",
  "idempotency_key": "client-generated-uuid"
}
```

`beneficiary_name` may be used instead of `beneficiary_id` for name-based resolution.
Ambiguous names return `409` with `candidates`.

Success `201`:

```json
{
  "ok": true,
  "requires_otp": true,
  "reference": "TXN-...",
  "status": "AWAITING_OTP",
  "otp_sent": true,
  "otp_error": "",
  "risk": {"level": "LOW", "score": 0, "signals": []},
  "duplicate": false,
  "message": "Transfer of ₹500.00 to Ravi is ready..."
}
```

In DEBUG, when Telegram delivery fails and `OTP_DEBUG_DISPLAY_ON_FAILURE=True`, a
`debug_otp` field is included. It is never returned otherwise.

Rate limit: 10 prepare attempts per user per `RATE_LIMIT_WINDOW_SECONDS` (`429`).

### `POST /banking/api/transfers/confirm/`

```json
{"reference": "TXN-...", "otp": "123456"}
```

or `{"transaction_id": 12, "otp": "123456"}`. Success returns the transaction plus
`available_balance` and `available_balance_display`. Wrong/expired OTP returns `409` with
`error` such as `invalid`, `expired`, `locked` or `missing`.

### `GET /banking/api/transfers/<reference>/status/`

Returns `{"ok": true, "transaction": {...}}`; `404` when the reference does not belong to
the signed-in customer.

### `POST /banking/api/transfers/<reference>/cancel/`

Cancels a transfer awaiting OTP/confirmation. Returns the cancelled transaction; no money
is debited. Returns `409` if the transaction can no longer be cancelled.

---

## Voice assistant

### `POST /voice/command/`

```json
{"text": "Send 500 to Ravi"}
```

```json
{"text": "నా బ్యాలెన్స్ ఎంత?", "lang": "te"}
```

Returns the conversation reply, including `ok`, `intent`, `message`, `speech`,
`requires_otp`, `reference` and optional clarification `candidates`. Rate limit: 60
commands per minute.

`lang` (`en`, `hi`, `te`) is optional; the script of `text` decides the language of the
reply, and `lang` is only the fallback. The reply carries the language actually used in
`lang`, so the client can pick the right voice.

### `POST /voice/confirm/`

```json
{"otp": "123456"}
```

Confirms the transfer currently awaiting OTP in the session. Rate limit: 10 attempts per
5 minutes.

### `POST /voice/clarify/`

```json
{"beneficiary_id": 3}
```

Resolves an ambiguous beneficiary from a previous `candidates` response.

### `POST /voice/transcribe/`

`multipart/form-data` with an `audio` file (max 15 MB) and an optional `lang`
(`en`, `hi`, `te`) used as the Whisper language hint. Returns
`{"ok": true, "text": "...", "lang": "te", "speech_ready": "..."}`. If no server-side
engine is configured, returns `503` with `"browser_fallback": true`.

### `POST /voice/speak/`

```json
{"text": "నా బ్యాలెన్స్ ఎంత?", "lang": "te"}
```

Renders the reply as `audio/mpeg` (server neural voice, used when the device has no
system voice for the language). Returns `503` with `"browser_fallback": true` when no
server voice is configured. Rate limit: 60 per minute.

### `GET /voice/status/`

Returns the pending conversation state: `awaiting`, `reference`,
`server_stt_available`, `server_tts_available`, `lang`.

### `POST /voice/dispute/confirm/`

```json
{"otp": "123456"}
```

Confirms the transaction dispute that is waiting for a code (the assistant
raised it in the chat and sent the code to Telegram). On success the amount of
a disputed credit is revoked from the credited account and returned to the
sender; a disputed payment is routed to support for review. Rate limit: 10
attempts per 5 minutes.

### `GET /voice/language/?lang=te&next=/assistant/doubt-center/`

Sets the assistant language for the session and redirects to `next` (a relative path,
default `/voice/`).

---

## RAG help centre

### `POST /assistant/ask/`

```json
{"question": "What is the minimum balance for a savings account?"}
```

```json
{"question": "పొదుపు ఖాతా కనీస నిల్వ ఎంత?", "lang": "te"}
```

```json
{
  "ok": true,
  "question": "...",
  "answer": "...",
  "speech": "...",
  "grounded": true,
  "lang": "te",
  "sources": [
    {"title": "Savings accounts", "version": "1.0", "score": 0.82, "passage": "..."}
  ]
}
```

The answer is written in the language of the question; a Telugu or Hindi question is
translated before retrieval and answered in the customer's language. If no approved
passage clears `RAG_MIN_SCORE`, `grounded` is `false`, `sources` is empty and the answer
says the information could not be found. Rate limit: 30 questions/minute.

A question about one of the customer's **own transactions** (a fraud or mistake
report, a dispute status, a transaction lookup) is an action, not a knowledge
question. It is routed to the assistant and the response carries the action
fields as well:

```json
{
  "ok": true,
  "is_action": true,
  "intent": "REPORT_DISPUTE",
  "answer": "I have raised dispute DSP-... please enter the code sent to Telegram.",
  "requires_otp": true,
  "options": [],
  "action_url": "/banking/disputes/",
  "data": {"dispute": "DSP-...", "otp_kind": "dispute", "transaction": "TXN-..."}
}
```

`options` holds the chips the customer can pick (transactions to report, reasons)
and `requires_otp` asks the client for the six digit code.

---

## Disputes

| Route | Name | Who | What |
|---|---|---|---|
| `GET /banking/disputes/` | `dispute_list` | customer | The customer's own dispute requests |
| `GET /banking/disputes/<reference>/` | `dispute_detail` | customer | One dispute with the transaction it is about |
| `GET /banking/admin/disputes/` | `admin_dispute_queue` | support | The support queue (needs `banking.review_dispute`) |
| `POST /banking/admin/disputes/<reference>/decision/` | `admin_dispute_decide` | support | `decision=approve` recovers the amount, `decision=reject` closes the case |

### `GET /assistant/sources/`

Lists active knowledge documents with type, source, current version, effective date and
chunk count.

### `GET /assistant/history/`

Returns the signed-in customer's last 20 conversations and their source references. Other
users' conversations are never included.

---

## Loans

### `GET /loans/emi/?product=PERSONAL&amount=100000&tenure=12`

```json
{
  "ok": true,
  "product": "PERSONAL",
  "amount": "100000",
  "tenure_months": 12,
  "annual_interest_rate": "14.50",
  "indicative_emi": "9002.25",
  "indicative_emi_display": "₹9,002.25",
  "total_payable": "108027.00",
  "disclaimer": "Indicative only. Final terms are set by an authorised bank officer."
}
```

Invalid parameters return `400`; an unknown product returns `404`.

Loan applications, document uploads and officer decisions are regular HTML form flows.
Approval requires all policy-required documents and the `loans.approve_loan` permission;
disbursement requires `loans.disburse_loan` and credits the customer's simulated account.
