/* One theme controller shared by the landing page and the dashboard. */
(function () {
  'use strict';

  const STORAGE_KEY = 'vmest-theme';
  const root = document.documentElement;
  const media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function readStoredTheme() {
    try {
      const value = window.localStorage.getItem(STORAGE_KEY);
      return value === 'light' || value === 'dark' ? value : null;
    } catch (_) {
      return null;
    }
  }

  function currentSystemTheme() {
    return media && media.matches ? 'dark' : 'light';
  }

  function updateControls(theme) {
    document.querySelectorAll('#theme, [data-theme-toggle]').forEach((button) => {
      const dark = theme === 'dark';
      button.textContent = dark ? '☀' : '☾';
      button.setAttribute('aria-pressed', String(dark));
      button.setAttribute('aria-label', dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối');
      button.title = dark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối';
    });
  }

  function applyTheme(theme, options) {
    const settings = Object.assign({ persist: true, announce: true }, options);
    const nextTheme = theme === 'dark' ? 'dark' : 'light';
    const previousTheme = root.dataset.vmestTheme || currentSystemTheme();

    root.dataset.vmestTheme = nextTheme;
    root.style.colorScheme = nextTheme;
    if (document.body) document.body.classList.toggle('dark', nextTheme === 'dark');
    updateControls(nextTheme);

    if (settings.persist) {
      try {
        window.localStorage.setItem(STORAGE_KEY, nextTheme);
      } catch (_) {
        // Keep the current page usable when storage is unavailable.
      }
    }

    if (settings.announce && previousTheme !== nextTheme) {
      window.dispatchEvent(new CustomEvent('vmest:themechange', { detail: { theme: nextTheme } }));
    }
  }

  // Set the root attribute before stylesheets paint to prevent a light-mode flash.
  const initialTheme = readStoredTheme() || currentSystemTheme();
  root.dataset.vmestTheme = initialTheme;
  root.style.colorScheme = initialTheme;

  document.addEventListener('DOMContentLoaded', () => {
    if (document.body) document.body.classList.toggle('dark', root.dataset.vmestTheme === 'dark');
    updateControls(root.dataset.vmestTheme || currentSystemTheme());
  }, { once: true });

  document.addEventListener('click', (event) => {
    const button = event.target.closest && event.target.closest('#theme, [data-theme-toggle]');
    if (!button) return;
    event.preventDefault();
    applyTheme(root.dataset.vmestTheme === 'dark' ? 'light' : 'dark');
  });

  window.addEventListener('storage', (event) => {
    if (event.key !== STORAGE_KEY) return;
    applyTheme(event.newValue === 'light' || event.newValue === 'dark' ? event.newValue : currentSystemTheme(), { persist: false });
  });

  if (media && media.addEventListener) {
    media.addEventListener('change', (event) => {
      if (!readStoredTheme()) applyTheme(event.matches ? 'dark' : 'light', { persist: false });
    });
  }

  window.VmestTheme = {
    get: () => root.dataset.vmestTheme || currentSystemTheme(),
    set: (theme) => applyTheme(theme),
    toggle: () => applyTheme(root.dataset.vmestTheme === 'dark' ? 'light' : 'dark')
  };
}());
