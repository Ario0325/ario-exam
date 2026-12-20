/* Ario Exam — account settings */
(function () {
  'use strict';

  var Ario = window.Ario || {};
  var $ = Ario.$ || function (sel, ctx) { return (ctx || document).querySelector(sel); };
  var $$ = Ario.$$ || function (sel, ctx) { return Array.prototype.slice.call((ctx || document).querySelectorAll(sel)); };
  var fa = new Intl.NumberFormat('fa-IR');
  var toast = function (type, title, text) { if (Ario.toast) Ario.toast({ type: type, title: title, text: text || '' }); };

  /* ---------- Settings nav scroll spy ---------- */
  var navLinks = $$('[data-settings-link]');
  var navSections = navLinks.map(function (link) {
    return document.getElementById(link.getAttribute('href').slice(1));
  }).filter(Boolean);
  var activeSection = '';

  function setActiveSection(id) {
    if (!id || id === activeSection) return;
    activeSection = id;
    navLinks.forEach(function (link) {
      var active = link.getAttribute('href') === '#' + id;
      link.classList.toggle('is-active', active);
      if (active) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
  }

  if (navSections.length) {
    var navTick = false;
    function syncNav() {
      navTick = false;
      var offset = 110;
      var current = navSections[0].id;
      navSections.forEach(function (section) {
        if (section.getBoundingClientRect().top <= offset) current = section.id;
      });
      var doc = document.documentElement;
      if (window.innerHeight + window.pageYOffset >= doc.scrollHeight - 4) {
        current = navSections[navSections.length - 1].id;
      }
      setActiveSection(current);
    }
    function requestNavSync() {
      if (navTick) return;
      navTick = true;
      window.requestAnimationFrame(syncNav);
    }
    window.addEventListener('scroll', requestNavSync, { passive: true });
    window.addEventListener('resize', requestNavSync);
    navLinks.forEach(function (link) {
      link.addEventListener('click', function () {
        setActiveSection(link.getAttribute('href').slice(1));
      });
    });
    syncNav();
  }

  /* ---------- Profile avatar ---------- */
  var avatarInput = $('[data-avatar-input]');
  var avatarPreview = $('[data-avatar-preview]');
  var avatarNodes = $$('[data-avatar-preview], [data-user-avatar]');
  var avatarInitials = avatarPreview ? avatarPreview.textContent.trim() : '';
  var avatarUrl = null;

  function renderAvatar() {
    avatarNodes.forEach(function (node) {
      if (avatarUrl) {
        var img = node.querySelector('img');
        if (!img) {
          img = document.createElement('img');
          img.alt = '';
          img.style.width = '100%';
          img.style.height = '100%';
          img.style.objectFit = 'cover';
          node.textContent = '';
          node.appendChild(img);
        }
        img.src = avatarUrl;
      } else {
        var current = node.querySelector('img');
        if (current) current.remove();
        node.textContent = avatarInitials;
      }
    });
  }

  if (avatarInput) {
    avatarInput.addEventListener('change', function () {
      var file = avatarInput.files && avatarInput.files[0];
      if (!file) return;
      if (!/^image\/(png|jpeg|webp)$/.test(file.type)) {
        toast('error', 'فرمت تصویر پشتیبانی نمی‌شود', 'فقط PNG، JPG یا WebP انتخاب کن.');
        avatarInput.value = '';
        return;
      }
      if (file.size > 2 * 1024 * 1024) {
        toast('error', 'حجم عکس زیاد است', 'حجم تصویر باید کمتر از ۲ مگابایت باشد.');
        avatarInput.value = '';
        return;
      }
      if (avatarUrl) URL.revokeObjectURL(avatarUrl);
      avatarUrl = URL.createObjectURL(file);
      var removeField = $('#removeAvatar');
      if (removeField) removeField.value = '0';
      renderAvatar();
      toast('success', 'عکس پروفایل انتخاب شد', 'برای ثبت نهایی، تغییرات را ذخیره کن.');
    });
  }

  var avatarRemove = $('[data-avatar-remove]');
  if (avatarRemove) {
    avatarRemove.addEventListener('click', function () {
      if (!avatarUrl) {
        toast('info', 'عکسی برای حذف نیست', 'در حال حاضر عکس پروفایلی ثبت نشده است.');
        return;
      }
      URL.revokeObjectURL(avatarUrl);
      avatarUrl = null;
      if (avatarInput) avatarInput.value = '';
      var removeField = $('#removeAvatar');
      if (removeField) removeField.value = '1';
      renderAvatar();
      toast('success', 'عکس پروفایل حذف شد', 'برای ثبت نهایی، تغییرات را ذخیره کن.');
    });
  }

  /* ---------- Profile form ---------- */
  var profileForm = $('#profileForm');
  var bioField = $('[data-bio]');
  var bioCount = $('[data-bio-count]');

  function updateBioCount() {
    if (bioField && bioCount) bioCount.textContent = fa.format(bioField.value.length) + ' از ۶۰۰';
  }
  if (bioField) {
    bioField.addEventListener('input', updateBioCount);
    updateBioCount();
  }

  if (profileForm) {
    profileForm.addEventListener('submit', function (event) {
      if (!profileForm.checkValidity()) {
        event.preventDefault();
        profileForm.reportValidity();
        return;
      }
      var submit = profileForm.querySelector('[type="submit"]');
      if (submit) {
        submit.disabled = true;
        submit.setAttribute('aria-busy', 'true');
      }
    });
    profileForm.addEventListener('reset', function () {
      window.setTimeout(updateBioCount, 0);
    });
  }

  /* ---------- Theme choice feedback ---------- */
  $$('[data-theme-choice]').forEach(function (input) {
    input.addEventListener('change', function () {
      if (!input.checked) return;
      var labels = { light: 'روشن', dark: 'تاریک', system: 'خودکار' };
      toast('success', 'تم ' + (labels[input.value] || '') + ' فعال شد', 'انتخاب تم در همین مرورگر ذخیره می‌شود.');
    });
  });

  /* ---------- Notification preferences ---------- */
  var prefCount = $('[data-pref-count]');
  var prefToggles = $$('[data-pref-toggle]');
  var prefsForm = $('#prefsForm');

  function updatePrefCount() {
    if (!prefCount) return;
    var active = prefToggles.filter(function (input) { return input.checked; }).length;
    prefCount.textContent = fa.format(active) + ' از ' + fa.format(prefToggles.length) + ' فعال';
  }

  prefToggles.forEach(function (input) {
    input.addEventListener('change', updatePrefCount);
  });
  updatePrefCount();

  if (prefsForm) {
    prefsForm.addEventListener('submit', function () {
      var submit = prefsForm.querySelector('[type="submit"]');
      if (submit) {
        submit.disabled = true;
        submit.setAttribute('aria-busy', 'true');
      }
    });
  }

  /* ---------- Password modal ---------- */
  var passwordForm = $('#passwordForm');
  if (passwordForm) {
    var passwordDialog = passwordForm.closest('dialog');
    var currentPassword = $('#currentPassword');
    var newPassword = $('#newPassword');
    var confirmPassword = $('#confirmPassword');
    var passwordFields = [
      { input: currentPassword, error: $('#currentPasswordError') },
      { input: newPassword, error: $('#newPasswordError') },
      { input: confirmPassword, error: $('#confirmPasswordError') }
    ];

    function clearPasswordError(field) {
      if (!field) return;
      if (field.input) field.input.removeAttribute('aria-invalid');
      if (field.error) {
        field.error.textContent = '';
        field.error.hidden = true;
      }
    }
    function showPasswordError(field, message) {
      if (!field) return;
      if (field.input) field.input.setAttribute('aria-invalid', 'true');
      if (field.error) {
        field.error.textContent = message;
        field.error.hidden = false;
      }
    }

    passwordFields.forEach(function (field) {
      if (!field.input) return;
      field.input.addEventListener('input', function () { clearPasswordError(field); });
    });

    passwordForm.addEventListener('submit', function (event) {
      passwordFields.forEach(clearPasswordError);
      var valid = true;

      if (!currentPassword || !currentPassword.value) {
        showPasswordError(passwordFields[0], 'رمز عبور فعلی را وارد کن.');
        valid = false;
      }
      if (!newPassword || newPassword.value.length < 8) {
        showPasswordError(passwordFields[1], 'رمز جدید باید حداقل ۸ نویسه باشد.');
        valid = false;
      } else if (currentPassword && newPassword.value === currentPassword.value) {
        showPasswordError(passwordFields[1], 'رمز جدید باید با رمز فعلی متفاوت باشد.');
        valid = false;
      }
      if (!confirmPassword || confirmPassword.value !== (newPassword ? newPassword.value : '')) {
        showPasswordError(passwordFields[2], 'تکرار رمز با رمز جدید یکسان نیست.');
        valid = false;
      }

      if (!valid) {
        event.preventDefault();
        var firstInvalid = passwordForm.querySelector('[aria-invalid="true"]');
        if (firstInvalid) firstInvalid.focus();
        return;
      }

      var submit = passwordForm.querySelector('[type="submit"]');
      if (submit) {
        submit.disabled = true;
        submit.setAttribute('aria-busy', 'true');
      }
    });
    passwordForm.addEventListener('reset', function () {
      passwordFields.forEach(clearPasswordError);
    });
    if (passwordDialog) {
      passwordDialog.addEventListener('close', function () {
        passwordForm.reset();
        passwordFields.forEach(clearPasswordError);
      });
    }
  }

  /* ---------- Delete account ---------- */
  var deleteForm = $('#deleteAccountForm');
  if (deleteForm) {
    var deleteConfirm = $('[data-delete-confirm]');
    var deleteSubmit = $('[data-delete-submit]');
    var deleteError = $('#deleteConfirmError');
    var deleteDialog = deleteForm.closest('dialog');

    if (deleteConfirm && deleteSubmit) {
      deleteConfirm.addEventListener('input', function () {
        var matches = deleteConfirm.value.trim() === 'حذف';
        deleteSubmit.disabled = !matches;
        deleteConfirm.removeAttribute('aria-invalid');
        if (deleteError) {
          deleteError.textContent = '';
          deleteError.hidden = true;
        }
      });
    }

    deleteForm.addEventListener('submit', function (event) {
      if (!deleteConfirm || deleteConfirm.value.trim() !== 'حذف') {
        event.preventDefault();
        if (deleteConfirm) deleteConfirm.setAttribute('aria-invalid', 'true');
        if (deleteError) {
          deleteError.textContent = 'برای تأیید، دقیقاً عبارت «حذف» را بنویس.';
          deleteError.hidden = false;
        }
        if (deleteConfirm) deleteConfirm.focus();
        return;
      }
      if (Ario.closeModal) Ario.closeModal(deleteDialog);
    });

    if (deleteDialog) {
      deleteDialog.addEventListener('close', function () {
        deleteForm.reset();
        if (deleteSubmit) deleteSubmit.disabled = true;
        if (deleteConfirm) deleteConfirm.removeAttribute('aria-invalid');
        if (deleteError) {
          deleteError.textContent = '';
          deleteError.hidden = true;
        }
      });
    }
  }

  /* ---------- Clean up object URLs ---------- */
  window.addEventListener('pagehide', function () {
    if (avatarUrl) URL.revokeObjectURL(avatarUrl);
  });
})();
