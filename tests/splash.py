"""Put the start-up splash away in a browser test, for good.

The splash opens itself a moment after the page loads, once the release
notes have been fetched and found new (bootstrap.js). A test that hid it
before that fetch answered had it come back over the page, and its next
click waited on a sidebar the splash covered. Wait for the notes first
(their box is shown as soon as they are read, seen or not), then hide it.
If the notes never arrive there is nothing to open it again, so it is
hidden after a short wait all the same.
"""

NO_SPLASH = """async () => {
    const notes = document.getElementById('splash-whatsnew');
    for (let i = 0; notes && notes.hidden && i < 100; i++) {
        await new Promise(r => setTimeout(r, 50));
    }
    const s = document.getElementById('splash');
    if (s) s.classList.add('hidden');
}"""
