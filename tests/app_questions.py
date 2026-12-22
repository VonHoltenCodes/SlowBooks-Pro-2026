"""Answering the app's own questions (utils.js askConfirm, askText,
sayNotice) in a Playwright test, the way page.on("dialog") answers the
browser's: the handler gets the question, and accepts or dismisses it.

    on_question(page, lambda q: (asked.append(q.message), q.accept()))

The app stopped using the browser's dialogs in #1706, so page.on("dialog")
never hears of these.
"""

_BINDING = "__answerAppQuestion"

# Tells Python of each question as it is put up, and presses the button the
# handler chose. A page with no handler left leaves the question open.
_WATCH = """() => {
    if (window.__watchingQuestions) return;
    window.__watchingQuestions = true;
    window.__openQuestions = 0;
    new MutationObserver(records => {
        for (const r of records) for (const el of r.addedNodes) {
            if (!el.classList || !el.classList.contains('choice-overlay')) continue;
            const box = el.querySelector('input');
            window.__openQuestions += 1;
            window.__answerAppQuestion(el.querySelector('#choice-text').textContent, box ? box.value : '').then(said => {
                if (said) {
                    if (box && said.text !== null) box.value = said.text;
                    el.querySelector(`[data-answer="${said.yes ? 'yes' : 'no'}"]`).click();
                }
                window.__openQuestions -= 1;
            });
        }
    }).observe(document, { childList: true, subtree: true });
}"""


class Question:
    """What a handler is given, named as Playwright's Dialog names it."""

    def __init__(self, message, default_value):
        self.message = message
        self.default_value = default_value
        self.said = None

    def accept(self, text=None):
        self.said = {"yes": True, "text": text}

    def dismiss(self):
        self.said = {"yes": False, "text": None}


def _handlers(page):
    handlers = getattr(page, "_app_question_handlers", None)
    if handlers is None:
        handlers = page._app_question_handlers = []

        def ask(message, value):
            if not handlers:
                return None
            handler, once = handlers[-1]
            if once:
                handlers.pop()
            question = Question(message, value)
            handler(question)
            return question.said

        page.expose_function(_BINDING, ask)
        page.add_init_script(f"({_WATCH})()")
        page.evaluate(_WATCH)
    return handlers


def on_question(page, handler):
    """Every question from here on goes to `handler`."""
    _handlers(page).append((handler, False))


def once_question(page, handler):
    """The next question goes to `handler`."""
    _handlers(page).append((handler, True))


def questions_answered(page):
    """Waits until each question put up so far has been answered."""
    page.wait_for_function("() => window.__openQuestions === 0")
