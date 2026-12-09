/* Install as an app.
   1) Before the first paint, marks the page html.pwa-standalone when it runs
      as an installed app (css/pwa.css styles only that; a browser tab is
      untouched). Loaded from <head>, not deferred, so the class is set
      before anything is drawn.
   2) Registers the service worker (/sw.js) so a browser offers "Install app"
      (Chrome, Edge, Android) or Add to Home Screen (Safari). Only in a secure
      context: https, or localhost. On a plain http address there is nothing
      to register and the app works exactly as before.
   3) In the installed app: keeps --pwa-header-h at the top bar's measured
      height (for the find bar, which sits just below it) and keeps
      <meta name="theme-color"> on the current theme's top colour. */
(function () {
  var root = document.documentElement;
  var standalone = false;
  try {
    standalone = !!(window.navigator.standalone ||
      (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches));
  } catch (e) { /* a browser tab */ }
  if (standalone) root.classList.add('pwa-standalone');

  if ('serviceWorker' in navigator && window.isSecureContext) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {
        /* the app works the same without it */
      });
    });
  }

  if (!standalone) return;

  function syncThemeColor() {
    var m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute('content', root.getAttribute('data-theme') === 'dark' ? '#2a2e38' : '#003366');
  }
  function measure() {
    var bar = document.getElementById('topbar');
    if (bar) root.style.setProperty('--pwa-header-h', Math.round(bar.getBoundingClientRect().height) + 'px');
  }
  function start() {
    syncThemeColor();
    if (window.MutationObserver) {
      new MutationObserver(syncThemeColor).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    }
    var bar = document.getElementById('topbar');
    if (bar && window.ResizeObserver) new ResizeObserver(measure).observe(bar);
    else window.addEventListener('resize', measure);
    measure();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
