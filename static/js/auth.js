/* Ario Exam — auth forms */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

  function toast(type, title, text) {
    if (Ario.toast) Ario.toast({ type: type, title: title, text: text || '' });
  }

  function fieldError(input, message) {
    if (!input) return;
    var field = input.closest('.field');
    var error = field ? field.querySelector('[data-field-error]') : null;
    input.setAttribute('aria-invalid', message ? 'true' : 'false');
    if (error) {
      error.hidden = !message;
      if (message) error.textContent = message;
    }
  }

  function validateEmail(input) {
    var value = (input.value || '').trim();
    if (!value) { fieldError(input, 'ایمیل را وارد کنید.'); return false; }
    if (!emailPattern.test(value)) { fieldError(input, 'ایمیل واردشده معتبر نیست.'); return false; }
    fieldError(input, '');
    return true;
  }

  function firstInvalid(form) {
    return form.querySelector('[aria-invalid="true"]');
  }

  function busy(button, isBusy, label) {
    if (!button) return;
    if (isBusy) {
      button.dataset.originalHtml = button.innerHTML;
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
      button.textContent = label || 'کمی صبر کنید…';
    } else {
      button.disabled = false;
      button.removeAttribute('aria-busy');
      if (button.dataset.originalHtml) {
        button.innerHTML = button.dataset.originalHtml;
        delete button.dataset.originalHtml;
      }
    }
  }

  function go(url) {
    window.setTimeout(function () { location.href = url; }, 550);
  }

  /* ---------- Password strength ---------- */
  var strengthLabels = ['خیلی ضعیف', 'ضعیف', 'متوسط', 'خوب', 'قوی'];

  function scorePassword(value) {
    var score = 0;
    if (value.length >= 8) score++;
    if (value.length >= 12) score++;
    if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score++;
    if (/\d/.test(value)) score++;
    if (/[^A-Za-z0-9]/.test(value)) score++;
    return Math.min(4, score);
  }

  $$('[data-pw-meter]').forEach(function (input) {
    var meter = input.closest('.field') ? input.closest('.field').querySelector('.pw-meter') : null;
    if (!meter) return;
    var label = meter.querySelector('small');
    input.addEventListener('input', function () {
      var value = input.value;
      var score = value ? scorePassword(value) : 0;
      meter.setAttribute('data-score', String(score));
      if (label) label.textContent = value ? strengthLabels[score] : 'قدرت رمز';
    });
  });

  /* ---------- Login ---------- */
  var loginForm = $('[data-login-form]');
  if (loginForm) {
    var emailInput = $('#loginEmail', loginForm);
    var passwordInput = $('#loginPassword', loginForm);
    var remember = $('#rememberMe', loginForm);
    var savedEmail = Ario.storageGet ? Ario.storageGet('ario-remember-email') : null;
    if (savedEmail && emailInput) {
      emailInput.value = savedEmail;
      if (remember) remember.checked = true;
    }

    [emailInput, passwordInput].forEach(function (input) {
      if (!input) return;
      input.addEventListener('input', function () { fieldError(input, ''); });
    });

    loginForm.addEventListener('submit', function (event) {
      var ok = validateEmail(emailInput);
      if (!passwordInput.value) {
        fieldError(passwordInput, 'رمز عبور را وارد کنید.');
        ok = false;
      } else if (passwordInput.value.length < 8) {
        fieldError(passwordInput, 'رمز عبور باید حداقل ۸ نویسه باشد.');
        ok = false;
      } else {
        fieldError(passwordInput, '');
      }

      if (!ok) {
        event.preventDefault();
        var invalid = firstInvalid(loginForm);
        if (invalid) invalid.focus();
        toast('error', 'فرم کامل نیست', 'موارد مشخص‌شده را اصلاح کنید و دوباره تلاش کنید.');
        return;
      }

      if (remember && Ario.storageSet) {
        if (remember.checked) Ario.storageSet('ario-remember-email', emailInput.value.trim());
        else if (Ario.storageRemove) Ario.storageRemove('ario-remember-email');
      }

      busy(loginForm.querySelector('[type="submit"]'), true, 'در حال ورود…');
    });
  }

  /* ---------- Register ---------- */
  var registerForm = $('[data-register-form]');
  if (registerForm) {
    var nameInput = $('#registerName', registerForm);
    var regEmail = $('#registerEmail', registerForm);
    var regPassword = $('#registerPassword', registerForm);
    var confirmPassword = $('#registerConfirm', registerForm);
    var terms = $('#acceptTerms', registerForm);

    [nameInput, regEmail, regPassword, confirmPassword].forEach(function (input) {
      if (!input) return;
      input.addEventListener('input', function () { fieldError(input, ''); });
    });

    registerForm.addEventListener('submit', function (event) {
      var ok = true;

      if (!nameInput.value.trim() || nameInput.value.trim().length < 3) {
        fieldError(nameInput, 'نام و نام خانوادگی را کامل وارد کنید.');
        ok = false;
      } else fieldError(nameInput, '');

      if (!validateEmail(regEmail)) ok = false;

      if (!regPassword.value || regPassword.value.length < 8) {
        fieldError(regPassword, 'رمز عبور باید حداقل ۸ نویسه باشد.');
        ok = false;
      } else if (scorePassword(regPassword.value) < 2) {
        fieldError(regPassword, 'رمز عبور ضعیف است؛ ترکیبی از حروف، عدد و نماد استفاده کنید.');
        ok = false;
      } else fieldError(regPassword, '');

      if (confirmPassword.value !== regPassword.value) {
        fieldError(confirmPassword, 'تکرار رمز عبور با رمز عبور یکسان نیست.');
        ok = false;
      } else fieldError(confirmPassword, '');

      var termsError = registerForm.querySelector('[data-terms-error]');
      if (terms && !terms.checked) {
        if (termsError) termsError.hidden = false;
        ok = false;
      } else if (termsError) {
        termsError.hidden = true;
      }

      if (!ok) {
        event.preventDefault();
        var invalid = firstInvalid(registerForm);
        if (invalid) invalid.focus();
        else if (terms && !terms.checked) terms.focus();
        toast('error', 'ثبت‌نام کامل نشد', 'فیلدهای مشخص‌شده را بررسی کنید.');
        return;
      }

      busy(registerForm.querySelector('[type="submit"]'), true, 'در حال ساخت حساب…');
    });
  }

  /* ---------- Forgot password ---------- */
  var forgotForm = $('[data-forgot-form]');
  if (forgotForm) {
    var forgotEmail = $('#forgotEmail', forgotForm);
    if (forgotEmail) {
      forgotEmail.addEventListener('input', function () { fieldError(forgotEmail, ''); });
    }

    forgotForm.addEventListener('submit', function (event) {
      if (!validateEmail(forgotEmail)) {
        event.preventDefault();
        forgotEmail.focus();
        toast('error', 'ایمیل معتبر نیست', 'نشانی ایمیل حساب خود را درست وارد کنید.');
        return;
      }
      busy(forgotForm.querySelector('[type="submit"]'), true, 'در حال ارسال…');
    });
  }
})();
