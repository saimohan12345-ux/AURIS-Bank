/* AURIS Bank — shared UI interactions */
(function () {
  'use strict';

  // Mobile sidebar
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

  // Auto-dismiss flash messages
  document.querySelectorAll('.alert-sai').forEach((alert) => {
    if (alert.dataset.sticky === 'true') return;
    window.setTimeout(() => {
      alert.style.transition = 'opacity .4s ease, transform .4s ease';
      alert.style.opacity = '0';
      alert.style.transform = 'translateY(-6px)';
      window.setTimeout(() => alert.remove(), 450);
    }, 9000);
  });

  // Confirm destructive actions
  document.querySelectorAll('form[data-confirm]').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  // Image upload preview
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

  // Copy to clipboard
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

  // Password visibility toggles
  document.querySelectorAll('[data-toggle-password]').forEach((button) => {
    button.addEventListener('click', () => {
      const input = document.querySelector(button.dataset.togglePassword);
      if (!input) return;
      const type = input.getAttribute('type') === 'password' ? 'text' : 'password';
      input.setAttribute('type', type);
      button.innerHTML = type === 'password'
        ? '<i class="bi bi-eye"></i>' : '<i class="bi bi-eye-slash"></i>';
    });
  });

  // Statement print
  document.querySelectorAll('[data-print]').forEach((button) => {
    button.addEventListener('click', () => window.print());
  });

  // Active navigation fallback based on path
  const path = window.location.pathname;
  document.querySelectorAll('.side-nav__link[href]').forEach((link) => {
    const href = new URL(link.href, window.location.origin).pathname;
    if (href !== '/' && path.startsWith(href) && !link.classList.contains('is-active')) {
      const exactActive = document.querySelector('.side-nav__link.is-active');
      if (!exactActive) link.classList.add('is-active');
    }
  });

  // Countdown timers for OTP pages
  document.querySelectorAll('[data-countdown]').forEach((element) => {
    let seconds = parseInt(element.dataset.countdown, 10) || 0;
    const render = () => {
      if (seconds <= 0) {
        element.textContent = 'Code expired';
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

  // Relocate modals and offcanvas elements to document.body to avoid stacking-context traps
  document.querySelectorAll('.modal, .offcanvas').forEach((el) => {
    if (el.parentElement && el.parentElement !== document.body) {
      document.body.appendChild(el);
    }
  });
})();
