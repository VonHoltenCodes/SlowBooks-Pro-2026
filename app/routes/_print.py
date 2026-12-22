# ============================================================================
# Print pages for reports (#683)
#
# Invoices, bills and the other documents have a Print button beside Save
# PDF: /print-preview answers the HTML the PDF is drawn from, with a script
# that opens the print dialog on load. A report's /print does the same for
# the report: it runs the report's own PDF route (same query string, same
# role checks, same 404s) with pdf_service capturing the page in place of
# rendering it, and answers that page.
# ============================================================================

import functools
import inspect

from fastapi.responses import HTMLResponse

# One script for every print page (reports, documents, the Budgets sheets).
# In a browser it prints at load. In the desktop app the page is a document
# window: on a Mac a WKWebView's own window.print() does nothing, and the
# shell's print hook is put in only after load (pywebview injects it at
# didFinishNavigation and then fires "pywebviewready"), so printing at
# onload opened no dialog there, ever (NEW-208, 2.31.7 gate). There the
# page prints once, at pywebviewready or a moment after load, whichever
# comes first. A Print button on the sheet starts it again: in a strip of
# its own above the sheet, in the page's flow, not printed. Fixed in a
# corner (W-124) it sat over whatever the corner held at the top of a long
# sheet, Budgets' November and December (2.31.7 gate, #813); in the flow it
# covers nothing, and the print dialog it repeats has opened at load. A
# document window opened at the sheet's one-time address (/print/<token>,
# #823) is the shell too, though its protocol is http: and window.pywebview
# is not there yet at load.
#
# The four empty corner boxes take the web view's own header and footer (the
# date and the page's title above, http://127.0.0.1:.../print/<token> and a
# page count below) off the printed sheet: Chromium leaves its own out where
# the page has margin boxes (131 and later; an older one ignores the rule,
# and so does a browser that does not know margin boxes). It takes all four:
# with the left ones alone the page count stayed. WebView2 offers no setting
# for it on window.print() (#1706). A corner box is outside the margins' own
# boxes and prints nothing, so no margin, running head or footer of a
# template moves; margin: 0, the usual way, would move them all.
NO_BROWSER_HEADER = (
    '<style>@page{@top-left-corner{content:""}@top-right-corner{content:""}'
    '@bottom-left-corner{content:""}@bottom-right-corner{content:""}}</style>'
)
PRINT_SCRIPT = (
    NO_BROWSER_HEADER + "<style>.sb-print-bar{display:flex;justify-content:flex-end;"
    "padding:6px 10px;margin:0 0 6px}"
    ".sb-print-again{font:13px sans-serif;padding:4px 14px;cursor:pointer}"
    "@media print{.sb-print-bar{display:none}}</style>"
    '<div class="sb-print-bar" id="sb-print-bar">'
    '<button type="button" class="sb-print-again" id="sb-print-again">Print</button>'
    "</div>"
    "<script>(function(){var done=false;"
    "function go(){if(done)return;done=true;window.print();}"
    "var shell=!/^https?:$/.test(location.protocol)||!!window.pywebview"
    "||/^\\/print\\//.test(location.pathname);"
    "if(shell){window.addEventListener('pywebviewready',go);"
    "window.addEventListener('load',function(){setTimeout(go,1500);});}"
    "else{window.addEventListener('load',go);}"
    "var bar=document.getElementById('sb-print-bar');"
    "if(bar&&document.body)document.body.insertBefore(bar,document.body.firstChild);"
    "var b=document.getElementById('sb-print-again');"
    "if(b)b.addEventListener('click',function(){window.print();});"
    "})();</script>"
)


def print_html(html_str: str) -> str:
    """A document's HTML with the on-load print script the document
    previews use. The footer needs nothing from the shell: every
    template draws it once, in the flow at the end, kept with the block
    before it (#1025, #1028, #1030)."""
    if "</body>" in html_str:
        return html_str.replace("</body>", PRINT_SCRIPT + "</body>", 1)
    return html_str + PRINT_SCRIPT


def print_page(pdf_endpoint):
    """The Print route for a PDF route: the same parameters and
    dependencies (the signature is the PDF route's), the page instead of
    the PDF."""
    from app.services import pdf_service

    def _answer(captured, response):
        if not captured:
            # the route answered without a page: pass it on as it is
            return response
        return HTMLResponse(content=print_html(captured[-1]))

    if inspect.iscoroutinefunction(pdf_endpoint):

        @functools.wraps(pdf_endpoint)
        async def page(*args, **kwargs):
            captured: list = []
            token = pdf_service._print_capture.set(captured)
            try:
                response = await pdf_endpoint(*args, **kwargs)
            finally:
                pdf_service._print_capture.reset(token)
            return _answer(captured, response)

    else:

        @functools.wraps(pdf_endpoint)
        def page(*args, **kwargs):
            captured: list = []
            token = pdf_service._print_capture.set(captured)
            try:
                response = pdf_endpoint(*args, **kwargs)
            finally:
                pdf_service._print_capture.reset(token)
            return _answer(captured, response)

    page.__doc__ = (
        "The report as a page that opens the print dialog: the HTML its PDF "
        "is rendered from (#683)."
    )
    return page


def add_print_routes(router) -> list[str]:
    """Beside every GET .../pdf route on ``router``, a GET .../print route.
    Returns the paths added."""
    from fastapi.routing import APIRoute

    added = []
    existing = {r.path for r in router.routes if isinstance(r, APIRoute)}
    for route in list(router.routes):
        if not isinstance(route, APIRoute) or "GET" not in route.methods:
            continue
        if not route.path.endswith("/pdf"):
            continue
        path = route.path[: -len("/pdf")] + "/print"
        if path in existing:
            continue
        router.add_api_route(
            path[len(router.prefix) :] if router.prefix else path,
            print_page(route.endpoint),
            methods=["GET"],
            name=f"{route.name}_print",
            response_class=HTMLResponse,
            tags=list(route.tags),
            dependencies=route.dependencies,
        )
        existing.add(path)
        added.append(path)
    return added
