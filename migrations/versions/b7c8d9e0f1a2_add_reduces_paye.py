"""reduces_paye flag (Zimbabwe localisation, Phase 0)

Adds a fourth wage-base reduction flag alongside the US federal/state/FICA
flags, on both the benefit-code rule and the posted stub snapshot. Approved
pension / NSSA-type pre-tax codes reduce the Zimbabwe PAYE-taxable wage base
independently of the US bases. The benefits engine tracks the PAYE base in
CalcResult.paye_base; the PAYE calculator itself is a later phase.

Existing rows default to False — US behaviour is unchanged.

Revision ID: b7c8d9e0f1a2
Revises: f8a9b0c1d2e3
Create Date: 2026-12-23

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b7c8d9e0f1a2"
down_revision: Union[str, None] = "f8a9b0c1d2e3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "benefit_codes",
        sa.Column(
            "reduces_paye",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "pay_stub_benefits",
        sa.Column(
            "reduces_paye",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("pay_stub_benefits", "reduces_paye")
    op.drop_column("benefit_codes", "reduces_paye")
