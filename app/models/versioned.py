"""A record whose responses carry ``version`` (#1949): what a save sends
back so a save against a record someone else changed is refused. See
app.services.record_version."""


class Versioned:
    @property
    def version(self) -> str:
        from app.services.record_version import version_of

        return version_of(self)
