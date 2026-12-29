"""The app's engine in a restore test, whose live company is a temp file."""

from sqlalchemy.pool import NullPool

from app.services import backup_service, company_file


class KeepTheTestConnection:
    """A restore disposes the app's engine so it re-reads the file. Disposing
    the suite's would drop the test's own transaction (see conftest's
    _suite_engine), so nothing happens here. The restore then puts the views
    and triggers in (#1843), and that goes to the file."""

    def dispose(self):
        pass

    def begin(self):
        return company_file.create_sqlite_engine(
            backup_service.DATABASE_URL, company_file.resolve_key, poolclass=NullPool
        ).begin()
