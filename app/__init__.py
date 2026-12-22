# Single source of truth for the application version: app/main.py reports
# it on the FastAPI app and /health, /api/system serves it to the frontend
# footer, and the Windows release workflow parses it for the installer.
__version__ = "2.33.2"

# The product's name. It does not change with an edition: the window and
# its title, the company picker, the sign-in pages, the pay page and the
# portal, the launcher's dialogs, the exe's properties, the Windows
# installer and the license all say this.
PRODUCT_NAME = "SlowBooks Pro 2026"

# The edition year, set at a release and never read from the clock: a copy
# installed years ago still says which edition it is. It goes beside the
# version number (the splash, the sidebar, About) and into the name printed
# at the foot of every document and PDF. index.html and the scripts beside
# it are static files that carry both as text; tests/test_edition_year.py
# keeps each of them equal to these.
EDITION_YEAR = "2027"
EDITION_NAME = f"SlowBooks Pro {EDITION_YEAR}"
