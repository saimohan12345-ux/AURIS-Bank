# AURIS UX & Information Architecture Restructuring (`UX_CHANGES.md`)

> Strictly **template, CSS, and small vanilla JS changes only**. Zero backend logic, Django models, URLs, view names, form field names, OTP flows, or security behaviors were changed.

---

## 1. Before vs. After Click Counts (Top 10 Customer Tasks)

| # | Customer Task | Before (Desktop / Mobile) | After (Desktop / Mobile) | What Changed |
| :- | :--- | :-: | :-: | :--- |
| 1 | Check balance | 1 / 1 (buried under duplicate CTAs) | **0 / 0** | Balance card + eye toggle sits cleanly above the fold |
| 2 | Voice banking | 1 / 1 (mic at top, chat below) | **1 / 1** (global FAB on every page) | Centered thumb-reach mic below chat; persistent floating Voice FAB on desktop |
| 3 | Send money | 2–4 / 3–5 | **2 / 2** | One-tap payee chips + quick-amount chips + sticky mobile Continue bar |
| 4 | View statement / passbook | 1 / 2 (`More` → scroll) | **1 / 1** | Added directly to mobile bottom nav & Home quick tiles; unified with Transactions tab |
| 5 | Add money request | 2 / 2 (modal-only) | **1 / 1** | Dedicated big Home quick tile with quick-amount chips |
| 6 | Track Add Money status | 2 / 2 (hidden inside modal) | **0 / 0** | Always-visible status strip directly on Home when requests exist |
| 7 | Ask a banking question | 2 / 2–3 (input at bottom) | **1 / 1–2** | Search-first input pinned at top with popular chips right below |
| 8 | Loans & EMI calculator | 2–3 / 2–3 (disconnected pages) | **1–2 / 1–2** | Tapping any loan card highlights it, loads its rate into the inline EMI calculator, and updates the Apply link |
| 9 | Add a new payee | 2–3 / 3 | **2 / 2** | `+ Add payee` placed right beside quick-pay chips on Send Money |
| 10 | Security / MPIN / Account # | 1–2 / 2–3 (duplicated) | **2 / 2** | Consolidated under `More` and the Profile dropdown menu |

---

## 2. What Moved Where & Why

### Navigation & Separation
- **Public Header (`templates/base.html`)**: Trimmed from 9 controls to `Home`, `Voice`, `Help`, `Loans`, theme toggle, and auth CTA (`My Dashboard` / `Admin Console` when logged in; `Sign in` / `Open account` when logged out).
- **Landing Page (`templates/home.html`)**: Login portal cards are now hidden when a user is already signed in.
- **Customer Sidebar (`templates/users/user_base.html`)**: Reduced from **10–11 flat items** to **4 primary links** (`Home`, `Voice Assistant`, `Send Money`, `Statement`) + a collapsible **`More`** group (`Loans`, `Help Centre`, `Disputes`, `Security & MPIN`, `Profile & Account #`). Auto-expands whenever a child page is active.
- **Customer Mobile Bottom Nav (`templates/users/user_base.html`)**: Replaced `Loans` with **`Statement`** so the 5 highest-frequency tasks stay under the thumb: `Home`, `Send`, **`Voice`** (prominent centered mic), `Statement`, `More`.
- **Customer Topbar (`templates/users/user_base.html`)**: Removed duplicate `Security` icon button; consolidated `Profile & Account #`, `Security & MPIN`, `Loans`, `Help Centre`, and `Log out` inside the avatar menu.
- **Global Voice FAB (`templates/users/user_base.html`)**: Persistent floating `Voice` button added at bottom-right on all desktop customer pages (hidden on `/voice/` itself and on mobile where the center bottom-nav mic already sits).
- **Admin Separation (`templates/admin/admin_base.html`)**: Clean staff-only sidebar (`Overview`, `Deposit Desk`, `Customers`, `Loans`, `Disputes`, plus `Settings`, `Loan Policies`, `Database Admin`) with pending count badges where context provides them.

### Home Base Dashboard (`templates/users/user_homepage.html`)
- Strict top-to-bottom hierarchy:
  1. Balance Card (with show/hide eye toggle + today's In/Out split bar)
  2. **4 Large Quick Action Tiles**: `Send Money`, `Voice Assistant`, `Add Money`, `Statement`
  3. Always-visible **Add Money Request Status Strip** (when requests exist)
  4. **Recent Transactions** with `View all →` and friendly empty state (`Add Money` / `Send Money` buttons)
  5. Compact secondary row: `Loans`, `Help Centre`, `Security & MPIN`
- Removed 3× duplicated `Send Money`, `Add Money`, and `Voice` promo blocks.

### Streamlined Task Flows
- **Voice Assistant (`templates/users/voice_banking.html`)**:
  - Reordered to thumb-first layout on mobile: **Transcript & Replies + Inline Confirmation / MPIN / 6-Box OTP above**; **Language Chips → Centered Mic Orb → Suggestion Chips → Type Input below** in thumb reach.
- **Send Money (`templates/users/manual_transfer.html`)**:
  - 3-step progress bar (`Details` → `Confirm & PIN/OTP` → `Done`).
  - One-tap **recent receiver chips** generated automatically from the payee `<select>`.
  - Quick amount buttons (`₹500`, `₹1,000`, `₹2,000`, `₹5,000`), `inputmode="decimal"`, `autofocus`, and **sticky bottom mobile Continue bar**.
- **Statement & Transactions (`account_statement.html`, `transaction_history.html`, `transaction_detail.html`)**:
  - Unified **`Statement | Transactions`** tab switch on both pages + friendly empty states with next-action CTAs.
- **Loans (`loan_portal.html`, `loan_application_form.html`, `loan_application_detail.html`)**:
  - Placed **5 loan product cards first**, wired directly to the **inline EMI calculator** below (highlights selected card, syncs rate + sliders + Apply link). Sticky submit bar on mobile apply form.
- **Help Centre (`doubt_center.html`)**:
  - Moved the **search/ask bar (with mic + autofocus)** and **popular question chips** to the top of the page, with cited answers directly below.
- **Security & Password (`security_settings.html`, `change_password.html`)**:
  - Fixed the Step 2 stepper bug in `change_password.html` (now a clear 2-step flow: `Send & verify code` → `New password`).
  - Updated stale `1 OTP / 2 OTPs` transfer limit wording to reflect MPIN-first transfers.
- **Persistent Breadcrumbs & Back Links**:
  - Added `.ux-back-bar` (pill Back button + breadcrumb trail) on `voice_banking`, `manual_transfer`, `transfer_otp`, `add_beneficiary`, `account_statement`, `transaction_history`, `transaction_detail`, `loan_portal`, `loan_application_form`, `loan_application_detail`, `doubt_center`, `dispute_list`, `dispute_detail`, `security_settings`, `change_password`, `profile_settings`, `admin_dashboard`, `admin/loan_dashboard`, `admin/loan_application_detail`, `admin/dispute_queue`, and `admin/loan_policy_management`.

### Admin Console (`templates/admin_home.html`)
- Replaced the single long scrolling page with **3 focused hash-synced tabs**: **`Overview`**, **`Deposit Desk`**, and **`Settings`** (works seamlessly with `/admin-home/#deposit-desk` and `/admin-home/#settings`).
- **Overview** now has **4 balanced KPI cards** (no orphan 5th card) and a prominent **`Needs Attention`** action list linking directly to pending deposits, new accounts, loan reviews, and disputes.

### Tap Targets, Clarity & Multilingual Safety (`static/css/app.css`, `static/js/app.js`)
- Enforced **`min-height: 44px`** on buttons, nav links, form fields, chips, tabs, and mobile icon controls.
- Set Indic-friendly line height (`1.38`) and `word-break: keep-all` so Telugu and Hindi labels never clip or overflow buttons/menus.
- Replaced jargon labels (`Ledger balance`, `Fund transfer`, `Doubt centre`, `Beneficiary`, `Retrieval-first`) with plain words (`Available Balance`, `Send Money`, `Help Centre`, `Payee`, `Cited Sources`).

---

## 3. Items Kept Unchanged (Hard Constraints)

1. **Separate `/add-money/` URL** — Not added because URLs/views cannot change. `Add Money` posts to `/user-homepage/` via the existing form and now shows status both on the Home strip and inside the modal.
2. **Separate `/banking/statement/` and `/banking/transactions/` routes** — Kept intact, unified visually via tabs.
3. **Admin pending deposit/customer counts on sub-pages** — `admin_home` receives `pending_deposit_count` and `pending_users` from its view context, so badges appear there; adding those queries to all other admin pages would require editing Python context processors (`open_loan_count` already renders on all admin pages).
4. **Dispute submission form** — Disputes are created via chat/voice; `dispute_list.html` now offers prominent CTAs straight into Help Centre and Voice instead of inventing an unsupported endpoint.
5. **Legacy unused templates** (`upload.html`, `verify.html`, `admin_evidence_view.html`, `telegram_settings.html`) — Left untouched since they are not reachable from active navigation.

---

## 4. Commits
- `76f37c9` — `feat(ux): 44px tap targets, Indic-safe labels, and IA layout helpers`
- `7c5f7ff` — `feat(ux): simplify customer, admin, and public navigation`
- `367a673` — `feat(ux): home base dashboard and thumb-first voice assistant`
- `e591104` — `feat(ux): streamline send money, statements, and search-first help centre`
- `d7b5c4d` — `feat(ux): connect loan cards to EMI, add breadcrumbs, fix password stepper`
- *(final commit)* — `feat(ux): tabbed admin console, needs-attention view, and UX_CHANGES.md`
