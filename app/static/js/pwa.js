/* Install as an app.
   1) Before the first paint, marks the page html.pwa-standalone when it runs
      as an installed app (any browser), and html.pwa-ios as well when that
      app is on an iPhone or iPad. css/pwa.css styles only html.pwa-ios: the
      band under the status bar and the taller, wrapping top bar are for
      iOS's home-screen app, not for an app installed from Chrome or Edge on
      a computer or Android, and not for a browser tab.
   2) Registers the service worker (/sw.js) so a browser offers "Install app"
      (Chrome, Edge, Android) or Add to Home Screen (Safari). Only in a secure
      context: https, or localhost. On a plain http address there is nothing
      to register and the app works exactly as before. Never in the desktop
      app: its window at http://127.0.0.1 is a secure context too, but it has
      nothing to install (and the server answers /sw.js there with a 404,
      which also covers a Mac, where pywebview arrives after the page loads).
   3) Keeps <meta name="theme-color"> on the color at the top of the page,
      in the current theme: in a browser tab (and an app installed from
      Chrome or Edge) the top bar's own top color, light or dark; in the
      iPhone and iPad app the band's, the sidebar's navy or the dark bar's
      dark. In the iPhone and iPad app it also keeps --pwa-header-h at the
      top bar's measured height (for the find bar, which sits just below it). */
(function () {
  var root = document.documentElement;
  var nav = window.navigator;
  var standalone = false;
  var ios = false;
  try {
    standalone = !!(nav.standalone ||
      (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches));
    // Safari's navigator.standalone is true in a home-screen app on an
    // iPhone or iPad; Chrome, Edge and Android have no such property and
    // report display-mode alone. An iPad asks for pages as a Mac, so a
    // "Mac" with a touch screen is an iPad (a real Mac has no touch points).
    ios = nav.standalone === true &&
      (/iPhone|iPad|iPod/.test(nav.userAgent || '') || (nav.maxTouchPoints || 0) > 1);
  } catch (e) { /* a browser tab */ }
  if (standalone) root.classList.add('pwa-standalone');
  if (ios) root.classList.add('pwa-ios');

  // The desktop app's window, as desktop_shim.js tells it.
  function desktopApp() {
    return typeof window.pywebview !== 'undefined' || /WebView2/.test(nav.userAgent || '');
  }

  if ('serviceWorker' in navigator && window.isSecureContext && !desktopApp()) {
    window.addEventListener('load', function () {
      if (desktopApp()) return;
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {
        /* the app works the same without it */
      });
    });
  }

  // The top of the page, per theme: dark.css's #topbar top stop in the dark
  // theme everywhere; in the light theme style.css's #topbar top stop, or
  // the iPhone and iPad app's navy band (pwa.css, = the manifest's color).
  var DARK_TOP = '#2a2e38';
  var LIGHT_TOP = ios ? '#003366' : '#e8edf2';
  function syncThemeColor() {
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', root.getAttribute('data-theme') === 'dark' ? DARK_TOP : LIGHT_TOP);
  }
  syncThemeColor();
  if (window.MutationObserver) {
    new MutationObserver(syncThemeColor).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
  }

  if (!ios) return;

  function measure() {
    var bar = document.getElementById('topbar');
    if (bar) root.style.setProperty('--pwa-header-h', Math.round(bar.getBoundingClientRect().height) + 'px');
  }
  function start() {
    var bar = document.getElementById('topbar');
    if (bar && window.ResizeObserver) new ResizeObserver(measure).observe(bar);
    else window.addEventListener('resize', measure);
    measure();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
