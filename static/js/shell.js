/* =====================================================================
   Ario Exam — app shell
   collapsible sidebar rail + command palette (Ctrl K)
   ===================================================================== */
(function () {
  'use strict';

  var $ = function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var storageGet = function (key) { try { return localStorage.getItem(key); } catch (e) { return null; } };
  var storageSet = function (key, value) { try { localStorage.setItem(key, value); } catch (e) {} };

  /* ---------------------------------------------------------------- rail */
  function setupRail() {
    var sidebar = $('.sidebar');
    if (!sidebar) return;

    $$('.side-link', sidebar).forEach(function (link) {
      var text = link.querySelector('.side-link__text');
      var label = (text ? text.textContent : link.textContent || '').replace(/\s+/g, ' ').trim();
      if (!label) return;
      link.setAttribute('data-label', label);
      if (!link.hasAttribute('aria-label')) link.setAttribute('aria-label', label);
    });

    $$('.side-nav__label', sidebar).forEach(function (label, index) {
      if (!label.id) label.id = 'rail-group-' + index;
    });

    var toggle = $('[data-rail-toggle]');
    var shell = $('.app-shell');
    if (!toggle || !shell) return;

    var saved = storageGet('ario-rail');
    if (saved === '1') {
      document.documentElement.setAttribute('data-rail', '1');
      toggle.setAttribute('aria-pressed', 'true');
      toggle.setAttribute('aria-label', 'باز کردن نوار کناری');
    }

    toggle.addEventListener('click', function () {
      var rail = document.documentElement.getAttribute('data-rail') === '1';
      var next = rail ? '0' : '1';
      document.documentElement.setAttribute('data-rail', next);
      storageSet('ario-rail', next);
      var collapsed = next === '1';
      toggle.setAttribute('aria-pressed', collapsed ? 'true' : 'false');
      toggle.setAttribute('aria-label', collapsed ? 'باز کردن نوار کناری' : 'جمع کردن نوار کناری');
      shell.classList.toggle('is-rail', collapsed);
    });

    if (document.documentElement.getAttribute('data-rail') === '1') shell.classList.add('is-rail');
  }

  /* ----------------------------------------------------- command palette */
  function setupPalette() {
    var dialog = $('#commandPalette');
    if (!dialog) return;
    var input = $('[data-cmdk-input]', dialog);
    var list = $('[data-cmdk-list]', dialog);
    var empty = $('[data-cmdk-empty]', dialog);
    if (!input || !list) return;

    var commands = [];
    var seen = Object.create(null);

    function add(command) {
      var key = (command.href || command.action || command.label).toLowerCase();
      if (seen[key]) return;
      seen[key] = true;
      commands.push(command);
    }

    function iconHref(link) {
      var use = link && link.querySelector('.icon use');
      return (use && (use.getAttribute('href') || use.getAttribute('xlink:href'))) || '';
    }

    $$('.sidebar .side-link').forEach(function (link) {
      add({
        label: link.getAttribute('data-label') || (link.textContent || '').replace(/\s+/g, ' ').trim(),
        href: link.getAttribute('href'),
        icon: iconHref(link),
        group: 'صفحات پنل'
      });
    });

    function data(name) { return dialog.getAttribute('data-url-' + name) || ''; }
    add({ label: 'جست‌وجوی آزمون‌ها', href: data('exams'), icon: '#i-search', group: 'دسترسی سریع' });
    add({ label: 'ساخت آزمون جدید', href: data('builder'), icon: '#i-plus', group: 'دسترسی سریع' });
    add({ label: 'نتایج و کارنامه‌ها', href: data('results'), icon: '#i-bar-chart', group: 'دسترسی سریع' });
    add({ label: 'اعلان‌ها', href: data('notifications'), icon: '#i-bell', group: 'دسترسی سریع' });
    add({ label: 'تنظیمات حساب کاربری', href: data('settings'), icon: '#i-settings', group: 'دسترسی سریع' });
    add({ label: 'بازگشت به صفحه اصلی', href: data('home'), icon: '#i-home', group: 'دسترسی سریع' });
    add({ label: 'تغییر تم روشن و تاریک', action: 'theme', icon: '#i-sun', group: 'دسترسی سریع' });

    commands = commands.filter(function (command) {
      return command.label && (command.href || command.action);
    });

    var active = 0;
    var visible = [];

    function buildItem(command, index) {
      var el = document.createElement(command.href ? 'a' : 'button');
      el.className = 'cmdk__item';
      el.id = 'cmdk-option-' + index;
      el.setAttribute('role', 'option');
      el.setAttribute('aria-selected', 'false');
      if (command.href) el.href = command.href;
      else {
        el.type = 'button';
        el.setAttribute('data-cmdk-action', command.action);
      }
      if (command.icon) {
        var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('class', 'icon');
        svg.setAttribute('aria-hidden', 'true');
        var use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
        use.setAttribute('href', command.icon);
        svg.appendChild(use);
        el.appendChild(svg);
      }
      var label = document.createElement('span');
      label.className = 'cmdk__item-label';
      label.textContent = command.label;
      el.appendChild(label);
      var arrow = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      arrow.setAttribute('class', 'icon cmdk__item-arrow');
      arrow.setAttribute('aria-hidden', 'true');
      var arrowUse = document.createElementNS('http://www.w3.org/2000/svg', 'use');
      arrowUse.setAttribute('href', '#i-arrow-left');
      arrow.appendChild(arrowUse);
      el.appendChild(arrow);
      return el;
    }

    function setActive(index) {
      if (!visible.length) {
        active = -1;
        input.removeAttribute('aria-activedescendant');
        return;
      }
      active = (index + visible.length) % visible.length;
      visible.forEach(function (el, i) {
        el.classList.toggle('is-active', i === active);
        el.setAttribute('aria-selected', i === active ? 'true' : 'false');
      });
      var current = visible[active];
      if (current) {
        input.setAttribute('aria-activedescendant', current.id);
        current.scrollIntoView({ block: 'nearest' });
      }
    }

    function render() {
      var query = input.value.trim().toLowerCase();
      var filtered = commands.filter(function (command) {
        return !query || command.label.toLowerCase().indexOf(query) !== -1;
      });
      list.textContent = '';
      visible = [];
      var lastGroup = '';
      filtered.forEach(function (command, index) {
        if (command.group && command.group !== lastGroup) {
          var header = document.createElement('div');
          header.className = 'cmdk__group';
          header.setAttribute('role', 'presentation');
          header.textContent = command.group;
          list.appendChild(header);
          lastGroup = command.group;
        }
        var el = buildItem(command, index);
        list.appendChild(el);
        visible.push(el);
      });
      if (empty) empty.hidden = visible.length !== 0;
      setActive(0);
    }

    function open() {
      input.value = '';
      render();
      if (typeof dialog.showModal === 'function') {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.setAttribute('open', '');
      }
      document.documentElement.classList.add('cmdk-open');
      window.setTimeout(function () { input.focus(); input.select(); }, 20);
    }

    function close() {
      document.documentElement.classList.remove('cmdk-open');
      if (typeof dialog.close === 'function' && dialog.open) dialog.close();
      else dialog.removeAttribute('open');
    }

    function run(commandEl) {
      if (!commandEl) return;
      var action = commandEl.getAttribute('data-cmdk-action');
      if (action === 'theme') {
        var toggle = $('[data-theme-toggle]');
        close();
        if (toggle) toggle.click();
        return;
      }
      if (commandEl.href) {
        close();
        window.location.assign(commandEl.href);
      }
    }

    $$('[data-command-open]').forEach(function (button) {
      button.addEventListener('click', function () {
        if (button.hasAttribute('data-cmdk-action')) return;
        open();
      });
    });
    var closeButton = $('[data-cmdk-close]', dialog);
    if (closeButton) closeButton.addEventListener('click', close);
    input.addEventListener('input', render);

    input.addEventListener('keydown', function (event) {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        setActive(active + 1);
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        setActive(active - 1);
      } else if (event.key === 'Enter') {
        event.preventDefault();
        if (visible[active]) run(visible[active]);
      } else if (event.key === 'Escape') {
        event.preventDefault();
        close();
      }
    });

    list.addEventListener('mousemove', function (event) {
      var item = event.target.closest('.cmdk__item');
      if (!item) return;
      var index = visible.indexOf(item);
      if (index !== -1 && index !== active) setActive(index);
    });

    list.addEventListener('click', function (event) {
      var item = event.target.closest('.cmdk__item');
      if (!item) return;
      if (!item.href) {
        event.preventDefault();
        run(item);
      }
    });

    dialog.addEventListener('cancel', function (event) {
      event.preventDefault();
      close();
    });
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) close();
    });

    document.addEventListener('keydown', function (event) {
      var isK = event.key === 'k' || event.key === 'K';
      if (isK && (event.ctrlKey || event.metaKey)) {
        event.preventDefault();
        if (dialog.open) close();
        else open();
        return;
      }
      if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey) {
        var tag = ((document.activeElement && document.activeElement.tagName) || '').toLowerCase();
        if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
        if (!dialog.open && !document.querySelector('[data-search-focus]')) {
          event.preventDefault();
          open();
        }
      }
    });
  }

  function boot() {
    setupRail();
    setupPalette();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
