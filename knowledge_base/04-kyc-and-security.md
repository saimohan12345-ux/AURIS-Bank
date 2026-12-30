---
title: KYC, Password Safety and Fraud Prevention
doc_type: SECURITY
version: 1.0
source: AURIS Bank Information Security and KYC Standards (academic demo)
effective_date: 2025-05-20
---

# KYC, Password Safety and Fraud Prevention

## KYC requirements

- Acceptable identity proof: passport, driving licence, voter identification,
  or a government-issued identity card.
- Acceptable address proof: utility bill, rental agreement, or a government
  document showing the current address.
- PAN or tax identification is required where the product or regulation
  requires it.
- KYC is refreshed every ten years for low-risk customers and more often for
  high-risk profiles.
- KYC documents are stored encrypted and are accessible only to authorised
  staff performing verification.

## Password rules

- Minimum length is 10 characters; common passwords and passwords containing
  only numbers are rejected.
- Do not reuse a banking password on any other website.
- Passwords are stored only as salted hashes. Bank staff cannot view a
  password.
- Never speak a password to a voice assistant, phone agent or chatbot. The AURIS
  assistant will never ask for one; password changes always use a secure typed
  field.

## One-time codes (OTP)

- A six-digit code is generated with a cryptographically secure random source.
- Codes expire after five minutes and allow at most five attempts.
- A code is single-use and invalidated when a new code is issued.
- Transaction codes are bound to the exact amount, beneficiary and pending
  transaction. Changing any detail invalidates the code.
- Never share a code with anyone, including someone claiming to be from the
  bank. AURIS Bank never asks for a code by phone, email or chat.

## Email OTP security

- OTP emails are single-use, expire in 5 minutes, and are bound to the active session.
- By default, account numbers are masked (`XXXX1234`) and require Gmail OTP verification to reveal in full.
  are shown.
- Customers may explicitly opt in to include balances. This is intended for
  the demonstration profile only.
- Full account numbers, passwords, PINs, identity documents and complete
  authentication secrets are never sent by email.
- Verification codes are sent only to the account holder's registered chat,
  never to a recipient, administrator or support agent.

## Login protection

- Five unsuccessful login attempts within fifteen minutes trigger a temporary
  throttle and a security alert.
- Repeated failures are recorded for administrator review without storing the
  attempted password.
- Successful logins from a new device or browser generate an alert.
- Sessions expire after four hours of inactivity or when the browser closes.

## Fraud warning signs

- A message urging immediate payment or claiming your account will be blocked.
- A caller asking for your OTP, password, PIN or full card number.
- A payment request to an unfamiliar beneficiary created minutes ago.
- A sudden request to change your registered email address.
- An unexpected notification about a login you did not perform.

If you notice any of these, do not proceed. Cancel the pending transaction if
it is still open, change your password through the secure settings page, and
contact the bank immediately.

## Reporting fraud

- Use the complaint and dispute procedure described in the FAQ.
- Provide the transaction reference, date and amount. Never include your
  password or a verification code.
- The bank will acknowledge a fraud report within one working day and provide a
  case reference.
