# ============================================================================
# What a bank feed brings besides transactions: the bank's own statement
# PDFs, and its images of checks and deposits.
#
# A row is made when the feed first lists the document, and its file comes
# after: downloaded once, kept in this company's stored files encrypted
# under the key the saved passwords are (app/services/crypto.py), and never
# asked for again while that copy can be read. These files show whole
# account and routing numbers and signatures, so they are in no API token's
# reach, in no accountant's copy and in no audit snapshot
# (app/services/bank_feed_documents.py says who reads them).
# ============================================================================

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)

from app.database import Base


class _Kept:
    """What both kinds of document keep about their file."""

    id = Column(Integer, primary_key=True)
    feed = Column(String(20), nullable=False)  # "ledgersync"
    # the feed's own id for the document, once per company
    external_id = Column(String(100), nullable=False)
    # the feed's account it was listed under
    external_account_id = Column(String(100), nullable=False)
    # the type our own reading of the bytes found, never the sender's word
    content_type = Column(String(40), nullable=True)
    size = Column(Integer, nullable=True)  # of the file itself, not as stored
    # The file's SHA-256, encrypted under the key its bytes are: a copy
    # whose key this install does not have is told by this alone, without
    # reading the file.
    sealed_sha256 = Column(Text, nullable=True)
    # why the file sent was not kept (not what it claimed, too large); it
    # is not asked for again
    refused = Column(String(200), nullable=True)
    fetched_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class BankFeedStatement(_Kept, Base):
    __tablename__ = "bank_feed_statements"
    __table_args__ = (
        UniqueConstraint("feed", "external_id", name="uq_bank_feed_statements_ext"),
    )

    bank_account_id = Column(
        Integer,
        ForeignKey("bank_accounts.id", name="fk_bank_feed_statements_bank_account"),
        nullable=True,
        index=True,
    )
    stored_file_id = Column(
        Integer,
        ForeignKey("stored_files.id", name="fk_bank_feed_statements_stored_file"),
        nullable=True,
    )
    statement_date = Column(Date, nullable=True)


class BankFeedCheckImage(_Kept, Base):
    __tablename__ = "bank_feed_check_images"
    __table_args__ = (
        UniqueConstraint("feed", "external_id", name="uq_bank_feed_check_images_ext"),
    )

    bank_account_id = Column(
        Integer,
        ForeignKey("bank_accounts.id", name="fk_bank_feed_check_images_bank_account"),
        nullable=True,
        index=True,
    )
    stored_file_id = Column(
        Integer,
        ForeignKey("stored_files.id", name="fk_bank_feed_check_images_stored_file"),
        nullable=True,
    )
    # as the bank reported them
    check_number = Column(String(50), nullable=True)
    amount = Column(Numeric(15, 2), nullable=True)  # the bank's sign
    payee = Column(String(200), nullable=True)
    description = Column(String(500), nullable=True)
    transaction_date = Column(Date, nullable=True)
    # as read off the image (or corrected by a person at the feed), kept
    # apart from the bank's own
    ocr_payee = Column(String(200), nullable=True)
    ocr_amount = Column(Numeric(15, 2), nullable=True)
    ocr_check_number = Column(String(50), nullable=True)
    ocr_bank_name = Column(String(200), nullable=True)
    ocr_check_date = Column(Date, nullable=True)
    # The transaction the feed matched the image to, which it can change,
    # and the statement line here that carries that transaction, if one
    # does. A plain id: a line's delete is never stopped by an image, and
    # each reading checks the line still is that transaction's.
    external_transaction_id = Column(String(100), nullable=True, index=True)
    bank_transaction_id = Column(Integer, nullable=True, index=True)
