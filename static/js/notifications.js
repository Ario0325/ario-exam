/* Ario Exam — notifications */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');

  function toast(type, title, text) {
    if (Ario.toast) Ario.toast({ type: type, title: title, text: text || '' });
  }

  var items = $$('[data-notif-item]');
  var countEls = $$('[data-unread-count]');
  var totalEls = $$('[data-notif-total]');
  var badges = $$('[data-notif-badge]');
  var dots = $$('[data-notif-dot]');
  var bell = $('[data-notif-bell]');
  var readAllBtn = $('[data-notif-read-all]');
  var readAllForm = $('[data-notif-read-all-form]');

  function isUnread(item) { return item.classList.contains('is-unread'); }

  function connectedItems() {
    return items.filter(function (item) { return item.isConnected; });
  }

  function updateCounts() {
    var all = connectedItems();
    var unread = all.filter(isUnread).length;
    countEls.forEach(function (el) { el.textContent = fa.format(unread); });
    badges.forEach(function (badge) {
      badge.textContent = fa.format(unread);
      badge.hidden = unread === 0;
    });
    dots.forEach(function (dot) { dot.hidden = unread === 0; });
    if (bell) {
      bell.setAttribute('aria-label', unread
        ? 'اعلان‌ها؛ ' + fa.format(unread) + ' اعلان خوانده‌نشده'
        : 'اعلان‌ها؛ همه خوانده شده');
    }
    if (readAllBtn) readAllBtn.disabled = unread === 0;
  }

  function post(form) {
    return Ario.api(form.action, {
      method: 'POST',
      headers: { 'X-Requested-With': 'XMLHttpRequest' }
    });
  }

  function setRead(item) {
    if (!isUnread(item)) return;
    item.classList.remove('is-unread');
    var readForm = item.querySelector('[data-notif-read-form]');
    if (readForm) readForm.remove();
    updateCounts();
  }

  function removeItem(item) {
    var group = item.closest('[data-notif-group]');
    var next = item.nextElementSibling;
    var nextFocus = next ? next.querySelector('[data-notif-dismiss]') : null;
    item.remove();
    if (group && !$$('[data-notif-item]', group).some(function (other) {
      return other.isConnected;
    })) group.hidden = true;
    updateCounts();
    if (nextFocus && nextFocus.isConnected) nextFocus.focus();
    else if (readAllBtn && !readAllBtn.disabled) readAllBtn.focus();
  }

  items.forEach(function (item) {
    var readForm = item.querySelector('[data-notif-read-form]');
    if (readForm) {
      readForm.addEventListener('submit', function (event) {
        if (!Ario.api) return;
        event.preventDefault();
        post(readForm)
          .then(function () {
            var dismiss = item.querySelector('[data-notif-dismiss]');
            setRead(item);
            if (dismiss && dismiss.isConnected) dismiss.focus();
            toast('success', 'خوانده شد', 'این اعلان به‌عنوان خوانده‌شده علامت خورد.');
          })
          .catch(function (error) {
            toast('error', 'ثبت نشد', error.message || 'ارتباط با سرور برقرار نشد.');
          });
      });
    }

    var dismissForm = item.querySelector('[data-notif-dismiss-form]');
    if (dismissForm) {
      dismissForm.addEventListener('submit', function (event) {
        if (!Ario.api) return;
        event.preventDefault();
        post(dismissForm)
          .then(function () {
            removeItem(item);
            toast('info', 'اعلان حذف شد', 'این اعلان از فهرست تو حذف شد.');
          })
          .catch(function (error) {
            toast('error', 'حذف نشد', error.message || 'ارتباط با سرور برقرار نشد.');
          });
      });
    }
  });

  if (readAllForm) {
    readAllForm.addEventListener('submit', function (event) {
      if (!Ario.api) return;
      event.preventDefault();
      post(readAllForm)
        .then(function () {
          connectedItems().forEach(function (item) { setRead(item); });
          updateCounts();
          toast('success', 'همه خوانده شد', 'همه‌ی اعلان‌ها به‌عنوان خوانده‌شده علامت خوردند.');
        })
        .catch(function (error) {
          toast('error', 'ثبت نشد', error.message || 'ارتباط با سرور برقرار نشد.');
        });
    });
  }

  updateCounts();
})();
