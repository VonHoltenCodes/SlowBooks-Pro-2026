/**
 * Desktop (pywebview) shim — only active inside the native desktop window.
 *
 * Problem this solves: the app opens print previews, PDFs, CSV exports and
 * attachments with window.open()/target="_blank". In a browser install the
 * new tab shares the session cookie and everything works. In the desktop
 * shell, pywebview routes "new window" requests to the SYSTEM browser,
 * which has a separate cookie jar — so those URLs came back
 * {"detail":"Not authenticated"}.
 *
 * Three things were tried and rejected before this design:
 *   1. An <iframe> overlay — blocked outright by this app's own
 *      Content-Security-Policy: frame-ancestors 'none' ("This content is
 *      blocked. Contact the site owner to fix the issue.").
 *   2. Handing the raw URL to Python to open in a second native pywebview
 *      window — field-tested and still came back "Not authenticated".
 *      pywebview windows in one process nominally share a WebView2
 *      profile, but a fresh top-level browsing context evidently doesn't
 *      reliably carry the first window's session cookie in practice.
 *   3. Fetching a Content-Disposition: attachment response from this
 *      page's own JS and saving it via createObjectURL + <a download> —
 *      field-tested and the fetch() itself failed ("Failed to fetch")
 *      even though the server logged a normal 200 for the same request.
 *      WebView2 (with ALLOW_DOWNLOADS on, needed for the final save step
 *      below) intercepts "attachment" responses as a native download at
 *      the network layer, regardless of whether the request came from a
 *      real click or a script's fetch() call — the response never reaches
 *      the page's fetch() promise.
 *
 * What actually works: fetch the URL from THIS page's own JavaScript —
 * exactly like the app's normal API calls, which is why those always
 * succeed — then hand the already-fetched content over to Python to
 * display. No second authenticated network request is ever made.
 *   - Every fetch here sends the X-Slowbooks-Desktop header, and the server
 *     answers Content-Disposition: inline instead of attachment for it
 *     (app/main.py), so the fetch() completes normally. A file to save —
 *     anything that is not a page or a PDF: a CSV or IIF export, an
 *     attachment — goes to save_document_file(), which writes it to
 *     Documents/SlowBooks Pro/Reports and says where; createObjectURL +
 *     <a download> is the fallback without the bridge.
 *   - Settings → Backups "Download" skips HTTP entirely — see the
 *     save_backup_file() branch in the click handler below. The backup
 *     file (application/octet-stream, never browser-renderable, so
 *     "inline" wouldn't help) is read straight off disk by Python and
 *     copied to the user's Downloads folder, since the desktop app and
 *     the file are already on the same machine.
 *   - A print or print-preview sheet (a GET under /api/ ending in /print
 *     or /print-preview) opens at a real address (#823): this page asks
 *     the server for a one-time token (POST /api/print-tokens, under this
 *     page's own sign-in, which the sheet inherits), and
 *     open_document_url() opens http://127.0.0.1:<port>/print/<token> in a
 *     new native window. The token is the permission, so the window needs
 *     no cookie (the failure of attempt 2 above); it serves once, within a
 *     minute. The print dialog's footer then prints that short address and
 *     the sheet's title, not the data: string an html= window has, and
 *     relative links and assets in the sheet resolve as in a browser.
 *   - On a Mac a document's Print (a /print-preview sheet: an invoice, an
 *     estimate, a bill, Print all) and a report's Print (a /print sheet
 *     with its PDF beside it, #1040) print the PDF instead
 *     (#1030): WebKit ignores the footer's keep-together rules, so a
 *     document ending near a sheet's foot printed one more sheet with only
 *     its footer, or nothing; WeasyPrint's PDF is right. The PDF is at the
 *     sheet's address with /pdf for /print-preview, and
 *     print_document_pdf() opens the Mac's print panel on it. Windows and
 *     Linux print the sheet as before (Chromium honours the rules).
 *   - Any other HTML response, or a sheet whose address cannot be made, is
 *     handed to open_document_html(), which opens it in a new native
 *     window via pywebview's html= parameter.
 *   - A PDF response is base64-encoded and handed to open_document_pdf(),
 *     which saves it under Documents/SlowBooks Pro and opens it from there
 *     (file:// needs no auth at all) in a window of its own, under a
 *     toolbar with Open in <the PDF app> and Show in folder.
 *
 * Ctrl + / Ctrl - / Ctrl 0 (Cmd on a Mac) and Ctrl + wheel step the Text
 * size setting from here too (text_size.js; see zoomKey below).
 *
 * In a normal browser this file is a no-op, but for
 * window.SlowbooksDesktop.saveFile(), which answers false there.
 */
(function () {
    'use strict';

    // pywebview injects window.pywebview once the window is ready; by the
    // time a user can click anything it's present, so no readiness gating
    // is needed at call time -- only checked defensively below.
    function inDesktopShell() {
        return typeof window.pywebview !== 'undefined'
            || navigator.userAgent.includes('WebView2');
    }

    // The employee self-service portal is a separate cookie-based site meant
    // for the employee's OWN browser. Fetching it here and showing the HTML in
    // a document window (the path every other same-origin _blank link takes)
    // rendered a dashboard whose tabs had no origin to navigate against —
    // "the portal only works on the first tab". Leave those links alone so
    // pywebview hands them to the system browser, which claims the token and
    // gets its own portal cookie.
    function isPortalUrl(url) {
        try {
            return new URL(url, window.location.href).pathname.startsWith('/portal/');
        } catch (e) {
            return false;
        }
    }

    function isSameOrigin(url) {
        try {
            const u = new URL(url, window.location.href);
            return u.origin === window.location.origin;
        } catch (e) {
            return false;
        }
    }

    // The absolute address of a web page that is not this app's own (another
    // site, or the portal); '' for anything else.
    function externalWebUrl(url) {
        try {
            const u = new URL(url, window.location.href);
            if (u.protocol !== 'http:' && u.protocol !== 'https:') return '';
            if (u.origin === window.location.origin && !isPortalUrl(u.href)) return '';
            return u.href;
        } catch (e) {
            return '';
        }
    }

    function filenameFromDisposition(disposition, fallback) {
        if (!disposition) return fallback;
        const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(disposition);
        return match ? decodeURIComponent(match[1]) : fallback;
    }

    function arrayBufferToBase64(buffer) {
        let binary = '';
        const bytes = new Uint8Array(buffer);
        const chunkSize = 32768; // avoid call-stack limits on String.fromCharCode
        for (let i = 0; i < bytes.length; i += chunkSize) {
            binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
        }
        return btoa(binary);
    }

    function saveBlob(blob, filename) {
        const objectUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objectUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(objectUrl); }, 30000);
    }

    // The notice after a save, with Show in folder: where the file is, or the
    // launcher's note when Documents refused it, and that the folder is
    // synced to the cloud when the launcher found that it is (#1708). One
    // with more to read than the path stays longer.
    function sayWhereSaved(result) {
        const synced = result.synced_by
            ? ' This folder is synced to the cloud by ' + result.synced_by + '.' : '';
        const message = (result.note || ('Saved to ' + result.path + (synced ? '.' : ''))) + synced;
        if (typeof toastAction === 'function') {
            toastAction(message, 'Show in folder', function () {
                window.pywebview.api.reveal_path(result.path);
            }, result.note || synced ? 20000 : 10000);
        } else if (typeof toast === 'function') {
            toast(message);
        }
    }

    // Save a file this page already holds through the native bridge: it goes
    // to Documents/SlowBooks Pro/Reports, and a toast says where, with Show
    // in folder. Resolves false when there is no bridge (a browser), so the
    // caller downloads the file itself. Pages that fetch a file themselves
    // (the IIF export) use it as window.SlowbooksDesktop.saveFile.
    // With saveAs the system's Save dialog asks where instead (a report's
    // Save As, #1693); dismissed, nothing is written and nothing is said.
    async function saveFile(blob, name, folder, saveAs) {
        const api = window.pywebview && window.pywebview.api;
        if (!api || !api.save_document_file) return false;
        const buffer = await blob.arrayBuffer();
        const result = saveAs
            ? await api.save_document_file(name, arrayBufferToBase64(buffer), '', true)
            : folder
                ? await api.save_document_file(name, arrayBufferToBase64(buffer), folder)
                : await api.save_document_file(name, arrayBufferToBase64(buffer));
        if (result && result.cancelled) return true;
        if (result && result.success && result.path) {
            sayWhereSaved(result);
        } else if (typeof toast === 'function') {
            toast('Could not save the file: ' + ((result && result.error) || 'unknown error'), 'error');
        }
        return true;
    }
    // Ctrl + / Ctrl - / Ctrl 0 (Cmd on a Mac) change the text size.
    // pywebview's zoomable=True (desktop_launcher.py) only turns on Ctrl +
    // wheel: the Windows release build switches WebView2's browser
    // accelerator keys off, which takes the zoom keys with it, and WKWebView
    // on a Mac has no zoom keys at all. They step through the Text size
    // setting's four sizes (text_size.js, #717), the one setting Settings →
    // My Preferences sets too, so there are not two zooms that multiply.
    // The size is kept per computer and applied from <head> on every page,
    // in a browser too; only the keys and the wheel are the desktop's.
    // A document window (print preview, PDF) is its own page with no shim,
    // so only pywebview's own wheel zoom reaches it.
    function textSize() {
        return window.SlowbooksTextSize || null;
    }

    function readZoom() {
        const sizes = textSize();
        return sizes ? sizes.read() : 100;
    }

    function applyZoom(size) {
        const sizes = textSize();
        return sizes ? sizes.apply(size) : 100;
    }

    function stepZoom(direction) {
        const sizes = textSize();
        if (!sizes) return 100;
        return direction === 0 ? sizes.apply(100) : sizes.step(direction);
    }

    // The keydown handler: true when the key was a zoom key and taken. Only
    // those combos are prevented; Ctrl+= in a text box zooms like anywhere
    // else, and every other key (Ctrl+S, Ctrl+K, plain typing) passes.
    function zoomKey(e) {
        if (!(e.ctrlKey || e.metaKey) || e.altKey || !inDesktopShell()) return false;
        let direction;
        if (e.key === '=' || e.key === '+' || e.code === 'NumpadAdd') direction = 1;
        else if (e.key === '-' || e.key === '_' || e.code === 'NumpadSubtract') direction = -1;
        else if (e.key === '0') direction = 0;
        else return false;
        e.preventDefault();
        stepZoom(direction);
        return true;
    }
    document.addEventListener('keydown', zoomKey, true);

    // Ctrl + wheel (Cmd on a Mac) steps the same size. pywebview's
    // zoomable=True gives WebView2 its own Ctrl + wheel, which zooms the
    // view without touching the setting, and the Cocoa backend never
    // reads the flag at all (2.30.0 gate NEW-186), so the shim takes the
    // wheel on both: one notch (a wheel's 100, or a trackpad's run of
    // small deltas adding up to it) is one size, and the size is kept
    // like the keys'. preventDefault keeps WebView2's own zoom out of it.
    let wheelRun = 0;
    function zoomWheel(e) {
        if (!(e.ctrlKey || e.metaKey) || !inDesktopShell()) return false;
        e.preventDefault();
        wheelRun += e.deltaY || 0;
        if (Math.abs(wheelRun) < 50) return true;
        const direction = wheelRun < 0 ? 1 : -1;
        wheelRun = 0;
        stepZoom(direction);
        return true;
    }
    document.addEventListener('wheel', zoomWheel, { capture: true, passive: false });

    window.SlowbooksDesktop = {
        saveFile: saveFile,
        // a report's PDF or CSV, saved where the person picks (#1693)
        saveAs: function (url) { return openSameOriginUrl(url, true); },
        // the print sheet a URL names, as POST /api/print-tokens takes it,
        // or null (#823)
        printSheet: printSheet,
        // whether this page is in the desktop window: there Ctrl+F (⌘F)
        // finds with the app's search, there being no browser find bar
        // to fall through to (#695)
        inShell: inDesktopShell,
        zoom: { handle: zoomKey, wheel: zoomWheel, apply: applyZoom, read: readZoom },
    };

    // Backups download URLs are handled by save_backup_file() instead of a
    // fetch (see module docstring) -- matched here so the click handler can
    // route them differently before falling into the generic fetch path.
    // A file someone attached (a receipt, a W-4) is a document, not a report:
    // it goes to Documents/SlowBooks Pro/Documents, with invoices, whatever
    // its own name (it went to .../Reports: macbase1, 2.18.0 round 6).
    function attachmentFolder(url) {
        return /\/api\/(attachments\/download|employees\/\d+\/documents)\//.test(url)
            ? 'Documents' : '';
    }

    function backupFilenameFromUrl(url) {
        const m = /\/api\/backups\/download\/([^/?#]+)/.exec(url);
        return m ? decodeURIComponent(m[1]) : null;
    }

    // A print sheet of this app: the server makes one-time addresses for
    // these and nothing else (app/routes/print_tokens.py). A check prints
    // as a PDF on the stock, so /api/checks/print takes the PDF path.
    const PRINT_SHEET_RE = /^\/api(\/[A-Za-z0-9_-]+)+\/(print|print-preview)$/;
    function printSheet(url) {
        try {
            const u = new URL(url, window.location.href);
            if (!PRINT_SHEET_RE.test(u.pathname) || /^\/api\/checks\//.test(u.pathname)) return null;
            return { path: u.pathname, query: u.search.replace(/^\?/, '') };
        } catch (e) {
            return null;
        }
    }

    // Open a print sheet at its one-time address (#823). True when the
    // window opened; false sends the caller down the fetch path, which
    // opens the sheet as before or says what refused it.
    async function openPrintAddress(url) {
        const api = window.pywebview && window.pywebview.api;
        const sheet = printSheet(url);
        if (!sheet || !api || !api.open_document_url) return false;
        let data;
        try {
            const res = await fetch('/api/print-tokens', {
                method: 'POST',
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json', 'X-Slowbooks-Desktop': '1' },
                body: JSON.stringify(sheet),
            });
            if (!res.ok) return false;
            data = await res.json();
        } catch (e) {
            return false;
        }
        if (!data || !data.token) return false;
        const address = window.location.origin + '/print/' + encodeURIComponent(data.token);
        let result;
        try {
            result = await api.open_document_url('SlowBooks Pro 2026', address);
        } catch (e) {
            return false;
        }
        return !!(result && result.success);
    }

    // On a Mac a document's Print prints its saved PDF (#1030): WebKit ignores
    // break-before: avoid and break-inside: avoid, so a document whose last
    // rows ended near a sheet's foot printed one more sheet carrying only
    // its footer, or nothing (2.32.0 gate, NEW-255); the PDF, drawn by
    // WeasyPrint, keeps the footer with the block before it. Every
    // /print-preview sheet has its PDF at /pdf with the same query, and so
    // has every report's /print (#1040: a customer statement prints by a
    // report's path, and still printed a blank sheet). A sheet with no PDF
    // beside it (the Budgets sheets) answers no PDF and prints as before.
    // True when the panel opened; false and the sheet prints as before,
    // which is also how Windows and Linux print (the bridge answers
    // unsupported there, and the PDF is never fetched for them).
    const IS_MAC = /Mac/.test(navigator.platform || '') || /Macintosh/.test(navigator.userAgent || '');
    function documentPdfUrl(url) {
        const sheet = printSheet(url);
        if (!sheet) return null;
        return sheet.path.replace(/\/(print-preview|print)$/, '/pdf') + (sheet.query ? '?' + sheet.query : '');
    }
    async function printDocumentPdf(url) {
        const api = window.pywebview && window.pywebview.api;
        if (!IS_MAC || !api || !api.print_document_pdf) return false;
        const pdfUrl = documentPdfUrl(url);
        if (!pdfUrl) return false;
        let response;
        try {
            response = await fetch(pdfUrl, {
                credentials: 'same-origin',
                headers: { 'X-Slowbooks-Desktop': '1' },
            });
        } catch (e) {
            return false;
        }
        const type = (response.headers.get('Content-Type') || '').toLowerCase();
        if (!response.ok || !type.includes('pdf')) return false;
        const title = filenameFromDisposition(response.headers.get('Content-Disposition') || '', 'document.pdf');
        let result;
        try {
            result = await api.print_document_pdf(title, arrayBufferToBase64(await response.arrayBuffer()));
        } catch (e) {
            return false;
        }
        if (result && result.success) return true;
        if (result && result.error && !result.unsupported && typeof toast === 'function') {
            toast('Could not print the PDF: ' + result.error, 'error');
        }
        return false;
    }

    async function openSameOriginUrl(url, saveAs) {
        if (await printDocumentPdf(url)) return;
        if (await openPrintAddress(url)) return;
        let response;
        try {
            response = await fetch(url, {
                credentials: 'same-origin',
                headers: { 'X-Slowbooks-Desktop': '1' },
            });
        } catch (e) {
            if (typeof toast === 'function') toast('Could not load the document: ' + e.message, 'error');
            return;
        }
        if (!response.ok) {
            // api.js's sentence for the refusal: a 422's list of entries
            // printed as "[object Object]" here.
            const message = typeof API !== 'undefined' && API.responseError
                ? await API.responseError(response, 'Could not load the document')
                : 'Could not load the document (HTTP ' + response.status + ')';
            if (typeof toast === 'function') toast(message, 'error');
            return;
        }

        const disposition = response.headers.get('Content-Disposition') || '';
        const contentType = (response.headers.get('Content-Type') || '').toLowerCase();
        const fallbackName = url.split('/').pop().split('?')[0] || 'download';

        // A page (print preview) opens in a window and a PDF in the viewer;
        // anything else is a file to save — a CSV or IIF export, an
        // attachment (a scanned receipt, a spreadsheet). Every request from
        // here carries the desktop header, so the server answers "inline"
        // (app/main.py) and a file to save can't be told by an "attachment"
        // disposition: only CSVs were, by type, and an image or an .iif fell
        // through to the page branch and showed as garbage text.
        const isPdf = contentType.includes('pdf');
        const isPage = contentType.includes('text/html');
        if (/attachment/i.test(disposition) || (!isPdf && !isPage)) {
            const name = filenameFromDisposition(disposition, fallbackName);
            const blob = await response.blob();
            // Prefer the bridge: it writes to Documents/SlowBooks Pro/Reports
            // and says where, exactly like Save PDF. A blob <a download> is
            // the fallback for a shell without the bridge.
            if (!(await saveFile(blob, name, attachmentFolder(url), saveAs))) saveBlob(blob, name);
            return;
        }

        if (isPdf) {
            const buffer = await response.arrayBuffer();
            const base64 = arrayBufferToBase64(buffer);
            const title = filenameFromDisposition(disposition, fallbackName);
            if (window.pywebview && window.pywebview.api && window.pywebview.api.open_document_pdf) {
                const folder = attachmentFolder(url);
                const result = saveAs
                    ? await window.pywebview.api.open_document_pdf(title, base64, '', true)
                    : folder
                        ? await window.pywebview.api.open_document_pdf(title, base64, folder)
                        : await window.pywebview.api.open_document_pdf(title, base64);
                if (result && result.success && result.path) {
                    // The viewer window has no address bar; tell the user where
                    // the file actually is and offer to open that folder. A
                    // `note` means Documents refused the write and the file
                    // went to the app's data folder instead: say so, at length.
                    sayWhereSaved(result);
                } else if (result && result.error && typeof toast === 'function') {
                    toast('Could not save the PDF: ' + result.error, 'error');
                }
            } else {
                bridgeMissing('save the PDF');
            }
            return;
        }

        // Anything else: an HTML page with no one-time address (see
        // openPrintAddress), shown from the HTML in hand
        const html = await response.text();
        if (window.pywebview && window.pywebview.api && window.pywebview.api.open_document_html) {
            await window.pywebview.api.open_document_html('SlowBooks Pro 2026', html);
        } else {
            bridgeMissing('open the document');
        }
    }

    // A branch that can do nothing must say so. "Click does nothing" cost a
    // full gate round to diagnose (2.9.0, macOS): the bridge object existed
    // but had no methods, and both branches above returned in silence.
    function bridgeMissing(what) {
        const msg = 'The desktop viewer is unavailable: the native bridge (window.pywebview.api) '
            + 'has no methods, so SlowBooks Pro cannot ' + what + '. Restart the app; if it persists, '
            + 'report it with the launcher log.';
        console.error(msg);
        if (typeof toast === 'function') toast(msg, 'error');
    }

    // Liveness check at startup: once pywebview reports ready (or after a
    // grace period if it never does), the api object must carry methods.
    // An empty api is exactly the failure mode that hid for months.
    let bridgeChecked = false;
    function checkBridge() {
        if (bridgeChecked || !inDesktopShell()) return;
        bridgeChecked = true;
        const api = window.pywebview && window.pywebview.api;
        const methods = api ? Object.keys(api).length : 0;
        if (methods === 0) {
            bridgeMissing('save or open documents');
        } else if (window.console && console.debug) {
            console.debug('desktop bridge ready: ' + methods + ' methods');
        }
    }
    window.addEventListener('pywebviewready', checkBridge);
    setTimeout(checkBridge, 8000);

    const realOpen = window.open.bind(window);
    window.open = function (url, target, features) {
        if (url && inDesktopShell() && isSameOrigin(url) && !isPortalUrl(url)) {
            openSameOriginUrl(url);
            return null;
        }
        // Another site's page (Google's sign-in, a state's permit lookup)
        // and the employee portal belong in the system browser. WebView2
        // hands a script's new window there; WKWebView drops it unless it
        // came from a clicked link (2.33.0 gate NEW-296), so the launcher
        // bridge opens it wherever the bridge is there.
        const outside = url && inDesktopShell() ? externalWebUrl(url) : '';
        if (outside && window.pywebview && window.pywebview.api
                && window.pywebview.api.open_external) {
            window.pywebview.api.open_external(outside);
            return null;
        }
        return realOpen(url, target, features);
    };

    // Same treatment for <a target="_blank"> anchors (attachment downloads,
    // employee documents, print-preview links) AND plain <a download>
    // anchors (CSV exports, Settings -> Backups "Download"). Field test
    // showed the latter were NOT handled correctly by WebView2's native
    // download flow -- ALLOW_DOWNLOADS routes them through a fresh request
    // that doesn't carry the session cookie, same underlying problem as
    // the PDF/print-preview 401 this file was written to fix, just via a
    // different link pattern. Both go through the same fetch-then-save
    // path below.
    document.addEventListener('click', function (e) {
        if (!inDesktopShell()) return;
        // A mailto: link (Contact support's Send) is the mail program's,
        // not the web view's: WebView2 hands the scheme to Windows, but
        // WKWebView can't load it and pywebview's delegate lets it drop
        // (2.30.0 gate NEW-185), so the launcher bridge opens it.
        const mail = e.target && e.target.closest
            ? e.target.closest('a[href^="mailto:"]')
            : null;
        if (mail && window.pywebview && window.pywebview.api && window.pywebview.api.open_external) {
            e.preventDefault();
            window.pywebview.api.open_external(mail.href);
            return;
        }
        const a = e.target && e.target.closest
            ? e.target.closest('a[target="_blank"], a[download]')
            : null;
        // A blob: link is a file the page already made (saveBlob's own
        // fallback): the web view downloads it; fetching it back here went
        // round in a circle.
        if (!a || !a.href || /^blob:/i.test(a.href) || !isSameOrigin(a.href)) return;
        if (isPortalUrl(a.href)) {
            // system browser via the launcher bridge when it's there;
            // otherwise fall through to WebView2's new-window handling,
            // which pywebview also routes to the system browser.
            if (window.pywebview && window.pywebview.api && window.pywebview.api.open_external) {
                e.preventDefault();
                window.pywebview.api.open_external(a.href);
            }
            return;
        }
        e.preventDefault();

        const backupFilename = backupFilenameFromUrl(a.href);
        if (backupFilename && window.pywebview && window.pywebview.api
                && window.pywebview.api.save_backup_file) {
            window.pywebview.api.save_backup_file(backupFilename).then(function (result) {
                if (result && result.success) {
                    if (typeof toast === 'function') toast('Saved to Downloads: ' + result.path);
                } else if (typeof toast === 'function') {
                    toast((result && result.error) || 'Could not save the backup', 'error');
                }
            });
            return;
        }

        openSameOriginUrl(a.href);
    }, true);
})();
