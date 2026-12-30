---
title: Fund Transfer Policy, Limits and Failures
doc_type: POLICY
version: 1.2
source: AURIS Bank Payments and Channels Policy (approved for the academic demo)
effective_date: 2025-06-15
---

# Fund Transfer Policy

Transfers in this project move simulated money between AURIS accounts. No real
banking network, card network or payment rail is used. A transfer is only
possible to a beneficiary whose account exists inside the simulated bank.

## Default limits

- Per transaction limit: ₹50,000 (an individual account may have a lower limit).
- Daily transfer limit: ₹2,00,000 per customer, calculated on posted transfers
  since midnight IST.
- A new beneficiary enters a 24-hour cooling period. Transfers to a new
  beneficiary require an additional confirmation and are treated as higher
  risk.
- Transfers to your own account are not permitted.

## Confirmation and verification

1. The customer selects a registered beneficiary, amount and optional remarks.
2. The banking service validates ownership, limits, balance and risk.
3. A pending transaction is created and a six-digit verification code is sent
   to the customer's registered Gmail / email address.
4. The code is valid for five minutes, allows at most five attempts, is
   single-use, and is bound to that amount, beneficiary and transaction.
5. Only after successful verification are the debit and credit posted to the
   ledger in one atomic database transaction.

The AI or voice assistant can prepare a transfer but cannot execute it, change
the amount after preparation, or bypass verification.

## Transfer states

- Draft: created but not submitted.
- Awaiting confirmation / Awaiting OTP: the service is waiting for the customer.
- Processing: the ledger posting is in progress.
- Successful: debit and credit are committed and a reference is issued.
- Failed: no money was debited; the reason is recorded.
- Cancelled: the customer cancelled a pending transfer.
- Expired: verification was not completed before the deadline.

## Why a transfer can fail

- **Insufficient available balance**: pending holds and the transfer amount
  exceed the available balance.
- **Daily or per-transaction limit exceeded**: the transfer is larger than the
  account limit or the total already sent today.
- **Incorrect or expired verification code**: the code is wrong, used twice, or
  older than five minutes.
- **Beneficiary outside the simulated bank**: the payee account is not an AURIS
  simulated account.
- **Beneficiary not registered or ambiguous**: the name does not match exactly
  one active beneficiary. The assistant asks for clarification instead of
  guessing.
- **Duplicate request**: the same request token was submitted twice. The
  original transaction is returned and no second debit occurs.
- **Risk restriction**: an unusually large or repeated attempt may require the
  customer to confirm again or contact the bank.

A failed transfer never debits the customer.

## Cancellation and reversal

- A pending transfer (awaiting confirmation or verification) can be cancelled
  by the customer. Cancelling invalidates the verification code and no money is
  debited.
- A completed transaction can be reported as a dispute from the chat: the
  customer names the transaction, chooses a reason (fraud, mistake, duplicate
  credit or an unrecognised credit) and confirms the report with a six digit
  code sent to the customer's registered Gmail. The assistant never reverses anything on its own.
- A credit that was received in error is reversed from the credited account
  and returned to the sender once the customer has confirmed the report.
- A payment that the customer made to a beneficiary is reviewed by a support
  officer before the amount is recovered from that beneficiary.
- A dispute can be raised for 30 days after the transaction. Older cases are
  handled by support.
- Reversal notifications are sent only after a reversal is actually posted.

## Notifications

The sender receives a confirmation after a successful debit. A registered
recipient also receives a credit notification. Notification messages never
contain a password, a verification code, a full account number or, unless the
customer explicitly opts in, an actual balance.
