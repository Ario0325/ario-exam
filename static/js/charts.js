/* Ario Exam — lightweight SVG/CSS charts (no dependencies)
   Public API (unchanged): window.ArioCharts = { line, bars, ring, init }
   Data hooks: [data-line-chart], [data-bar-chart], [data-ring] */
(function () {
  'use strict';

  var uid = 0;
  var registered = [];
  var faCache = {};
  var themeTimer = null;

  /* ------------------------------------------------------------ helpers */

  function escapeHTML(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function parseList(value) {
    if (!value) return [];
    return value.split(',').map(function (part) { return part.trim(); }).filter(function (part) { return part !== ''; });
  }

  function parseNumbers(value) {
    return parseList(value).map(function (n) { return parseFloat(n) || 0; });
  }

  /* Persian digits, consistent with the fa_digits templates / Intl usage elsewhere */
  function toFa(value, decimals) {
    var key = decimals || 0;
    try {
      if (!faCache[key]) {
        faCache[key] = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: key, minimumFractionDigits: 0 });
      }
      var num = Number(value);
      if (!isFinite(num)) num = 0;
      return faCache[key].format(num);
    } catch (e) {
      return String(value == null ? '' : value).replace(/[0-9]/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'.charAt(+d); });
    }
  }

  function reducedMotion() {
    try {
      return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    } catch (e) { return false; }
  }

  /* Resolve a custom property (follows var() chains such as --series-2: var(--tick)) */
  function cssVar(name, depth) {
    try {
      var value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
      var d = depth || 0;
      if (d < 4 && value.indexOf('var(') === 0) {
        var match = /var\(\s*(--[\w-]+)/.exec(value);
        if (match) return cssVar(match[1], d + 1);
      }
      return value;
    } catch (e) { return ''; }
  }

  /* Colors read from CSS so charts follow html[data-theme="dark"] */
  function themeColors() {
    return {
      accent: cssVar('--accent') || '#1f4bff',
      series2: cssVar('--series-2') || cssVar('--tick') || '#ff6b35',
      ink: cssVar('--ink') || '#0b1220',
      surface: cssVar('--surface') || '#ffffff'
    };
  }

  /* Rough text metrics (11px axis labels) so nothing overflows the chart box */
  function textWidth(text, size) {
    var str = String(text == null ? '' : text);
    var w = 0;
    for (var i = 0; i < str.length; i++) {
      var ch = str.charAt(i);
      if (ch === ' ') w += size * 0.3;
      else if (ch >= '0' && ch <= '9') w += size * 0.55;
      else if (ch >= '۰' && ch <= '۹') w += size * 0.55;
      else if ('.,/:%-ـ'.indexOf(ch) > -1) w += size * 0.3;
      else w += size * 0.78;
    }
    return w;
  }

  function niceNum(range, round) {
    var exp = Math.floor(Math.log(range) / Math.LN10);
    var frac = range / Math.pow(10, exp);
    var nice;
    if (round) {
      nice = frac < 1.5 ? 1 : frac < 2.25 ? 2 : frac < 3.75 ? 2.5 : frac < 7.5 ? 5 : 10;
    } else {
      nice = frac <= 1 ? 1 : frac <= 2 ? 2 : frac <= 3.75 ? 2.5 : frac <= 7.5 ? 5 : 10;
    }
    return nice * Math.pow(10, exp);
  }

  /* Snapped [min, max] domain + round tick values for the Y axis */
  function niceScale(min, max, count) {
    if (!(max > min)) max = min + (min ? Math.abs(min) * 0.2 : 1);
    var step = niceNum((max - min) / Math.max(1, count - 1), true);
    if (!(step > 0)) step = 1;
    var nmin = Math.floor(min / step) * step;
    var nmax = Math.ceil(max / step) * step;
    if (!(nmax > nmin)) nmax = nmin + step;
    var ticks = [];
    var v = nmin;
    var guard = 0;
    while (v <= nmax + step * 0.5 && guard < 24) {
      ticks.push(Math.round(v / step) * step);
      v += step;
      guard++;
    }
    return { min: nmin, max: nmax, step: step, ticks: ticks };
  }

  /* Catmull-Rom spline through the points, expressed as cubic beziers */
  function smoothPath(points) {
    if (points.length < 2) return '';
    var d = 'M' + points[0][0] + ',' + points[0][1];
    for (var i = 0; i < points.length - 1; i++) {
      var p0 = points[i - 1] || points[i];
      var p1 = points[i];
      var p2 = points[i + 1];
      var p3 = points[i + 2] || p2;
      var c1x = p1[0] + (p2[0] - p0[0]) / 6;
      var c1y = p1[1] + (p2[1] - p0[1]) / 6;
      var c2x = p2[0] - (p3[0] - p1[0]) / 6;
      var c2y = p2[1] - (p3[1] - p1[1]) / 6;
      d += ' C' + c1x + ',' + c1y + ' ' + c2x + ',' + c2y + ' ' + p2[0] + ',' + p2[1];
    }
    return d;
  }

  /* 1 SVG unit === 1 CSS pixel, so axis text and strokes keep their real size on phones. */
  function chartWidth(container) {
    var measured = container.clientWidth || 0;
    return Math.max(280, Math.round(measured) || 600);
  }

  function markWidth(container) {
    var w = Math.round(container.clientWidth || 0);
    if (w) container.setAttribute('data-chart-width', String(w));
  }

  /* Re-render on container resize; the width guard + debounce keep it loop-free. */
  function watchWidth(container, render) {
    function run() {
      render();
      markWidth(container);
    }
    var lastSeen = function () {
      return parseFloat(container.getAttribute('data-chart-width')) || 0;
    };
    /* Seed the guard so the observer's initial pass does not re-render (and restart animations). */
    if (!lastSeen()) markWidth(container);
    if (typeof ResizeObserver === 'function') {
      var timer = null;
      new ResizeObserver(function (entries) {
        var next = Math.round(entries[0].contentRect.width);
        if (!next) return;
        if (Math.abs(next - lastSeen()) < 12) return;
        if (timer) clearTimeout(timer);
        timer = setTimeout(function () { timer = null; run(); }, 140);
      }).observe(container);
      return;
    }
    var ftimer = null;
    window.addEventListener('resize', function () {
      if (ftimer) clearTimeout(ftimer);
      ftimer = setTimeout(function () {
        ftimer = null;
        var next = Math.round(container.clientWidth || 0);
        if (!next) return;
        if (Math.abs(next - lastSeen()) < 12) return;
        run();
      }, 150);
    });
  }

  /* Remember the last render options so theme/resize re-renders keep the data */
  function staticOpts(el) {
    var base = (el && el._arioChartOpts) || {};
    var copy = {};
    for (var key in base) {
      if (Object.prototype.hasOwnProperty.call(base, key)) copy[key] = base[key];
    }
    copy.__static = true;
    return copy;
  }

  function remember(el, type) {
    if (!el) return;
    el._arioChartType = type;
    if (registered.indexOf(el) === -1) registered.push(el);
  }

  /* ----------------------------------------------------------- tooltip */

  function tooltipFor(container) {
    var tip = container.querySelector('.chart-tooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'chart-tooltip';
      tip.setAttribute('aria-hidden', 'true');
      try {
        if (getComputedStyle(container).position === 'static') container.style.position = 'relative';
      } catch (e) { container.style.position = 'relative'; }
      container.appendChild(tip);
    }
    return tip;
  }

  function placeTooltip(container, tip, html, x, y) {
    tip.innerHTML = html;
    tip.classList.add('is-on');
    var cw = container.clientWidth || 0;
    var ch = container.clientHeight || 0;
    var tw = tip.offsetWidth || 0;
    var th = tip.offsetHeight || 0;
    var left = x;
    if (cw) left = Math.max(tw / 2 + 4, Math.min(cw - tw / 2 - 4, left));
    var top = y - th - 16;
    if (top < 0) top = y + 16;
    if (ch) top = Math.max(0, Math.min(top, ch - th - 4));
    tip.style.left = left + 'px';
    tip.style.top = top + 'px';
  }

  function swatch(color) {
    return '<i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:' + color + ';margin-inline-end:6px"></i>';
  }

  /* -------------------------------------------------------- line chart */

  function line(container, options) {
    if (!container) return;
    var opts = options || {};
    var isStatic = !!opts.__static;
    var labels = opts.labels || parseList(container.getAttribute('data-labels'));
    var values = opts.values || parseNumbers(container.getAttribute('data-values'));
    var secondary = opts.secondary || opts.secondaryValues || parseNumbers(container.getAttribute('data-secondary-values'));
    var secondaryLabel = opts.secondaryLabel || container.getAttribute('data-secondary-label') || '';
    var primaryLabel = opts.primaryLabel || container.getAttribute('data-primary-label') || '';
    if (!values.length) return;
    if (secondary.length > values.length) secondary = secondary.slice(0, values.length);

    var colors = themeColors();
    var width = chartWidth(container);
    var height = width < 460 ? 172 : 220;
    var padTop = 24;
    var padBottom = 34;
    var plotLeft = 14;
    var gutter = 58;
    var plotRight = Math.max(plotLeft + 120, width - gutter);
    var bottom = height - padBottom;

    var all = values.concat(secondary);
    var dataMax = Math.max.apply(null, all);
    var dataMin = Math.min.apply(null, all);
    if (!(dataMax > dataMin)) dataMax = dataMin + (dataMin ? Math.abs(dataMin) * 0.2 : 1);
    var scale = niceScale(dataMin, dataMax, 5);
    var smin = scale.min;
    var smax = scale.max;
    var sspan = smax - smin || 1;

    function yOf(value) {
      return bottom - ((value - smin) / sspan) * (bottom - padTop);
    }

    var step = values.length > 1 ? (plotRight - plotLeft) / (values.length - 1) : 0;
    function xOf(index) {
      return values.length > 1 ? plotLeft + step * index : (plotLeft + plotRight) / 2;
    }
    function toPoints(list) {
      return list.map(function (value, index) { return [xOf(index), yOf(value)]; });
    }

    var points = toPoints(values);
    var secondaryPoints = secondary.length ? toPoints(secondary) : [];
    var primaryPath = smoothPath(points);
    var secondaryPath = smoothPath(secondaryPoints);
    var areaPath = primaryPath
      ? primaryPath + ' L' + points[points.length - 1][0] + ',' + bottom + ' L' + points[0][0] + ',' + bottom + ' Z'
      : '';
    var id = 'ario-chart-' + (++uid);

    /* Y axis: gridlines + value labels parked in the right-hand (RTL start) gutter */
    var grid = '';
    var tickDecimals = (scale.step < 1 || scale.step % 1) ? 1 : 0;
    for (var g = 0; g < scale.ticks.length; g++) {
      var gy = yOf(scale.ticks[g]);
      grid += '<line class="chart-grid-line" x1="' + plotLeft + '" y1="' + gy + '" x2="' + plotRight + '" y2="' + gy + '"></line>';
      grid += '<text class="chart-axis-label" x="' + (plotRight + 29) + '" y="' + (gy + 4) + '" text-anchor="middle">' + escapeHTML(toFa(scale.ticks[g], tickDecimals)) + '</text>';
    }

    /* X axis: smart skipping + clamped anchoring so labels never overflow */
    var maxLabelW = 0;
    var li;
    for (li = 0; li < labels.length; li++) maxLabelW = Math.max(maxLabelW, textWidth(labels[li], 11));
    var capacity = Math.max(2, Math.floor((plotRight - plotLeft + 24) / (maxLabelW + 16)));
    var count = Math.min(labels.length, capacity);
    var show = {};
    if (count >= labels.length) {
      for (li = 0; li < labels.length; li++) show[li] = true;
    } else {
      for (li = 0; li < count; li++) {
        show[Math.round((li * (labels.length - 1)) / (count - 1 || 1))] = true;
      }
    }
    var xLabels = '';
    for (li = 0; li < labels.length; li++) {
      if (!show[li]) continue;
      var lx = xOf(li);
      var half = Math.min(textWidth(labels[li], 11) / 2, width / 3);
      lx = Math.max(half + 2, Math.min(width - half - 2, lx));
      xLabels += '<text class="chart-axis-label" x="' + lx + '" y="' + (height - 12) + '" text-anchor="middle">' + escapeHTML(labels[li]) + '</text>';
    }

    var dots = points.map(function (point, index) {
      return '<circle class="chart-dot" cx="' + point[0] + '" cy="' + point[1] + '" r="3.6" style="opacity:0;transition:opacity var(--dur-2) var(--ease)"></circle>';
    }).join('');
    var secondaryDots = secondaryPoints.map(function (point) {
      return '<circle class="chart-dot chart-dot--secondary" cx="' + point[0] + '" cy="' + point[1] + '" r="3" style="opacity:0;transition:opacity var(--dur-2) var(--ease)"></circle>';
    }).join('');
    var hits = points.map(function (point, index) {
      var desc = escapeHTML((labels[index] != null ? labels[index] : '') + ': ' + toFa(values[index], 1));
      return '<circle class="chart-hit" cx="' + point[0] + '" cy="' + point[1] + '" r="15" fill="transparent" tabindex="0" focusable="true" role="img" aria-label="' + desc + '"></circle>';
    }).join('');

    var legend = '';
    if (primaryLabel || secondaryLabel) {
      legend = '<div class="chart-legend">' +
        (primaryLabel ? '<span><i class="legend-dot"></i>' + escapeHTML(primaryLabel) + '</span>' : '') +
        (secondaryLabel && secondary.length ? '<span><i class="legend-dot legend-dot--secondary"></i>' + escapeHTML(secondaryLabel) + '</span>' : '') +
        '</div>';
    }

    container.innerHTML =
      '<svg viewBox="0 0 ' + width + ' ' + height + '" role="img" aria-label="' + escapeHTML(primaryLabel || 'نمودار روند') + '">' +
      '<defs><linearGradient id="' + id + '" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="' + colors.accent + '" stop-opacity="0.30"></stop>' +
      '<stop offset="100%" stop-color="' + colors.accent + '" stop-opacity="0"></stop>' +
      '</linearGradient></defs>' +
      grid + xLabels +
      (areaPath ? '<path class="chart-area" d="' + areaPath + '" fill="url(#' + id + ')"></path>' : '') +
      '<line class="chart-guide" x1="0" y1="0" x2="0" y2="0" style="opacity:0;transition:opacity var(--dur-1) var(--ease);stroke:' + colors.accent + ';stroke-width:1;stroke-dasharray:3 4"></line>' +
      (secondaryPath ? '<path class="chart-line chart-line--secondary" d="' + secondaryPath + '"></path>' : '') +
      (primaryPath ? '<path class="chart-line" d="' + primaryPath + '"></path>' : '') +
      dots + secondaryDots + hits +
      '</svg>' + legend;
    markWidth(container);

    var svg = container.querySelector('svg');
    var guide = container.querySelector('.chart-guide');
    var dotEls = svg.querySelectorAll('.chart-dot:not(.chart-dot--secondary)');
    var sdotEls = svg.querySelectorAll('.chart-dot--secondary');
    var hitEls = svg.querySelectorAll('.chart-hit');
    var tip = tooltipFor(container);
    var activeIndex = -1;

    function armDraw(pathEl) {
      if (!pathEl || isStatic || reducedMotion()) return;
      pathEl.classList.add('is-drawing');
      pathEl.setAttribute('pathLength', '1');
      var cleared = false;
      var done = function () {
        if (cleared) return;
        cleared = true;
        pathEl.classList.remove('is-drawing');
        pathEl.removeAttribute('pathLength');
      };
      pathEl.addEventListener('animationend', done);
      window.setTimeout(done, 1500);
    }
    armDraw(svg.querySelector('.chart-line:not(.chart-line--secondary)'));
    armDraw(svg.querySelector('.chart-line--secondary'));

    function showAt(index) {
      var p = points[index];
      var html = '<div style="opacity:.7;font-weight:500">' + escapeHTML(labels[index] != null ? labels[index] : '') + '</div>';
      html += '<div>' + swatch(colors.accent) + escapeHTML(primaryLabel || 'مقدار') + ' <b>' + toFa(values[index], 1) + '</b></div>';
      if (secondaryPoints.length && secondaryPoints[index]) {
        html += '<div>' + swatch(colors.series2) + escapeHTML(secondaryLabel || 'سری دوم') + ' <b>' + toFa(secondary[index], 1) + '</b></div>';
      }
      var svgRect = svg.getBoundingClientRect();
      var cRect = container.getBoundingClientRect();
      var sx = svgRect.width ? svgRect.width / width : 1;
      placeTooltip(container, tip, html, (svgRect.left - cRect.left) + p[0] * sx, (svgRect.top - cRect.top) + p[1] * sx);
    }

    function activate(index) {
      if (index < 0 || index >= points.length) return;
      if (activeIndex !== index) {
        for (var k = 0; k < dotEls.length; k++) {
          var on = k === index;
          dotEls[k].classList.toggle('is-active', on);
          dotEls[k].style.opacity = on ? '1' : '0';
        }
        for (var j = 0; j < sdotEls.length; j++) sdotEls[j].style.opacity = j === index ? '1' : '0';
        if (guide) {
          guide.setAttribute('x1', points[index][0]);
          guide.setAttribute('x2', points[index][0]);
          guide.setAttribute('y1', padTop);
          guide.setAttribute('y2', bottom);
          guide.style.opacity = '0.55';
        }
        activeIndex = index;
      }
      showAt(index);
    }

    function hideTip() {
      activeIndex = -1;
      tip.classList.remove('is-on');
      if (guide) guide.style.opacity = '0';
      for (var k = 0; k < dotEls.length; k++) {
        dotEls[k].classList.remove('is-active');
        dotEls[k].style.opacity = '0';
      }
      for (var j = 0; j < sdotEls.length; j++) sdotEls[j].style.opacity = '0';
    }

    svg.addEventListener('pointermove', function (evt) {
      var rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      var localX = (evt.clientX - rect.left) * (width / rect.width);
      var idx = step ? Math.round((localX - plotLeft) / step) : 0;
      if (idx < 0) idx = 0;
      if (idx > points.length - 1) idx = points.length - 1;
      activate(idx);
    });
    svg.addEventListener('pointerleave', hideTip);

    Array.prototype.forEach.call(hitEls, function (hit, index) {
      hit.addEventListener('focus', function () { activate(index); });
      hit.addEventListener('blur', hideTip);
      hit.addEventListener('keydown', function (evt) {
        var next = -1;
        if (evt.key === 'ArrowRight' || evt.key === 'ArrowDown') next = index + 1;
        else if (evt.key === 'ArrowLeft' || evt.key === 'ArrowUp') next = index - 1;
        else if (evt.key === 'Home') next = 0;
        else if (evt.key === 'End') next = hitEls.length - 1;
        if (next >= 0 && next < hitEls.length) {
          evt.preventDefault();
          hitEls[next].focus();
        }
      });
    });

    container._arioChartOpts = {
      labels: labels,
      values: values,
      secondary: secondary,
      primaryLabel: primaryLabel,
      secondaryLabel: secondaryLabel
    };
    remember(container, 'line');
  }

  /* --------------------------------------------------------- bar chart */

  function bars(container, options) {
    if (!container) return;
    var opts = options || {};
    var labels = opts.labels || parseList(container.getAttribute('data-labels'));
    var values = opts.values || parseNumbers(container.getAttribute('data-values'));
    var highlight = opts.highlight != null ? opts.highlight : parseInt(container.getAttribute('data-highlight') || '-1', 10);
    var suffix = container.getAttribute('data-suffix') || '';
    if (!values.length) return;
    var fixedMax = opts.max != null ? opts.max : parseFloat(container.getAttribute('data-max'));
    var max = fixedMax > 0 ? fixedMax : (Math.max.apply(null, values) || 1);
    var showValues = opts.showValues != null ? !!opts.showValues : container.hasAttribute('data-show-values');
    var isStatic = !!opts.__static;
    var colors = themeColors();

    var columns = values.map(function (value, index) {
      var heightPct = Math.max(6, Math.round((value / max) * 100));
      if (showValues) heightPct = Math.min(heightPct, 78);
      var isHighlight = index === highlight;
      var label = labels[index] != null ? labels[index] : '';
      var shown = toFa(value, 1) + suffix;
      var style = 'height:' + heightPct + '%;';
      style += isStatic ? 'animation:none;' : 'animation-delay:' + (index * 70) + 'ms;';
      style += 'transition:filter var(--dur-2) var(--ease), translate var(--dur-2) var(--ease)';
      var valueSpan = showValues
        ? '<span class="chart-bar-value" style="font-size:10.5px;font-weight:700;line-height:1;color:' +
          (isHighlight ? 'var(--tick-ink)' : 'var(--accent-text)') + '">' + escapeHTML(shown) + '</span>'
        : '';
      return '<div class="chart-bar-col">' + valueSpan +
        '<span class="chart-bar' + (isHighlight ? ' chart-highlight' : '') + '" style="' + style +
        '" tabindex="0" role="img" aria-label="' + escapeHTML(label + ': ' + shown) + '"></span>' +
        '<span class="chart-bar-label">' + escapeHTML(label) + '</span>' +
        '</div>';
    }).join('');

    container.innerHTML = '<div class="chart-bars" role="img" aria-label="' + escapeHTML(opts.label || 'نمودار ستونی') + '">' + columns + '</div>';

    var tip = tooltipFor(container);
    var barEls = container.querySelectorAll('.chart-bar');
    Array.prototype.forEach.call(barEls, function (bar, index) {
      function show() {
        var label = labels[index] != null ? labels[index] : '';
        var html = '<div style="opacity:.7;font-weight:500">' + escapeHTML(label) + '</div>' +
          '<div>' + swatch(index === highlight ? colors.series2 : colors.accent) + '<b>' + escapeHTML(toFa(values[index], 1) + suffix) + '</b></div>';
        var cRect = container.getBoundingClientRect();
        var bRect = bar.getBoundingClientRect();
        placeTooltip(container, tip, html, bRect.left - cRect.left + bRect.width / 2, bRect.top - cRect.top);
        bar.style.translate = '0 -4px';
      }
      function hide() {
        tip.classList.remove('is-on');
        bar.style.translate = '';
      }
      bar.addEventListener('pointerenter', show);
      bar.addEventListener('pointerleave', hide);
      bar.addEventListener('focus', show);
      bar.addEventListener('blur', hide);
    });

    container._arioChartOpts = {
      labels: labels,
      values: values,
      highlight: highlight,
      showValues: showValues,
      max: fixedMax,
      label: opts.label
    };
    remember(container, 'bars');
  }

  /* ------------------------------------------------------- ring / donut */

  function ring(el) {
    if (!el) return;
    var percent = parseFloat(el.getAttribute('data-ring')) || 0;
    percent = Math.min(100, Math.max(0, percent));
    var circle = el.querySelector('[data-ring-progress]');
    if (!circle) return;
    remember(el, 'ring');
    var radius = parseFloat(circle.getAttribute('r')) || 54;
    var circumference = 2 * Math.PI * radius;
    var offset = circumference - (percent / 100) * circumference;
    circle.setAttribute('stroke-dasharray', String(circumference));
    var center = el.querySelector('[data-ring-percent]');
    if (center) center.textContent = toFa(Math.round(percent)) + '٪';
    if (reducedMotion()) {
      circle.setAttribute('stroke-dashoffset', String(offset));
      return;
    }
    circle.setAttribute('stroke-dashoffset', String(circumference));
    circle.style.transition = 'stroke-dashoffset .7s var(--ease)';
    window.requestAnimationFrame(function () {
      window.setTimeout(function () {
        circle.setAttribute('stroke-dashoffset', String(offset));
      }, 40);
    });
  }

  /* ------------------------------------------------------------ skeleton */

  function withSkeleton(el, render) {
    if (el.getAttribute('data-chart-skeleton') === 'off') { render(); return; }
    var height = el.getBoundingClientRect().height;
    if (!el.dataset.chartHeight && height > 40) el.dataset.chartHeight = String(Math.round(height));
    el.style.minHeight = (el.dataset.chartHeight || 220) + 'px';
    var sk = document.createElement('div');
    sk.className = 'skeleton chart-skeleton';
    sk.style.height = (el.dataset.chartHeight || 220) + 'px';
    sk.setAttribute('aria-hidden', 'true');
    el.appendChild(sk);
    window.requestAnimationFrame(function () {
      window.setTimeout(function () {
        if (sk.parentNode) sk.parentNode.removeChild(sk);
        el.removeAttribute('aria-busy');
        render();
      }, 90);
    });
  }

  /* ----------------------------------------------------------- bootstrap */

  function initAll(root) {
    var scope = root || document;
    Array.prototype.forEach.call(scope.querySelectorAll('[data-line-chart]'), function (el) {
      if (el.getAttribute('data-chart-ready') === 'true') return;
      el.setAttribute('aria-busy', 'true');
      withSkeleton(el, function () { line(el); });
      watchWidth(el, function () { line(el, staticOpts(el)); });
      el.setAttribute('data-chart-ready', 'true');
    });
    Array.prototype.forEach.call(scope.querySelectorAll('[data-bar-chart]'), function (el) {
      if (el.getAttribute('data-chart-ready') === 'true') return;
      el.setAttribute('aria-busy', 'true');
      withSkeleton(el, function () { bars(el); });
      watchWidth(el, function () { bars(el, staticOpts(el)); });
      el.setAttribute('data-chart-ready', 'true');
    });
    Array.prototype.forEach.call(scope.querySelectorAll('[data-ring]'), function (el) { ring(el); });
  }

  /* Theme changes: re-render charts that embed resolved colors (debounced, prunes detached nodes) */
  function rerenderForTheme() {
    if (themeTimer) window.clearTimeout(themeTimer);
    themeTimer = window.setTimeout(function () {
      themeTimer = null;
      for (var i = registered.length - 1; i >= 0; i--) {
        var el = registered[i];
        if (!el || !document.documentElement.contains(el)) {
          registered.splice(i, 1);
          continue;
        }
        var type = el._arioChartType;
        if (type === 'line') line(el, staticOpts(el));
        else if (type === 'bars') bars(el, staticOpts(el));
        else if (type === 'ring') ring(el);
      }
    }, 160);
  }

  document.addEventListener('ario:themechange', rerenderForTheme);
  try {
    if (typeof MutationObserver === 'function') {
      new MutationObserver(rerenderForTheme).observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-theme']
      });
    }
  } catch (e) {}

  window.ArioCharts = { line: line, bars: bars, ring: ring, init: initAll };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { initAll(document); });
  } else {
    initAll(document);
  }
})();
