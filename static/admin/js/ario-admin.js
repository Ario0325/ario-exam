/* Ario admin theme — small interactions: theme toggle, sidebar drawer,
   user menu, live nav filter, mobile filter drawer and toast dismissal. */
(function () {
  'use strict';

  var root = document.documentElement;
  var body = document.body;

  function qs(selector, ctx) {
    return (ctx || document).querySelector(selector);
  }
  function qsa(selector, ctx) {
    return Array.prototype.slice.call((ctx || document).querySelectorAll(selector));
  }

  /* ---------------------------------------------------------- theme toggle */
  function applyTheme(theme) {
    root.setAttribute('data-theme', theme);
    var meta = qs('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#070C18' : '#0B1530');
    try {
      localStorage.setItem('ario-theme', theme);
    } catch (e) {
      /* storage disabled — the theme still applies for this page */
    }
  }
  var themeBtn = qs('[data-adm-theme-toggle]');
  if (themeBtn) {
    themeBtn.addEventListener('click', function () {
      applyTheme(root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
    });
  }

  /* ------------------------------------------------------ overlays/drawers */
  var shell = qs('#container');
  var scrim = qs('[data-adm-scrim]');
  var sidebarToggle = qs('[data-adm-sidebar-toggle]');
  var filterToggle = qs('[data-adm-filter-toggle]');
  var filterScrim = qs('[data-adm-filter-scrim]');
  var changelist = qs('#changelist');

  function setSidebar(open) {
    if (!shell) return;
    shell.classList.toggle('is-sidebar-open', open);
    if (scrim) scrim.hidden = !open;
    if (sidebarToggle) sidebarToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    body.style.overflow = open ? 'hidden' : '';
  }

  function setFilters(open) {
    if (!changelist) return;
    changelist.classList.toggle('is-filter-open', open);
    if (filterScrim) filterScrim.hidden = !open;
    if (filterToggle) filterToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    body.style.overflow = open ? 'hidden' : '';
  }

  function closeOverlays() {
    setSidebar(false);
    setFilters(false);
  }

  if (sidebarToggle) {
    sidebarToggle.addEventListener('click', function () {
      setSidebar(!(shell && shell.classList.contains('is-sidebar-open')));
    });
  }
  if (scrim) {
    scrim.addEventListener('click', function () {
      setSidebar(false);
    });
  }
  if (filterToggle) {
    filterToggle.addEventListener('click', function () {
      setFilters(!(changelist && changelist.classList.contains('is-filter-open')));
    });
  }
  if (filterScrim) {
    filterScrim.addEventListener('click', function () {
      setFilters(false);
    });
  }
  qsa('[data-adm-filter-close]').forEach(function (button) {
    button.addEventListener('click', function () {
      setFilters(false);
    });
  });

  /* ------------------------------------------------------------- user menu */
  var userMenu = qs('[data-adm-menu]');
  function setMenu(open) {
    if (!userMenu) return;
    var toggle = qs('[data-adm-menu-toggle]', userMenu);
    var panel = qs('[data-adm-menu-panel]', userMenu);
    userMenu.classList.toggle('is-open', open);
    if (panel) panel.hidden = !open;
    if (toggle) toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (userMenu) {
    var menuToggle = qs('[data-adm-menu-toggle]', userMenu);
    if (menuToggle) {
      menuToggle.addEventListener('click', function (event) {
        event.stopPropagation();
        setMenu(!userMenu.classList.contains('is-open'));
      });
    }
    document.addEventListener('click', function (event) {
      if (userMenu.classList.contains('is-open') && !userMenu.contains(event.target)) {
        setMenu(false);
      }
    });
  }
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      setMenu(false);
      closeOverlays();
    }
  });
  window.addEventListener('resize', function () {
    if (window.innerWidth > 1024) closeOverlays();
  });

  /* ------------------------------------------------------------ nav filter */
  var navFilter = qs('[data-adm-nav-filter]');
  if (navFilter) {
    var groups = qsa('[data-adm-nav-group]');
    var navEmpty = qs('[data-adm-nav-empty]');
    navFilter.addEventListener('input', function () {
      var term = navFilter.value.trim().toLowerCase();
      var anyVisible = false;
      groups.forEach(function (group) {
        var titleEl = qs('.adm-nav__title', group);
        var title = titleEl ? titleEl.textContent.toLowerCase() : '';
        var groupHit = term === '' || title.indexOf(term) !== -1;
        var shown = 0;
        qsa('[data-adm-nav-item]', group).forEach(function (item) {
          var visible = term === '' || groupHit || item.textContent.toLowerCase().indexOf(term) !== -1;
          item.hidden = !visible;
          if (visible) shown += 1;
        });
        group.hidden = shown === 0;
        if (shown > 0) anyVisible = true;
      });
      if (navEmpty) navEmpty.hidden = term === '' || anyVisible;
    });
  }

  /* ----------------------------------------------------------- toast close */
  function dismissToast(item) {
    if (item.classList.contains('is-leaving')) return;
    item.classList.add('is-leaving');
    window.setTimeout(function () {
      if (item.parentNode) item.parentNode.removeChild(item);
    }, 320);
  }
  qsa('[data-adm-toasts] li').forEach(function (item) {
    var timer = window.setTimeout(function () {
      dismissToast(item);
    }, 9000);
    item.addEventListener('click', function () {
      window.clearTimeout(timer);
      dismissToast(item);
    });
  });
})();
