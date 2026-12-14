# Single source of truth for the application version: app/main.py reports
# it on the FastAPI app and /health, /api/system serves it to the frontend
# footer, and the Windows release workflow parses it for the installer.
__version__ = "2.33.0"

# The edition year, set at a release and never read from the clock: a copy
# installed years ago still says which edition it is. It is the year in the
# product's name wherever a person reads it: the window and its title, the
# splash, the footer of every printed document, the pay page and the portal,
# the launcher's dialogs and the exe's properties. index.html, the scripts
# beside it and the Windows installer script are static files that carry the
# name as text; tests/test_edition_year.py keeps each of them equal to this.
EDITION_YEAR = "2027"
PRODUCT_NAME = f"SlowBooks Pro {EDITION_YEAR}"
