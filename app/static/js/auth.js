/**
 * SlowBooks Pro — Auth overlay (Phase 9.7)
 *
 * Injects a full-screen login/setup overlay when the API returns 401, or
 * when /api/auth/status reports first-time setup is needed.
 *
 * Two views:
 *   - login: password only
 *   - setup: full first-run wizard (company info, operator name/email,
 *            defaults, password)
 *
 * The initial view is decided by /api/auth/status. Race-safe: a flurry of
 * 401s from parallel API calls can only ever paint one overlay.
 *
 * On an install with a firm profile (#1961) the status says so, and the
 * overlay asks who you are first (renderFirm below).
 */
(function () {
    "use strict";

    const AUTH_STATUS_URL = "/api/auth/status";
    const AUTH_SETUP_URL = "/api/auth/setup";
    const AUTH_LOGIN_URL = "/api/auth/login";
    const AUTH_COMPANY_URL = "/api/auth/company";
    // The username a company switch carried over (#358): the sign-in screen
    // of the company switched to has it chosen already.
    const SWITCH_USERNAME_KEY = "slowbooks_switch_username";

    const OVERLAY_ID = "auth-overlay";
    const MIN_PASSWORD_LEN = 8;

    // ----- network ---------------------------------------------------------

    async function checkStatus() {
        try {
            const res = await fetch(AUTH_STATUS_URL, {
                credentials: "same-origin",
                // the sign-in screen's own check: only it is told why a
                // sign-in ended, once (W-255)
                headers: { "X-SlowBooks-Sign-In-Screen": "1" },
            });
            if (!res.ok) return { authenticated: false, setup_needed: false };
            return await res.json();
        } catch (e) {
            return { authenticated: false, setup_needed: false };
        }
    }

    async function postJSON(url, body) {
        const res = await fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: "same-origin",
            body: JSON.stringify(body),
        });
        if (!res.ok) {
            let detail = "Request failed";
            try {
                const data = await res.json();
                // A 422 is a list of entries; API.errorMessage turns them into
                // sentences ("Company name must be 200 characters or fewer.")
                // where a bare list used to print "[object Object]".
                // (API is a top-level const in api.js: a shared global
                // binding, not a property of window.)
                detail = typeof API !== "undefined" && typeof API.errorMessage === "function"
                    ? API.errorMessage(data.detail, detail)
                    : (typeof data.detail === "string" ? data.detail : detail);
            } catch (e) {}
            const err = new Error(detail);
            err.status = res.status;
            throw err;
        }
        return res.json();
    }

    // ----- shared chrome ---------------------------------------------------

    function buildShell(innerHTML) {
        const root = document.createElement("div");
        root.id = OVERLAY_ID;
        root.setAttribute(
            "style",
            "position:fixed;inset:0;z-index:99999;background:rgba(0,0,0,0.85);" +
                "display:flex;align-items:flex-start;justify-content:center;" +
                // the margins shrink with Text size (--ui-scale, style.css)
                // so the form, which grows, still fits the window at 150%
                // with Forgot your password? open (#813)
                "padding:calc(48px / var(--ui-scale, 1)) 16px;overflow-y:auto;" +
                "font-family:system-ui,-apple-system,Segoe UI,sans-serif;"
        );
        root.innerHTML = innerHTML;
        return root;
    }

    // The overlay covers the whole window, so Tab stays on it. It used to go
    // on from its last control to what it covers: the splash under first-run
    // Setup, the page under sign-in (2.33.3 round 2, P2-1).
    if (typeof keepFocusOn === "function") {
        keepFocusOn(function () { return document.getElementById(OVERLAY_ID); });
    }

    function inputStyle() {
        return (
            "width:100%;padding:9px 11px;font-size:14px;border:1px solid #ccc;" +
            "border-radius:4px;box-sizing:border-box;"
        );
    }

    function labelStyle() {
        return "display:block;font-size:12px;color:#555;margin:10px 0 4px;font-weight:600;";
    }

    function sectionHeader(text) {
        return (
            '<div style="margin:18px 0 4px;padding-bottom:4px;border-bottom:1px solid #eee;' +
            'font-size:11px;text-transform:uppercase;letter-spacing:0.05em;color:#767676;font-weight:700;">' +
            text +
            "</div>"
        );
    }

    function field(id, label, opts) {
        opts = opts || {};
        const type = opts.type || "text";
        // `required` triggers HTML5 validation; `aria-required` is the
        // semantic flag screen readers consume. Both belong on every
        // required input — keep them in lockstep.
        const required = opts.required ? ' required aria-required="true"' : "";
        const minlength = opts.minlength ? ' minlength="' + opts.minlength + '"' : "";
        const placeholder = opts.placeholder
            ? ' placeholder="' + opts.placeholder + '"'
            : "";
        const autocomplete = opts.autocomplete
            ? ' autocomplete="' + opts.autocomplete + '"'
            : "";
        const value = opts.value ? ' value="' + escapeText(opts.value) + '"' : "";
        // A username is kept as typed: macOS otherwise capitalizes its first
        // letter and autocorrects it ("ownro" was saved as "owner").
        const asTyped = /username/.test(id) || opts.autocomplete === "username"
            ? ' autocapitalize="none" autocorrect="off" spellcheck="false"'
            : "";
        // Asterisk: bold + larger so a quick scan catches it. aria-hidden
        // because the same info is conveyed by aria-required on the input.
        const asterisk = opts.required
            ? ' <span aria-hidden="true" style="color:#a4242b;font-weight:700;font-size:15px;">*</span>'
            : "";
        return (
            '<label for="' +
            id +
            '" style="' +
            labelStyle() +
            '">' +
            label +
            asterisk +
            "</label>" +
            '<input id="' +
            id +
            '" name="' +
            id +
            '" type="' +
            type +
            '"' +
            required +
            minlength +
            placeholder +
            autocomplete +
            asTyped +
            value +
            ' style="' +
            inputStyle() +
            '">'
        );
    }

    function escapeText(text) {
        return String(text)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function row(...cells) {
        return (
            '<div style="display:grid;grid-template-columns:repeat(' +
            cells.length +
            ',1fr);gap:10px;">' +
            cells.map((c) => "<div>" + c + "</div>").join("") +
            "</div>"
        );
    }

    function linkButtonStyle() {
        return (
            "display:inline;background:none;border:0;padding:0;color:#0066cc;" +
            "font-size:13px;cursor:pointer;text-decoration:underline;font-family:inherit;"
        );
    }

    function primaryButtonStyle() {
        return (
            "width:100%;padding:11px;font-size:15px;font-weight:600;" +
            "background:#0066cc;color:#fff;border:0;border-radius:4px;cursor:pointer;"
        );
    }

    function errorBoxStyle() {
        return "color:#c00;font-size:13px;margin-top:10px;min-height:18px;";
    }

    // ----- login view ------------------------------------------------------

    // Server Edition: set from /api/auth/status — when more than one user
    // exists, the login form gains a username field. Single-user installs
    // never see it.
    let multiUser = false;
    let usernames = [];
    // Several companies on one server (#358): the sign-in screen asks which.
    let companies = [];
    // The company's own logo (2.32.0), from /api/auth/status: there only
    // when the company turned "Show the company logo in SlowBooks Pro" on.
    let companyLogo = "";

    function rememberedUsername() {
        try { return sessionStorage.getItem(SWITCH_USERNAME_KEY) || ""; } catch (e) { return ""; }
    }

    function rememberUsername(name) {
        try {
            if (name) sessionStorage.setItem(SWITCH_USERNAME_KEY, name);
            else sessionStorage.removeItem(SWITCH_USERNAME_KEY);
        } catch (e) {}
    }

    function companySelectHTML() {
        if (companies.length < 2) return "";
        const opts = companies.map(function (c) {
            const e = document.createElement("option");
            e.value = c.file; e.textContent = c.name;
            if (c.current) e.setAttribute("selected", "");
            return e.outerHTML;
        }).join("");
        return (
            '<label for="auth-company" style="display:block;font-size:12px;font-weight:600;margin-bottom:4px;">Company</label>' +
            '<select id="auth-company" style="' + inputStyle() + '">' + opts + "</select>" +
            '<div style="height:10px"></div>'
        );
    }

    // Inside the native desktop window the launcher's bridge is present;
    // in a browser (Server Edition) it is not, and the picker does not exist.
    function isDesktopShell() {
        return typeof window.pywebview !== "undefined" && window.pywebview.api
            && typeof window.pywebview.api.show_picker === "function";
    }

    // The desktop app's own window, as /api/auth/status says (`desktop`).
    // The bridge is not always there yet when the sign-in screen is drawn:
    // on macOS pywebview injects it after the page has loaded, so the screen
    // the app starts on never offered "Choose a different company →", and
    // someone in the wrong company had no way back (2.18.0 gate, macbase1
    // NEW-8). The server's word draws the link; a click waits for the bridge.
    let desktopWindow = false;
    // The app's own window on a firm's install (#1961), as the status says
    // (`firm_window`): it serves every company the way a served install
    // does, so there is no list of company files to go back to.
    let firmWindow = false;

    function offersPicker() {
        if (firmWindow) return false;
        return desktopWindow || isDesktopShell();
    }

    function switchCompanyHTML() {
        return (
            '<br><button type="button" id="auth-switch-company" style="' +
            linkButtonStyle() +
            '">Choose a different company →</button>'
        );
    }

    let waitingForBridge = false;

    function openPicker(errBox) {
        if (isDesktopShell()) {
            window.pywebview.api.show_picker();
            return;
        }
        if (waitingForBridge) return; // a second click while waiting
        waitingForBridge = true;
        window.addEventListener("pywebviewready", function () {
            waitingForBridge = false;
            if (isDesktopShell()) window.pywebview.api.show_picker();
        }, { once: true });
        setTimeout(function () {
            if (waitingForBridge && errBox) {
                errBox.textContent = "The company list opens in the SlowBooks Pro window.";
            }
        }, 5000);
    }

    function wireSwitchCompany(overlay) {
        const switchCompany = overlay.querySelector("#auth-switch-company");
        if (!switchCompany) return;
        const errBox = overlay.querySelector("#auth-error");
        switchCompany.addEventListener("click", function () {
            openPicker(errBox);
        });
    }

    // A screen drawn before the bridge arrived, when the server did not say
    // this is the desktop app: add the link now that the bridge is here.
    window.addEventListener("pywebviewready", function () {
        const overlay = document.getElementById(OVERLAY_ID);
        if (!overlay || firmWindow || !isDesktopShell() || overlay.querySelector("#auth-switch-company")) return;
        const linkRow = overlay.querySelector("#auth-link-row");
        if (!linkRow) return;
        linkRow.insertAdjacentHTML("beforeend", switchCompanyHTML());
        wireSwitchCompany(overlay);
    });

    function userSelectHTML() {
        if (!usernames.length) {
            return field("auth-username", "Username", {
                required: true,
                autocomplete: "username",
            });
        }
        const chosen = rememberedUsername();
        const opts = usernames.map(function (u) {
            const e = document.createElement("option");
            e.value = u; e.textContent = u;
            if (u === chosen) e.setAttribute("selected", "");
            return e.outerHTML;
        }).join("");
        return (
            '<label for="auth-username" style="display:block;font-size:12px;font-weight:600;margin-bottom:4px;">Who is signing in?</label>' +
            '<select id="auth-username" required style="' + inputStyle() + '">' + opts + "</select>"
        );
    }

    // The logo of the company this screen signs in to, above its name: an
    // <img> of the address the status gave (the server's own route, which
    // serves nothing but that image), never the image's markup. None when
    // the status gave none: not opted in, no logo, or a company that
    // cannot be opened now. Put away if it fails to load (wireLogin).
    function companyLogoHTML() {
        if (!/^\/api\/auth\/company-logo\?[A-Za-z0-9=&._%-]+$/.test(companyLogo)) return "";
        return (
            '<img id="auth-company-logo" src="' + escapeText(companyLogo) + '" alt="' +
            escapeText(existingCompany.name || "Company logo") + '" ' +
            'style="display:block;width:200px;max-width:100%;height:64px;object-fit:contain;object-position:left center;margin:0 0 12px;">'
        );
    }

    let oidcLabel = "";

    // Why a sign-in through the identity provider came back here: the
    // server's redirect names a reason (routes/oidc.py) and the sentence is
    // ours, so a link someone made up can show nothing else.
    const SSO_SENTENCES = {
        unavailable: "The sign-in provider could not be reached. Try again in a moment, or sign in with a password.",
        failed: "Single sign-on did not finish. Try again, or sign in with a password.",
        denied: "Your account has no access to these books. Ask your administrator for it.",
        restoring: "A backup is being restored. Try again in a moment.",
    };

    // The sentence for this page's address, once: the reason is taken off the
    // address, so a reload or a bookmark does not say it again.
    function takeSsoSentence() {
        const here = window.location;
        if (!here || !/[?&]sso=/.test(here.search || "")) return "";
        const reason = new URLSearchParams(here.search).get("sso");
        window.history.replaceState(window.history.state, "", here.pathname + (here.hash || ""));
        return Object.prototype.hasOwnProperty.call(SSO_SENTENCES, reason) ? SSO_SENTENCES[reason] : "";
    }

    function loginViewHTML() {
        // Name the books: with several companies on one machine, "Unlock
        // SlowBooks" did not say whose password it wanted (explore 2.17.3,
        // macbase1 F2).
        const name = existingCompany.name;
        return (
            '<form id="auth-form" ' +
            'style="background:#fff;color:#111;padding:calc(32px / var(--ui-scale, 1)) 28px;border-radius:8px;' +
            'min-width:340px;max-width:400px;width:100%;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            companyLogoHTML() +
            '<h2 id="auth-title" style="margin:0 0 6px;font-size:20px;">' +
            (name ? "Unlock " + escapeText(name) : "Unlock SlowBooks Pro") +
            "</h2>" +
            '<p style="margin:0 0 20px;color:#555;font-size:13px;line-height:1.5;">' +
            (multiUser
                ? "Sign in to continue."
                : name
                    ? "Enter the password for " + escapeText(name) + " to continue."
                    : "Enter your password to continue.") +
            "</p>" +
            recoveryNoticeHTML() +
            companySelectHTML() +
            (oidcLabel ? '<a class="btn btn-secondary" style="display:block;margin-bottom:14px" href="/api/auth/oidc/login">' + escapeText(oidcLabel) + "</a>" : "") +
            (multiUser ? userSelectHTML() + '<div style="height:10px"></div>' : "") +
            field("auth-password", "Password", {
                type: "password",
                required: true,
                autocomplete: "current-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' +
            primaryButtonStyle() +
            '">Unlock</button>' +
            '<div id="auth-error" style="' +
            errorBoxStyle() +
            '"></div>' +
            '<div style="margin-top:12px;text-align:center;">' +
            '<button type="button" id="auth-forgot" aria-expanded="false" aria-controls="auth-forgot-panel" style="' +
            linkButtonStyle() + '">Forgot your password?</button></div>' +
            '<div id="auth-forgot-panel" hidden style="' + noticeStyle() + 'margin-top:10px;"></div>' +
            '<div id="auth-link-row" style="margin-top:16px;text-align:center;">' +
            (offersPicker() ? switchCompanyHTML() : "") +
            "</div>" +
            "</form>"
        );
    }

    // ----- forgot your password? (#719) -----------------------------------

    // From /api/auth/status: {kind, message, elsewhere?}. kind is "ask_admin"
    // (Server Edition, another administrator), "recovery" (an encrypted
    // desktop file: open it with its recovery key), "reset_here" (a desktop
    // file that is not encrypted) or "recovery_reset" (opened with its
    // recovery key just now). The last two are what the app's own window can
    // do: the status cannot tell that window from a browser at its address
    // (W-125), so the reset is offered only where the launcher's bridge is,
    // and a page without it says `elsewhere` instead. The administrators'
    // names come through the bridge too, never in the status.
    let forgot = null;
    let windowBridge = null;   // a promise of the bridge's api, or of null
    let bridgeWaited = false;  // the one wait for a late bridge is over

    // The launcher's api when this page is the app's own window, else null.
    // The first call waits for a bridge that arrives after the page (macOS);
    // later calls answer at once, and still find one that came later yet.
    function windowCanReset() {
        if (bridgeWaited) return Promise.resolve(bridgeNow("reset_admin_password"));
        if (!windowBridge) {
            windowBridge = bridgeFor("reset_admin_password").then(function (api) {
                bridgeWaited = true;
                return api;
            });
        }
        return windowBridge;
    }

    function noticeStyle() {
        return (
            "padding:10px 12px;background:#eef4ff;border:1px solid #b9cdf2;border-radius:6px;" +
            "color:#1a2b3c;font-size:13px;line-height:1.5;"
        );
    }

    function forgotOffersReset() {
        return !!forgot && (forgot.kind === "reset_here" || forgot.kind === "recovery_reset");
    }

    function resetButtonHTML(id) {
        return (
            '<button type="button" id="' + id + '" style="' + linkButtonStyle() +
            'margin-top:6px;">Set a new administrator password</button>'
        );
    }

    // The notice a company opened with its recovery key shows at once: an
    // empty place in the page, filled when the window's bridge has answered
    // (a browser never sees it).
    function recoveryNoticeHTML() {
        if (!forgot || forgot.kind !== "recovery_reset") return "";
        return '<div id="auth-recovery-notice" hidden style="' + noticeStyle() + 'margin:0 0 14px;"></div>';
    }

    function wireForgot(overlay, onSuccess) {
        const link = overlay.querySelector("#auth-forgot");
        const panel = overlay.querySelector("#auth-forgot-panel");
        const notice = overlay.querySelector("#auth-recovery-notice");
        if (notice && forgot && forgot.kind === "recovery_reset") {
            windowCanReset().then(function (api) {
                if (!api || !notice.isConnected) return;
                notice.innerHTML = escapeText(forgot.message) + "<br>" + resetButtonHTML("auth-reset-open");
                notice.hidden = false;
                notice.querySelector("#auth-reset-open").addEventListener("click", function () {
                    renderReset(onSuccess);
                });
            });
        }
        if (!link || !panel) return;
        const ask = "Ask an administrator to reset it under Settings, Users.";
        const fill = function (offer) {
            let message = (forgot && forgot.message) || ask;
            if (forgotOffersReset() && !offer) message = forgot.elsewhere || ask;
            panel.innerHTML = '<span id="auth-forgot-text">' + escapeText(message) + "</span>" +
                (offer ? "<br>" + resetButtonHTML("auth-reset-here") : "");
            const here = panel.querySelector("#auth-reset-here");
            if (here) {
                here.addEventListener("click", function () { renderReset(onSuccess); });
                here.focus();
            }
        };
        link.addEventListener("click", function () {
            const showing = panel.hidden;
            panel.hidden = !showing;
            link.setAttribute("aria-expanded", showing ? "true" : "false");
            if (!showing) return;
            if (!forgotOffersReset()) { fill(false); return; }
            // only the app's own window has the bridge; a browser at the
            // same address is told where to go instead. That sentence shows
            // at once rather than after the wait for a bridge a browser
            // never gets (up to five seconds, #813); the reset is offered
            // in its place should the bridge arrive (the Mac app's comes
            // after the page).
            const api = bridgeNow("reset_admin_password");
            fill(!!api);
            if (api || bridgeWaited) return;
            windowCanReset().then(function (late) {
                if (late && !panel.hidden && panel.isConnected) fill(true);
            });
        });
    }

    // The launcher's bridge, waited for: on macOS it arrives after the page
    // has loaded. Resolves to the api, or null when there is none (a
    // browser, which can never set a password this way).
    function bridgeNow(method) {
        const there = typeof window.pywebview !== "undefined" && window.pywebview.api &&
            typeof window.pywebview.api[method] === "function";
        return there ? window.pywebview.api : null;
    }

    function bridgeFor(method) {
        if (bridgeNow(method)) return Promise.resolve(window.pywebview.api);
        return new Promise(function (resolve) {
            const timer = setTimeout(function () { resolve(null); }, 5000);
            window.addEventListener("pywebviewready", function () {
                clearTimeout(timer);
                resolve(bridgeNow(method));
            }, { once: true });
        });
    }

    function resetViewHTML(admins) {
        const name = existingCompany.name;
        let who = "";
        if (admins.length > 1) {
            who =
                '<label for="auth-reset-user" style="' + labelStyle() + '">Administrator</label>' +
                '<select id="auth-reset-user" required style="' + inputStyle() + '">' +
                admins.map(function (a) {
                    const e = document.createElement("option");
                    e.value = a; e.textContent = a;
                    return e.outerHTML;
                }).join("") + "</select>";
        } else if (admins.length === 1 && multiUser) {
            who = '<p style="margin:0 0 4px;color:#333;font-size:13px;">Administrator: <strong>' +
                escapeText(admins[0]) + "</strong></p>";
        }
        return (
            '<form id="auth-form" ' +
            'style="background:#fff;color:#111;padding:calc(32px / var(--ui-scale, 1)) 28px;border-radius:8px;' +
            'min-width:340px;max-width:400px;width:100%;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            '<h2 id="auth-title" style="margin:0 0 6px;font-size:20px;">Set a new administrator password</h2>' +
            '<p style="margin:0 0 14px;color:#555;font-size:13px;line-height:1.5;">' +
            (name ? "For " + escapeText(name) + ". " : "") +
            "The administrator signs in with this password from now on, and is signed out everywhere else." +
            "</p>" +
            who +
            field("auth-reset-password", "New password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-reset-confirm", "Confirm the new password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() +
            '">Set the password and sign in</button>' +
            '<div id="auth-error" role="alert" style="' + errorBoxStyle() + '"></div>' +
            '<div style="margin-top:12px;text-align:center;">' +
            '<button type="button" id="auth-reset-cancel" style="' + linkButtonStyle() +
            '">Back to sign in</button></div>' +
            "</form>"
        );
    }

    async function renderReset(onSuccess) {
        // whose password: the names come from the launcher, which asks the
        // server with the window's secret (the status names nobody, W-125)
        let admins = [];
        const bridge = await windowCanReset();
        if (bridge && typeof bridge.reset_admins === "function") {
            try {
                const out = await bridge.reset_admins();
                if (out && out.success && Array.isArray(out.admins)) admins = out.admins;
            } catch (err) { /* the form still works for a lone administrator */ }
        }
        removeOverlay();
        const overlay = buildShell(resetViewHTML(admins));
        document.body.appendChild(overlay);
        const form = overlay.querySelector("#auth-form");
        const pw = overlay.querySelector("#auth-reset-password");
        const pw2 = overlay.querySelector("#auth-reset-confirm");
        const who = overlay.querySelector("#auth-reset-user");
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        overlay.querySelector("#auth-reset-cancel").addEventListener("click", function () {
            renderView("login", onSuccess);
        });
        (who || pw).focus();
        form.addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";
            if (pw.value.length < MIN_PASSWORD_LEN) {
                errBox.textContent = "Password must be at least " + MIN_PASSWORD_LEN + " characters.";
                return;
            }
            if (pw.value !== pw2.value) {
                errBox.textContent = "Passwords do not match.";
                return;
            }
            btn.disabled = true;
            btn.textContent = "...";
            const done = function (message) {
                errBox.textContent = message;
                btn.disabled = false;
                btn.textContent = "Set the password and sign in";
            };
            const api = await windowCanReset();
            if (!api) {
                done("A new administrator password can be set only in the SlowBooks Pro window, on the computer that holds the company file.");
                return;
            }
            let result;
            try {
                result = await api.reset_admin_password(who ? who.value : "", pw.value);
            } catch (err) {
                result = null;
            }
            if (!result || !result.success) {
                done((result && result.error) || "The new password could not be set.");
                return;
            }
            try {
                const body = { password: pw.value };
                if (result.username) body.username = result.username;
                await postJSON(AUTH_LOGIN_URL, body);
            } catch (err) {
                // set, but the sign-in did not go through: sign in by hand
                renderView("login", onSuccess);
                const box = document.querySelector("#" + OVERLAY_ID + " #auth-error");
                if (box) box.textContent = "The new password is set. Sign in with it.";
                return;
            }
            if (forgot && forgot.kind === "recovery_reset") {
                showRecoveryStillWorks(overlay, onSuccess);
                return;
            }
            removeOverlay();
            if (onSuccess) onSuccess();
            else window.location.reload();
        });
    }

    // After a reset by the recovery key: the key is not used up. It still
    // opens the file; anyone else who may have seen it can too.
    function showRecoveryStillWorks(overlay, onSuccess) {
        const form = overlay.querySelector("#auth-form");
        form.innerHTML =
            '<h2 style="margin:0 0 6px;font-size:20px;">The new password is set</h2>' +
            '<p id="auth-recovery-still" style="margin:0 0 14px;color:#333;font-size:13px;line-height:1.5;">' +
            "Your recovery key still opens this company file, and still lets you set a new administrator password. " +
            "If anyone else may have seen it, make a new one under Settings, Company File Encryption, New recovery key. " +
            "The new key is shown once; keep it where the backups are not.</p>" +
            '<button type="button" id="auth-reset-continue" style="' + primaryButtonStyle() + '">Open the books</button>';
        const go = form.querySelector("#auth-reset-continue");
        go.addEventListener("click", function () {
            removeOverlay();
            if (onSuccess) onSuccess();
            else window.location.reload();
        });
        go.focus();
    }

    // The Company select on a served host's screens (#358): another
    // company's own people and its own password. The person stays chosen
    // when the other company has them. Shared by the sign-in and the setup
    // view, so a wrong choice is one more choice away from either.
    function wireCompanySelect(overlay, onSuccess) {
        const companyInput = overlay.querySelector("#auth-company");
        if (!companyInput) return;
        const errBox = overlay.querySelector("#auth-error");
        const userInput = overlay.querySelector("#auth-username");
        companyInput.addEventListener("change", async function () {
            errBox.textContent = "";
            if (userInput) rememberUsername(userInput.value);
            try {
                const r = await postJSON(AUTH_COMPANY_URL, { file: companyInput.value });
                if (r && r.authenticated) {
                    // This session's sign-in opens that company too, so it
                    // is signed in there now: start from its Home page, as
                    // the topbar's switch does. (It used to call promptAuth,
                    // which found the session signed in and drew nothing:
                    // the screen closed onto the page the old company's
                    // missing file had left, with the old company's name in
                    // the topbar — 2.25.0 gate, macbase1 NEW-169, #370.)
                    rememberUsername("");
                    removeOverlay();
                    window.location.hash = "#/";
                    window.location.reload();
                    return;
                }
                removeOverlay();
                promptAuth(onSuccess);
            } catch (err) {
                errBox.textContent = err.message;
            }
        });
    }

    function wireLogin(overlay, onSuccess) {
        const form = overlay.querySelector("#auth-form");
        wireSwitchCompany(overlay);
        const input = overlay.querySelector("#auth-password");
        const userInput = overlay.querySelector("#auth-username");
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        wireCompanySelect(overlay, onSuccess);
        wireForgot(overlay, onSuccess);
        const logo = overlay.querySelector("#auth-company-logo");
        if (logo) logo.addEventListener("error", function () { logo.remove(); });
        (rememberedUsername() && userInput ? input : (userInput || input)).focus();

        form.addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";
            btn.disabled = true;
            btn.textContent = "...";
            try {
                const body = { password: input.value };
                if (userInput) body.username = userInput.value.trim();
                await postJSON(AUTH_LOGIN_URL, body);
                rememberUsername("");
                removeOverlay();
                if (onSuccess) onSuccess();
                else window.location.reload();
            } catch (err) {
                // 409 means no password is set yet — bounce to setup so the
                // user isn't stuck staring at "setup required" with no path.
                if (err.status === 409) {
                    errBox.textContent =
                        "No password set yet. Switching to first-time setup.";
                    setTimeout(function () {
                        renderView("setup", onSuccess);
                    }, 800);
                    return;
                }
                errBox.textContent = err.message;
                btn.disabled = false;
                btn.textContent = "Unlock";
            }
        });
    }

    // ----- setup view ------------------------------------------------------

    // Filled from /api/auth/status before the setup view renders.
    let existingCompany = { name: "", hasData: false };

    function setupViewHTML() {
        const existingNotice = existingCompany.hasData
            ? '<div style="margin:0 0 12px;padding:10px 12px;background:#fff7e0;' +
              'border:1px solid #e8c56a;border-radius:6px;color:#5a4300;font-size:13px;line-height:1.5;">' +
              "This company file already contains books" +
              (existingCompany.name ? " for <strong>" + escapeText(existingCompany.name) + "</strong>" : "") +
              ". Setup only adds your operator password; keep the company name unless you mean to rename these books." +
              "</div>"
            : "";
        return (
            '<form id="auth-form" ' +
            'style="background:#fff;color:#111;padding:28px 28px 24px;border-radius:8px;' +
            'min-width:380px;max-width:440px;width:100%;' +
            // Never taller than the window: the fields scroll above the
            // button, which stays in view (#1704). The recovery key, which
            // takes this form's place, scrolls in the form itself.
            'box-sizing:border-box;max-height:100%;overflow-y:auto;display:flex;flex-direction:column;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            '<div id="auth-setup-fields" style="flex:0 1 auto;min-height:120px;overflow-y:auto;margin:0 -28px;padding:0 28px;">' +
            // The setup's teaching lines sit behind one tortoise beside its
            // heading (#977): the lead, the Settings line and Legal entity.
            '<div style="display:flex;align-items:center;gap:4px;margin:0 0 8px;">' +
            '<h2 style="margin:0;font-size:22px;">Set up SlowBooks Pro 2026</h2>' +
            hintList("Set up SlowBooks Pro 2026", [
                { text: "Just enough to get you in. You can configure everything else later." },
                {
                    text:
                        "You can add your address, phone, tax ID, payment defaults, " +
                        "and integrations in Settings after you sign in.",
                },
                {
                    name: "Legal entity",
                    id: "entity_choice-hint",
                    text:
                        "Picks the tax return and the equity accounts (owner's equity and draw; partner capital; " +
                        "common stock and shareholder distributions). You can change it in Settings. " +
                        "Nonprofit corporation also makes this a nonprofit company, with the net-asset accounts and donor words.",
                },
            ]) +
            "</div>" +
            existingNotice +
            // On a served host the setup form is one choice among the
            // companies, like the sign-in: a company nobody has set up yet,
            // chosen by the wrong person, held the browser on this form
            // with no way back (2.25.0 gate, skytech W-28, #369). Empty on
            // a server with one company, and on the desktop.
            companySelectHTML() +
            field("operator_name", "Your name", { required: true }) +
            field("operator_email", "Your email", {
                type: "email",
                required: true,
                autocomplete: "email",
            }) +
            field("company_name", "Company name", {
                required: true,
                placeholder: "My Company",
                value: existingCompany.name,
            }) +
            field("company_email", "Company email", {
                type: "email",
                placeholder: "Leave blank if same as yours",
            }) +
            entityField() +

            // Account numbers on the chart (#567): on unless unticked; the
            // seeded chart keeps its numbers either way
            '<label style="display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
            '<input type="checkbox" id="use_account_numbers" checked style="margin-top:3px;">' +
            '<span><strong>Use account numbers.</strong> Accounts read "6100 - Name" and list by number. ' +
            'Untick it if your business does not number its accounts; you can change this under Settings.</span></label>' +
            field("auth-password", "Password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-password-confirm", "Confirm password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            // Encrypt the company file from the first day (#290): shown on
            // the desktop, where the key is the person's own; a server
            // keys the file from its operator secret, under Settings.
            (desktopWindow
                ? '<label style="display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
                  '<input type="checkbox" id="auth-encrypt" style="margin-top:3px;">' +
                  '<span><strong>Encrypt this company file.</strong> Nothing readable is written to disk; your sign-in unlocks the books, ' +
                  'and a recovery key shown once opens them if every password is lost. Recommended where the customer list is private ' +
                  '(a clinic, a law office).</span></label>'
                : '') +
            '</div>' +
            '<button type="submit" id="auth-submit" style="flex:none;margin-top:18px;' +
            primaryButtonStyle() +
            '">Set up & continue</button>' +
            '<div id="auth-error" style="' +
            errorBoxStyle() +
            '"></div>' +
            "</form>"
        );
    }

    // Legal entity type (#488), one picker: the entity, with an LLC's tax
    // election folded in as "LLC taxed as …". Chosen here, before the first
    // posting, the equity accounts follow it; "Decide later" leaves the
    // chart as seeded and Settings → Company asks again.
    var ENTITY_CHOICES = [
        ["", "Decide later"],
        ["sole_proprietor", "Sole proprietor"],
        ["llc:disregarded", "LLC, single member (taxed as a sole proprietor)"],
        ["llc:partnership", "LLC taxed as a partnership"],
        ["llc:s_corp", "LLC taxed as an S corporation"],
        ["llc:c_corp", "LLC taxed as a C corporation"],
        ["general_partnership", "General partnership"],
        ["limited_partnership", "Limited partnership"],
        ["llp", "Limited liability partnership"],
        ["s_corp", "S corporation"],
        ["c_corp", "C corporation"],
        ["nonprofit_corp", "Nonprofit corporation"],
    ];

    // A short fixed list of kinds, not names: it stays the system's own
    // dropdown. Type-ahead took it for a payee picker ("entity"), and its
    // list opened behind this screen.
    function entityField() {
        var options = ENTITY_CHOICES.map(function (pair) {
            return '<option value="' + pair[0] + '">' + pair[1] + "</option>";
        }).join("");
        return (
            '<label for="entity_choice" style="' + labelStyle() + '">Legal entity</label>' +
            '<select id="entity_choice" name="entity_choice" data-no-search aria-describedby="entity_choice-hint" style="' + inputStyle() + '">' +
            options +
            "</select>"
        );
    }

    function entityPayload(choice) {
        if (!choice) return {};
        var parts = choice.split(":");
        var out = { entity_type: parts[0] };
        if (parts[1]) out.llc_tax_election = parts[1];
        return out;
    }

    function collectSetupPayload(overlay) {
        const ids = [
            "operator_name",
            "operator_email",
            "company_name",
            "company_email",
        ];
        const out = {
            password: overlay.querySelector("#auth-password").value,
        };
        const encrypt = overlay.querySelector("#auth-encrypt");
        if (encrypt && encrypt.checked) out.encrypt = true;
        const entity = overlay.querySelector("#entity_choice");
        if (entity) Object.assign(out, entityPayload(entity.value));

        const numbers = overlay.querySelector("#use_account_numbers");
        if (numbers) out.use_account_numbers = numbers.checked ? "true" : "false";
        ids.forEach(function (id) {
            const el = overlay.querySelector("#" + id);
            if (el && el.value.trim() !== "") {
                out[id] = el.value.trim();
            }
        });
        return out;
    }

    function wireSetup(overlay, onSuccess) {
        const form = overlay.querySelector("#auth-form");
        const pw = overlay.querySelector("#auth-password");
        const pw2 = overlay.querySelector("#auth-password-confirm");
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        const firstField = overlay.querySelector("#operator_name");

        wireCompanySelect(overlay, onSuccess);
        if (firstField) firstField.focus();

        form.addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";

            if (pw.value.length < MIN_PASSWORD_LEN) {
                errBox.textContent =
                    "Password must be at least " + MIN_PASSWORD_LEN + " characters.";
                return;
            }
            if (pw.value !== pw2.value) {
                errBox.textContent = "Passwords do not match.";
                return;
            }

            btn.disabled = true;
            btn.textContent = "...";
            try {
                const done = await postJSON(AUTH_SETUP_URL, collectSetupPayload(overlay));
                if (done && done.recovery_key) {
                    // the wizard's last page: the recovery key, shown once
                    showRecoveryKey(overlay, done, onSuccess);
                    return;
                }
                if (done && done.encryption_note) await sayNotice(done.encryption_note);
                removeOverlay();
                if (onSuccess) onSuccess();
                else window.location.reload();
            } catch (err) {
                // 409 means the password was set between status check and
                // submit — guide the user to the login view rather than
                // leaving them stuck.
                // Two 409s: a password already set (switch to sign in), and
                // a company name another file already has, which stays here
                // with its sentence (2.24.0 round 2, W-24: it switched to an
                // Unlock form for a company with no password).
                if (err.status === 409 && !/already named/i.test(err.message || "")) {
                    errBox.textContent =
                        "Setup is already complete on this server. Switching to sign in.";
                    setTimeout(function () {
                        renderView("login", onSuccess);
                    }, 800);
                    return;
                }
                errBox.textContent = err.message;
                btn.disabled = false;
                btn.textContent = "Set up & continue";
            }
        });
    }

    // The recovery key, shown once after setup encrypted the file (#290):
    // copy it, or save it as a text file, then go on into the books.
    function showRecoveryKey(overlay, done, onSuccess) {
        const form = overlay.querySelector("#auth-form");
        if (!form) return;
        form.innerHTML =
            '<h2 style="margin:0 0 6px;font-size:22px;">Your recovery key</h2>' +
            '<p style="margin:0 0 10px;color:#333;font-size:13px;line-height:1.5;">The company file is encrypted. ' +
            "<strong>This recovery key is shown once.</strong> It opens the file, and every backup of it, if every " +
            "administrator's password is lost, and then lets you set a new administrator password. " +
            "Anyone holding it can read the books, so keep it where the backups are not: " +
            "a safe, a password manager, a sealed envelope.</p>" +
            '<p id="auth-recovery-key" style="margin:0 0 12px;font-family:monospace;font-size:16px;letter-spacing:0.04em;' +
            'text-align:center;padding:10px;border:1px solid #c6ccd4;border-radius:6px;user-select:all;">' +
            escapeText(done.recovery_key) + "</p>" +
            '<div style="display:flex;gap:8px;margin-bottom:12px;">' +
            '<button type="button" id="auth-copy-key" style="flex:1;padding:8px;border:1px solid #c6ccd4;border-radius:6px;background:#f4f6f8;cursor:pointer;">Copy</button>' +
            '<button type="button" id="auth-save-key" style="flex:1;padding:8px;border:1px solid #c6ccd4;border-radius:6px;background:#f4f6f8;cursor:pointer;">Save as a text file</button>' +
            "</div>" +
            '<button type="button" id="auth-kept-key" style="' + primaryButtonStyle() + '">I have kept it, open the books</button>';
        const text = done.recovery_file || done.recovery_key;
        form.querySelector("#auth-copy-key").addEventListener("click", async function () {
            try { await navigator.clipboard.writeText(done.recovery_key); this.textContent = "Copied"; }
            catch (e) { this.textContent = "Select the key and copy it"; }
        });
        form.querySelector("#auth-save-key").addEventListener("click", async function () {
            const name = ((existingCompany.name || "company").replace(/[^A-Za-z0-9 _-]+/g, "").trim() || "company") + " recovery key.txt";
            const api = window.pywebview && window.pywebview.api;
            if (api && api.save_secret_file) {
                // a Save panel on the desktop: never the synced Reports folder unasked
                const r = await api.save_secret_file(name, text);
                this.textContent = r && r.success ? "Saved" : (r && r.cancelled ? "Not saved" : "Could not save");
                return;
            }
            const blob = new Blob([text], { type: "text/plain" });
            if (window.SlowbooksDesktop && (await window.SlowbooksDesktop.saveFile(blob, name))) { this.textContent = "Saved"; return; }
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url; a.download = name;
            document.body.appendChild(a); a.click(); a.remove();
            setTimeout(function () { URL.revokeObjectURL(url); }, 30000);
            this.textContent = "Saved";
        });
        form.querySelector("#auth-kept-key").addEventListener("click", function () {
            removeOverlay();
            if (onSuccess) onSuccess();
            else window.location.reload();
        });
        form.querySelector("#auth-kept-key").focus();
    }

    // ----- a firm's sign-in (#1961) ----------------------------------------
    //
    // On an install with a firm profile the sign-in asks who you are first:
    // /api/auth/status names no company until someone has signed in, then
    // only the companies that person can open. One of a company's own users
    // (a client, say) signs in at that company's own address, which carries
    // its sign-in code (?company=...), never from a list.

    const FIRM_LOGIN_URL = "/api/auth/firm/login";
    const FIRM_PASSWORD_URL = "/api/auth/firm/password";
    const FIRM_COMPANY_LOGIN_URL = "/api/auth/firm/company-login";
    const AUTH_LOGOUT_URL = "/api/auth/logout";
    const FIRM_OFFER_URL = "/api/auth/firm/offer";
    const FIRM_SETUP_URL = "/api/auth/firm/setup";
    const FIRM_COMPANY_SETUP_URL = "/api/auth/firm/company-setup";
    const SERVING_GUIDE_URL = "https://www.slowbookspro.com/docs/server-edition/";
    const FIRM_RECOVER_URL = "/api/auth/firm/recover";
    const FIRM_CODES_URL = "/api/auth/firm/recovery-codes";
    const FIRM_CODES_SAVED_URL = "/api/auth/firm/recovery-codes/saved";
    // at this many codes left, or fewer, a firm administrator is told
    const RECOVERY_CODES_LOW = 3;

    // What /api/auth/status said of the firm's sign-in, or null on an
    // install with no firm profile (where none of this is ever drawn).
    let firm = null;

    function companyCode() {
        const here = window.location;
        const found = /[?&]company=([A-Za-z0-9_-]{8,100})(?:&|$)/.exec((here && here.search) || "");
        return found ? found[1] : "";
    }

    function firmFormHTML(title, lead, inner) {
        return (
            '<form id="auth-form" ' +
            'style="background:#fff;color:#111;padding:calc(32px / var(--ui-scale, 1)) 28px;border-radius:8px;' +
            'min-width:340px;max-width:400px;width:100%;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            '<h2 id="auth-title" style="margin:0 0 6px;font-size:20px;">' + title + "</h2>" +
            '<p id="auth-lead" style="margin:0 0 20px;color:#555;font-size:13px;line-height:1.5;">' + lead + "</p>" +
            inner +
            '<div id="auth-error" role="alert" style="' + errorBoxStyle() + '"></div>' +
            '<div id="auth-link-row" style="margin-top:16px;text-align:center;"></div>' +
            "</form>"
        );
    }

    function firmWhoHTML(button) {
        return (
            field("auth-username", "Username", { required: true, autocomplete: "username" }) +
            '<div style="height:10px"></div>' +
            field("auth-password", "Password", {
                type: "password",
                required: true,
                autocomplete: "current-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">' + button + "</button>"
        );
    }

    function firmSignInHTML() {
        return firmFormHTML(
            "Sign in to SlowBooks Pro",
            "Enter your username and password to continue.",
            // a firm profile that cannot be read: nobody signs in until it
            // is put back, so the page says it before anyone tries
            (firm && typeof firm.unreadable === "string" && firm.unreadable
                ? '<p id="auth-firm-unreadable" role="alert" style="' + noticeStyle() + 'margin:0 0 12px;">' +
                  escapeText(firm.unreadable) + "</p>"
                : "") +
            firmWhoHTML("Sign in") +
            '<div style="margin-top:12px;text-align:center;">' +
            '<button type="button" id="auth-forgot" aria-expanded="false" aria-controls="auth-forgot-panel" style="' +
            linkButtonStyle() + '">Forgot your password?</button></div>' +
            '<div id="auth-forgot-panel" hidden style="' + noticeStyle() + 'margin-top:10px;">' +
            "Ask a firm administrator to reset it under Settings, Firm, Firm Staff." +
            // a firm administrator's own way back, wherever they are
            " A firm administrator who has their recovery codes can set a new password with one: " +
            '<button type="button" id="auth-firm-use-code" style="' + linkButtonStyle() +
            '">Use a recovery code</button>.' +
            // a firm administrator's own, at the computer that holds the
            // books: the link is shown once the window's bridge is there
            '<span id="auth-firm-reset-offer" hidden> A firm administrator who has forgotten theirs can set a new one here, ' +
            "on the computer that holds the books: " +
            '<button type="button" id="auth-firm-reset" style="' + linkButtonStyle() +
            '">Set a new firm administrator password</button></span></div>' +
            // a company's own users land here too: say where they sign in
            '<div style="margin-top:8px;text-align:center;">' +
            '<button type="button" id="auth-own-company" aria-expanded="false" aria-controls="auth-own-company-panel" style="' +
            linkButtonStyle() + '">Not one of the firm\u2019s staff?</button></div>' +
            '<div id="auth-own-company-panel" hidden style="' + noticeStyle() + 'margin-top:10px;">' +
            (firm && firm.window === true
                // the app's own window has no address bar: the company's
                // sign-in code is typed with the username and password
                ? "This sign-in is for the firm\u2019s staff. Your company has a sign-in of its own: " +
                  'ask the firm for your company\u2019s sign-in code, then <button type="button" id="auth-own-here" style="' +
                  linkButtonStyle() + '">sign in to your company</button>'
                : "This sign-in is for the firm\u2019s staff. Your company has a sign-in address of its own: " +
                  "use the link you were given, or ask the firm for your company\u2019s address.") +
            (firm && firm.own_sign_in === true
                ? ' On this computer: <button type="button" id="auth-own-here" style="' + linkButtonStyle() +
                  '">Sign in to this company with its own sign-in</button>'
                : "") +
            "</div>"
        );
    }

    function companySignInHTML() {
        const typed = firm && firm.window === true && !companyCode();
        return firmFormHTML(
            "Sign in to your books",
            typed
                ? "Enter your company\u2019s sign-in code, and the username and password you were given for it."
                : "Enter the username and password you were given for this company.",
            (typed
                ? field("auth-company-code", "Company sign-in code", { required: true, autocomplete: "off" }) +
                  '<div style="height:10px"></div>'
                : "") +
            firmWhoHTML("Sign in")
        );
    }

    // The code alone, from a code or from the whole sign-in address.
    function typedCompanyCode(text) {
        const given = String(text || "").trim();
        const found = /[?&]company=([A-Za-z0-9_-]{8,100})(?:&|$)/.exec(given);
        return found ? found[1] : given;
    }

    function firmPasswordHTML() {
        return firmFormHTML(
            "Set your password",
            "The password you signed in with was for one use. Choose one of your own to continue.",
            field("auth-new-password", "New password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-new-password-confirm", "Confirm the new password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">Set the password</button>'
        );
    }

    // A firm administrator who has forgotten their password: who they
    // are, one of their ten recovery codes, and the new password.
    function firmRecoverHTML() {
        return firmFormHTML(
            "Use a recovery code",
            "For a firm administrator who has forgotten their password. Enter your username and one of your " +
            "recovery codes, then a new password. Each code works one time. You are signed out everywhere else.",
            field("auth-username", "Username", { required: true, autocomplete: "username" }) +
            field("auth-recovery-code", "Recovery code", {
                required: true,
                autocomplete: "off",
                placeholder: "XXXX-XXXX-XXXX-XXXX",
            }) +
            field("auth-new-password", "New password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-new-password-confirm", "Confirm the new password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">Set the new password</button>'
        );
    }

    // ----- a firm administrator's recovery codes (#1961) -------------------
    //
    // Ten codes, shown once: here after the administrator has chosen their
    // own password, and in Firm Staff when they make a new set. The sheet
    // is the same in both; it is not passed until the box is ticked.

    const CODES_WORDS =
        "<strong>These codes are shown this once.</strong> If you forget your password, one of them sets a new one: " +
        "choose Forgot your password? on the sign-in page, then Use a recovery code. Each code works one time. " +
        "Without them, and without another firm administrator, there is no way back in. " +
        "Print them or copy them somewhere safe now, apart from your password.";

    function recoveryCodesText(codes) {
        return codes.join("\n");
    }

    function recoveryCodesSheetHTML(codes) {
        const buttonStyle = "flex:1;padding:8px;border:1px solid #c6ccd4;border-radius:6px;background:#f4f6f8;color:#111;cursor:pointer;";
        return (
            '<div id="recovery-codes-sheet">' +
            '<p id="recovery-codes-words" style="margin:0 0 10px;font-size:13px;line-height:1.5;">' + CODES_WORDS + "</p>" +
            '<ol id="recovery-codes-list" aria-label="Your ten recovery codes" style="margin:0 0 12px;padding:10px 10px 10px 34px;' +
            "border:1px solid #c6ccd4;border-radius:6px;font-family:monospace;font-size:15px;line-height:1.7;" +
            // two columns only where two whole codes fit side by side: in a
            // narrow window a number ran into the end of the code before it
            'letter-spacing:0.04em;columns:2 13.5em;column-gap:44px;white-space:nowrap;user-select:text;">' +
            codes.map(function (code) { return "<li>" + escapeText(code) + "</li>"; }).join("") +
            "</ol>" +
            '<div style="display:flex;gap:8px;margin-bottom:12px;">' +
            '<button type="button" id="recovery-codes-copy" style="' + buttonStyle + '">Copy</button>' +
            '<button type="button" id="recovery-codes-print" style="' + buttonStyle + '">Print</button>' +
            "</div>" +
            '<div id="recovery-codes-said" role="status" aria-live="polite" style="min-height:16px;font-size:12px;margin-bottom:8px;"></div>' +
            '<label for="recovery-codes-saved" style="display:flex;gap:8px;align-items:center;margin:0 0 12px;font-size:13px;">' +
            '<input type="checkbox" id="recovery-codes-saved"> I have saved these codes</label>' +
            '<button type="button" id="recovery-codes-continue" disabled style="' + primaryButtonStyle() + 'opacity:0.5;">Continue</button>' +
            "</div>"
        );
    }

    // Not the Print button's id (recovery-codes-print): the two shared one,
    // and the rule that keeps the printed sheet off the screen hid the button.
    const PRINT_SHEET_ID = "recovery-codes-printout";
    const PRINT_CLASS = "printing-recovery-codes";

    function forgetPrintedCodes() {
        const sheet = document.getElementById(PRINT_SHEET_ID);
        if (sheet) sheet.remove();
        const root = document.documentElement;
        if (root && root.classList) root.classList.remove(PRINT_CLASS);
    }

    // The codes alone on the printed page (style.css hides the rest while
    // the class is on). Nothing is sent anywhere: the browser's own print.
    function printRecoveryCodes(codes, who) {
        forgetPrintedCodes();
        const sheet = document.createElement("div");
        sheet.id = PRINT_SHEET_ID;
        sheet.innerHTML =
            "<h1>SlowBooks Pro recovery codes</h1>" +
            "<p>" + (who ? "For " + escapeText(who) + ". " : "") +
            "Each code sets a new password one time: on the sign-in page choose Forgot your password?, " +
            "then Use a recovery code. Keep this sheet apart from your password.</p>" +
            "<ol>" + codes.map(function (code) { return "<li>" + escapeText(code) + "</li>"; }).join("") + "</ol>";
        document.body.appendChild(sheet);
        const root = document.documentElement;
        if (root && root.classList) root.classList.add(PRINT_CLASS);
        if (typeof window.print !== "function") return false;
        // the sheet holds the codes: it goes as soon as printing is over
        if (typeof window.addEventListener === "function") {
            window.addEventListener("afterprint", forgetPrintedCodes, { once: true });
        }
        window.print();
        return true;
    }

    // `done` is called when the box is ticked and Continue pressed; a
    // refusal it throws is shown and the button given back.
    function wireRecoveryCodes(root, codes, who, done) {
        const find = function (sel) { return root.querySelector(sel); };
        const said = find("#recovery-codes-said");
        const tick = find("#recovery-codes-saved");
        const go = find("#recovery-codes-continue");
        find("#recovery-codes-copy").addEventListener("click", async function () {
            try {
                await navigator.clipboard.writeText(recoveryCodesText(codes));
                said.textContent = "Copied. Paste them somewhere safe now.";
            } catch (e) {
                said.textContent = "This page could not copy them. Select the codes and copy them, or print them.";
            }
        });
        find("#recovery-codes-print").addEventListener("click", function () {
            if (!printRecoveryCodes(codes, who)) {
                said.textContent = "Printing is not available here. Copy the codes instead.";
            }
        });
        tick.addEventListener("change", function () {
            go.disabled = !tick.checked;
            go.style.opacity = tick.checked ? "1" : "0.5";
        });
        go.addEventListener("click", async function () {
            if (!tick.checked) {
                said.textContent = "Tick the box when you have saved the codes.";
                return;
            }
            go.disabled = true;
            try {
                await done();
                forgetPrintedCodes();
            } catch (err) {
                said.textContent = err.message;
                go.disabled = false;
            }
        });
    }

    // Shown to a firm administrator right after they have chosen their own
    // password, before any company: the set is made as the page opens.
    async function renderRecoveryCodes(onSuccess) {
        removeOverlay();
        const overlay = buildShell(firmFormHTML(
            "Your recovery codes",
            "A way back in if you forget your password.",
            '<div id="auth-codes-box"></div>'
        ));
        document.body.appendChild(overlay);
        paintStatusBar("login");
        overlay.querySelector("#auth-form").addEventListener("submit", function (e) { e.preventDefault(); });
        firmLinkRow(overlay, ['<button type="button" id="auth-firm-sign-out" style="' + linkButtonStyle() + '">Sign out</button>']);
        wireFirmSignOut(overlay, onSuccess);
        if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
        let made;
        try {
            made = await postJSON(FIRM_CODES_URL, {});
        } catch (err) {
            if (err.status === 401) {
                // the sign-in ended while this screen was coming up
                removeOverlay();
                promptAuth(onSuccess);
                return;
            }
            overlay.querySelector("#auth-error").textContent = err.message;
            return;
        }
        const codes = Array.isArray(made.codes) ? made.codes : [];
        overlay.querySelector("#auth-codes-box").innerHTML = recoveryCodesSheetHTML(codes);
        wireRecoveryCodes(overlay, codes, firm && (firm.display_name || firm.username), async function () {
            let done = await postJSON(FIRM_CODES_SAVED_URL, {});
            forgetPrintedCodes();
            if (ownBooksWanted) {
                // "Keep our firm's own books here": made now, and opened
                const wanted = ownBooksWanted;
                ownBooksWanted = null;
                try {
                    done = await postJSON(FIRM_COMPANY_SETUP_URL, wanted);
                } catch (err) {
                    // the firm is made and the person signed in: its own
                    // books are added from the list of companies instead
                }
            }
            if (done && done.authenticated) {
                firmDone(onSuccess);
                return;
            }
            removeOverlay();
            promptAuth(onSuccess);
        });
        const first = overlay.querySelector("#recovery-codes-copy");
        if (first) first.focus();
    }

    // Changing a password of your own, from the sign-in screen: who you
    // are and the password in use, then the new one.
    function firmChangeHTML() {
        return firmFormHTML(
            "Change your password",
            "Enter your username and the password you use now, then the new one. You are signed out everywhere else.",
            field("auth-username", "Username", { required: true, autocomplete: "username" }) +
            field("auth-password", "Current password", {
                type: "password",
                required: true,
                autocomplete: "current-password",
            }) +
            field("auth-new-password", "New password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-new-password-confirm", "Confirm the new password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">Change the password and sign in</button>'
        );
    }

    // A firm administrator with few recovery codes left is told where a
    // new set is made.
    function codesLowText(left) {
        if (typeof left !== "number" || left > RECOVERY_CODES_LOW) return "";
        const have = left === 0 ? "You have no recovery codes left."
            : left === 1 ? "You have 1 recovery code left."
            : "You have " + left + " recovery codes left.";
        return have + " Make a new set under Settings, Firm, Firm Staff: the old codes stop working and the new ten are shown once.";
    }

    function codesLowHTML() {
        const text = firm && firm.admin === true ? codesLowText(firm.recovery_codes_left) : "";
        return text
            ? '<p id="auth-codes-low" role="status" style="' + noticeStyle() + 'margin:0 0 12px;">' + escapeText(text) + "</p>"
            : "";
    }

    function firmCompaniesHTML() {
        const list = Array.isArray(firm.companies) ? firm.companies : [];
        const who = firm.display_name || firm.username || "";
        if (!list.length) {
            return firmFormHTML(
                "No company yet",
                (who ? "Signed in as " + escapeText(who) + ". " : "") +
                // The app's own window has one company open, the one chosen
                // from its list: the person may well be in others.
                (firm.admin === true
                    ? "The firm has no company you are in yet. Add one here; more are added under Companies once one is open."
                    : offersPicker()
                    ? "This company is not open to you. Ask a firm administrator to add you to it, " +
                      "or sign out and choose another company."
                    : "No company is open to you yet. Ask a firm administrator to add you to one."),
                firm.admin === true
                    ? '<button type="button" id="auth-firm-add-company" style="' + primaryButtonStyle() + '">Add a company</button>'
                    : ""
            );
        }
        const opts = list.map(function (c) {
            const e = document.createElement("option");
            e.value = c.file; e.textContent = c.name;
            return e.outerHTML;
        }).join("");
        return firmFormHTML(
            "Choose a company",
            who ? "Signed in as " + escapeText(who) + "." : "Choose the company to open.",
            codesLowHTML() +
            '<label for="auth-company" style="display:block;font-size:12px;font-weight:600;margin-bottom:4px;">Company</label>' +
            '<select id="auth-company" required style="' + inputStyle() + '">' + opts + "</select>" +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">Open</button>' +
            (firm.admin === true
                ? '<div style="margin-top:10px;text-align:center;"><button type="button" id="auth-firm-add-company" style="' +
                  linkButtonStyle() + '">Add a company</button></div>'
                : "")
        );
    }

    // A firm administrator's forgotten password, set in the app's own
    // window (#1961): the launcher sends it with the window's secret, as it
    // sends a company administrator's reset.
    async function renderFirmReset(onSuccess) {
        const api = await bridgeFor("reset_firm_admin_password");
        let admins = [];
        if (api && typeof api.reset_firm_admins === "function") {
            try {
                const out = await api.reset_firm_admins();
                if (out && out.success && Array.isArray(out.admins)) admins = out.admins;
            } catch (err) { /* the form still works for a lone administrator */ }
        }
        removeOverlay();
        const who = admins.length > 1
            ? '<label for="auth-reset-user" style="' + labelStyle() + '">Firm administrator</label>' +
              '<select id="auth-reset-user" required style="' + inputStyle() + '">' +
              admins.map(function (a) {
                  const e = document.createElement("option");
                  e.value = a; e.textContent = a;
                  return e.outerHTML;
              }).join("") + '</select><div style="height:10px"></div>'
            : "";
        const overlay = buildShell(firmFormHTML(
            "Set a new firm administrator password",
            "The firm administrator signs in with this password from now on, and is signed out everywhere else. " +
            "The firm\u2019s activity log says it was set at this computer.",
            who +
            field("auth-new-password", "New password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            '<div style="height:10px"></div>' +
            field("auth-new-password-confirm", "Confirm the new password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<div style="height:14px"></div>' +
            '<button type="submit" id="auth-submit" style="' + primaryButtonStyle() + '">Set the password and sign in</button>'
        ));
        document.body.appendChild(overlay);
        paintStatusBar("login");
        firmLinkRow(overlay, ['<button type="button" id="auth-firm-back" style="' + linkButtonStyle() + '">Back to sign in</button>']);
        overlay.querySelector("#auth-firm-back").addEventListener("click", function () { renderFirm(onSuccess); });
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        const pw = overlay.querySelector("#auth-new-password");
        const chosen = overlay.querySelector("#auth-reset-user");
        (chosen || pw).focus();
        overlay.querySelector("#auth-form").addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";
            if (pw.value.length < MIN_PASSWORD_LEN) {
                errBox.textContent = "Password must be at least " + MIN_PASSWORD_LEN + " characters.";
                return;
            }
            if (pw.value !== overlay.querySelector("#auth-new-password-confirm").value) {
                errBox.textContent = "Passwords do not match.";
                return;
            }
            btn.disabled = true;
            let result = null;
            try {
                if (api) result = await api.reset_firm_admin_password(chosen ? chosen.value : "", pw.value);
            } catch (err) { result = null; }
            if (!result || !result.success) {
                errBox.textContent = (result && result.error) ||
                    "A new firm administrator password can be set only in the SlowBooks Pro window, on the computer that holds the books.";
                btn.disabled = false;
                return;
            }
            try {
                await postJSON(FIRM_LOGIN_URL, { username: result.username, password: pw.value });
            } catch (err) { /* set, but not signed in: the sign-in says so below */ }
            // from the start, signed in or at the sign-in with the new password
            window.location.reload();
        });
    }

    // ----- first run: one business, or many clients? (#1961) ---------------
    //
    // On a new install that can hold a firm profile, first-run setup asks
    // two questions before anything else. One business, just me: the setup
    // it always was. Many clients: the firm profile and its first person,
    // then the first company. Several people: how serving is set up today.

    async function firmOffered() {
        try {
            const res = await fetch(FIRM_OFFER_URL, { credentials: "same-origin" });
            if (!res.ok) return false;
            const offer = await res.json();
            return !!offer && offer.offered === true;
        } catch (e) {
            return false;
        }
    }

    function choiceHTML(name, legend, choices) {
        return (
            '<fieldset style="border:0;padding:0;margin:14px 0 0;">' +
            '<legend style="font-size:14px;font-weight:600;color:#111;padding:0;margin:0 0 6px;">' + legend + "</legend>" +
            choices.map(function (c, i) {
                return (
                    '<label style="display:flex;gap:8px;align-items:flex-start;margin:6px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
                    '<input type="radio" name="' + name + '" id="' + name + "-" + c[0] + '" value="' + c[0] + '"' +
                    (i === 0 ? " checked" : "") + ' style="margin-top:3px;">' +
                    "<span>" + c[1] + "</span></label>"
                );
            }).join("") +
            "</fieldset>"
        );
    }

    function firstRunFormHTML(title, inner, button) {
        return (
            '<form id="auth-form" ' +
            'style="background:#fff;color:#111;padding:28px 28px 24px;border-radius:8px;' +
            'min-width:380px;max-width:440px;width:100%;' +
            'box-sizing:border-box;max-height:100%;overflow-y:auto;display:flex;flex-direction:column;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            '<div id="auth-setup-fields" style="flex:0 1 auto;min-height:120px;overflow-y:auto;margin:0 -28px;padding:0 28px;">' +
            '<h2 id="auth-title" style="margin:0 0 8px;font-size:22px;">' + title + "</h2>" +
            inner +
            "</div>" +
            '<button type="submit" id="auth-submit" style="flex:none;margin-top:18px;' + primaryButtonStyle() + '">' + button + "</button>" +
            '<div id="auth-error" role="alert" style="' + errorBoxStyle() + '"></div>' +
            '<div id="auth-link-row" style="margin-top:12px;text-align:center;"></div>' +
            "</form>"
        );
    }

    function firstRunQuestionsHTML() {
        return firstRunFormHTML(
            "Set up SlowBooks Pro 2026",
            '<p style="margin:0;color:#555;font-size:13px;line-height:1.5;">Two questions first, so setup asks only what fits.</p>' +
            choiceHTML("auth-clients", "One business, or many clients?", [
                ["one", "One business: these are my own books."],
                ["many", "Many clients: a bookkeeping or accounting firm that keeps a set of books for each."],
            ]) +
            choiceHTML("auth-people", "Just me on this computer, or several people?", [
                ["me", "Just me on this computer."],
                ["several", "Several people."],
            ]) +
            '<p id="auth-serving-note" hidden style="' + noticeStyle() + 'margin:12px 0 0;">' +
            "Several people work in the same books when this computer serves them to the office network, " +
            "and each of them signs in from a browser. " +
            '<span id="auth-serving-how">' + SERVING_AFTER_SETUP + "</span> " +
            '<a href="' + SERVING_GUIDE_URL + '" target="_blank" rel="noopener">The Server Edition guide</a> has the steps. ' +
            "Nothing is served until you say so there.</p>",
            "Continue"
        );
    }

    // "Several people" (#1961): when setup is done, Serve this office from
    // this computer is offered by its own screen (serve_office.js), which
    // explains, asks, and where this install cannot do it says why with the
    // guide. Here, before anyone has signed in, only the launcher can say
    // what this computer can do; its refusal is shown as it is.
    const SERVING_AFTER_SETUP =
        "When setup is done, SlowBooks Pro shows how this office is served from this computer and asks before it does anything.";
    const SERVE_AFTER_KEY = "slowbooks-serve-after-setup";

    function wantServingAfterSetup(wanted) {
        try {
            if (wanted) sessionStorage.setItem(SERVE_AFTER_KEY, "1");
            else sessionStorage.removeItem(SERVE_AFTER_KEY);
        } catch (e) { /* the section under Settings is there either way */ }
    }

    // Once someone is signed in after a setup that answered "Several
    // people": the screen of Serve this office from this computer, once.
    function serveAfterSetup() {
        let wanted = false;
        try {
            wanted = sessionStorage.getItem(SERVE_AFTER_KEY) === "1";
            sessionStorage.removeItem(SERVE_AFTER_KEY);
        } catch (e) { return; }
        if (!wanted) return;
        // after the app has drawn its first page, which closes any dialog
        setTimeout(function () {
            if (window.ServeOffice && typeof window.ServeOffice.start === "function") window.ServeOffice.start();
        }, 1500);
    }

    // What the launcher says of this computer, for the note: its refusal
    // (a Mac, Linux, a copy installed for one user), or nothing to add.
    async function servingRefusalHere() {
        const api = await bridgeFor("office_serving_state");
        if (!api) return "";
        try {
            const here = await api.office_serving_state();
            return (here && typeof here.refusal === "string" && here.refusal) || "";
        } catch (e) {
            return "";
        }
    }

    function firmProfileHTML() {
        return firstRunFormHTML(
            "Your firm",
            '<p style="margin:0;color:#555;font-size:13px;line-height:1.5;">' +
            "The firm profile holds your staff and their sign-ins, once, for every client's books on this install. " +
            "You are its first person and its administrator.</p>" +
            '<p id="auth-firm-own-books" style="' + noticeStyle() + 'margin:12px 0 0;">' +
            "You start in a sample company, to try things on. Your staff and your clients' companies are added " +
            "after this, under Settings, Firm.</p>" +
            field("firm_name", "Firm name", { required: true }) +
            field("firm_display_name", "Your name", { required: true, autocomplete: "name" }) +
            field("firm_username", "Username", {
                required: true,
                autocomplete: "username",
                placeholder: "3-50 letters, digits, . _ -",
            }) +
            field("auth-password", "Password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
                placeholder: MIN_PASSWORD_LEN + "+ characters",
            }) +
            field("auth-password-confirm", "Confirm password", {
                type: "password",
                required: true,
                minlength: MIN_PASSWORD_LEN,
                autocomplete: "new-password",
            }) +
            '<label style="display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
            '<input type="checkbox" id="firm_own_books" aria-controls="firm-own-books-fields" style="margin-top:3px;">' +
            "<span><strong>Keep our firm\u2019s own books here.</strong> A company named after the firm is made with it. " +
            "Leave it unticked if the firm keeps its own books somewhere else; they can be added later like any company.</span></label>" +
            '<div id="firm-own-books-fields" hidden>' +
            field("company_email", "Company email", { type: "email" }) +
            entityField() +
            '<label style="display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
            '<input type="checkbox" id="use_account_numbers" checked style="margin-top:3px;">' +
            '<span><strong>Use account numbers.</strong> Accounts read "6100 - Name" and list by number. ' +
            "Untick it if the firm does not number its accounts; you can change this under Settings.</span></label>" +
            "</div>",
            "Create the firm profile"
        );
    }

    function firstCompanyHTML() {
        return firstRunFormHTML(
            "Add a company",
            '<p style="margin:0;color:#555;font-size:13px;line-height:1.5;">' +
            "A client's books, or the firm's own. Your staff are put in it with their roles; " +
            "more companies are added under Companies, and the rest of this one's details under Settings.</p>" +
            field("company_name", "Company name", {
                required: true,
                value: firm && firm.first_company_name ? firm.first_company_name : "",
            }) +
            field("company_email", "Company email", { type: "email" }) +
            entityField() +
            '<label style="display:flex;gap:8px;align-items:flex-start;margin:12px 0 0;font-size:13px;color:#333;line-height:1.5;">' +
            '<input type="checkbox" id="use_account_numbers" checked style="margin-top:3px;">' +
            '<span><strong>Use account numbers.</strong> Accounts read "6100 - Name" and list by number. ' +
            'Untick it if the business does not number its accounts; you can change this under Settings.</span></label>',
            "Set up & continue"
        );
    }

    function firstRunShow(html) {
        removeOverlay();
        const overlay = buildShell(html);
        document.body.appendChild(overlay);
        paintStatusBar("setup");
        if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
        return overlay;
    }

    function renderFirstRunQuestions(onSuccess) {
        const overlay = firstRunShow(firstRunQuestionsHTML());
        const note = overlay.querySelector("#auth-serving-note");
        const several = overlay.querySelector("#auth-people-several");
        const me = overlay.querySelector("#auth-people-me");
        const many = overlay.querySelector("#auth-clients-many");
        const how = overlay.querySelector("#auth-serving-how");
        let refusal = "";
        const sync = function () { note.hidden = !several.checked; };
        several.addEventListener("change", sync);
        me.addEventListener("change", sync);
        servingRefusalHere().then(function (said) {
            // this computer cannot serve the office: said now, in the
            // launcher's own words, and nothing is offered after setup
            refusal = said;
            if (said && how.isConnected) how.textContent = said;
        });
        overlay.querySelector("#auth-clients-one").focus();
        overlay.querySelector("#auth-form").addEventListener("submit", function (e) {
            e.preventDefault();
            wantServingAfterSetup(several.checked && !refusal);
            // where setup ends without loading the page again
            const done = onSuccess ? function () { onSuccess(); serveAfterSetup(); } : onSuccess;
            if (many.checked) renderFirmProfile(done);
            // one business: the setup it always was
            else renderView("setup", done);
        });
    }

    function renderFirmProfile(onSuccess) {
        const overlay = firstRunShow(firmProfileHTML());
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        const pw = overlay.querySelector("#auth-password");
        const pw2 = overlay.querySelector("#auth-password-confirm");
        firmLinkRow(overlay, ['<button type="button" id="auth-firm-back" style="' + linkButtonStyle() + '">Back</button>']);
        overlay.querySelector("#auth-firm-back").addEventListener("click", function () {
            // in the app's own window the two questions were asked before
            // the server started: back to them
            if (firmWindow) leaveFirmWindow(errBox);
            else renderFirstRunQuestions(onSuccess);
        });
        const ownBooks = overlay.querySelector("#firm_own_books");
        const ownFields = overlay.querySelector("#firm-own-books-fields");
        ownBooks.addEventListener("change", function () { ownFields.hidden = !ownBooks.checked; });
        overlay.querySelector("#firm_name").focus();
        overlay.querySelector("#auth-form").addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";
            if (pw.value.length < MIN_PASSWORD_LEN) {
                errBox.textContent = "Password must be at least " + MIN_PASSWORD_LEN + " characters.";
                return;
            }
            if (pw.value !== pw2.value) {
                errBox.textContent = "Passwords do not match.";
                return;
            }
            btn.disabled = true;
            btn.textContent = "...";
            try {
                const firmName = overlay.querySelector("#firm_name").value.trim();
                // the firm's own books, made once the recovery codes are
                // saved (the server makes no company before that)
                ownBooksWanted = null;
                if (ownBooks.checked) {
                    ownBooksWanted = { company_name: firmName };
                    const email = overlay.querySelector("#company_email").value.trim();
                    if (email) ownBooksWanted.company_email = email;
                    Object.assign(ownBooksWanted, entityPayload(overlay.querySelector("#entity_choice").value));
                    ownBooksWanted.use_account_numbers = overlay.querySelector("#use_account_numbers").checked ? "true" : "false";
                }
                await postJSON(FIRM_SETUP_URL, {
                    firm_name: firmName,
                    display_name: overlay.querySelector("#firm_display_name").value.trim(),
                    username: overlay.querySelector("#firm_username").value.trim(),
                    password: pw.value,
                });
                // the firm profile is made and this person signed in: the
                // status now asks them to save their recovery codes
                removeOverlay();
                promptAuth(onSuccess);
            } catch (err) {
                errBox.textContent = err.message;
                btn.disabled = false;
                btn.textContent = "Create the firm profile";
            }
        });
    }

    // What "Keep our firm's own books here" asked for on the firm profile
    // form, until the recovery codes are saved; gone with the page.
    let ownBooksWanted = null;

    // The window serving a firm has nothing to serve a firm with (no firm
    // profile, and none can be made here): the launcher goes back to its
    // own first screen.
    function leaveFirmWindow(errBox) {
        bridgeFor("show_picker").then(function (api) {
            if (api && typeof api.show_picker === "function") api.show_picker();
            else if (errBox) errBox.textContent = "Close SlowBooks Pro and open it again.";
        });
    }

    function renderFirstCompany(onSuccess) {
        const overlay = firstRunShow(firstCompanyHTML());
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        firmLinkRow(overlay, [
            '<button type="button" id="auth-firm-back" style="' + linkButtonStyle() + '">Back</button>',
            '<button type="button" id="auth-firm-sign-out" style="' + linkButtonStyle() + '">Sign out</button>',
        ]);
        overlay.querySelector("#auth-firm-back").addEventListener("click", function () {
            removeOverlay();
            promptAuth(onSuccess);
        });
        wireFirmSignOut(overlay, onSuccess);
        overlay.querySelector("#company_name").focus();
        overlay.querySelector("#auth-form").addEventListener("submit", async function (e) {
            e.preventDefault();
            errBox.textContent = "";
            const body = { company_name: overlay.querySelector("#company_name").value.trim() };
            const email = overlay.querySelector("#company_email").value.trim();
            if (email) body.company_email = email;
            Object.assign(body, entityPayload(overlay.querySelector("#entity_choice").value));
            body.use_account_numbers = overlay.querySelector("#use_account_numbers").checked ? "true" : "false";
            btn.disabled = true;
            btn.textContent = "...";
            try {
                await postJSON(FIRM_COMPANY_SETUP_URL, body);
                firmDone(onSuccess);
            } catch (err) {
                errBox.textContent = err.message;
                btn.disabled = false;
                btn.textContent = "Set up & continue";
            }
        });
    }

    function firmDone(onSuccess) {
        removeOverlay();
        // a company's books, from their Home page
        if (onSuccess) onSuccess();
        else window.location.reload();
    }

    function firmLinkRow(overlay, links) {
        const linkRow = overlay.querySelector("#auth-link-row");
        if (!linkRow) return;
        linkRow.innerHTML = links.join("<br>");
    }

    function wireFirmSignOut(overlay, onSuccess) {
        const out = overlay.querySelector("#auth-firm-sign-out");
        if (!out) return;
        out.addEventListener("click", async function () {
            try { await postJSON(AUTH_LOGOUT_URL, {}); } catch (err) { /* signed out either way below */ }
            removeOverlay();
            promptAuth(onSuccess);
        });
    }

    // The three screens of a firm's sign-in, and the one a company's own
    // users get at that company's address.
    // No company is open on any of the firm's screens, so the window's title
    // bar and the tab name none. The last company's name stayed there after
    // Sign out, over the firm's sign-in (2.35.0-rc.1 round 2).
    function plainTitle() {
        try {
            document.title = "SlowBooks Pro 2026";
            if (typeof App !== "undefined" && App && typeof App.setWindowTitle === "function") App.setWindowTitle("");
        } catch (e) { /* the title is a convenience */ }
    }

    function renderFirm(onSuccess, asked) {
        plainTitle();
        if (firm.signed_in === true && !firm.must_change_password && firm.recovery_codes_owed === true) {
            // a firm administrator who has just chosen their own password:
            // their recovery codes, before the first company or any other
            renderRecoveryCodes(onSuccess);
            return;
        }
        removeOverlay();
        const code = companyCode();
        const signedIn = firm.signed_in === true;
        let view = "who";
        if (signedIn) view = firm.must_change_password ? "password" : "companies";
        // "own": the desktop window's one company, which needs no code
        else if (code || asked === "own") view = "company";
        else if (asked === "change") view = "change";
        else if (asked === "recover") view = "recover";
        const html = view === "who" ? firmSignInHTML()
            : view === "recover" ? firmRecoverHTML()
            : view === "company" ? companySignInHTML()
            : view === "password" ? firmPasswordHTML()
            : view === "change" ? firmChangeHTML()
            : firmCompaniesHTML();
        const overlay = buildShell(html);
        document.body.appendChild(overlay);
        paintStatusBar("login");
        const form = overlay.querySelector("#auth-form");
        const errBox = overlay.querySelector("#auth-error");
        const btn = overlay.querySelector("#auth-submit");
        const label = btn ? btn.textContent : "";
        const signOut = '<button type="button" id="auth-firm-sign-out" style="' + linkButtonStyle() + '">Sign out</button>';
        if (view === "who") {
            firmLinkRow(overlay, [
                '<button type="button" id="auth-firm-change" style="' + linkButtonStyle() + '">Change your password</button>',
            ].concat(offersPicker() ? [switchCompanyHTML().replace(/^<br>/, "")] : []));
            wireSwitchCompany(overlay);
            overlay.querySelector("#auth-firm-change").addEventListener("click", function () {
                renderFirm(onSuccess, "change");
            });
            const forgotLink = overlay.querySelector("#auth-forgot");
            const panel = overlay.querySelector("#auth-forgot-panel");
            forgotLink.addEventListener("click", function () {
                panel.hidden = !panel.hidden;
                forgotLink.setAttribute("aria-expanded", panel.hidden ? "false" : "true");
            });
            overlay.querySelector("#auth-firm-use-code").addEventListener("click", function () {
                renderFirm(onSuccess, "recover");
            });
            if (asked === "recovered") {
                // back from Use a recovery code, which worked
                overlay.querySelector("#auth-lead").textContent =
                    "Your password is changed, and that recovery code is used up. Sign in with the new password.";
            }
            // offered only where the launcher can send it: the app's window
            bridgeFor("reset_firm_admin_password").then(function (api) {
                const offer = overlay.querySelector("#auth-firm-reset-offer");
                if (!api || !offer || !offer.isConnected) return;
                offer.hidden = false;
                overlay.querySelector("#auth-firm-reset").addEventListener("click", function () {
                    renderFirmReset(onSuccess);
                });
            });
            const ownLink = overlay.querySelector("#auth-own-company");
            const ownPanel = overlay.querySelector("#auth-own-company-panel");
            ownLink.addEventListener("click", function () {
                ownPanel.hidden = !ownPanel.hidden;
                ownLink.setAttribute("aria-expanded", ownPanel.hidden ? "false" : "true");
            });
            const ownHere = overlay.querySelector("#auth-own-here");
            if (ownHere) ownHere.addEventListener("click", function () { renderFirm(onSuccess, "own"); });
        } else if (view === "change") {
            firmLinkRow(overlay, ['<button type="button" id="auth-firm-back" style="' + linkButtonStyle() + '">Back to sign in</button>']);
            overlay.querySelector("#auth-firm-back").addEventListener("click", function () {
                // from the start: a change that got as far as the sign-in
                // has signed this browser in
                window.location.reload();
            });
        } else if (view === "recover") {
            firmLinkRow(overlay, ['<button type="button" id="auth-firm-back" style="' + linkButtonStyle() + '">Back to sign in</button>']);
            overlay.querySelector("#auth-firm-back").addEventListener("click", function () { renderFirm(onSuccess); });
        } else if (view === "company") {
            firmLinkRow(overlay, ['<a id="auth-firm-staff" href="/" style="' + linkButtonStyle() + '">Firm staff sign in here</a>']);
        } else {
            // a firm administrator reaches Firm Staff and the firm's
            // companies from here, with no company open
            const firmPage = view === "companies" && firm.admin === true && window.FirmPage;
            firmLinkRow(overlay, (firmPage
                ? ['<button type="button" id="auth-firm-page" style="' + linkButtonStyle() + '">Firm staff and companies</button>']
                : []).concat([signOut]));
            wireFirmSignOut(overlay, onSuccess);
            const addCompany = overlay.querySelector("#auth-firm-add-company");
            if (addCompany) addCompany.addEventListener("click", function () { renderFirstCompany(onSuccess); });
            if (firmPage) {
                const openFirmPage = function () {
                    removeOverlay();
                    window.FirmPage.open({ onClose: function () { promptAuth(onSuccess); } });
                };
                overlay.querySelector("#auth-firm-page").addEventListener("click", openFirmPage);
                // straight there after a firm profile was just set up
                if (window.FirmPage.wantedAfterReload()) { openFirmPage(); return; }
            }
        }
        const first = overlay.querySelector("#auth-username, #auth-new-password, #auth-company, #auth-firm-sign-out");
        if (first) first.focus();

        form.addEventListener("submit", async function (e) {
            e.preventDefault();
            if (!btn) return;
            errBox.textContent = "";
            let url = FIRM_LOGIN_URL;
            let body;
            if (view === "who" || view === "company") {
                body = {
                    username: overlay.querySelector("#auth-username").value.trim(),
                    password: overlay.querySelector("#auth-password").value,
                };
                if (view === "company") {
                    url = FIRM_COMPANY_LOGIN_URL;
                    const typedCode = overlay.querySelector("#auth-company-code");
                    if (code) body.link = code;
                    else if (typedCode) body.link = typedCompanyCode(typedCode.value);
                }
            } else if (view === "password" || view === "change" || view === "recover") {
                const pw = overlay.querySelector("#auth-new-password").value;
                if (pw.length < MIN_PASSWORD_LEN) {
                    errBox.textContent = "Password must be at least " + MIN_PASSWORD_LEN + " characters.";
                    return;
                }
                if (pw !== overlay.querySelector("#auth-new-password-confirm").value) {
                    errBox.textContent = "Passwords do not match.";
                    return;
                }
                url = FIRM_PASSWORD_URL;
                body = { new_password: pw };
                if (view === "change") body.current_password = overlay.querySelector("#auth-password").value;
                if (view === "recover") {
                    url = FIRM_RECOVER_URL;
                    body = {
                        username: overlay.querySelector("#auth-username").value.trim(),
                        code: overlay.querySelector("#auth-recovery-code").value.trim(),
                        new_password: pw,
                    };
                }
            } else {
                url = AUTH_COMPANY_URL;
                body = { file: overlay.querySelector("#auth-company").value };
            }
            btn.disabled = true;
            btn.textContent = "...";
            try {
                if (view === "change") {
                    // who you are first, with the password in use; the
                    // change itself is then that signed-in person's
                    await postJSON(FIRM_LOGIN_URL, {
                        username: overlay.querySelector("#auth-username").value.trim(),
                        password: body.current_password,
                    });
                }
                const done = await postJSON(url, body);
                if (view === "recover") {
                    // the new password is set: it is typed at the sign-in
                    renderFirm(onSuccess, "recovered");
                    return;
                }
                if (done && done.authenticated) {
                    if (view === "companies") window.location.hash = "#/";
                    firmDone(onSuccess);
                    return;
                }
                // signed in, and not in a company yet: the next screen is
                // whatever the status says now
                removeOverlay();
                promptAuth(onSuccess);
            } catch (err) {
                if (err.status === 401 && (view === "password" || view === "companies")) {
                    // the sign-in ended while this screen was up
                    removeOverlay();
                    promptAuth(onSuccess);
                    return;
                }
                errBox.textContent = err.message;
                btn.disabled = false;
                btn.textContent = label;
            }
        });
        if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
    }

    // ----- a role this version does not know (#1935) ----------------------
    // The server refuses such a sign-in everything but its status and Sign
    // out, so the shell behind would be half drawn and every click a
    // refusal. This box says why, in the server's own sentence, and offers
    // the one thing that works.

    function unknownRoleViewHTML(sentence) {
        return (
            '<div id="auth-form" role="alertdialog" aria-labelledby="auth-title" aria-describedby="auth-role-unknown" ' +
            'style="background:#fff;color:#111;padding:calc(32px / var(--ui-scale, 1)) 28px;border-radius:8px;' +
            'min-width:340px;max-width:400px;width:100%;' +
            'box-shadow:0 20px 60px rgba(0,0,0,0.4);">' +
            '<h2 id="auth-title" style="margin:0 0 6px;font-size:20px;">This sign-in cannot open SlowBooks Pro</h2>' +
            '<p id="auth-role-unknown" style="margin:0 0 20px;color:#555;font-size:13px;line-height:1.5;">' +
            escapeText(sentence) +
            "</p>" +
            '<button type="button" id="auth-sign-out" style="' +
            primaryButtonStyle() +
            '">Sign out</button>' +
            '<div id="auth-error" style="' +
            errorBoxStyle() +
            '"></div>' +
            "</div>"
        );
    }

    function renderUnknownRole(sentence) {
        removeOverlay();
        const overlay = buildShell(unknownRoleViewHTML(sentence));
        document.body.appendChild(overlay);
        const text = document.getElementById("status-text");
        if (text) text.textContent = "Sign out to continue";
        const button = overlay.querySelector("#auth-sign-out");
        button.addEventListener("click", async function () {
            button.disabled = true;
            try {
                await postJSON("/api/auth/logout", {});
            } catch (e) {
                // the cookie may have ended already: carry on, as the
                // header's Sign out does
            }
            const shell = window.pywebview && window.pywebview.api;
            if (shell && typeof shell.show_picker === "function") {
                shell.show_picker();
                return;
            }
            window.location.reload();
        });
        button.focus();
        if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
    }

    // ----- view orchestration ---------------------------------------------

    function removeOverlay() {
        const existing = document.getElementById(OVERLAY_ID);
        if (existing) existing.remove();
    }

    // The status bar behind the overlay. The shell's own placeholder and the
    // failed first page load used to read "Error loading page · Company:
    // bookkeeper.sbk" behind a brand-new company's sign-in (explore 2.17.3,
    // skytech M18); nothing had failed.
    function paintStatusBar(mode) {
        const text = document.getElementById("status-text");
        if (text) {
            text.textContent = mode === "setup"
                ? "Set up this company to continue"
                : "Sign in to continue";
        }
        const company = document.getElementById("status-company");
        if (company) {
            company.textContent = existingCompany.name
                ? "Company: " + existingCompany.name
                : "";
        }
    }

    function renderView(mode, onSuccess) {
        removeOverlay();
        const html = mode === "setup" ? setupViewHTML() : loginViewHTML();
        const overlay = buildShell(html);
        document.body.appendChild(overlay);
        paintStatusBar(mode);
        if (mode === "setup") {
            wireSetup(overlay, onSuccess);
        } else {
            wireLogin(overlay, onSuccess);
        }
        // A first screen is up: boot_check.js stops waiting for one.
        if (window.SlowBooksBoot) window.SlowBooksBoot.drawn();
    }

    // Single entry point used by api.js (on 401) and the DOMContentLoaded
    // handler. The view follows /api/auth/status: a company nobody has set
    // up yet opens on first-run setup, every other one on sign-in. (It used
    // to open on "Unlock SlowBooks — enter your password" for a company that
    // had no password; the way on was a small link, or a wrong password —
    // explore 2.17.3, skytech M18 / macbase1 F1.) The cross-links still flip
    // between the two.
    //
    // Race-safe: a flurry of 401s from parallel API calls shares one status
    // check and can only ever paint one overlay. Resolves to true while an
    // overlay is up (the page reloads when the person is in), false when the
    // session turned out to be signed in after all.
    let authPromptPromise = null;
    function promptAuth(onSuccess) {
        if (document.getElementById(OVERLAY_ID)) return Promise.resolve(true);
        if (authPromptPromise) return authPromptPromise;
        authPromptPromise = (async function () {
            try {
                const status = await checkStatus();
                multiUser = status.multi_user === true;
                oidcLabel = status.oidc_label || "";
                desktopWindow = status.desktop === true;
                usernames = Array.isArray(status.usernames) ? status.usernames : [];
                companies = Array.isArray(status.companies) ? status.companies : [];
                forgot = status.forgot && typeof status.forgot === "object" ? status.forgot : null;
                // start looking for the window's bridge now, so "Forgot your
                // password?" has its answer by the time it is pressed
                if (forgotOffersReset()) windowCanReset();
                companyLogo = typeof status.company_logo_url === "string" ? status.company_logo_url : "";
                if (window.SlowBooksAppIcon) window.SlowBooksAppIcon(status.app_manifest_url, status.app_touch_icon_url);
                existingCompany = {
                    // on sign-in, as the company list names it: a restored
                    // copy's books still carry the original's name (#1705)
                    name: (!status.setup_needed && status.company_listed_name) || status.company_name || "",
                    hasData: status.has_data === true,
                };
                const ssoSentence = takeSsoSentence();
                if (status.authenticated && typeof status.role_unknown === "string" && status.role_unknown) {
                    // signed in, with a role this version does not know
                    // (#1935): the sentence and Sign out, not the shell
                    renderUnknownRole(status.role_unknown);
                    return true;
                }
                if (status.authenticated) {
                    // a setup that answered "Several people" just ended
                    serveAfterSetup();
                    return false;
                }
                firm = status.firm && typeof status.firm === "object" && status.firm.sign_in === true ? status.firm : null;
                firmWindow = status.firm_window === true || !!(firm && firm.window === true);
                if (firmWindow && !firm) {
                    // "Many clients" was answered at the app's first
                    // screen: the firm profile comes first. (Or the firm
                    // profile is gone: back to the launcher's own screen.)
                    if (await firmOffered()) renderFirmProfile(onSuccess);
                    else {
                        renderView("login", onSuccess);
                        leaveFirmWindow(document.querySelector("#" + OVERLAY_ID + " #auth-error"));
                    }
                    return true;
                }
                if (firm) {
                    // an install with a firm profile (#1961): who you are
                    // first, then the companies that person can open
                    renderFirm(onSuccess);
                    if (status.company_unavailable) {
                        const box = document.querySelector("#" + OVERLAY_ID + " #auth-error");
                        if (box) box.textContent = status.company_unavailable;
                    }
                    return true;
                }
                if (status.setup_needed && status.has_data !== true && (await firmOffered())) {
                    // a new install that can hold a firm profile (#1961):
                    // one business, or many clients?
                    renderFirstRunQuestions(onSuccess);
                    return true;
                }
                renderView(status.setup_needed ? "setup" : "login", onSuccess);
                if (status.company_unavailable) {
                    // the session's company cannot be opened now (#358):
                    // the sentence, with the other companies still offered
                    const box = document.querySelector("#" + OVERLAY_ID + " #auth-error");
                    if (box) box.textContent = status.company_unavailable;
                } else if (typeof status.signed_out === "string" && status.signed_out) {
                    // why this sign-in ended: its company was restored from
                    // a backup (W-255); the server tells it once
                    const box = document.querySelector("#" + OVERLAY_ID + " #auth-error");
                    if (box) box.textContent = status.signed_out;
                } else if (ssoSentence) {
                    const box = document.querySelector("#" + OVERLAY_ID + " #auth-error");
                    if (box) box.textContent = ssoSentence;
                }
                return true;
            } finally {
                authPromptPromise = null;
            }
        })();
        return authPromptPromise;
    }

    // Expose globals so api.js can prompt on 401
    window.SlowbooksAuth = {
        promptAuth: promptAuth,
        // the header's company switch (app.js) when the sign-in did not
        // open the other company: its sign-in screen has this person chosen
        rememberUsername: rememberUsername,
        // Back-compat: explicit view requests still work
        promptLogin: function () {
            renderView("login");
        },
        promptSetup: function () {
            renderView("setup");
        },
        // a firm administrator's recovery codes, as a sheet another page
        // (Firm Staff, for a new set) shows in its own dialog
        recoveryCodes: {
            html: recoveryCodesSheetHTML,
            wire: wireRecoveryCodes,
            forget: forgetPrintedCodes,
            lowText: codesLowText,
        },
    };

    document.addEventListener("DOMContentLoaded", function () {
        promptAuth();
    });
})();
