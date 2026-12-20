/* Ario Exam — core interactions */
(function () {
  'use strict';

  var $ = function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var reduceQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  var faNumber = new Intl.NumberFormat('fa-IR');
  var currentYear = new Intl.DateTimeFormat('fa-IR', { year: 'numeric' }).format(new Date());

  function escapeHTML(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function staticUrl(path) {
    return window.Ario && window.Ario.static ? window.Ario.static(path) : '/static/' + path;
  }

  function icon(name, extra) {
    return '<svg class="icon' + (extra ? ' ' + extra : '') + '" aria-hidden="true" focusable="false"><use href="' + staticUrl('img/icons.svg') + '#i-' + name + '"></use></svg>';
  }

  function formatNumber(value, decimals) {
    try {
      return new Intl.NumberFormat('fa-IR', { maximumFractionDigits: decimals || 0, minimumFractionDigits: decimals || 0 }).format(value);
    } catch (e) {
      return String(value);
    }
  }

  function debounce(fn, wait) {
    var timer;
    return function () {
      var args = arguments, ctx = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(ctx, args); }, wait);
    };
  }

  function storageGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) {}
  }
  function storageRemove(key) {
    try { localStorage.removeItem(key); } catch (e) {}
  }

  /* ---------- Toasts ---------- */
  var toastIcons = { success: 'check-circle', error: 'alert-circle', warning: 'alert-triangle', info: 'info' };

  function getToastStack() {
    var stack = $('.toast-stack');
    if (!stack) {
      stack = document.createElement('div');
      stack.className = 'toast-stack';
      stack.setAttribute('aria-live', 'polite');
      document.body.appendChild(stack);
    }
    return stack;
  }

  function toast(options) {
    var opts = typeof options === 'string' ? { title: options } : (options || {});
    var type = opts.type || 'info';
    var duration = opts.duration == null ? 4600 : opts.duration;
    var stack = getToastStack();

    while (stack.children.length >= 4) stack.removeChild(stack.firstElementChild);

    var el = document.createElement('div');
    el.className = 'toast toast--' + type;
    el.setAttribute('role', type === 'error' ? 'alert' : 'status');

    var iconBox = document.createElement('div');
    iconBox.className = 'toast__icon';
    iconBox.innerHTML = icon(toastIcons[type] || 'info');

    var content = document.createElement('div');
    content.className = 'toast__content';
    var title = document.createElement('div');
    title.className = 'toast__title';
    title.textContent = opts.title || 'اعلان';
    content.appendChild(title);
    if (opts.text) {
      var text = document.createElement('div');
      text.className = 'toast__text';
      text.textContent = opts.text;
      content.appendChild(text);
    }
    if (opts.action && typeof opts.action.onClick === 'function') {
      var action = document.createElement('button');
      action.type = 'button';
      action.className = 'toast__action';
      action.textContent = opts.action.label || 'مشاهده';
      action.addEventListener('click', function () {
        opts.action.onClick();
        dismiss();
      });
      content.appendChild(action);
    }

    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'toast__close';
    close.setAttribute('aria-label', 'بستن اعلان');
    close.innerHTML = icon('x');
    close.addEventListener('click', dismiss);

    var progress = document.createElement('span');
    progress.className = 'toast__progress';
    progress.style.animationDuration = duration + 'ms';

    el.appendChild(iconBox);
    el.appendChild(content);
    el.appendChild(close);
    el.appendChild(progress);
    stack.appendChild(el);

    var timer = null;
    var dismissed = false;

    function dismiss() {
      if (dismissed) return;
      dismissed = true;
      clearTimeout(timer);
      el.classList.add('is-leaving');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 240);
    }

    if (duration > 0) timer = setTimeout(dismiss, duration);
    el.addEventListener('mouseenter', function () { clearTimeout(timer); if (progress) progress.style.animationPlayState = 'paused'; });
    el.addEventListener('mouseleave', function () {
      if (duration > 0 && !dismissed) {
        if (progress) progress.style.animationPlayState = 'running';
        timer = setTimeout(dismiss, 1800);
      }
    });

    return { dismiss: dismiss, element: el };
  }

  /* ---------- Theme ---------- */
  var themeMedia = window.matchMedia('(prefers-color-scheme: dark)');

  function getThemeChoice() {
    return storageGet('ario-theme') || 'light';
  }

  function effectiveTheme(choice) {
    if (choice === 'light' || choice === 'dark') return choice;
    return themeMedia.matches ? 'dark' : 'light';
  }

  function syncThemeUI(choice) {
    var isDark = document.documentElement.getAttribute('data-theme') === 'dark';
    $$('[data-theme-toggle]').forEach(function (btn) {
      btn.setAttribute('aria-label', isDark ? 'تغییر به تم روشن' : 'تغییر به تم تاریک');
      btn.title = isDark ? 'تم روشن' : 'تم تاریک';
    });
    $$('[data-theme-choice]').forEach(function (input) {
      input.checked = input.value === choice;
    });
  }

  function applyTheme(choice, emit) {
    var commit = function () {
      storageSet('ario-theme', choice);
      var theme = effectiveTheme(choice);
      document.documentElement.setAttribute('data-theme', theme);
      var meta = $('meta[name="theme-color"]');
      if (meta) meta.setAttribute('content', theme === 'dark' ? '#070c16' : '#f4f6fb');
      syncThemeUI(choice);
      if (emit !== false) {
        document.dispatchEvent(new CustomEvent('ario:themechange', { detail: { choice: choice, theme: theme } }));
      }
    };
    if (typeof document.startViewTransition === 'function' && !reduceQuery.matches) {
      document.startViewTransition(commit);
    } else {
      commit();
    }
  }

  /* ---------- Loading primitives ---------- */
  function skeleton(el, opts) {
    if (!el) return;
    var lines = (opts && opts.lines) || 3;
    el.setAttribute('aria-busy', 'true');
    var box = document.createElement('div');
    box.className = 'sk-text';
    for (var i = 0; i < lines; i += 1) box.appendChild(document.createElement('span'));
    el.textContent = '';
    el.appendChild(box);
  }

  function busy(btn, on, label) {
    if (!btn || btn.tagName === 'INPUT') return;
    if (on) {
      if (btn.getAttribute('aria-busy') === 'true') return;
      btn.setAttribute('data-ario-label', btn.innerHTML);
      btn.setAttribute('aria-busy', 'true');
      btn.setAttribute('aria-disabled', 'true');
      btn.style.minWidth = btn.offsetWidth + 'px';
      var spinner = document.createElement('span');
      spinner.className = 'spinner';
      spinner.setAttribute('aria-hidden', 'true');
      btn.insertBefore(spinner, btn.firstChild);
      if (label) {
        var text = document.createElement('span');
        text.className = 'btn__label';
        text.textContent = label;
        btn.appendChild(text);
      }
    } else if (btn.getAttribute('aria-busy') === 'true') {
      btn.removeAttribute('aria-busy');
      btn.removeAttribute('aria-disabled');
      btn.style.minWidth = '';
      if (btn.hasAttribute('data-ario-label')) {
        btn.innerHTML = btn.getAttribute('data-ario-label');
        btn.removeAttribute('data-ario-label');
      }
    }
  }

  /* ---------- Server-rendered toasts ---------- */
  function setupServerToasts() {
    $$('[data-server-toast]').forEach(function (el) {
      var close = el.querySelector('[data-toast-close]');
      var dismissed = false;
      var paused = false;
      var timer;
      var duration = 5200;
      var progress = document.createElement('span');
      progress.className = 'toast__progress';
      progress.style.animationDuration = duration + 'ms';
      el.appendChild(progress);

      function dismiss() {
        if (dismissed) return;
        dismissed = true;
        clearTimeout(timer);
        el.classList.add('is-leaving');
        setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 240);
      }
      function schedule(ms) {
        clearTimeout(timer);
        timer = setTimeout(dismiss, ms);
      }
      if (close) close.addEventListener('click', dismiss);
      el.addEventListener('mouseenter', function () {
        paused = true;
        clearTimeout(timer);
        progress.style.animationPlayState = 'paused';
      });
      el.addEventListener('mouseleave', function () {
        if (dismissed) return;
        paused = false;
        progress.style.animationPlayState = 'running';
        schedule(1800);
      });
      schedule(duration);
    });
  }

  /* ---------- Route progress ---------- */
  function setupRouteProgress() {
    if (reduceQuery.matches) return;
    function start() { document.body.classList.add('is-navigating'); }
    function stop() { document.body.classList.remove('is-navigating'); }
    window.addEventListener('pageshow', stop);
    document.addEventListener('click', function (event) {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      var link = event.target.closest('a[href]');
      if (!link || (link.target && link.target !== '_self')) return;
      if (link.hasAttribute('download') || link.hasAttribute('data-no-progress')) return;
      var href = link.getAttribute('href') || '';
      if (!href || href.charAt(0) === '#' || /^(mailto:|tel:|javascript:)/i.test(href)) return;
      if (link.origin && link.origin !== location.origin) return;
      if (link.pathname === location.pathname && link.search === location.search && link.hash) return;
      start();
    });
    document.addEventListener('submit', function (event) {
      if (event.defaultPrevented) return;
      var form = event.target;
      if (form.hasAttribute('data-ajax') || form.hasAttribute('data-no-progress') || form.target === '_blank') return;
      start();
    });
  }

  function setupTheme() {
    syncThemeUI(getThemeChoice());
    document.addEventListener('click', function (event) {
      var toggle = event.target.closest('[data-theme-toggle]');
      if (!toggle) return;
      var current = effectiveTheme(getThemeChoice());
      applyTheme(current === 'dark' ? 'light' : 'dark');
    });
    $$('[data-theme-choice]').forEach(function (input) {
      input.addEventListener('change', function () {
        if (input.checked) applyTheme(input.value);
      });
    });
    var onSchemeChange = function () {
      if (getThemeChoice() === 'system') applyTheme('system', false);
    };
    if (themeMedia.addEventListener) themeMedia.addEventListener('change', onSchemeChange);
    else if (themeMedia.addListener) themeMedia.addListener(onSchemeChange);
  }

  /* ---------- Focus trap ---------- */
  var focusableSelector = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

  function trapFocus(container) {
    function handleKey(event) {
      if (event.key !== 'Tab') return;
      var items = $$(focusableSelector, container).filter(function (el) {
        return el.offsetWidth > 0 || el.offsetHeight > 0 || el.getClientRects().length > 0;
      });
      if (!items.length) { event.preventDefault(); return; }
      var first = items[0];
      var last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    container.addEventListener('keydown', handleKey);
    return function () { container.removeEventListener('keydown', handleKey); };
  }

  /* ---------- Modals (native <dialog>) ---------- */
  var modalTriggers = new WeakMap();

  function openModal(id) {
    var dialog = typeof id === 'string' ? document.getElementById(id) : id;
    if (!dialog || typeof dialog.showModal !== 'function') return null;
    if (!dialog.open) {
      modalTriggers.set(dialog, document.activeElement);
      dialog.showModal();
    }
    document.body.classList.add('no-scroll');
    var autoFocus = dialog.querySelector('[data-autofocus]');
    if (autoFocus) setTimeout(function () { autoFocus.focus(); }, 60);
    return dialog;
  }

  function closeModal(dialog) {
    if (!dialog) return;
    if (dialog.open) dialog.close();
  }

  function returnFocusTo(dialog) {
    var trigger = modalTriggers.get(dialog);
    modalTriggers.delete(dialog);
    if (trigger && trigger.isConnected && typeof trigger.focus === 'function') trigger.focus();
  }

  function setupModals() {
    document.addEventListener('click', function (event) {
      var opener = event.target.closest('[data-modal-open]');
      if (opener) {
        event.preventDefault();
        openModal(opener.getAttribute('data-modal-open'));
        return;
      }
      var closer = event.target.closest('[data-modal-close]');
      if (closer) {
        event.preventDefault();
        var dialog = closer.closest('dialog');
        modalTriggers.set(dialog, modalTriggers.get(dialog) || document.activeElement);
        closeModal(dialog);
      }
    });
    $$('dialog.modal').forEach(function (dialog) {
      dialog.addEventListener('close', function () {
        if (!$('dialog.modal[open]')) document.body.classList.remove('no-scroll');
        returnFocusTo(dialog);
      });
      dialog.addEventListener('click', function (event) {
        if (event.target === dialog) {
          var rect = dialog.getBoundingClientRect();
          var inside = event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
          if (!inside) closeModal(dialog);
        }
      });
    });
  }

  /* ---------- Dropdowns ---------- */
  function setupDropdowns() {
    document.addEventListener('click', function (event) {
      var toggle = event.target.closest('[data-dropdown-toggle]');
      if (toggle) {
        event.preventDefault();
        var panel = document.getElementById(toggle.getAttribute('aria-controls'));
        if (!panel) return;
        var willOpen = panel.hidden;
        $$('.dropdown__panel').forEach(function (other) { other.hidden = true; });
        $$('[data-dropdown-toggle]').forEach(function (btn) { btn.setAttribute('aria-expanded', 'false'); });
        panel.hidden = !willOpen;
        toggle.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
        return;
      }
      if (!event.target.closest('.dropdown__panel') && !event.target.closest('[data-dropdown-toggle]')) {
        $$('.dropdown__panel').forEach(function (panel) { panel.hidden = true; });
        $$('[data-dropdown-toggle]').forEach(function (btn) { btn.setAttribute('aria-expanded', 'false'); });
      }
    });
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape') return;
      var openPanel = $('.dropdown__panel:not([hidden])');
      if (!openPanel) return;
      var toggle = $('[data-dropdown-toggle][aria-controls="' + openPanel.id + '"]');
      openPanel.hidden = true;
      if (toggle) {
        toggle.setAttribute('aria-expanded', 'false');
        toggle.focus();
      }
    });
  }

  /* ---------- Mobile nav & sidebar ---------- */
  function setupMobileNav() {
    var nav = $('.mobile-nav');
    var scrim = $('.nav-scrim');
    if (!nav || !scrim) return;
    var releaseFocus = null;

    function open() {
      nav.classList.add('is-open');
      nav.removeAttribute('aria-hidden');
      scrim.classList.add('is-open');
      document.body.classList.add('no-scroll');
      $$('[data-mobile-nav-toggle]').forEach(function (btn) { btn.setAttribute('aria-expanded', 'true'); });
      releaseFocus = trapFocus(nav);
      var first = nav.querySelector('a, button');
      if (first) setTimeout(function () { first.focus(); }, 80);
    }
    function close(returnFocus) {
      nav.classList.remove('is-open');
      nav.setAttribute('aria-hidden', 'true');
      scrim.classList.remove('is-open');
      document.body.classList.remove('no-scroll');
      $$('[data-mobile-nav-toggle]').forEach(function (btn) { btn.setAttribute('aria-expanded', 'false'); });
      if (releaseFocus) { releaseFocus(); releaseFocus = null; }
      if (returnFocus) {
        var trigger = $('[data-mobile-nav-toggle]');
        if (trigger) trigger.focus();
      }
    }
    if (!nav.hasAttribute('aria-hidden')) nav.setAttribute('aria-hidden', 'true');
    document.addEventListener('click', function (event) {
      if (event.target.closest('[data-mobile-nav-toggle]')) {
        event.preventDefault();
        if (nav.classList.contains('is-open')) close(true);
        else open();
      } else if (event.target.closest('[data-mobile-nav-close]')) {
        event.preventDefault();
        close(true);
      } else if (event.target.closest('[data-mobile-nav-link]')) {
        close(false);
      }
    });
    scrim.addEventListener('click', function () { close(true); });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) close(true);
    });
  }

  function setupSidebar() {
    var sidebar = $('.sidebar');
    var scrim = $('.sidebar-scrim');
    if (!sidebar || !scrim) return;
    var releaseFocus = null;
    var drawerMode = window.matchMedia('(max-width: 980px)');

    function setOpen(isOpen) {
      sidebar.classList.toggle('is-open', isOpen);
      scrim.classList.toggle('is-open', isOpen);
      document.body.classList.toggle('no-scroll', isOpen && drawerMode.matches);
      $$('[data-sidebar-toggle]').forEach(function (btn) { btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false'); });
      /* Off-canvas only below 980px; on desktop the sidebar is a real column. */
      var hiddenDrawer = drawerMode.matches && !isOpen;
      sidebar.toggleAttribute('inert', hiddenDrawer);
      if (hiddenDrawer) sidebar.setAttribute('aria-hidden', 'true');
      else sidebar.removeAttribute('aria-hidden');
    }
    function open() {
      setOpen(true);
      releaseFocus = trapFocus(sidebar);
      var first = sidebar.querySelector('a, button');
      if (first) setTimeout(function () { first.focus(); }, 60);
    }
    function close(returnFocus) {
      setOpen(false);
      if (releaseFocus) { releaseFocus(); releaseFocus = null; }
      if (returnFocus) {
        var trigger = $('[data-sidebar-toggle]');
        if (trigger) trigger.focus();
      }
    }
    setOpen(false);
    var onModeChange = function () { setOpen(sidebar.classList.contains('is-open')); };
    if (drawerMode.addEventListener) drawerMode.addEventListener('change', onModeChange);
    else if (drawerMode.addListener) drawerMode.addListener(onModeChange);
    $$('[data-sidebar-toggle]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        if (sidebar.classList.contains('is-open')) close(true); else open();
      });
    });
    document.addEventListener('click', function (event) {
      if (drawerMode.matches && event.target.closest('.sidebar a')) close(false);
    });
    scrim.addEventListener('click', function () { close(true); });
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && sidebar.classList.contains('is-open')) close(true);
    });
    window.addEventListener('resize', debounce(function () {
      if (window.innerWidth > 980) close(false);
    }, 150));
  }

  /* ---------- Header scroll ---------- */
  function setupHeaderScroll() {
    var header = $('.site-header');
    if (!header) return;
    var queued = false;
    function update() {
      header.classList.toggle('is-scrolled', window.scrollY > 10);
      queued = false;
    }
    update();
    window.addEventListener('scroll', function () {
      if (queued) return;
      queued = true;
      requestAnimationFrame(update);
    }, { passive: true });
  }

  /* ---------- Reveal on scroll ---------- */
  function setupReveal() {
    var items = $$('.reveal');
    if (!items.length) return;
    if (reduceQuery.matches || !('IntersectionObserver' in window)) {
      items.forEach(function (el) { el.classList.add('is-visible'); });
      return;
    }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var el = entry.target;
        var delay = el.getAttribute('data-delay');
        if (delay) el.style.setProperty('--delay', delay + 'ms');
        el.classList.add('is-visible');
        observer.unobserve(el);
      });
    }, { threshold: .12, rootMargin: '0px 0px -36px 0px' });
    items.forEach(function (el) { observer.observe(el); });

    /* Safety sweep: any element the viewport jumped past (anchor link,
       restored scroll position, instant scrollTo) would never intersect
       again and stay hidden forever — reveal it on the next scroll. */
    function sweep() {
      var vh = window.innerHeight;
      for (var i = 0; i < items.length; i++) {
        var el = items[i];
        if (el.classList.contains('is-visible')) continue;
        if (el.getBoundingClientRect().top < vh - 36) {
          var d = el.getAttribute('data-delay');
          if (d) el.style.setProperty('--delay', d + 'ms');
          el.classList.add('is-visible');
          observer.unobserve(el);
        }
      }
    }
    var sweepQueued = false;
    window.addEventListener('scroll', function () {
      if (sweepQueued) return;
      sweepQueued = true;
      requestAnimationFrame(function () { sweepQueued = false; sweep(); });
    }, { passive: true });
    sweep();
  }

  /* ---------- Animated counters ---------- */
  function setupCounters() {
    var counters = $$('[data-count]');
    if (!counters.length) return;
    function run(el) {
      var target = parseFloat(el.getAttribute('data-count'));
      var decimals = parseInt(el.getAttribute('data-decimals') || '0', 10);
      var prefix = el.getAttribute('data-prefix') || '';
      var suffix = el.getAttribute('data-suffix') || '';
      if (isNaN(target)) return;
      if (reduceQuery.matches) { el.textContent = prefix + formatNumber(target, decimals) + suffix; return; }
      var start = null;
      var duration = 1500;
      function step(ts) {
        if (!start) start = ts;
        var progress = Math.min((ts - start) / duration, 1);
        var eased = 1 - Math.pow(1 - progress, 3);
        el.textContent = prefix + formatNumber(target * eased, decimals) + suffix;
        if (progress < 1) requestAnimationFrame(step);
        else el.textContent = prefix + formatNumber(target, decimals) + suffix;
      }
      requestAnimationFrame(step);
    }
    if (!('IntersectionObserver' in window)) { counters.forEach(run); return; }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        run(entry.target);
        observer.unobserve(entry.target);
      });
    }, { threshold: .5 });
    counters.forEach(function (el) { observer.observe(el); });
  }

  /* ---------- Tabs ---------- */
  function setupTabs() {
    $$('[data-tabs]').forEach(function (group) {
      var buttons = $$('[data-tab]', group);
      var panels = $$('[data-tab-panel]', group);
      if (!buttons.length) return;
      var rtl = (document.documentElement.getAttribute('dir') || 'rtl') === 'rtl';
      function activate(value, focus) {
        buttons.forEach(function (btn) {
          var active = btn.getAttribute('data-tab') === value;
          btn.classList.toggle('is-active', active);
          btn.setAttribute('aria-selected', active ? 'true' : 'false');
          btn.setAttribute('tabindex', active ? '0' : '-1');
          if (active && focus) btn.focus();
        });
        panels.forEach(function (panel) {
          var shouldShow = panel.getAttribute('data-tab-panel') === value;
          panel.hidden = !shouldShow;
        });
        group.dispatchEvent(new CustomEvent('ario:tabchange', { bubbles: true, detail: { value: value } }));
      }
      buttons.forEach(function (btn, index) {
        var isActive = btn.classList.contains('is-active') || btn.getAttribute('aria-selected') === 'true' || index === 0;
        btn.setAttribute('role', 'tab');
        if (isActive) activate(btn.getAttribute('data-tab'), false);
        btn.addEventListener('click', function () { activate(btn.getAttribute('data-tab'), false); });
        btn.addEventListener('keydown', function (event) {
          var current = buttons.indexOf(btn);
          var next = null;
          if (event.key === 'Home') next = 0;
          else if (event.key === 'End') next = buttons.length - 1;
          else if (event.key === 'ArrowLeft') next = (current + (rtl ? 1 : -1) + buttons.length) % buttons.length;
          else if (event.key === 'ArrowRight') next = (current + (rtl ? -1 : 1) + buttons.length) % buttons.length;
          if (next == null) return;
          event.preventDefault();
          activate(buttons[next].getAttribute('data-tab'), true);
        });
      });
    });
  }

  /* ---------- Password visibility ---------- */
  function setupPasswordToggles() {
    $$('[data-pw-toggle]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var wrapper = btn.closest('.input-group');
        var input = wrapper ? wrapper.querySelector('input') : null;
        if (!input) return;
        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        btn.setAttribute('aria-label', show ? 'پنهان کردن رمز عبور' : 'نمایش رمز عبور');
        var use = btn.querySelector('use');
        if (use) use.setAttribute('href', staticUrl('img/icons.svg') + '#i-' + (show ? 'eye-off' : 'eye'));
      });
    });
  }

  /* ---------- Copy & demo actions ---------- */
  function copyText(value) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(value);
    }
    return new Promise(function (resolve, reject) {
      try {
        var textarea = document.createElement('textarea');
        textarea.value = value;
        textarea.setAttribute('readonly', '');
        textarea.style.position = 'fixed';
        textarea.style.opacity = '0';
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
        resolve();
      } catch (e) { reject(e); }
    });
  }

  function setupGlobalActions() {
    document.addEventListener('click', function (event) {
      var copyBtn = event.target.closest('[data-copy]');
      if (copyBtn) {
        event.preventDefault();
        var value = copyBtn.getAttribute('data-copy') || copyBtn.getAttribute('data-copy-target') && $(copyBtn.getAttribute('data-copy-target')).textContent.trim() || '';
        copyText(value).then(function () {
          toast({ type: 'success', title: 'کپی شد', text: 'متن موردنظر در حافظه ذخیره شد.' });
        }).catch(function () {
          toast({ type: 'error', title: 'کپی نشد', text: 'مرورگر اجازه‌ی دسترسی به حافظه را نداد.' });
        });
        return;
      }
      var printBtn = event.target.closest('[data-print]');
      if (printBtn) { event.preventDefault(); window.print(); return; }
      var demoBtn = event.target.closest('[data-toast]');
      if (demoBtn) {
        event.preventDefault();
        toast({
          type: demoBtn.getAttribute('data-toast-type') || 'info',
          title: demoBtn.getAttribute('data-toast'),
          text: demoBtn.getAttribute('data-toast-text') || ''
        });
      }
    });
  }

  /* ---------- Persian date & year ---------- */
  function setupDates() {
    $$('[data-today]').forEach(function (el) {
      try {
        el.textContent = new Intl.DateTimeFormat('fa-IR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date());
      } catch (e) {}
    });
    $$('[data-year]').forEach(function (el) { el.textContent = currentYear; });
  }

  /* ---------- Search shortcut ---------- */
  function isVisible(el) {
    if (typeof el.checkVisibility === 'function') return el.checkVisibility({ visibilityProperty: true });
    return el.offsetParent !== null;
  }

  function setupSearchShortcut() {
    document.addEventListener('keydown', function (event) {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
      var tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      var search = $('[data-search-focus]');
      /* The field is display:none on narrow screens; focusing it would do nothing visible. */
      if (!search || !isVisible(search)) return;
      event.preventDefault();
      search.focus();
    });
  }

  /* ---------- Server-side filter forms ---------- */
  function setupAutoSubmitFilters() {
    $$('[data-auto-submit]').forEach(function (control) {
      control.addEventListener('change', function () {
        if (control.form) control.form.submit();
      });
    });
  }

  /* ---------- Destructive form guard ---------- */
  function setupConfirmForms() {
    document.addEventListener('submit', function (event) {
      var message = event.target.getAttribute && event.target.getAttribute('data-confirm');
      if (message && !window.confirm(message)) event.preventDefault();
    });
  }

  /* ---------- Image fade-in ---------- */
  function setupImageFade() {
    $$('img.hero__photo, .avatar img').forEach(function (img) {
      if (img.complete) {
        img.classList.add('is-loaded');
        return;
      }
      var mark = function () { img.classList.add('is-loaded'); };
      img.addEventListener('load', mark, { once: true });
      img.addEventListener('error', mark, { once: true });
    });
  }

  /* ---------- Hover prefetch ---------- */
  function setupPrefetch() {
    if (reduceQuery.matches) return;
    if (navigator.connection && navigator.connection.saveData) return;
    var seen = Object.create(null);
    document.addEventListener('pointerover', function (event) {
      if (event.pointerType && event.pointerType !== 'mouse') return;
      var target = event.target;
      if (!target || !target.closest) return;
      var link = target.closest('a[href]');
      if (!link || link.origin !== location.origin) return;
      if (link.target && link.target !== '_self') return;
      if (link.hasAttribute('download') || link.hasAttribute('data-no-progress')) return;
      if (link.pathname === location.pathname && link.search === location.search) return;
      var href = link.href;
      if (!href || seen[href]) return;
      seen[href] = 1;
      var rel = document.createElement('link');
      rel.rel = 'prefetch';
      rel.href = href;
      document.head.appendChild(rel);
    }, { passive: true });
  }

  /* ---------- Boot ---------- */
  function boot() {
    setupTheme();
    setupModals();
    setupDropdowns();
    setupMobileNav();
    setupSidebar();
    setupHeaderScroll();
    setupReveal();
    setupCounters();
    setupTabs();
    setupPasswordToggles();
    setupGlobalActions();
    setupDates();
    setupSearchShortcut();
    setupAutoSubmitFilters();
    setupConfirmForms();
    setupServerToasts();
    setupRouteProgress();
    setupImageFade();
    setupPrefetch();
  }

  window.Ario = {
    $: $,
    $$: $$,
    icon: icon,
    toast: toast,
    formatNumber: formatNumber,
    escapeHTML: escapeHTML,
    debounce: debounce,
    prefersReducedMotion: function () { return reduceQuery.matches; },
    storageGet: storageGet,
    storageSet: storageSet,
    storageRemove: storageRemove,
    applyTheme: applyTheme,
    openModal: openModal,
    closeModal: closeModal,
    copyText: copyText,
    trapFocus: trapFocus,
    skeleton: skeleton,
    busy: busy
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
