import time
from app.models.auth import OIDCLogin

TTL = 300


def save(db, digest):
    now = int(time.time())
    db.query(OIDCLogin).filter(OIDCLogin.expires <= now).delete()
    db.add(OIDCLogin(digest=digest, expires=now + TTL))
    db.commit()


def consume(db, digest):
    count = (
        db.query(OIDCLogin)
        .filter(OIDCLogin.digest == digest, OIDCLogin.expires > int(time.time()))
        .delete()
    )
    db.commit()
    return count == 1
