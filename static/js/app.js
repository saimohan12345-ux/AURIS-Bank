/* AURIS Bank — shared UI interactions
 * Vanilla JS only: theme toggle, sidebar drawer, password reveal,
 * button loading state, balance mask toggle, 6-box OTP enhancer,
 * scroll reveals, landing voice demo switcher, and utility helpers.
 */
(function () {
  'use strict';

  const prefersReducedMotion = window.matchMedia
    ? window.matchMedia('(prefers-reduced-motion: reduce)').matches
    : false;

  // ------------------------------------------------------------------
  // 1. Theme toggle (Light / Dark) persisted in localStorage
  // ------------------------------------------------------------------
  const THEME_KEY = 'auris-theme';
  const root = document.documentElement;
  const themeButtons = document.querySelectorAll('[data-theme-toggle]');

  function applyTheme(theme) {
    const next = theme === 'dark' ? 'dark' : 'light';
    root.setAttribute('data-theme', next);
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.setAttribute('content', next === 'dark' ? '#050c1a' : '#061124');
    themeButtons.forEach((btn) => {
      const isDark = next === 'dark';
      btn.setAttribute('aria-pressed', String(isDark));
      btn.setAttribute('title', isDark ? 'Switch to light theme' : 'Switch to dark theme');
      btn.setAttribute('aria-label', isDark ? 'Switch to light theme' : 'Switch to dark theme');
    });
  }

  // Sync initial button state with whatever head inline script applied
  applyTheme(root.getAttribute('data-theme') || 'light');

  themeButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      try { window.localStorage.setItem(THEME_KEY, next); } catch (e) { /* storage blocked */ }
      applyTheme(next);
    });
  });

  // ------------------------------------------------------------------
  // 2. Mobile sidebar drawer
  // ------------------------------------------------------------------
  const sidebar = document.querySelector('.sidebar');
  const backdrop = document.querySelector('.sidebar-backdrop');
  const toggles = document.querySelectorAll('[data-sidebar-toggle]');

  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove('is-open');
    if (backdrop) backdrop.classList.remove('is-visible');
    document.body.style.overflow = '';
  }

  toggles.forEach((button) => {
    button.addEventListener('click', () => {
      if (!sidebar) return;
      const willOpen = !sidebar.classList.contains('is-open');
      sidebar.classList.toggle('is-open', willOpen);
      if (backdrop) backdrop.classList.toggle('is-visible', willOpen);
      document.body.style.overflow = willOpen ? 'hidden' : '';
    });
  });
  if (backdrop) backdrop.addEventListener('click', closeSidebar);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeSidebar();
  });

  // ------------------------------------------------------------------
  // 3. Auto-dismiss flash messages
  // ------------------------------------------------------------------
  document.querySelectorAll('.alert-sai').forEach((alert) => {
    if (alert.dataset.sticky === 'true') return;
    window.setTimeout(() => {
      alert.style.transition = 'opacity .4s ease, transform .4s ease';
      alert.style.opacity = '0';
      alert.style.transform = 'translateY(-6px)';
      window.setTimeout(() => alert.remove(), 450);
    }, 9000);
  });

  // ------------------------------------------------------------------
  // 4. Confirm destructive actions & submit loading states
  // ------------------------------------------------------------------
  document.querySelectorAll('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
        form.dataset.cancelled = 'true';
      } else {
        delete form.dataset.cancelled;
      }
    });
  });

  document.querySelectorAll('form').forEach((form) => {
    if (form.dataset.noLoading === 'true') return;
    form.addEventListener('submit', (event) => {
      if (event.defaultPrevented || form.dataset.cancelled === 'true') return;
      if (typeof form.checkValidity === 'function' && !form.checkValidity()) return;
      const submitter = event.submitter || form.querySelector('button[type="submit"]:not(:disabled)');
      if (!submitter || submitter.dataset.noLoading === 'true' || submitter.classList.contains('is-loading')) return;
      if (submitter.closest('.sidebar-profile')) return;
      // Preserve form button name/value before disabling on the next tick
      const label = submitter.dataset.loadingText;
      submitter.classList.add('is-loading');
      submitter.setAttribute('aria-busy', 'true');
      if (!submitter.querySelector('.spinner-border')) {
        const spinner = document.createElement('span');
        spinner.className = 'spinner-border spinner-border-sm';
        spinner.setAttribute('role', 'status');
        spinner.setAttribute('aria-hidden', 'true');
        if (label) {
          submitter.dataset.originalHtml = submitter.innerHTML;
          submitter.innerHTML = '';
          submitter.appendChild(spinner);
          submitter.appendChild(document.createTextNode(' ' + label));
        } else {
          submitter.prepend(spinner);
        }
      }
      // Delay disable slightly so browsers include submitter name/value in POST body
      window.setTimeout(() => { submitter.disabled = true; }, 10);
    });
  });

  // Restore buttons when navigating back via bfcache
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    document.querySelectorAll('button.is-loading').forEach((btn) => {
      btn.classList.remove('is-loading');
      btn.disabled = false;
      btn.removeAttribute('aria-busy');
      if (btn.dataset.originalHtml) {
        btn.innerHTML = btn.dataset.originalHtml;
      } else {
        const sp = btn.querySelector('.spinner-border');
        if (sp) sp.remove();
      }
    });
  });

  // ------------------------------------------------------------------
  // 5. Image upload preview
  // ------------------------------------------------------------------
  document.querySelectorAll('input[type="file"][data-preview]').forEach((input) => {
    input.addEventListener('change', () => {
      const target = document.querySelector(input.dataset.preview);
      if (!target || !input.files || !input.files[0]) return;
      const reader = new FileReader();
      reader.onload = (event) => {
        target.src = event.target.result;
        target.classList.remove('d-none');
      };
      reader.readAsDataURL(input.files[0]);
    });
  });

  // ------------------------------------------------------------------
  // 6. Copy to clipboard
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-copy]').forEach((button) => {
    button.addEventListener('click', async () => {
      const value = button.dataset.copy;
      try {
        await navigator.clipboard.writeText(value);
        const original = button.innerHTML;
        button.innerHTML = '<i class="bi bi-check2"></i>';
        window.setTimeout(() => { button.innerHTML = original; }, 1400);
      } catch (error) { /* clipboard unavailable */ }
    });
  });

  // ------------------------------------------------------------------
  // 7. Password visibility toggles (explicit + automatic enhancement)
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-toggle-password]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = document.querySelector(button.dataset.togglePassword);
      if (!input) return;
      const type = input.getAttribute('type') === 'password' ? 'text' : 'password';
      input.setAttribute('type', type);
      button.setAttribute('aria-pressed', String(type === 'text'));
      button.innerHTML = type === 'password'
        ? '<i class="bi bi-eye"></i>' : '<i class="bi bi-eye-slash"></i>';
    });
  });

  document.querySelectorAll('input[type="password"]').forEach((input) => {
    if (
      input.dataset.noPwToggle === 'true' ||
      input.classList.contains('otp-box') ||
      input.classList.contains('otp-input') ||
      input.closest('.pw-wrap') ||
      input.closest('.input-group')
    ) return;
    const parent = input.parentElement;
    if (!parent) return;
    const wrap = document.createElement('div');
    wrap.className = 'pw-wrap';
    parent.insertBefore(wrap, input);
    wrap.appendChild(input);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pw-toggle';
    btn.setAttribute('aria-label', 'Show password');
    btn.setAttribute('aria-pressed', 'false');
    btn.innerHTML = '<i class="bi bi-eye"></i>';
    btn.addEventListener('click', () => {
      const showing = input.getAttribute('type') === 'password';
      input.setAttribute('type', showing ? 'text' : 'password');
      btn.setAttribute('aria-pressed', String(showing));
      btn.setAttribute('aria-label', showing ? 'Hide password' : 'Show password');
      btn.innerHTML = showing ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
    });
    wrap.appendChild(btn);
  });

  // ------------------------------------------------------------------
  // 8. Balance show / hide toggle (persisted in localStorage)
  // ------------------------------------------------------------------
  const BAL_KEY = 'auris-hide-balance';
  const balToggles = document.querySelectorAll('[data-balance-toggle]');
  if (balToggles.length) {
    let hidden = false;
    try { hidden = window.localStorage.getItem(BAL_KEY) === '1'; } catch (e) { /* noop */ }

    const renderBalanceState = () => {
      document.querySelectorAll('[data-balance-value]').forEach((el) => {
        if (!el.dataset.rawBalance) el.dataset.rawBalance = el.textContent.trim();
        el.textContent = hidden ? '₹ ••••••' : el.dataset.rawBalance;
      });
      balToggles.forEach((btn) => {
        btn.setAttribute('aria-pressed', String(hidden));
        btn.setAttribute('aria-label', hidden ? 'Show balance' : 'Hide balance');
        btn.innerHTML = hidden ? '<i class="bi bi-eye"></i>' : '<i class="bi bi-eye-slash"></i>';
      });
    };
    renderBalanceState();

    balToggles.forEach((btn) => {
      btn.addEventListener('click', () => {
        hidden = !hidden;
        try { window.localStorage.setItem(BAL_KEY, hidden ? '1' : '0'); } catch (e) { /* noop */ }
        renderBalanceState();
      });
    });
  }

  // ------------------------------------------------------------------
  // 9. Reusable 6-box OTP input enhancer
  //    Markup: <div class="otp-boxes" data-otp-target="#realInput"></div>
  // ------------------------------------------------------------------
  function initOtpBoxes(container) {
    if (!container || container.dataset.otpReady === '1') return;
    const targetSelector = container.dataset.otpTarget;
    const target = targetSelector ? document.querySelector(targetSelector) : null;
    if (!target) return;

    const length = parseInt(container.dataset.otpLength || '6', 10);
    container.dataset.otpReady = '1';
    container.innerHTML = '';
    const boxes = [];

    const syncToTarget = () => {
      const value = boxes.map((b) => b.value).join('');
      target.value = value;
      target.dispatchEvent(new Event('input', { bubbles: true }));
    };

    const fillFromString = (str, startIdx) => {
      const digits = (str || '').replace(/\D/g, '');
      if (!digits) return;
      for (let i = 0; i < digits.length && startIdx + i < length; i++) {
        const box = boxes[startIdx + i];
        box.value = digits[i];
        box.classList.add('is-filled');
      }
      syncToTarget();
      const focusIdx = Math.min(startIdx + digits.length, length - 1);
      boxes[focusIdx].focus();
    };

    for (let i = 0; i < length; i++) {
      const box = document.createElement('input');
      box.type = 'text';
      box.inputMode = 'numeric';
      box.autocomplete = i === 0 ? 'one-time-code' : 'off';
      box.maxLength = 1;
      box.className = 'otp-box';
      box.setAttribute('aria-label', `Digit ${i + 1} of ${length}`);

      box.addEventListener('input', () => {
        const clean = box.value.replace(/\D/g, '');
        if (clean.length > 1) {
          fillFromString(clean, i);
          return;
        }
        box.value = clean;
        box.classList.toggle('is-filled', Boolean(clean));
        syncToTarget();
        if (clean && i < length - 1) boxes[i + 1].focus();
      });

      box.addEventListener('keydown', (e) => {
        if (e.key === 'Backspace' && !box.value && i > 0) {
          boxes[i - 1].focus();
          boxes[i - 1].value = '';
          boxes[i - 1].classList.remove('is-filled');
          syncToTarget();
        } else if (e.key === 'ArrowLeft' && i > 0) {
          e.preventDefault();
          boxes[i - 1].focus();
        } else if (e.key === 'ArrowRight' && i < length - 1) {
          e.preventDefault();
          boxes[i + 1].focus();
        }
      });

      box.addEventListener('paste', (e) => {
        e.preventDefault();
        const pasted = (e.clipboardData || window.clipboardData).getData('text');
        fillFromString(pasted, i);
      });

      boxes.push(box);
      container.appendChild(box);
    }

    // Seed boxes if target already has digits (e.g., server pre-fill)
    if (target.value) fillFromString(target.value, 0);

    // Expose reset & focus helper on container
    container._aurisOtpReset = () => {
      boxes.forEach((b) => { b.value = ''; b.classList.remove('is-filled'); });
      target.value = '';
    };
    container._aurisOtpFocus = () => {
      if (boxes[0]) boxes[0].focus();
    };
  }

  document.querySelectorAll('.otp-boxes[data-otp-target]').forEach(initOtpBoxes);
  window.AURIS = window.AURIS || {};
  window.AURIS.initOtpBoxes = initOtpBoxes;

  // ------------------------------------------------------------------
  // 10. Statement print & active navigation fallback
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-print]').forEach((button) => {
    button.addEventListener('click', () => window.print());
  });

  const path = window.location.pathname;
  document.querySelectorAll('.side-nav__link[href]').forEach((link) => {
    const href = new URL(link.href, window.location.origin).pathname;
    if (href !== '/' && path.startsWith(href) && !link.classList.contains('is-active')) {
      const exactActive = document.querySelector('.side-nav__link.is-active');
      if (!exactActive) link.classList.add('is-active');
    }
  });

  // ------------------------------------------------------------------
  // 11. Countdown timers for OTP pages & resend buttons
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-countdown]').forEach((element) => {
    let seconds = parseInt(element.dataset.countdown, 10) || 0;
    const render = () => {
      if (seconds <= 0) {
        element.textContent = element.dataset.expiredText || 'Code expired';
        element.classList.add('text-danger');
        return;
      }
      const minutes = Math.floor(seconds / 60);
      const rest = String(seconds % 60).padStart(2, '0');
      element.textContent = `Code expires in ${minutes}:${rest}`;
      seconds -= 1;
      window.setTimeout(render, 1000);
    };
    render();
  });

  document.querySelectorAll('[data-resend-cooldown]').forEach((btn) => {
    let left = parseInt(btn.dataset.resendCooldown, 10) || 30;
    const originalText = btn.textContent.trim();
    btn.disabled = true;
    const tick = () => {
      if (left <= 0) {
        btn.disabled = false;
        btn.textContent = originalText;
        return;
      }
      btn.textContent = `${originalText} (${left}s)`;
      left -= 1;
      window.setTimeout(tick, 1000);
    };
    tick();
  });

  // ------------------------------------------------------------------
  // 12. Scroll reveals (progressive, fails safe to visible)
  // ------------------------------------------------------------------
  const revealEls = document.querySelectorAll('.reveal');
  if (revealEls.length && !prefersReducedMotion && 'IntersectionObserver' in window) {
    revealEls.forEach((el) => el.classList.add('reveal-init'));
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -32px 0px' });
    revealEls.forEach((el) => observer.observe(el));
  }

  // ------------------------------------------------------------------
  // 13. Landing page interactive voice demo switcher
  // ------------------------------------------------------------------
  const demoCard = document.querySelector('[data-voice-demo]');
  if (demoCard) {
    const SAMPLES = {
      te: {
        userLabel: 'మీరు మాట్లాడారు · Telugu',
        user: '“నా ఖాతా బ్యాలెన్స్ ఎంత ఉంది?”',
        replyLabel: 'AURIS సమాధానం · Voice + Text',
        reply: '“మీ AURIS పొదుపు ఖాతాలో ₹24,500.00 అందుబాటులో ఉన్నాయి.”',
      },
      hi: {
        userLabel: 'आपने कहा · Hindi',
        user: '“रवि को ₹500 भेजो।”',
        replyLabel: 'AURIS जवाब · MPIN Protected',
        reply: '“₹500 रवि कुमार को भेजने से पहले कृपया अपना MPIN दर्ज करें।”',
      },
      en: {
        userLabel: 'You spoke · English',
        user: '“What is the interest rate on an education loan?”',
        replyLabel: 'AURIS reply · Grounded RAG',
        reply: '“Education loans start at 8.85% p.a. with repayment after your moratorium period. Source: loan_policy.md”',
      },
    };
    const chipBtns = demoCard.querySelectorAll('[data-demo-lang]');
    const userLabel = demoCard.querySelector('[data-demo-user-label]');
    const userText = demoCard.querySelector('[data-demo-user]');
    const replyLabel = demoCard.querySelector('[data-demo-reply-label]');
    const replyText = demoCard.querySelector('[data-demo-reply]');
    const order = ['te', 'hi', 'en'];
    let idx = 0;
    let userPicked = false;

    const showLang = (lang) => {
      const s = SAMPLES[lang];
      if (!s) return;
      chipBtns.forEach((b) => {
        const active = b.dataset.demoLang === lang;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-pressed', String(active));
      });
      if (userLabel) userLabel.textContent = s.userLabel;
      if (userText) userText.textContent = s.user;
      if (replyLabel) replyLabel.textContent = s.replyLabel;
      if (replyText) replyText.textContent = s.reply;
    };

    chipBtns.forEach((btn) => {
      btn.addEventListener('click', () => {
        userPicked = true;
        showLang(btn.dataset.demoLang);
      });
    });

    showLang(order[0]);
    if (!prefersReducedMotion) {
      window.setInterval(() => {
        if (userPicked) return;
        idx = (idx + 1) % order.length;
        showLang(order[idx]);
      }, 4200);
    }
  }

  // ------------------------------------------------------------------
  // 14. Relocate modals/offcanvas to body to avoid stacking traps
  // ------------------------------------------------------------------
  document.querySelectorAll('.modal, .offcanvas').forEach((el) => {
    if (el.parentElement && el.parentElement !== document.body) {
      document.body.appendChild(el);
    }
  });

  // ------------------------------------------------------------------
  // 15. One-tap receiver chips + quick amount chips on Send Money
  // ------------------------------------------------------------------
  const payeeChipsWrap = document.querySelector('[data-payee-chips]');
  if (payeeChipsWrap) {
    const select = document.querySelector(payeeChipsWrap.dataset.payeeChips);
    if (select) {
      const opts = Array.from(select.options).filter((o) => o.value);
      const syncActive = () => {
        payeeChipsWrap.querySelectorAll('.ux-payee-chip').forEach((chip) => {
          const active = chip.dataset.value === select.value;
          chip.classList.toggle('is-active', active);
          chip.setAttribute('aria-pressed', String(active));
        });
      };
      opts.slice(0, 6).forEach((opt) => {
        const label = opt.textContent.trim();
        const shortName = label.split('—')[0].split('(')[0].trim();
        const parts = shortName.split(/\s+/).filter(Boolean);
        const initials = ((parts[0] || '?')[0] + ((parts[1] || '')[0] || '')).toUpperCase();
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ux-payee-chip';
        btn.dataset.value = opt.value;
        btn.setAttribute('aria-pressed', 'false');
        btn.innerHTML = `<span class="ux-payee-chip__init">${initials}</span><span>${shortName}</span>`;
        btn.addEventListener('click', () => {
          select.value = opt.value;
          select.dispatchEvent(new Event('change', { bubbles: true }));
          syncActive();
          const amt = document.querySelector('#transferForm input[name="amount"]');
          if (amt && !amt.value) amt.focus();
        });
        payeeChipsWrap.appendChild(btn);
      });
      select.addEventListener('change', syncActive);
      syncActive();
    }
  }

  document.querySelectorAll('[data-fill-amount]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = document.querySelector(btn.dataset.fillTarget || '#transferForm input[name="amount"]');
      if (!target) return;
      target.value = btn.dataset.fillAmount;
      target.dispatchEvent(new Event('input', { bubbles: true }));
      target.focus();
    });
  });

  // ------------------------------------------------------------------
  // 16. Hash-driven focused tab panels (e.g. Admin Overview/Deposit/Settings)
  // ------------------------------------------------------------------
  const tabGroups = document.querySelectorAll('[data-ux-tabs]');
  tabGroups.forEach((group) => {
    const buttons = Array.from(group.querySelectorAll('[data-ux-tab]'));
    const panels = Array.from(document.querySelectorAll(`[data-ux-panel-group="${group.dataset.uxTabs}"]`));
    const activate = (id, pushHash) => {
      if (!panels.some((p) => p.dataset.uxPanel === id)) id = panels[0] ? panels[0].dataset.uxPanel : id;
      buttons.forEach((b) => {
        const active = b.dataset.uxTab === id;
        b.classList.toggle('is-active', active);
        b.setAttribute('aria-selected', String(active));
      });
      panels.forEach((p) => {
        p.classList.toggle('d-none', p.dataset.uxPanel !== id);
      });
      // Also highlight matching sidebar links if present
      document.querySelectorAll('[data-admin-tab-link]').forEach((link) => {
        link.classList.toggle('is-active', link.dataset.adminTabLink === id);
      });
      if (pushHash && window.history && window.history.replaceState) {
        const hash = id === 'overview' ? '' : `#${id}`;
        window.history.replaceState(null, '', window.location.pathname + window.location.search + hash);
      }
    };
    buttons.forEach((btn) => {
      btn.addEventListener('click', () => activate(btn.dataset.uxTab, true));
    });
    const fromHash = () => {
      const h = (window.location.hash || '').replace(/^#/, '');
      if (h && panels.some((p) => p.dataset.uxPanel === h)) activate(h, false);
      else activate(group.dataset.uxDefault || (panels[0] ? panels[0].dataset.uxPanel : ''), false);
    };
    window.addEventListener('hashchange', fromHash);
    fromHash();
  });

  // ------------------------------------------------------------------
  // 17. Auto-select Loan product card -> inline EMI calculator sync
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-select-loan]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const code = btn.dataset.selectLoan;
      const select = document.getElementById('emiProduct');
      const applyLink = document.getElementById('emiApplyLink');
      document.querySelectorAll('.loan-card[data-loan-code]').forEach((card) => {
        card.classList.toggle('is-selected', card.dataset.loanCode === code);
      });
      if (select) {
        select.value = code;
        select.dispatchEvent(new Event('change', { bubbles: true }));
      }
      if (applyLink && applyLink.dataset.applyBase) {
        applyLink.href = `${applyLink.dataset.applyBase}?product=${encodeURIComponent(code)}`;
        applyLink.innerHTML = `Apply for ${btn.dataset.loanName || 'this loan'} <i class="bi bi-arrow-right ms-1"></i>`;
      }
      const calc = document.getElementById('emiCalculatorCard');
      if (calc) calc.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  });

  // ------------------------------------------------------------------
  // 18. Sidebar "More" group persistence & auto-open when child active
  // ------------------------------------------------------------------
  document.querySelectorAll('[data-more-toggle]').forEach((toggle) => {
    const target = document.getElementById(toggle.getAttribute('aria-controls'));
    if (!target) return;
    if (target.querySelector('.side-nav__link.is-active')) {
      target.classList.remove('d-none');
      toggle.setAttribute('aria-expanded', 'true');
    }
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!open));
      target.classList.toggle('d-none', open);
    });
  });

  // ------------------------------------------------------------------
  // 19. Subtle autofocus helper for [data-autofocus] inputs
  // ------------------------------------------------------------------
  const af = document.querySelector('[data-autofocus]');
  if (af && window.innerWidth >= 768) {
    try { af.focus({ preventScroll: true }); } catch (e) { /* noop */ }
  }
})();
