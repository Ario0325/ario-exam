/* Ario — one-shot "dealt moments" reveal helper.
   Previously this file also flipped an `is-ready` class on <html> in a rAF
   callback, but no stylesheet or script consumed it; the class change forced a
   full-document style recalculation right after first paint (~1s long task on
   mobile Lighthouse). It was removed — only real [data-moment] elements are
   observed now. */
(function () {
  'use strict';
  var moments = document.querySelectorAll('[data-moment]');
  if (!moments.length) return;

  var reduce = window.matchMedia('(prefers-reduced-motion: reduce)');

  function wake(el) { el.classList.add('is-live'); }

  if (reduce.matches || !('IntersectionObserver' in window)) {
    Array.prototype.forEach.call(moments, wake);
    return;
  }

  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (!entry.isIntersecting) return;
      wake(entry.target);
      io.unobserve(entry.target);
    });
  }, { threshold: 0.25 });

  Array.prototype.forEach.call(moments, function (el) { io.observe(el); });
})();
