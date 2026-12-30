---
title: Accounts, Balances and Charges
doc_type: PRODUCT
version: 1.0
source: AURIS Bank Retail Banking Policy (approved for the academic demo)
effective_date: 2025-04-01
---

# Accounts, Balances and Charges

AURIS Bank offers two simulated deposit products for this academic project: the
Savings Account and the Current Account. All balances shown anywhere in the
application come from the double-entry ledger; no AI-generated text is ever
used as proof of a balance.

## Savings Account

- Minimum average monthly balance: ₹1,000.
- Interest rate: 3.00% per annum, calculated daily and credited quarterly.
- Suitable for salaried individuals, students and joint account holders.
- Unlimited digital credits are permitted. Debits are subject to the transfer
  limits in the fund transfer policy.
- A nominee can be registered at account opening or later through a branch
  request. Nominee changes require identity verification.

## Current Account

- Minimum average monthly balance: ₹5,000.
- No interest is paid on current account balances.
- Intended for businesses, proprietors and trusts.
- Cash and digital transaction limits are higher than the savings account and
  are agreed at account opening.

## Non-maintenance charges

- Savings Account: ₹100 per month when the average monthly balance falls below
  ₹1,000.
- Current Account: ₹250 per month when the average monthly balance falls below
  ₹5,000.
- Digital transfers inside the simulated bank carry no fee.
- Charges are debited at the end of the month and appear in the account
  statement.

## Available balance and ledger balance

- **Ledger balance** is the sum of all posted credits minus all posted debits.
- **Available balance** is the ledger balance minus holds for transfers that
  have been prepared but not yet confirmed. Preparing a transfer therefore
  reduces the available balance, but money leaves the ledger only after the
  transaction verification code is confirmed.
- A transfer cannot be prepared for more than the available balance.

## Adding money and deposits

- Customers can request to add money to their account directly from their dashboard using the **Add Money** option.
- In accordance with simulated bank controls, all cash and external deposits are authorized and credited by the Bank Administrator through the **Bank Admin Console** (`/admin-home/`).
- The Bank Administrator can also directly credit any customer account at the Bank Admin Deposit Desk (`/admin-home/`).
- Once authorized and credited by the Bank Admin, the account balance updates immediately in the double-entry ledger, and the balance updates immediately in the double-entry ledger.

## Account closure

- The customer must clear all pending transactions and holds.
- A closure request requires identity verification and confirmation of the
  reason for closure.
- Any remaining ledger balance is returned to the customer in the simulated
  environment and the account status becomes Closed.

## Statements

- Customers can download a statement of posted ledger entries from the
  Account Statement page.
- Statements show the transaction reference, direction, amount, running
  balance and posting date. They never include another customer's private
  information.
