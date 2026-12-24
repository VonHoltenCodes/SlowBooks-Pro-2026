"""The deliberately small, typed transaction interface for direct agents."""

from datetime import date as dt_date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import model_validator

from pydantic import Field

from app.schemas.common import StrictModel, WholeCents
from app.schemas.banking import StatementAdd, StatementMatch
from app.schemas.expenses import ExpenseCreate
from app.schemas.journal import JournalEntryCreate
from app.schemas.transfers import TransferCreate


class ExpensePost(StrictModel):
    kind: Literal["expense"]
    data: ExpenseCreate


class JournalPost(StrictModel):
    kind: Literal["journal"]
    data: JournalEntryCreate


class TransferPost(StrictModel):
    kind: Literal["transfer"]
    data: TransferCreate


class StatementPosting(StrictModel):
    statement_id: int = Field(gt=0)
    expected_bank_account_id: int = Field(gt=0)
    expected_date: dt_date
    expected_amount: WholeCents("The statement amount")


class StatementAddPost(StatementPosting):
    kind: Literal["statement_add"]
    data: StatementAdd


class StatementMatchPost(StatementPosting):
    kind: Literal["statement_match"]
    data: StatementMatch


AgentTransaction = Annotated[
    ExpensePost | JournalPost | TransferPost | StatementAddPost | StatementMatchPost,
    Field(discriminator="kind"),
]


class AgentBatch(StrictModel):
    transactions: list[AgentTransaction] = Field(min_length=1, max_length=50)

    @model_validator(mode="after")
    def distinct_statement_lines(self):
        statement_ids = [
            item.statement_id
            for item in self.transactions
            if isinstance(item, StatementPosting)
        ]
        if len(statement_ids) != len(set(statement_ids)):
            raise ValueError("Each statement line may appear only once per batch.")
        match_ids = [
            item.data.line_id
            for item in self.transactions
            if isinstance(item, StatementMatchPost)
        ]
        if len(match_ids) != len(set(match_ids)):
            raise ValueError("Each ledger match may appear only once per batch.")
        return self


class AgentConfig(StrictModel):
    mode: Literal["disabled", "review"]


class ExtractedStatementLine(StrictModel):
    row: int = Field(gt=0, le=100000)
    date: dt_date
    amount: WholeCents("The statement amount")
    payee: str = Field(min_length=1, max_length=200)
    memo: str = Field(default="", max_length=500)
    check_number: str | None = Field(default=None, max_length=50)


class ExtractedStatement(StrictModel):
    bank_account_id: int = Field(gt=0)
    document_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    start_date: dt_date
    end_date: dt_date
    opening_balance: WholeCents("The opening balance")
    closing_balance: WholeCents("The closing balance")
    lines: list[ExtractedStatementLine] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def reconcile_extraction(self):
        if self.start_date > self.end_date:
            raise ValueError("Statement start must not be after its end.")
        if len({line.row for line in self.lines}) != len(self.lines):
            raise ValueError(
                "Each extracted statement row must have a unique row number."
            )
        if any(
            not self.start_date <= line.date <= self.end_date
            or not line.amount
            or not line.payee.strip()
            for line in self.lines
        ):
            raise ValueError(
                "Every statement row needs an in-period date, nonzero amount, and description."
            )
        if (
            self.opening_balance
            + sum((line.amount for line in self.lines), Decimal("0"))
            != self.closing_balance
        ):
            raise ValueError(
                "The extracted rows do not reconcile the opening and closing balances."
            )
        return self
