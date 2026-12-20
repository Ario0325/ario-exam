/* Ario Exam — server-driven catalog */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };

  var search = $('[data-exams-search]');
  $$('[data-quick-search]').forEach(function (tag) {
    tag.addEventListener('click', function () {
      if (!search) return;
      search.value = tag.getAttribute('data-quick-search') || '';
      if (search.form) search.form.submit();
      else search.focus();
    });
  });

  function toast(options) {
    if (Ario.toast) Ario.toast(options);
  }

  $$('[data-bookmark-url]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (btn.dataset.busy === '1') return;
      btn.dataset.busy = '1';
      btn.setAttribute('aria-busy', 'true');
      Ario.api(btn.getAttribute('data-bookmark-url'), { method: 'POST' })
        .then(function (data) {
          var active = !!data.bookmarked;
          btn.classList.toggle('is-active', active);
          btn.setAttribute('aria-pressed', active ? 'true' : 'false');
          toast({
            type: active ? 'success' : 'info',
            title: active ? 'نشان شد' : 'نشان برداشته شد',
            text: active ? 'این آزمون به نشان‌شده‌های شما اضافه شد.' : 'این آزمون از فهرست نشان‌شده‌ها حذف شد.'
          });
        })
        .catch(function (error) {
          if (error.status === 401) {
            window.location.href = '/login/?next=' + encodeURIComponent(window.location.pathname + window.location.search);
            return;
          }
          toast({ type: 'error', title: 'انجام نشد', text: error.message || 'دوباره تلاش کنید.' });
        })
        .finally(function () {
          btn.removeAttribute('aria-busy');
          btn.dataset.busy = '0';
        });
    });
  });
})();
