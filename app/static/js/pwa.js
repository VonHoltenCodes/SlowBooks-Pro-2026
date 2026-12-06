/* Install as an app: registers the service worker (/sw.js) so a browser
   offers "Install app" (Chrome, Edge, Android) or Add to Home Screen
   (Safari). Only in a secure context: https, or localhost. On a plain
   http address (a server reached by its LAN name) there is nothing to
   register and the app works exactly as before. */
(function () {
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {
      /* the app works the same without it */
    });
  });
})();
