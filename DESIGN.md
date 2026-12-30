# AURIS Design System

> **AURIS — The Bank That Actually Listens**  
> Multilingual (Telugu, Hindi, English) voice-first banking assistant academic demo.

## 1. Principles
1. **Friendly, human, trustworthy** — Gen Z energy grounded in deep navy stability and crisp financial clarity.
2. **Multilingual-first** — Every font pairing falls back cleanly to **Noto Sans Telugu** and **Noto Sans Devanagari**.
3. **Voice as the hero** — Five unmistakable orb states (`idle`, `listening`, `processing`, `speaking`, `error`).
4. **Honest & safe** — Clear academic-demo notices, `Sample` labels on mock figures, zero leaked staff credentials.
5. **Accessible by default** — WCAG AA contrast (`≥ 4.5:1`), visible focus rings, keyboard navigation, ARIA live regions, and `prefers-reduced-motion` support.

## 2. Color Tokens (`[data-theme="light" | "dark"]`)

| Token | Light | Dark | Purpose |
|---|---|---|---|
| `--navy-950` | `#061124` | `#040914` | Primary dark anchor / sidebar |
| `--navy-900` | `#0B1B33` | `#0B1B33` | Balance card / contrast surface |
| `--canvas` | `#F4F7FB` | `#050C1A` | Page background |
| `--surface` | `#FFFFFF` | `#0C1A2E` | Primary cards, modals, inputs |
| `--surface-2` | `#EDF2F8` | `#122640` | Soft wells, table headers, subtle pills |
| `--line` | `#DCE4F0` | `#1E3554` | Hairline borders |
| `--ink` | `#0B172A` | `#F1F5F9` | Primary text |
| `--muted` | `#475569` | `#A6B7CC` | Secondary text (WCAG AA contrast) |
| `--accent` | `#00BFA6` | `#14D9BE` | Primary aqua/teal brand accent |
| `--accent-strong` | `#047857` | `#34D399` | High-contrast text / links |
| `--accent-2` | `#06B6D4` | `#22D3EE` | Secondary aqua gradient stop |
| `--coral` | `#FF6B4A` | `#FF8466` | Warm highlight for key actions |
| `--amber` | `#D97706` | `#FBBF24` | Warnings / admin accents |
| `--indigo` | `#5B5FE8` | `#818CF8` | AI / grounding accents |
| `--danger` | `#DC2626` | `#F87171` | Errors / debits |
| `--success` | `#059669` | `#34D399` | Verified / credits |

## 3. Typography
- **Headings:** `Bricolage Grotesque`, `Plus Jakarta Sans`, `Noto Sans Telugu`, `Noto Sans Devanagari`, sans-serif
- **Body:** `Plus Jakarta Sans`, `Noto Sans Telugu`, `Noto Sans Devanagari`, system-ui, sans-serif
- **Numbers & IDs:** `IBM Plex Mono`, ui-monospace, monospace (`font-variant-numeric: tabular-nums`)

| Role | Size | Weight | Tracking |
|---|---|---|---|
| Display | `clamp(2.3rem, 5vw, 3.85rem)` | `800` | `-0.03em` |
| Page H1 | `clamp(1.45rem, 2.5vw, 1.95rem)` | `800` | `-0.025em` |
| Card H2 | `1rem` | `700` | `-0.01em` |
| Body | `0.94rem` | `400–500` | `0` |
| Small / Label | `0.8rem–0.84rem` | `600` | `0` |
| Micro / Eyebrow | `0.72rem` | `700` | `+0.12em` uppercase |

## 4. Spacing, Radius & Elevation
- **Spacing (4px base):** `--sp-1: 4px`, `--sp-2: 8px`, `--sp-3: 12px`, `--sp-4: 16px`, `--sp-5: 24px`, `--sp-6: 32px`, `--sp-7: 48px`, `--sp-8: 64px`
- **Radius:** `--r-sm: 10px`, `--r-md: 16px`, `--r-lg: 24px`, `--r-xl: 32px`, `--r-pill: 999px`
- **Shadows:** `--shadow-sm`, `--shadow-md`, `--shadow-lg`, `--shadow-glow` (softened/deepened automatically in dark mode)

## 5. Motion Rules
- Easing: `cubic-bezier(.22, 1, .36, 1)`
- Durations: `160ms` micro interactions · `260ms` drawers/tabs · `420ms` reveals
- Scroll reveals use `IntersectionObserver` with graceful fallback (`.reveal` visible without JS).
- All animations and smooth scrolling collapse under `@media (prefers-reduced-motion: reduce)`.

## 6. Signature Components
- **Theme toggle** (`[data-theme-toggle]`) persisted in `localStorage` (`auris-theme`), applied before first paint to prevent flash.
- **Voice Orb** (`.voice-orb`): `idle` · `.is-listening` · `.is-thinking` · `.is-speaking` · `.is-error`.
- **Language Chip Bar** (`.lang-chips`): Native-script pills (`తెలుగు`, `हिन्दी`, `English`).
- **6-Box OTP Input** (`.otp-boxes`): Auto-advance, backspace, clipboard paste, resend countdown, and animated success tick (`.success-tick`).
- **Mobile Bottom Nav** (`.mobile-bottom-nav`): Fixed bottom bar on `< 992px` customer screens (`Overview`, `Voice`, `Transfer`, `Loans`, `More`).
- **EMI Range Sliders** (`.emi-slider`) with live principal vs. interest split bar.
- **Balance Show/Hide Toggle** (`[data-balance-toggle]`) persisted in `localStorage`.
- **Academic Demo Notice** (`.demo-banner`) on registration, loan, and document upload forms.
- **Iconography:** Bootstrap Icons (`1.11.3`) exclusively.
