/* Ario Exam — mistake practice (instant feedback, no score) */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var config = $('[data-practice-config]');
  var list = $('[data-practice-list]');
  if (!config || !list) return;

  var checkUrl = config.getAttribute('data-check-url');
  var cards = $$('[data-practice-q]', list);
  if (!cards.length) return;

  var iconUrl = Ario.static ? Ario.static('img/icons.svg') : '/static/img/icons.svg';
  var total = parseInt(config.getAttribute('data-total'), 10) || cards.length;
  var state = { answered: 0, correct: parseInt(config.getAttribute('data-correct'), 10) || 0 };
  cards.forEach(function (card) {
    if (card.getAttribute('data-checked') === 'true') state.answered += 1;
  });

  function fa(value) {
    return String(value).replace(/\d/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'[d]; });
  }

  function toast(type, title, text) {
    if (Ario.toast) Ario.toast({ type: type, title: title, text: text || '', duration: 4200 });
  }

  function answerOf(card) {
    var type = card.getAttribute('data-qtype');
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
    if (type === 'numeric' || type === 'short') {
      var field = card.querySelector('[data-numeric], [data-text]');
      var value = field ? field.value.trim() : '';
      return value || null;
    }
    if (type === 'ordering') {
      return $$('[data-order-item]', card).map(function (item) { return item.getAttribute('data-id'); });
    }
    return null;
  }

  function renumber(card) {
    $$('[data-order-item]', card).forEach(function (item, index) {
      var num = $('[data-order-num]', item);
      if (num) num.textContent = fa(index + 1);
    });
  }

  function refreshProgress() {
    var answered = $('[data-practice-answered]');
    var correct = $('[data-practice-correct]');
    var summaryCorrect = $('[data-summary-correct]');
    var track = $('[data-practice-progress]');
    var bar = $('[data-practice-progress-bar]');
    if (answered) answered.textContent = fa(state.answered);
    if (correct) correct.textContent = fa(state.correct);
    if (summaryCorrect) summaryCorrect.textContent = fa(state.correct);
    var percent = total ? Math.round(state.answered / total * 100) : 0;
    if (bar) bar.style.width = percent + '%';
    if (track) track.setAttribute('aria-valuenow', String(state.answered));
    var summary = $('[data-practice-summary]');
    if (summary) summary.hidden = state.answered < total;
  }

  function showFeedback(card, result) {
    var box = $('[data-practice-feedback]', card);
    if (!box) return;
    var ok = !!result.correct;
    box.hidden = false;
    box.classList.toggle('practice-feedback--ok', ok);
    box.classList.toggle('practice-feedback--bad', !ok);
    var badge = $('[data-feedback-state]', box);
    if (badge) {
      badge.classList.toggle('badge--green', ok);
      badge.classList.toggle('badge--rose', !ok);
      var use = badge.querySelector('use');
      if (use) use.setAttribute('href', iconUrl + '#i-' + (ok ? 'check-circle' : 'x-circle'));
      var label = $('[data-feedback-label]', badge);
      if (label) label.textContent = ok ? 'پاسخ درست' : 'پاسخ نادرست';
    }
    var correctText = $('[data-feedback-correct]', box);
    if (correctText && result.correct_text) correctText.textContent = result.correct_text;
    var explain = $('[data-feedback-explain]', box);
    if (explain && result.explanation) explain.textContent = result.explanation;
  }

  function lockCard(card) {
    card.setAttribute('data-checked', 'true');
    var fieldset = $('.practice-field', card);
    if (fieldset) fieldset.disabled = true;
    var button = $('[data-practice-check]', card);
    if (button) {
      button.disabled = true;
      var label = $('[data-practice-check-label]', button);
      if (label) label.textContent = 'بررسی‌شده';
    }
  }

  function check(card) {
    if (card.getAttribute('data-checked') === 'true') return;
    var button = $('[data-practice-check]', card);
    var response = answerOf(card);
    if (response === null || response === undefined) {
      toast('warning', 'پاسخ خالی است', 'اول پاسخت را انتخاب کن یا وارد کن، بعد بررسی را بزن.');
      return;
    }
    if (button) button.disabled = true;
    Ario.api(checkUrl, {
      method: 'POST',
      body: { question_id: parseInt(card.getAttribute('data-qid'), 10), response: response }
    }).then(function (data) {
      lockCard(card);
      showFeedback(card, data);
      state.answered = data.answered_count;
      state.correct = data.correct_count;
      refreshProgress();
      if (data.complete) {
        toast('success', 'تمرین کامل شد', 'همه‌ی سؤال‌ها را بررسی کردی؛ نتیجه را در بالای صفحه ببین.');
      }
    }).catch(function (error) {
      if (button) button.disabled = false;
      toast('error', 'بررسی انجام نشد', error && error.message ? error.message : 'اتصال را بررسی کن و دوباره تلاش کن.');
    });
  }

  cards.forEach(function (card) {
    var type = card.getAttribute('data-qtype');
    var button = $('[data-practice-check]', card);
    if (button) button.addEventListener('click', function () { check(card); });

    if (type === 'ordering') {
      renumber(card);
      card.addEventListener('click', function (event) {
        var up = event.target.closest('[data-order-up]');
        var down = event.target.closest('[data-order-down]');
        if (!up && !down) return;
        if (card.getAttribute('data-checked') === 'true') return;
        var row = (up || down).closest('[data-order-item]');
        if (!row) return;
        var parent = row.parentNode;
        if (up && row.previousElementSibling) parent.insertBefore(row, row.previousElementSibling);
        if (down && row.nextElementSibling) parent.insertBefore(row.nextElementSibling, row);
        renumber(card);
        row.focus();
      });
    }

    if (type === 'numeric' || type === 'short') {
      var field = card.querySelector('[data-numeric], [data-text]');
      if (field) {
        field.addEventListener('keydown', function (event) {
          if (event.key === 'Enter') {
            event.preventDefault();
            check(card);
          }
        });
      }
    }
  });

  refreshProgress();
})();
