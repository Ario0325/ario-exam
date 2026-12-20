/* Ario Exam — exam management page */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');
  var normalize = function (value) { return String(value || '').toLowerCase().replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').trim(); };

  function activateHashTab() {
    if (!window.location.hash) return;
    var hash = window.location.hash.slice(1).replace(/^panel-/, '');
    var tab = $('[data-tab="' + hash + '"]');
    if (tab && tab.getAttribute('aria-selected') !== 'true') tab.click();
  }
  activateHashTab();
  window.addEventListener('hashchange', activateHashTab);

  /* ---------- Questions search ---------- */
  var questionsBody = $('[data-questions-body]');
  if (questionsBody) {
    var questionRows = $$('[data-question-row]', questionsBody);
    var questionsSearch = $('[data-questions-search]');
    var questionsEmpty = $('[data-questions-empty]', questionsBody);
    var questionsCount = $('[data-questions-count]');

    function filterQuestions() {
      var query = normalize(questionsSearch ? questionsSearch.value : '');
      var count = 0;
      questionRows.forEach(function (row) {
        var match = !query || normalize(row.getAttribute('data-text') + ' ' + row.getAttribute('data-type-label')).indexOf(query) !== -1;
        row.hidden = !match;
        if (match) count++;
      });
      if (questionsEmpty) questionsEmpty.hidden = count !== 0;
      if (questionsCount) questionsCount.textContent = fa.format(count) + ' سؤال نمایش داده می‌شود';
    }

    if (questionsSearch) {
      var debouncedQ = Ario.debounce ? Ario.debounce(filterQuestions, 180) : filterQuestions;
      questionsSearch.addEventListener('input', debouncedQ);
    }
    filterQuestions();
  }

  /* ---------- Live exam monitor ---------- */
  var livePanel = $('[data-live-url]');
  if (livePanel) {
    var liveUrl = livePanel.getAttribute('data-live-url');
    var liveUpdated = $('[data-live-updated]', livePanel);
    var liveActiveList = $('[data-live-active-list]', livePanel);
    var liveRecentList = $('[data-live-recent-list]', livePanel);
    var liveBadge = $('[data-live-badge]', livePanel);
    var toFa = function (value) { return String(value).replace(/\d/g, function (digit) { return '۰۱۲۳۴۵۶۷۸۹'[digit]; }); };
    var setLive = function (selector, value) {
      var el = $(selector, livePanel);
      if (el) el.textContent = fa.format(value);
    };
    var renderLiveList = function (el, rows, emptyText, formatter) {
      if (!el) return;
      el.innerHTML = '';
      if (!rows || !rows.length) {
        var empty = document.createElement('li');
        empty.className = 'live-list__empty';
        empty.textContent = emptyText;
        el.appendChild(empty);
        return;
      }
      rows.forEach(function (row) {
        var li = document.createElement('li');
        var name = document.createElement('span');
        name.className = 'live-list__name';
        name.textContent = row.name;
        var meta = document.createElement('span');
        meta.className = 'live-list__meta';
        meta.textContent = formatter(row);
        li.appendChild(name);
        li.appendChild(meta);
        el.appendChild(li);
      });
    };
    var clockText = function (seconds) {
      var m = Math.floor(seconds / 60);
      var s = seconds % 60;
      return toFa(m + ':' + ('0' + s).slice(-2));
    };
    var pollLive = function () {
      if (!Ario.api) return;
      Ario.api(liveUrl).then(function (data) {
        if (!data || !data.ok) return;
        setLive('[data-live-active]', data.in_progress);
        setLive('[data-live-submitted]', data.submitted);
        setLive('[data-live-pending]', data.pending_review);
        setLive('[data-live-participants]', data.participants);
        setLive('[data-live-integrity]', data.integrity_total);
        if (liveUpdated) liveUpdated.textContent = 'آخرین به‌روزرسانی: ' + toFa(data.updated_at);
        renderLiveList(liveActiveList, data.active, 'در این لحظه کسی در حال پاسخ‌دهی نیست.', function (row) {
          return fa.format(row.answered) + ' از ' + fa.format(row.total) + ' پاسخ · ' + clockText(row.remaining) + ' مانده' + (row.integrity ? ' · ' + fa.format(row.integrity) + ' هشدار' : '');
        });
        renderLiveList(liveRecentList, data.recent, 'هنوز آزمونی تحویل داده نشده است.', function (row) {
          return fa.format(row.score20) + ' از ۲۰ · ' + toFa(row.at);
        });
        if (liveBadge) liveBadge.classList.add('is-live');
      }).catch(function () {
        if (liveBadge) liveBadge.classList.remove('is-live');
      });
    };
    pollLive();
    window.setInterval(function () {
      if (document.visibilityState !== 'hidden') pollLive();
    }, 10000);
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') pollLive();
    });
  }
})();
