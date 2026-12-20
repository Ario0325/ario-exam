/* Ario Exam — AI studio & AI grading interactions */
(function () {
  'use strict';

  var fa = new Intl.NumberFormat('fa-IR');

  // Busy state for AI forms (generation and exam-wide AI grading).
  Array.prototype.forEach.call(document.querySelectorAll('[data-ai-busy]'), function (form) {
    form.addEventListener('submit', function () {
      var button = form.querySelector('button[type="submit"]');
      var busy = form.querySelector('[data-ai-busy-text]');
      var label = form.querySelector('[data-ai-label]');
      if (button) {
        button.disabled = true;
        button.setAttribute('aria-busy', 'true');
      }
      if (label) {
        label.textContent = form.getAttribute('data-ai-busy') || 'هوش مصنوعی در حال تصحیح است…';
      }
      if (busy) busy.hidden = false;
    });
  });

  // Prompt composer: live character counter and ready-made ideas.
  var prompt = document.querySelector('[data-ai-prompt]');
  var counter = document.querySelector('[data-ai-char-count]');
  if (prompt && counter) {
    var limit = parseInt(prompt.getAttribute('maxlength'), 10) || 0;
    var update = function () {
      var length = prompt.value.length;
      counter.textContent = limit
        ? fa.format(length) + ' از ' + fa.format(limit) + ' نویسه'
        : fa.format(length) + ' نویسه';
      counter.classList.toggle('is-near', limit > 0 && length >= limit * 0.9);
    };
    prompt.addEventListener('input', update);
    update();
  }
  Array.prototype.forEach.call(document.querySelectorAll('[data-ai-suggestion]'), function (button) {
    button.addEventListener('click', function () {
      if (!prompt) return;
      prompt.value = button.getAttribute('data-ai-suggestion') || '';
      prompt.dispatchEvent(new Event('input', { bubbles: true }));
      prompt.focus();
    });
  });

  // Preview selection: keep the counter and "select all" in sync.
  var createForm = document.querySelector('[data-ai-create]');
  if (createForm) {
    var items = Array.prototype.slice.call(createForm.querySelectorAll('[data-ai-item]'));
    var selectAll = createForm.querySelector('[data-ai-select-all]');
    var selectedCounter = createForm.querySelector('[data-ai-selected-count]');
    var submit = createForm.querySelector('[data-ai-create-submit]');
    var total = items.length;

    var refresh = function () {
      var checked = items.filter(function (item) { return item.checked; }).length;
      if (selectedCounter) {
        selectedCounter.textContent = checked
          ? fa.format(checked) + ' از ' + fa.format(total) + ' سؤال انتخاب شده'
          : 'حداقل یک سؤال را انتخاب کن';
        selectedCounter.classList.toggle('is-empty', checked === 0);
      }
      if (selectAll) {
        selectAll.checked = total > 0 && checked === total;
        selectAll.indeterminate = checked > 0 && checked < total;
      }
      if (submit) submit.disabled = checked === 0;
    };

    items.forEach(function (item) { item.addEventListener('change', refresh); });
    if (selectAll) {
      selectAll.addEventListener('change', function () {
        items.forEach(function (item) { item.checked = selectAll.checked; });
        refresh();
      });
    }
    createForm.addEventListener('submit', function (event) {
      if (!items.some(function (item) { return item.checked; })) {
        event.preventDefault();
        refresh();
      }
    });
    refresh();
  }
})();
