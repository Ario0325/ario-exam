/* Ario Exam — dashboards */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var Charts = window.ArioCharts;
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };

  if (Charts) Charts.init(document);

  /* ---------- Chart range tabs ---------- */
  $$('[data-chart-range]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var group = btn.closest('.tabs');
      if (group) {
        $$('[data-chart-range]', group).forEach(function (other) {
          var active = other === btn;
          other.classList.toggle('is-active', active);
          other.setAttribute('aria-pressed', active ? 'true' : 'false');
        });
      }
      var panel = btn.closest('.panel');
      var chart = panel ? panel.querySelector('[data-line-chart]') : null;
      if (!chart || !Charts) return;
      var key = btn.getAttribute('data-chart-range');
      var values = chart.getAttribute('data-' + key + '-values');
      var labels = chart.getAttribute('data-' + key + '-labels');
      if (!values || !labels) return;
      Charts.line(chart, {
        values: values.split(',').map(Number),
        labels: labels.split(',').map(function (part) { return part.trim(); }),
        primaryLabel: chart.getAttribute('data-primary-label'),
        secondaryValues: (chart.getAttribute('data-' + key + '-secondary') || '').split(',').map(Number).filter(function (n) { return !isNaN(n); }),
        secondaryLabel: chart.getAttribute('data-secondary-label')
      });
      chart.setAttribute('data-chart-ready', 'true');
    });
  });

  /* ---------- Countdown ---------- */
  $$('[data-countdown]').forEach(function (root) {
    var minutes = parseFloat(root.getAttribute('data-countdown-minutes') || '0');
    if (!minutes) return;
    var target = Date.now() + minutes * 60 * 1000;
    var hoursEl = root.querySelector('[data-cd-h]');
    var minsEl = root.querySelector('[data-cd-m]');
    var secsEl = root.querySelector('[data-cd-s]');
    var fa = new Intl.NumberFormat('fa-IR', { minimumIntegerDigits: 2, useGrouping: false });
    var timer = null;
    var last = null;

    function tick() {
      var diff = Math.max(0, target - Date.now());
      var totalSeconds = Math.floor(diff / 1000);
      var h = Math.floor(totalSeconds / 3600);
      var m = Math.floor((totalSeconds % 3600) / 60);
      var s = totalSeconds % 60;
      var key = h + ':' + m + ':' + s;
      if (key !== last) {
        last = key;
        if (hoursEl) hoursEl.textContent = fa.format(h);
        if (minsEl) minsEl.textContent = fa.format(m);
        if (secsEl) secsEl.textContent = fa.format(s);
      }
      if (diff <= 0) {
        window.clearInterval(timer);
        var caption = root.querySelector('[data-cd-caption]');
        if (caption) caption.textContent = 'زمان شروع فرا رسید';
      }
    }

    tick();
    timer = window.setInterval(tick, 1000);
  });

  /* ---------- Progress bars on load ---------- */
  requestAnimationFrame(function () {
    $$('[data-progress]').forEach(function (bar) {
      var value = Math.min(100, Math.max(0, parseFloat(bar.getAttribute('data-progress')) || 0));
      bar.style.width = '0%';
      requestAnimationFrame(function () { bar.style.width = value + '%'; });
    });
  });
})();
