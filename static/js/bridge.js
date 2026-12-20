/* Ario Exam — server bridge (CSRF, JSON API, static paths) */
(function () {
  'use strict';

  var Ario = (window.Ario = window.Ario || {});
  var root = document.documentElement;
  var staticBase = root.getAttribute('data-static') || '/static/';

  function getCookie(name) {
    var match = document.cookie.match(new RegExp('(^|;\\s*)' + name + '=([^;]*)'));
    return match ? decodeURIComponent(match[2]) : '';
  }

  Ario.static = function (path) {
    return staticBase + String(path || '').replace(/^\/+/, '');
  };

  Ario.csrfToken = function () {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return getCookie('csrftoken') || (meta ? meta.getAttribute('content') : '');
  };

  Ario.api = function (url, options) {
    options = options || {};
    var method = (options.method || 'GET').toUpperCase();
    var headers = Object.assign({ Accept: 'application/json' }, options.headers || {});
    var body = options.body;

    if (body !== undefined && body !== null && !(body instanceof FormData) && typeof body !== 'string') {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(body);
    }
    if (method !== 'GET' && method !== 'HEAD') {
      headers['X-CSRFToken'] = Ario.csrfToken();
    }

    return fetch(url, {
      method: method,
      headers: headers,
      body: body,
      credentials: 'same-origin'
    }).then(function (response) {
      return response.text().then(function (text) {
        var data = null;
        if (text) {
          try { data = JSON.parse(text); } catch (error) { data = { detail: text }; }
        }
        if (!response.ok) {
          var message = (data && (data.error || data.detail)) || 'درخواست انجام نشد.';
          if (response.status === 401 || response.status === 403) {
            message = message || 'دسترسی به این بخش مجاز نیست.';
          }
          var failure = new Error(message);
          failure.status = response.status;
          failure.data = data;
          throw failure;
        }
        return data;
      });
    });
  };

  Ario.redirect = function (url, delay) {
    window.setTimeout(function () { window.location.href = url; }, delay || 0);
  };
})();
