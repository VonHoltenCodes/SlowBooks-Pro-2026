"""A saved receipt outlives its worker (#1952)."""

import sqlalchemy as sa
from alembic import command

from app.models.stored_files import StoredFile
from app.services import ocr_service, receipt_queue
from tests.test_migration_w2_box12_1728 import _cfg
from tests.test_ocr import CANNED_RECEIPT_TEXT, _png_bytes


def test_receipt_queue_migration(tmp_path):
    url = "sqlite:///" + (tmp_path / "receipts.db").as_posix()
    cfg = _cfg(url)
    before = "c9246e1f7a30"
    command.upgrade(cfg, before)
    engine = sa.create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO stored_files (kind, original_name, data) VALUES ('receipt_scan', 'old.png', :data)"
                ),
                {"data": b"saved"},
            )
        command.upgrade(cfg, "d2b7f39a6c15")
        with engine.connect() as conn:
            assert conn.execute(
                sa.text(
                    "SELECT data, scan_state, scan_owner, scan_slot, scan_result FROM stored_files"
                )
            ).one() == (b"saved", None, None, None, None)
        command.downgrade(cfg, before)
        with engine.connect() as conn:
            assert conn.scalar(sa.text("SELECT data FROM stored_files")) == b"saved"
            assert "scan_state" not in {
                c["name"] for c in sa.inspect(conn).get_columns("stored_files")
            }
    finally:
        engine.dispose()


def test_timeout_retry_and_interrupted_scan(client, db_session, monkeypatch):
    monkeypatch.setattr(ocr_service, "tesseract_available", lambda: True)
    monkeypatch.setattr(ocr_service, "ocr_language", lambda: "eng")
    monkeypatch.setattr(ocr_service, "preprocess_page", lambda data: (data, 1))
    attempts = []

    def recognize(data, lang=None):
        attempts.append(data)
        if len(attempts) == 1:
            raise ocr_service.OCRRuntimeError("Tesseract timed out after 20s")
        return CANNED_RECEIPT_TEXT, []

    monkeypatch.setattr(ocr_service, "ocr_image_words", recognize)
    image = _png_bytes()
    upload = client.post(
        "/api/ocr/receipt?queued=true", files={"file": ("r.png", image, "image/png")}
    )
    assert upload.status_code == 202 and upload.json()["state"] == "waiting"
    key = upload.json()["intake_id"]
    path = f"/api/ocr/intake/{key}"
    assert client.get(path).json()["state"] == "failed"
    assert client.get(path + "/image").content == image
    assert client.post(path + "/retry").status_code == 202
    assert client.get(path).json()["result"]["total"] == "76.93"
    assert attempts == [image, image]

    # Simulate a worker dying after claiming the saved file.
    row = db_session.query(StoredFile).filter_by(token=key).one()
    row.scan_state, row.scan_slot, row.scan_result = "scanning", 0, None
    db_session.commit()
    with receipt_queue.slot(0) as held:
        assert held and client.get(path).json()["state"] == "scanning"
    assert client.get(path).json()["state"] == "failed"
    assert client.get(path + "/image").content == image
    assert client.delete(path).status_code == 200
    assert client.get(path).status_code == 404


def test_three_saved_uploads_resume_with_two_slots(tmp_path, monkeypatch):
    """Fresh sessions after a restart, including a second claim for one file."""
    import asyncio
    import threading
    from sqlalchemy.orm import Session
    from app.routes import ocr
    from app.schemas.ocr import OcrReceiptResponse

    engine = sa.create_engine("sqlite:///" + (tmp_path / "queue.db").as_posix())
    StoredFile.__table__.create(engine)
    with Session(engine) as db:
        keys = [
            ocr_service.save_intake(
                db, bytes([i]), "r.png", "image/png", owner="user:1"
            )
            for i in range(3)
        ]
    started = []
    release = threading.Event()

    def recognize(db, data, key, mime):
        started.append(key)
        assert release.wait(5)
        return OcrReceiptResponse(intake_id=key)

    monkeypatch.setattr(ocr, "_scan_receipt_sync", recognize)
    monkeypatch.setattr(ocr, "_scans_at_once", None)

    async def resume():
        tasks = [
            asyncio.create_task(ocr._background(engine, key, True))
            for key in keys + keys[:1]
        ]
        try:
            for _ in range(100):
                if len(started) == 2:
                    break
                await asyncio.sleep(0.02)
            with Session(engine) as db:
                assert sorted(r.scan_state for r in db.query(StoredFile)) == [
                    "scanning",
                    "scanning",
                    "waiting",
                ]
        finally:
            release.set()
            await asyncio.gather(*tasks)

    try:
        asyncio.run(resume())
        assert sorted(started) == sorted(keys)
        with Session(engine) as db:
            assert db.query(StoredFile).filter_by(scan_state="read").count() == 3
    finally:
        engine.dispose()
