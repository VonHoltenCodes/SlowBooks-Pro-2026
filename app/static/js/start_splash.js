/**
 * The About box is not drawn at start when its terms have been read.
 *
 * #splash is in the page as it arrives, so it was drawn, fading in, until
 * bootstrap.js (the last script of the page) put it away: about a quarter of
 * a second of the About box on every load, seen after a firm sign-in, where
 * the page loads a second time (2.35.0-rc.1 round 2, the Mac's lap). This
 * marks <html> before the first paint when the terms were acknowledged on
 * this computer, and the stylesheet keeps the box undrawn while the mark is
 * on. bootstrap.js takes the mark off once it has decided for itself: it
 * opens the box when the terms are a newer version or the release notes are
 * new, and About opens it any time.
 *
 * Loaded from <head>. ES5 like boot_check.js, and a file of its own on this
 * origin, so script-src 'self' never blocks it.
 */
(function () {
    'use strict';
    try {
        if (window.localStorage.getItem('slowbooks.license_ack') !== null) {
            document.documentElement.className += ' start-splash-seen';
        }
    } catch (e) { /* no storage: the box is drawn, as before */ }
}());
