/* Ario Exam — exam runner */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  var CONFIG = (function () {
    var el = $('[data-runner-config]');
    return {
      autosaveUrl: el ? el.getAttribute('data-autosave-url') : '',
      submitUrl: el ? el.getAttribute('data-submit-url') : '',
      resultUrl: el ? el.getAttribute('data-result-url') : 'result.html',
      deadline: el ? el.getAttribute('data-deadline') : '',
      attemptId: el ? el.getAttribute('data-attempt-id') : '',
      integrityUrl: el ? el.getAttribute('data-integrity-url') : ''
    };
  })();

  var INITIAL = (function () {
    var el = document.getElementById('attempt-state');
    if (!el) return {};
    try { return JSON.parse(el.textContent || '{}') || {}; } catch (error) { return {}; }
  })();

  var ICON_URL = (Ario.static ? Ario.static('img/icons.svg') : '/static/img/icons.svg');
  var STORAGE_KEY = 'ario-exam-run-v1:' + (CONFIG.attemptId || 'local');

  var cards = $$('[data-question]');
  var total = cards.length;
  if (!total) return;

  var answers = {};
  var flags = {};
  var uploads = {};
  var initialOrders = {};
  var current = 0;
  var deadline = 0;
  var locked = false;
  var finished = false;
  var saveTimer = null;
  var timerId = null;
  var warnedFive = false;
  var warnedOne = false;
  var saveErrorShown = false;
  var releasePaletteFocus = null;
  var dragRow = null;
  var overRow = null;

  var aside = $('#runnerAside');
  var scrim = $('.runner-scrim');
  var paletteToggle = $('[data-palette-toggle]');
  var offlineBanner = $('[data-offline-banner]');
  var drawerQuery = window.matchMedia('(max-width: 900px)');

  function toPersian(value) {
    return String(value).replace(/\d/g, function (digit) { return '۰۱۲۳۴۵۶۷۸۹'[digit]; });
  }

  function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
  }

  function qidOf(card) { return card.getAttribute('data-qid'); }
  function typeOf(card) { return card.getAttribute('data-qtype'); }
  function hasAnswer(qid) { return Object.prototype.hasOwnProperty.call(answers, qid); }

  function announce(message) {
    var status = $('[data-runner-status]');
    if (status) status.textContent = message;
  }

  /* ---------- Answer model ---------- */
  function answerOf(card) {
    var type = typeOf(card);
    if (type === 'single' || type === 'truefalse') {
      var checked = card.querySelector('input[type="radio"]:checked');
      return checked ? checked.value : null;
    }
    if (type === 'multi') {
      var selected = $$('input[type="checkbox"]:checked', card).map(function (input) { return input.value; });
      return selected.length ? selected : null;
    }
    if (type === 'fill') {
      var blanks = $$('[data-fill]', card).map(function (input) { return input.value.trim(); });
      return blanks.some(Boolean) ? blanks : null;
    }
    if (type === 'matching') {
      var values = $$('[data-match]', card).map(function (select) { return select.value; });
      return values.some(Boolean) ? values : null;
    }
    if (type === 'numeric' || type === 'short' || type === 'essay') {
      var field = card.querySelector('[data-numeric], [data-text]');
      var value = field ? field.value.trim() : '';
      return value || null;
    }
    if (type === 'ordering') {
      if (card.getAttribute('data-touched') !== 'true') return null;
      return $$('[data-order-item]', card).map(function (item) { return item.getAttribute('data-id'); });
    }
    if (type === 'upload' || type === 'file') return null;
    return null;
  }

  function syncMatchState(card) {
    $$('[data-match]', card).forEach(function (select) {
      select.setAttribute('data-empty', select.value ? 'false' : 'true');
    });
  }

  function refreshOrderNumbers(card) {
    var rows = $$('[data-order-item]', card);
    rows.forEach(function (item, index) {
      var num = item.querySelector('[data-order-num]');
      if (num) num.textContent = fa.format(index + 1);
      var up = item.querySelector('[data-order-up]');
      var down = item.querySelector('[data-order-down]');
      if (up) up.disabled = index === 0;
      if (down) down.disabled = index === rows.length - 1;
    });
  }

  function renderOrder(card, ids) {
    var list = card.querySelector('[data-order-list]');
    if (!list || !Array.isArray(ids)) return;
    ids.forEach(function (id) {
      var item = null;
      $$('[data-order-item]', list).some(function (row) {
        if (row.getAttribute('data-id') === id) { item = row; return true; }
        return false;
      });
      if (item) list.appendChild(item);
    });
    refreshOrderNumbers(card);
  }

  function applyAnswer(card, value) {
    var type = typeOf(card);
    if (value === null || value === undefined) return;

    if (type === 'single' || type === 'truefalse') {
      var chosen = String(value);
      $$('input[type="radio"]', card).forEach(function (input) {
        input.checked = input.value === chosen;
      });
      return;
    }
    if (type === 'multi') {
      var list = Array.isArray(value) ? value.map(String) : [String(value)];
      $$('input[type="checkbox"]', card).forEach(function (input) {
        input.checked = list.indexOf(input.value) !== -1;
      });
      return;
    }
    if (type === 'fill') {
      var blanks = Array.isArray(value) ? value : [value];
      $$('[data-fill]', card).forEach(function (input, index) {
        input.value = blanks[index] == null ? '' : String(blanks[index]);
      });
      return;
    }
    if (type === 'matching') {
      var values = Array.isArray(value) ? value : [value];
      $$('[data-match]', card).forEach(function (select, index) {
        select.value = values[index] == null ? '' : String(values[index]);
      });
      syncMatchState(card);
      return;
    }
    if (type === 'numeric' || type === 'short' || type === 'essay') {
      var field = card.querySelector('[data-numeric], [data-text]');
      if (field) field.value = String(value);
      return;
    }
    if (type === 'ordering') {
      if (Array.isArray(value)) renderOrder(card, value.map(String));
      card.setAttribute('data-touched', 'true');
    }
  }

  function recordAnswer(card, options) {
    var qid = qidOf(card);
    var value = answerOf(card);
    if (value === null) delete answers[qid];
    else answers[qid] = value;
    updateProgress();
    if (!options || !options.silent) scheduleSave();
  }

  function resetCard(card) {
    var type = typeOf(card);
    if (type === 'ordering') {
      renderOrder(card, initialOrders[qidOf(card)] || []);
      card.removeAttribute('data-touched');
      return;
    }
    $$('input[type="radio"], input[type="checkbox"]', card).forEach(function (input) { input.checked = false; });
    $$('[data-fill], [data-numeric], [data-text]', card).forEach(function (input) { input.value = ''; });
    $$('[data-match]', card).forEach(function (select) { select.value = ''; });
    syncMatchState(card);
    var fileInput = card.querySelector('[data-file]');
    if (fileInput) fileInput.value = '';
  }

  function countAnswered() {
    var count = Object.keys(answers).length;
    Object.keys(uploads).forEach(function (qid) {
      if (!Object.prototype.hasOwnProperty.call(answers, qid)) count += 1;
    });
    return count;
  }

  function formatSize(bytes) {
    if (!bytes) return '';
    if (bytes < 1024) return fa.format(bytes) + ' بایت';
    if (bytes < 1024 * 1024) return fa.format(Math.round(bytes / 1024)) + ' کیلوبایت';
    return fa.format(Math.round((bytes / (1024 * 1024)) * 10) / 10) + ' مگابایت';
  }

  function showUpload(card, name, size) {
    var box = card.querySelector('[data-upload-files]');
    var nameEl = card.querySelector('[data-upload-name]');
    var noteEl = card.querySelector('[data-upload-note]');
    if (nameEl) nameEl.textContent = name || '';
    if (noteEl) noteEl.textContent = size ? formatSize(size) : 'فایل ثبت‌شده';
    if (box) box.hidden = !name;
  }

  function handleUpload(card, input) {
    if (locked || finished) return;
    var file = input.files && input.files[0];
    if (!file) return;
    var qid = qidOf(card);

    if (!CONFIG.autosaveUrl || !window.Ario || !Ario.api) {
      uploads[qid] = true;
      showUpload(card, file.name, file.size);
      updateProgress();
      queuePersist();
      setSaveState('saved');
      return;
    }

    var data = new FormData();
    data.append('question_id', qid);
    data.append('file', file);
    setSaveState('saving');

    Ario.api(CONFIG.autosaveUrl, { method: 'POST', body: data }).then(function (result) {
      uploads[qid] = true;
      showUpload(card, (result && result.name) || file.name, file.size);
      updateProgress();
      setSaveState('saved');
      if (Ario.toast) {
        Ario.toast({ type: 'success', title: 'فایل بارگذاری شد', text: (result && result.name) || file.name });
      }
    }).catch(function (error) {
      setSaveState('error');
      input.value = '';
      if (Ario.toast) {
        Ario.toast({
          type: 'error',
          title: 'بارگذاری ناموفق بود',
          text: (error && error.message) || 'دوباره تلاش کن.'
        });
      }
    });
  }

  /* ---------- Progress & palette ---------- */
  function updateProgress() {
    var count = countAnswered();
    var percent = Math.round((count / total) * 100);
    var flagged = Object.keys(flags).length;

    $$('[data-answered-count]').forEach(function (el) { el.textContent = fa.format(count); });
    $$('[data-progress-percent]').forEach(function (el) { el.textContent = fa.format(percent) + '٪'; });

    var bar = $('[data-progress-bar]');
    if (bar) bar.style.width = percent + '%';
    var track = $('[data-progress-track]');
    if (track) track.setAttribute('aria-valuenow', String(count));

    var ring = $('[data-palette-progress]');
    if (ring) ring.style.setProperty('--p', String(percent));
    $$('[data-palette-percent]').forEach(function (el) { el.textContent = fa.format(percent) + '٪'; });
    $$('[data-palette-answered]').forEach(function (el) { el.textContent = fa.format(count); });
    $$('[data-palette-flagged]').forEach(function (el) { el.textContent = fa.format(flagged); });

    updatePalette();
  }

  function buildPalette() {
    var palette = $('[data-palette]');
    if (!palette) return;
    palette.textContent = '';
    cards.forEach(function (card, index) {
      var button = document.createElement('button');
      button.type = 'button';
      button.className = 'palette-btn';
      button.textContent = fa.format(index + 1);
      button.setAttribute('data-goto', String(index));
      button.addEventListener('click', function () {
        closePalette(false);
        goTo(index);
      });
      palette.appendChild(button);
    });
  }

  function updatePalette() {
    $$('.palette-btn').forEach(function (button, index) {
      var card = cards[index];
      if (!card) return;
      var qid = qidOf(card);
      var answered = hasAnswer(qid);
      var flagged = !!flags[qid];
      button.classList.toggle('is-answered', answered);
      button.classList.toggle('is-flagged', flagged);
      button.classList.toggle('is-current', index === current);
      if (index === current) button.setAttribute('aria-current', 'true');
      else button.removeAttribute('aria-current');

      var label = 'سؤال ' + fa.format(index + 1) + '، ' + (answered ? 'پاسخ‌داده‌شده' : 'بی‌پاسخ');
      if (flagged) label += '، علامت‌دار';
      button.setAttribute('aria-label', label);
      button.title = label;
    });

    var answeredCount = countAnswered();
    $$('[data-palette-answered]').forEach(function (el) { el.textContent = fa.format(answeredCount); });
    $$('[data-palette-flagged]').forEach(function (el) { el.textContent = fa.format(Object.keys(flags).length); });
  }

  function updateNav() {
    var atStart = current === 0;
    var atEnd = current === total - 1;
    $$('[data-prev]').forEach(function (button) { button.disabled = atStart; });
    $$('[data-next-label]').forEach(function (label) { label.textContent = atEnd ? 'پایان آزمون' : 'بعدی'; });
    $$('[data-next]').forEach(function (button) {
      button.setAttribute('aria-label', atEnd ? 'پایان آزمون و ارسال' : 'سؤال بعدی');
    });
    $$('[data-mobile-counter]').forEach(function (el) {
      el.textContent = fa.format(current + 1) + ' / ' + fa.format(total);
    });
  }

  function goTo(index, options) {
    var opts = options || {};
    current = clamp(index, 0, total - 1);
    cards.forEach(function (card, cardIndex) {
      card.hidden = cardIndex !== current;
    });

    var main = $('[data-runner-main]');
    if (main) main.scrollTop = 0;

    updateNav();
    updatePalette();

    if (opts.focus !== false) {
      var label = cards[current].querySelector('.qcard__label');
      if (label) {
        label.setAttribute('tabindex', '-1');
        label.focus({ preventScroll: true });
      }
    }

    if (opts.announce !== false) {
      var answered = hasAnswer(qidOf(cards[current]));
      announce('سؤال ' + fa.format(current + 1) + ' از ' + fa.format(total) + '، ' + (answered ? 'پاسخ‌داده‌شده' : 'بی‌پاسخ'));
    }

    if (opts.persist !== false && !finished) queuePersist();
  }

  /* ---------- Flags & ordering ---------- */
  function setFlagUI(card) {
    var qid = qidOf(card);
    var button = card.querySelector('[data-flag]');
    if (!button) return;
    var active = !!flags[qid];
    var number = fa.format(cards.indexOf(card) + 1);
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', active ? 'true' : 'false');
    button.setAttribute('aria-label', (active ? 'حذف علامت سؤال ' : 'علامت‌زدن سؤال ') + number);
  }

  function toggleFlag(card) {
    if (locked) return;
    var qid = qidOf(card);
    if (flags[qid]) delete flags[qid];
    else flags[qid] = true;
    setFlagUI(card);
    updateProgress();
    scheduleSave();
    announce('سؤال ' + fa.format(cards.indexOf(card) + 1) + (flags[qid] ? ' علامت‌دار شد.' : ' از حالت علامت‌دار خارج شد.'));
  }

  function moveOrder(card, row, direction) {
    if (!row) return;
    if (direction < 0) {
      var previous = row.previousElementSibling;
      if (!previous) return;
      row.parentNode.insertBefore(row, previous);
    } else {
      var next = row.nextElementSibling;
      if (!next) return;
      row.parentNode.insertBefore(next, row);
    }
    refreshOrderNumbers(card);
    card.setAttribute('data-touched', 'true');
    recordAnswer(card);
  }

  function setupOrderDrag(card) {
    var list = card.querySelector('[data-order-list]');
    if (!list) return;

    list.addEventListener('dragstart', function (event) {
      var row = event.target.closest('[data-order-item]');
      if (!row || locked) {
        event.preventDefault();
        return;
      }
      dragRow = row;
      row.classList.add('is-dragging');
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = 'move';
        try { event.dataTransfer.setData('text/plain', row.getAttribute('data-id')); } catch (error) {}
      }
    });

    list.addEventListener('dragover', function (event) {
      if (!dragRow) return;
      event.preventDefault();
      var target = event.target.closest('[data-order-item]');
      if (!target || target === dragRow) return;
      // Read geometry before touching the DOM: rows really do move under the
      // cursor here, so the box cannot be cached from dragstart.
      var rect = target.getBoundingClientRect();
      var insertAfter = event.clientY > rect.top + rect.height / 2;
      if (overRow !== target) {
        if (overRow) overRow.classList.remove('is-over');
        target.classList.add('is-over');
        overRow = target;
      }
      list.insertBefore(dragRow, insertAfter ? target.nextSibling : target);
    });

    list.addEventListener('dragleave', function (event) {
      var target = event.target.closest('[data-order-item]');
      if (target && target !== overRow) target.classList.remove('is-over');
    });

    list.addEventListener('drop', function (event) {
      if (dragRow) event.preventDefault();
    });

    list.addEventListener('dragend', function () {
      if (!dragRow) return;
      dragRow.classList.remove('is-dragging');
      $$('.is-over', list).forEach(function (el) { el.classList.remove('is-over'); });
      overRow = null;
      dragRow = null;
      refreshOrderNumbers(card);
      card.setAttribute('data-touched', 'true');
      recordAnswer(card);
    });
  }

  function setupOrders() {
    cards.forEach(function (card) {
      if (typeOf(card) !== 'ordering') return;
      // The server already rendered this attempt's stored order (attempt.option_orders);
      // reshuffling here would show one order and grade another attempt's layout.
      var ids = $$('[data-order-item]', card).map(function (row) {
        return row.getAttribute('data-id');
      });
      initialOrders[qidOf(card)] = ids.slice();
      refreshOrderNumbers(card);
      setupOrderDrag(card);
    });
  }

  /* ---------- Autosave & state ---------- */
  function setSaveState(state) {
    var wrap = $('[data-save-state]');
    if (!wrap) return;
    var label = $('[data-save-label]');
    var icon = $('[data-save-icon]');
    var config = {
      idle: { text: 'ذخیره‌ی خودکار', icon: 'i-refresh', className: '' },
      saving: { text: 'در حال ذخیره…', icon: 'i-refresh', className: 'is-saving' },
      saved: { text: 'ذخیره شد', icon: 'i-check-circle', className: 'is-saved' },
      error: { text: 'ذخیره نشد', icon: 'i-alert-circle', className: '' }
    }[state] || { text: 'ذخیره‌ی خودکار', icon: 'i-refresh', className: '' };

    wrap.classList.toggle('is-saving', config.className === 'is-saving');
    wrap.classList.toggle('is-saved', config.className === 'is-saved');
    if (label) label.textContent = config.text;
    if (icon) icon.setAttribute('href', ICON_URL + '#' + config.icon);
  }

  function persistState(silent) {
    if (finished) return false;
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
        version: 2,
        index: current,
        answers: answers,
        flags: flags,
        uploads: Object.keys(uploads),
        savedAt: Date.now()
      }));
      if (!silent) setSaveState('saved');
      return true;
    } catch (error) {
      if (!saveErrorShown) {
        saveErrorShown = true;
        if (Ario.toast) {
          Ario.toast({
            type: 'warning',
            title: 'ذخیره‌ی محلی فعال نیست',
            text: 'مرورگر اجازه‌ی ذخیره‌سازی محلی را نمی‌دهد؛ پاسخ‌ها همچنان روی سرور ذخیره می‌شوند.'
          });
        }
      }
      return false;
    }
  }

  var persistTimer = null;

  /* A keystroke used to rewrite the whole snapshot synchronously; batching the
     writes keeps typing off the storage thread. */
  function queuePersist() {
    if (persistTimer) window.clearTimeout(persistTimer);
    persistTimer = window.setTimeout(function () {
      persistTimer = null;
      persistState(true);
    }, 600);
  }

  function flushPersist() {
    if (persistTimer) {
      window.clearTimeout(persistTimer);
      persistTimer = null;
    }
    persistState(true);
  }

  function serverAnswers() {
    var out = {};
    cards.forEach(function (card) {
      var qid = qidOf(card);
      var type = typeOf(card);
      if (type === 'upload' || type === 'file') return;
      out[qid] = Object.prototype.hasOwnProperty.call(answers, qid) ? answers[qid] : null;
    });
    return out;
  }

  function serverFlags() {
    var out = {};
    cards.forEach(function (card) {
      var qid = qidOf(card);
      out[qid] = !!flags[qid];
    });
    return out;
  }

  /* Autosave v2: the server already holds INITIAL; only answers and flags
     that differ from the last acknowledged snapshot are sent. */
  var ackedAnswers = null;
  var ackedFlags = null;

  function baselineAnswers() {
    var out = {};
    var init = (INITIAL.answers && typeof INITIAL.answers === 'object') ? INITIAL.answers : {};
    cards.forEach(function (card) {
      var qid = qidOf(card);
      var type = typeOf(card);
      if (type === 'upload' || type === 'file') return;
      out[qid] = Object.prototype.hasOwnProperty.call(init, qid) ? init[qid] : null;
    });
    return out;
  }

  function baselineFlags() {
    var out = {};
    var init = (INITIAL.flags && typeof INITIAL.flags === 'object') ? INITIAL.flags : {};
    cards.forEach(function (card) {
      var qid = qidOf(card);
      out[qid] = !!init[qid];
    });
    return out;
  }

  function dirtyPayload() {
    var currentAnswers = serverAnswers();
    var currentFlags = serverFlags();
    if (!ackedAnswers || !ackedFlags) {
      return { answers: currentAnswers, flags: currentFlags, hasChanges: true };
    }
    var answersOut = {};
    var flagsOut = {};
    var hasChanges = false;
    Object.keys(currentAnswers).forEach(function (qid) {
      if (JSON.stringify(currentAnswers[qid]) !== JSON.stringify(ackedAnswers[qid])) {
        answersOut[qid] = currentAnswers[qid];
        hasChanges = true;
      }
    });
    Object.keys(currentFlags).forEach(function (qid) {
      if (!!currentFlags[qid] !== !!ackedFlags[qid]) {
        flagsOut[qid] = !!currentFlags[qid];
        hasChanges = true;
      }
    });
    return { answers: answersOut, flags: flagsOut, hasChanges: hasChanges };
  }

  function acknowledge(payload) {
    if (!ackedAnswers || !ackedFlags) return;
    Object.keys(payload.answers).forEach(function (qid) {
      ackedAnswers[qid] = payload.answers[qid];
    });
    Object.keys(payload.flags).forEach(function (qid) {
      ackedFlags[qid] = !!payload.flags[qid];
    });
  }

  var savePromise = null;

  function syncServer() {
    if (finished || locked) return Promise.resolve();
    persistState(true);
    if (!CONFIG.autosaveUrl || !window.Ario || !Ario.api) {
      setSaveState('saved');
      return Promise.resolve();
    }
    if (savePromise) return savePromise;

    function sendLatest() {
      var payload = dirtyPayload();
      if (!payload.hasChanges) return Promise.resolve();
      var sent = { answers: payload.answers, flags: payload.flags };
      return Ario.api(CONFIG.autosaveUrl, {
        method: 'POST',
        body: { answers: sent.answers, flags: sent.flags, client_seq: Date.now() }
      }).then(function () {
        acknowledge(sent);
        if (dirtyPayload().hasChanges) return sendLatest();
      });
    }

    savePromise = sendLatest()
      .then(function () {
        setSaveState('saved');
      })
      .catch(function (error) {
        setSaveState('error');
        if (error && error.status === 400 && /زمان/.test(error.message || '')) {
          onTimeUp();
          return;
        }
        if (!saveErrorShown) {
          saveErrorShown = true;
          if (Ario.toast) {
            Ario.toast({
              type: 'error',
              title: 'ذخیره نشد',
              text: (error && error.message) || 'ارتباط با سرور برقرار نشد؛ پاسخ‌ها در همین مرورگر نگه داشته می‌شوند.'
            });
          }
        }
      })
      .finally(function () { savePromise = null; });
    return savePromise;
  }

  function scheduleSave() {
    setSaveState('saving');
    queuePersist();
    if (saveTimer) window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(function () {
      saveTimer = null;
      syncServer();
    }, 620);
  }

  /* sendBeacon cannot carry the CSRF header, so the last save before teardown
     goes out as a keepalive fetch; localStorage stays the fallback. */
  function flushServer() {
    if (finished || locked || !CONFIG.autosaveUrl || !window.fetch) return;
    if (saveTimer) {
      window.clearTimeout(saveTimer);
      saveTimer = null;
    }
    var token = Ario.csrfToken ? Ario.csrfToken() : '';
    fetch(CONFIG.autosaveUrl, {
      method: 'POST',
      headers: { Accept: 'application/json', 'Content-Type': 'application/json', 'X-CSRFToken': token },
      body: JSON.stringify({ answers: serverAnswers(), flags: serverFlags(), client_seq: Date.now() }),
      credentials: 'same-origin',
      keepalive: true
    }).catch(function () {});
  }

  function readState() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (!parsed) return null;
      return parsed;
    } catch (error) {
      return null;
    }
  }

  function hydrate(state) {
    var result = { index: 0, resume: false };
    var localAnswers = (state && state.answers && typeof state.answers === 'object') ? state.answers : {};
    var localFlags = (state && state.flags && typeof state.flags === 'object') ? state.flags : {};
    var savedAnswers = Object.assign({}, INITIAL.answers || {}, localAnswers);
    var savedFlags = Object.assign({}, INITIAL.flags || {}, localFlags);
    var restored = {};

    cards.forEach(function (card) {
      var qid = qidOf(card);
      var type = typeOf(card);

      if (savedFlags[qid]) {
        flags[qid] = true;
        setFlagUI(card);
      }

      if (type === 'upload' || type === 'file') {
        var stored = savedAnswers[qid];
        var name = stored && typeof stored === 'object' ? stored.name : '';
        if (name) {
          uploads[qid] = true;
          showUpload(card, name, '');
        }
        return;
      }

      var value = savedAnswers[qid];
      if (value !== undefined && value !== null && !(Array.isArray(value) && !value.length)) {
        applyAnswer(card, value);
        var normalized = answerOf(card);
        if (normalized !== null) restored[qid] = normalized;
      }
    });

    answers = restored;
    var savedIndex = parseInt(state && state.index, 10);
    result.index = isNaN(savedIndex) ? 0 : clamp(savedIndex, 0, total - 1);
    result.resume = Object.keys(savedAnswers).length > 0 || Object.keys(savedFlags).length > 0 || Object.keys(uploads).length > 0;
    return result;
  }

  /* ---------- Timer ---------- */
  function renderTimer(remaining) {
    var value = $('[data-timer-value]');
    var minutes = Math.floor(remaining / 60);
    var seconds = remaining % 60;
    if (value) value.textContent = toPersian(('0' + minutes).slice(-2)) + ':' + toPersian(('0' + seconds).slice(-2));

    var timer = $('[data-timer]');
    if (timer) {
      timer.classList.toggle('is-warning', remaining <= 300 && remaining > 60);
      timer.classList.toggle('is-danger', remaining <= 60);
    }

    if (remaining <= 300 && remaining > 0 && !warnedFive) {
      warnedFive = true;
      announce('پنج دقیقه تا پایان آزمون باقی مانده است.');
      if (Ario.toast) Ario.toast({ type: 'warning', title: '۵ دقیقه باقی مانده', text: 'به سؤالات بی‌پاسخ و علامت‌دار سر بزن و پاسخ‌ها را نهایی کن.' });
    }
    if (remaining <= 60 && remaining > 0 && !warnedOne) {
      warnedOne = true;
      announce('یک دقیقه تا پایان آزمون باقی مانده است.');
      if (Ario.toast) Ario.toast({ type: 'error', title: '۱ دقیقه باقی مانده', text: 'در پایان زمان، پاسخ‌های ثبت‌شده خودکار ارسال می‌شوند.', duration: 7000 });
    }
  }

  function startTimer() {
    var remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    warnedFive = remaining <= 300;
    warnedOne = remaining <= 60;
    renderTimer(remaining);

    if (remaining <= 0) {
      onTimeUp();
      return;
    }

    timerId = window.setInterval(function () {
      var next = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      renderTimer(next);
      if (next <= 0) {
        window.clearInterval(timerId);
        timerId = null;
        onTimeUp();
      }
    }, 1000);
  }

  function lockQuestions() {
    cards.forEach(function (card) {
      $$('input, select, textarea', card).forEach(function (field) { field.disabled = true; });
      $$('[data-order-up], [data-order-down], [data-flag], [data-clear]', card).forEach(function (button) { button.disabled = true; });
    });
  }

  function onTimeUp() {
    if (locked || finished) return;
    locked = true;
    if (timerId) {
      window.clearInterval(timerId);
      timerId = null;
    }
    if (saveTimer) {
      window.clearTimeout(saveTimer);
      saveTimer = null;
    }
    renderTimer(0);
    var timerLabel = $('[data-timer-label]');
    if (timerLabel) timerLabel.textContent = 'زمان پایان یافت';
    lockQuestions();
    flushPersist();
    setSaveState('saved');
    announce('زمان آزمون به پایان رسید. پاسخ‌های ثبت‌شده نگه داشته شدند.');
    var openSubmitDialog = $('#submitModal');
    if (openSubmitDialog && openSubmitDialog.open) Ario.closeModal(openSubmitDialog);
    if (Ario.toast) {
      Ario.toast({
        type: 'warning',
        title: 'زمان آزمون تمام شد',
        text: 'پاسخ‌های ثبت‌شده به‌صورت خودکار ارسال می‌شوند و کارنامه‌ات آماده می‌شود.',
        duration: 7000
      });
    }
    if (Ario.openModal) Ario.openModal('timeUpModal');
    window.setTimeout(function () {
      if (!finished) submitExam();
    }, 2600);
  }

  /* ---------- Submit & exit ---------- */
  function updateSummary() {
    var answered = countAnswered();
    var unanswered = Math.max(0, total - answered);
    var flagged = Object.keys(flags).length;

    $$('[data-summary-answered]').forEach(function (el) { el.textContent = fa.format(answered); });
    $$('[data-summary-unanswered]').forEach(function (el) { el.textContent = fa.format(unanswered); });
    $$('[data-summary-flagged]').forEach(function (el) { el.textContent = fa.format(flagged); });

    var warning = $('[data-unanswered-warning]');
    if (warning) {
      warning.hidden = unanswered === 0;
      var text = $('[data-unanswered-text]');
      if (text) {
        text.textContent = fa.format(unanswered) + ' سؤال هنوز بی‌پاسخ است؛ می‌توانی برگردی و پاسخ بدهی یا همین حالا ارسال کنی.';
      }
    }
  }

  function openSubmit() {
    if (finished) return;
    if (locked) {
      if (Ario.openModal) Ario.openModal('timeUpModal');
      return;
    }
    closePalette(false);
    updateSummary();
    if (Ario.openModal) Ario.openModal('submitModal');
  }

  function setOverlay(open) {
    var overlay = $('[data-submit-overlay]');
    if (!overlay) return;
    overlay.classList.toggle('is-open', open);
    overlay.setAttribute('aria-hidden', open ? 'false' : 'true');
    document.body.classList.toggle('no-scroll', open);
  }

  function stopClocks() {
    if (timerId) {
      window.clearInterval(timerId);
      timerId = null;
    }
    if (saveTimer) {
      window.clearTimeout(saveTimer);
      saveTimer = null;
    }
  }

  function submitExam() {
    if (finished) return;
    finished = true;
    locked = true;
    stopClocks();
    flushPersist();
    $$('dialog[open]').forEach(function (dialog) {
      if (Ario.closeModal) Ario.closeModal(dialog);
    });
    setOverlay(true);

    function goToResult(url) {
      try { window.localStorage.removeItem(STORAGE_KEY); } catch (error) {}
      window.location.href = url || CONFIG.resultUrl || 'result.html';
    }

    if (!CONFIG.submitUrl || !window.Ario || !Ario.api) {
      window.setTimeout(function () { goToResult(); }, 900);
      return;
    }

    // Let an in-flight autosave land first, then send the final snapshot, so an
    // older request cannot overwrite answers after submission.
    var inflight = savePromise || Promise.resolve();
    var flush = inflight.catch(function () {}).then(function () {
      if (!CONFIG.autosaveUrl) return null;
      return Ario.api(CONFIG.autosaveUrl, {
        method: 'POST',
        body: { answers: serverAnswers(), flags: serverFlags() }
      });
    }).catch(function () {});

    flush.then(function () {
      return Ario.api(CONFIG.submitUrl, { method: 'POST', body: {} });
    }).then(function (data) {
      goToResult(data && data.result_url);
    }).catch(function (error) {
      finished = false;
      locked = false;
      setOverlay(false);
      setSaveState('error');
      if (Ario.toast) {
        Ario.toast({
          type: 'error',
          title: 'ارسال نشد',
          text: (error && error.message) || 'ارتباط با سرور برقرار نشد؛ دوباره تلاش کن.',
          duration: 8000
        });
      }
      if (deadline > Date.now()) startTimer();
      if (Ario.openModal) Ario.openModal('timeUpModal');
    });
  }

  function restartExam() {
    finished = true;
    locked = true;
    stopClocks();
    try { window.localStorage.removeItem(STORAGE_KEY); } catch (error) {}

    var reload = function () { window.location.reload(); };
    if (!CONFIG.autosaveUrl || !window.Ario || !Ario.api) {
      reload();
      return;
    }

    var cleared = {};
    cards.forEach(function (card) {
      var type = typeOf(card);
      if (type === 'upload' || type === 'file') return;
      cleared[qidOf(card)] = null;
    });

    (savePromise || Promise.resolve()).catch(function () {}).then(function () {
      return Ario.api(CONFIG.autosaveUrl, {
        method: 'POST',
        body: { answers: cleared, flags: {} }
      });
    }).then(reload).catch(function (error) {
      if (Ario.toast) {
        Ario.toast({
          type: 'error',
          title: 'پاک‌کردن پاسخ‌ها ناموفق بود',
          text: (error && error.message) || 'دوباره تلاش کن.'
        });
      }
      finished = false;
      locked = false;
    });
  }

  /* ---------- Palette drawer ---------- */
  function openPalette() {
    if (!aside || !drawerQuery.matches) return;
    aside.classList.add('is-open');
    if (scrim) scrim.classList.add('is-open');
    aside.removeAttribute('inert');
    aside.removeAttribute('aria-hidden');
    if (paletteToggle) paletteToggle.setAttribute('aria-expanded', 'true');
    if (Ario.trapFocus) releasePaletteFocus = Ario.trapFocus(aside);
    var active = $$('.palette-btn', aside)[current];
    if (active) window.setTimeout(function () { active.focus(); }, 80);
  }

  function closePalette(returnFocus) {
    if (!aside) return;
    aside.classList.remove('is-open');
    if (scrim) scrim.classList.remove('is-open');
    if (paletteToggle) paletteToggle.setAttribute('aria-expanded', 'false');
    if (releasePaletteFocus) {
      releasePaletteFocus();
      releasePaletteFocus = null;
    }
    if (drawerQuery.matches) {
      aside.setAttribute('inert', '');
      aside.setAttribute('aria-hidden', 'true');
    }
    if (returnFocus && paletteToggle) paletteToggle.focus();
  }

  function syncDrawer() {
    if (!aside) return;
    if (drawerQuery.matches) {
      if (!aside.classList.contains('is-open')) {
        aside.setAttribute('inert', '');
        aside.setAttribute('aria-hidden', 'true');
        if (paletteToggle) paletteToggle.setAttribute('aria-expanded', 'false');
      }
    } else {
      aside.classList.remove('is-open');
      if (scrim) scrim.classList.remove('is-open');
      aside.removeAttribute('inert');
      aside.removeAttribute('aria-hidden');
      if (paletteToggle) paletteToggle.setAttribute('aria-expanded', 'false');
      if (releasePaletteFocus) {
        releasePaletteFocus();
        releasePaletteFocus = null;
      }
    }
  }

  /* ---------- Events ---------- */
  function setupQuestionEvents() {
    var root = $('[data-questions]');
    if (!root) return;

    root.addEventListener('change', function (event) {
      var card = event.target.closest('[data-question]');
      if (!card) return;
      if (locked) {
        event.preventDefault();
        return;
      }
      if (event.target.matches('[data-file]')) {
        handleUpload(card, event.target);
        return;
      }
      if (event.target.matches('[data-match]')) syncMatchState(card);
      recordAnswer(card);
    });

    root.addEventListener('input', function (event) {
      var card = event.target.closest('[data-question]');
      if (!card || locked) return;
      if (event.target.matches('[data-fill], [data-numeric], [data-text]')) recordAnswer(card);
    });

    root.addEventListener('click', function (event) {
      var card = event.target.closest('[data-question]');
      if (!card) return;

      if (event.target.closest('[data-clear]')) {
        if (locked) return;
        var clearType = typeOf(card);
        if (clearType === 'upload' || clearType === 'file') {
          if (Ario.toast) {
            Ario.toast({
              type: 'info',
              title: 'فایل ثبت‌شده',
              text: 'تا ارسال نهایی، آخرین فایل بارگذاری‌شده روی سرور نگه داشته می‌شود.'
            });
          }
          return;
        }
        resetCard(card);
        recordAnswer(card);
        announce('پاسخ سؤال ' + fa.format(cards.indexOf(card) + 1) + ' پاک شد.');
        return;
      }
      if (event.target.closest('[data-flag]')) {
        toggleFlag(card);
        return;
      }
      if (event.target.closest('[data-order-up]')) {
        if (locked) return;
        moveOrder(card, event.target.closest('[data-order-item]'), -1);
        return;
      }
      if (event.target.closest('[data-order-down]')) {
        if (locked) return;
        moveOrder(card, event.target.closest('[data-order-item]'), 1);
      }
    });
  }

  function setupActions() {
    document.addEventListener('click', function (event) {
      if (event.target.closest('[data-palette-toggle]')) {
        event.preventDefault();
        if (aside && aside.classList.contains('is-open')) closePalette(true);
        else openPalette();
        return;
      }
      if (event.target.closest('[data-palette-close]')) {
        event.preventDefault();
        closePalette(true);
        return;
      }
      var previous = event.target.closest('[data-prev]');
      if (previous) {
        event.preventDefault();
        goTo(current - 1);
        return;
      }
      var next = event.target.closest('[data-next]');
      if (next) {
        event.preventDefault();
        if (current === total - 1) openSubmit();
        else goTo(current + 1);
        return;
      }
      if (event.target.closest('[data-submit-open]')) {
        event.preventDefault();
        openSubmit();
        return;
      }
      if (event.target.closest('[data-exit]')) {
        event.preventDefault();
        if (Ario.openModal) Ario.openModal('exitModal');
      }
    });

    $$('[data-confirm-submit]').forEach(function (button) {
      button.addEventListener('click', function () {
        var dialog = button.closest('dialog');
        if (dialog) Ario.closeModal(dialog);
        submitExam();
      });
    });

    $$('[data-restart-exam]').forEach(function (button) {
      button.addEventListener('click', function () {
        var label = button.querySelector('[data-restart-label]');
        if (button.getAttribute('data-armed') !== 'true') {
          button.setAttribute('data-armed', 'true');
          if (label) label.textContent = 'مطمئنی؟ پاک کن';
          button._armTimer = window.setTimeout(function () {
            button.removeAttribute('data-armed');
            if (label) label.textContent = 'شروع دوباره';
          }, 3500);
          return;
        }
        if (button._armTimer) window.clearTimeout(button._armTimer);
        restartExam();
      });
    });
  }

  function setupKeyboard() {
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        if (aside && aside.classList.contains('is-open')) {
          event.preventDefault();
          closePalette(true);
        }
        return;
      }
      if (event.defaultPrevented) return;
      if ($('dialog[open]')) return;
      if (aside && aside.classList.contains('is-open')) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;

      var target = event.target;
      var tag = target.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return;

      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        if (current < total - 1) goTo(current + 1);
        return;
      }
      if (event.key === 'ArrowRight') {
        event.preventDefault();
        if (current > 0) goTo(current - 1);
        return;
      }
      if (event.key === 'f' || event.key === 'F') {
        event.preventDefault();
        toggleFlag(cards[current]);
        return;
      }

      var persianDigits = { '۱': '1', '۲': '2', '۳': '3', '۴': '4', '۵': '5', '۶': '6', '۷': '7', '۸': '8', '۹': '9' };
      var key = persianDigits[event.key] || event.key;
      if (!/^[1-9]$/.test(key)) return;

      var type = typeOf(cards[current]);
      if (type !== 'single' && type !== 'multi' && type !== 'truefalse') return;
      event.preventDefault();
      chooseOption(cards[current], parseInt(key, 10) - 1);
    });
  }

  function chooseOption(card, index) {
    if (locked) return;
    var type = typeOf(card);
    if (type === 'single' || type === 'truefalse') {
      var radios = $$('input[type="radio"]', card);
      if (index >= radios.length) return;
      radios[index].checked = true;
      radios[index].dispatchEvent(new Event('change', { bubbles: true }));
      return;
    }
    var boxes = $$('input[type="checkbox"]', card);
    if (index >= boxes.length) return;
    boxes[index].checked = !boxes[index].checked;
    boxes[index].dispatchEvent(new Event('change', { bubbles: true }));
  }

  /* ---------- Boot ---------- */
  $$('.qcard__label').forEach(function (label) { label.setAttribute('tabindex', '-1'); });

  setupOrders();
  buildPalette();
  setupQuestionEvents();
  setupActions();
  syncDrawer();

  var parsedDeadline = Date.parse(CONFIG.deadline);
  deadline = isFinite(parsedDeadline) && parsedDeadline > 0
    ? parsedDeadline
    : Date.now() + 45 * 60 * 1000;

  ackedAnswers = baselineAnswers();
  ackedFlags = baselineFlags();
  var boot = hydrate(readState());
  current = boot.index;

  goTo(current, { focus: false, announce: false, persist: false });
  updateProgress();
  updatePalette();
  setSaveState(boot.resume ? 'saved' : 'idle');
  persistState(true);

  if (boot.resume && countAnswered() > 0 && deadline > Date.now()) {
    if (Ario.toast) {
      Ario.toast({
        type: 'info',
        title: 'ادامه‌ی آزمون',
        text: 'از سؤال ' + fa.format(current + 1) + ' ادامه دادی؛ پاسخ‌های قبلی بازیابی شدند.',
        duration: 5200
      });
    }
  }

  startTimer();
  setupKeyboard();

  if (drawerQuery.addEventListener) drawerQuery.addEventListener('change', syncDrawer);
  else if (drawerQuery.addListener) drawerQuery.addListener(syncDrawer);

  window.addEventListener('pagehide', function () {
    if (finished) return;
    flushPersist();
    flushServer();
  });
  /* ---------- Integrity monitor (optional, per exam) ---------- */
  var integritySent = {};

  function reportIntegrity(kind, label) {
    if (!CONFIG.integrityUrl || finished || locked) return;
    var now = Date.now();
    if (integritySent[kind] && now - integritySent[kind] < 3000) return;
    integritySent[kind] = now;
    var headers = { 'Content-Type': 'application/json', Accept: 'application/json' };
    var token = Ario.csrfToken ? Ario.csrfToken() : '';
    if (token) headers['X-CSRFToken'] = token;
    try {
      window.fetch(CONFIG.integrityUrl, {
        method: 'POST',
        headers: headers,
        body: JSON.stringify({ kind: kind }),
        credentials: 'same-origin',
        keepalive: true
      }).catch(function () {});
    } catch (error) { /* monitoring must never break the exam */ }
    if (!integritySent['notified_' + kind]) {
      integritySent['notified_' + kind] = true;
      if (Ario.toast) {
        Ario.toast({
          type: 'warning',
          title: 'رویداد ثبت شد',
          text: label + ' در گزارش پایش این آزمون ثبت شد.',
          duration: 3600
        });
      }
    }
  }

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden' && !finished) {
      flushPersist();
      flushServer();
      reportIntegrity('tab_hidden', 'خروج از تب آزمون');
    }
  });
  document.addEventListener('copy', function () {
    reportIntegrity('copy', 'کپی از متن آزمون');
  });
  document.addEventListener('paste', function () {
    reportIntegrity('paste', 'چسباندن متن در آزمون');
  });

  function setOfflineBanner(isOffline) {
    if (!offlineBanner) return;
    offlineBanner.hidden = !(isOffline && !finished && !locked);
  }

  window.addEventListener('offline', function () { setOfflineBanner(true); });
  window.addEventListener('online', function () {
    setOfflineBanner(false);
    if (!finished && !locked) scheduleSave();
  });
  if (window.navigator && navigator.onLine === false) setOfflineBanner(true);
})();
