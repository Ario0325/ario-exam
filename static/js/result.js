/* Ario Exam — result page */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');
  var reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  var toPersian = function (value) {
    return String(value).replace(/\d/g, function (digit) { return '۰۱۲۳۴۵۶۷۸۹'[digit]; });
  };
  var normalize = function (value) {
    return String(value || '').toLowerCase().replace(/[يى]/g, 'ی').replace(/ك/g, 'ک').trim();
  };

  /* ---------- Score ring ---------- */
  var ring = $('[data-result-ring]');
  var ringProgress = $('[data-result-ring-progress]');
  var scoreValue = $('[data-score-value]');

  function animateScore() {
    if (!ring || !ringProgress) return;
    var score = parseFloat(ring.getAttribute('data-score')) || 0;
    var max = parseFloat(ring.getAttribute('data-max')) || 20;
    var ratio = Math.max(0, Math.min(1, score / max));
    var radius = ringProgress.r.baseVal.value || 80;
    var circumference = 2 * Math.PI * radius;
    var finalOffset = circumference * (1 - ratio);

    ringProgress.setAttribute('stroke-dasharray', circumference.toFixed(2));

    var formatScore = function (value) {
      var rounded = Math.round(value * 10) / 10;
      return toPersian(String(rounded));
    };

    if (reduceMotion.matches) {
      ringProgress.style.strokeDashoffset = finalOffset.toFixed(2);
      if (scoreValue) scoreValue.textContent = formatScore(score);
      return;
    }

    ringProgress.style.strokeDashoffset = circumference.toFixed(2);
    if (scoreValue) scoreValue.textContent = toPersian('0');

    var duration = 1150;
    var start = null;
    function frame(timestamp) {
      if (start === null) start = timestamp;
      var progress = Math.min(1, (timestamp - start) / duration);
      var eased = 1 - Math.pow(1 - progress, 3);
      ringProgress.style.strokeDashoffset = (circumference - (circumference - finalOffset) * eased).toFixed(2);
      if (scoreValue) scoreValue.textContent = formatScore(score * eased);
      if (progress < 1) window.requestAnimationFrame(frame);
    }
    window.requestAnimationFrame(frame);
  }

  /* ---------- Confetti ---------- */
  function spawnConfetti() {
    var container = $('[data-confetti]');
    if (!container || reduceMotion.matches) return;
    var score = parseFloat(ring ? ring.getAttribute('data-score') : 0) || 0;
    var max = parseFloat(ring ? ring.getAttribute('data-max') : 0) || 20;
    if (max <= 0 || score / max < 0.75) return;

    var colors = ['#6366f1', '#818cf8', '#a5b4fc', '#c7d2fe', '#fbbf24', '#5eead4'];
    var count = window.innerWidth < 640 ? 18 : 30;
    var fragment = document.createDocumentFragment();

    for (var i = 0; i < count; i++) {
      var piece = document.createElement('span');
      piece.style.insetInlineStart = (Math.random() * 100).toFixed(1) + '%';
      piece.style.background = colors[i % colors.length];
      piece.style.width = (5 + Math.random() * 5).toFixed(1) + 'px';
      piece.style.height = (9 + Math.random() * 8).toFixed(1) + 'px';
      piece.style.borderRadius = Math.random() > 0.6 ? '999px' : '2px';
      piece.style.opacity = (0.45 + Math.random() * 0.4).toFixed(2);
      piece.style.setProperty('--fall', (3 + Math.random() * 2.6).toFixed(2) + 's');
      piece.style.setProperty('--delay', (Math.random() * 1.4).toFixed(2) + 's');
      fragment.appendChild(piece);
    }

    container.appendChild(fragment);
    window.setTimeout(function () { container.textContent = ''; }, 7500);
  }

  /* ---------- Answer review ---------- */
  var cards = $$('[data-review-card]');
  var filters = $$('[data-review-filter]');
  var search = $('[data-review-search]');
  var emptyState = $('[data-review-empty]');
  var resetButton = $('[data-review-reset]');
  var moreButton = $('[data-review-more]');
  var moreLabel = $('[data-review-more-label]');
  var moreWrap = moreButton ? moreButton.parentElement : null;
  var status = $('[data-review-status]');
  var activeFilter = 'all';
  var expanded = false;
  var PAGE_SIZE = 4;
  var prePrintExpanded = null;

  function matchesFilter(card, query) {
    var state = card.getAttribute('data-state');
    if (activeFilter !== 'all' && state !== activeFilter) return false;
    if (!query) return true;
    var haystack = normalize(
      card.getAttribute('data-search') + ' ' + card.getAttribute('data-type') + ' ' + card.textContent
    );
    return haystack.indexOf(query) !== -1;
  }

  function revealCard(card, index) {
    if (reduceMotion.matches || typeof card.animate !== 'function') return;
    card.animate(
      [
        { opacity: 0, transform: 'translateY(7px)' },
        { opacity: 1, transform: 'none' }
      ],
      {
        duration: 240,
        delay: Math.min(index, 5) * 25,
        easing: 'cubic-bezier(0.23, 1, 0.32, 1)',
        fill: 'both'
      }
    );
  }

  function applyReview(options) {
    var animate = options && options.animate;
    var query = normalize(search ? search.value : '');
    var matchCount = 0;

    cards.forEach(function (card) {
      var isMatch = matchesFilter(card, query);
      var index = matchCount;
      if (isMatch) matchCount++;
      var show = isMatch && (expanded || index < PAGE_SIZE);
      var wasHidden = card.hidden;
      card.hidden = !show;
      if (show && wasHidden && animate) revealCard(card, index);
    });

    if (emptyState) emptyState.hidden = matchCount !== 0;

    if (moreWrap && moreButton) {
      var showMore = !expanded && matchCount > PAGE_SIZE;
      moreWrap.hidden = !showMore;
      if (showMore && moreLabel) {
        moreLabel.textContent = 'نمایش همه‌ی ' + fa.format(matchCount) + ' پاسخ';
      }
    }

    if (status) {
      status.textContent = matchCount
        ? fa.format(matchCount) + ' پاسخ نمایش داده می‌شود.'
        : 'پاسخی با این فیلتر پیدا نشد.';
    }
  }

  function setFilter(value) {
    activeFilter = value;
    filters.forEach(function (button) {
      var active = button.getAttribute('data-review-filter') === value;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  filters.forEach(function (button) {
    button.addEventListener('click', function () {
      setFilter(button.getAttribute('data-review-filter'));
      expanded = false;
      applyReview({ animate: true });
    });
  });

  if (search) {
    var debouncedReview = Ario.debounce
      ? Ario.debounce(function () { applyReview({ animate: true }); }, 180)
      : function () { applyReview({ animate: true }); };
    search.addEventListener('input', function () {
      expanded = false;
      debouncedReview();
    });
  }

  if (moreButton) {
    moreButton.addEventListener('click', function () {
      expanded = true;
      applyReview({ animate: true });
    });
  }

  if (resetButton) {
    resetButton.addEventListener('click', function () {
      if (search) search.value = '';
      setFilter('all');
      expanded = false;
      applyReview({ animate: true });
      if (search) search.focus();
    });
  }

  window.addEventListener('beforeprint', function () {
    if (prePrintExpanded !== null) return;
    prePrintExpanded = expanded;
    expanded = true;
    applyReview();
  });

  window.addEventListener('afterprint', function () {
    if (prePrintExpanded === null) return;
    expanded = prePrintExpanded;
    prePrintExpanded = null;
    applyReview();
  });

  animateScore();
  spawnConfetti();
  applyReview();
})();
