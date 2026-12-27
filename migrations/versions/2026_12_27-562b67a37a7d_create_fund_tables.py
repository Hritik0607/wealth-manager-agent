"""create schemes, nav_history and fund_metrics

The first step: creates the three empty tables from wealth_advisor/data/models.py.

Revision ID: 562b67a37a7d
Revises:
Create Date: 2026-12-27 13:07:01.499145
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# Alembic uses these to put the steps in order.
revision: str = "562b67a37a7d"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply this step."""
    op.create_table(
        "schemes",
        sa.Column("scheme_code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "asset_class",
            sa.Enum(
                "equity",
                "debt",
                "commodity",
                "alternative",
                name="assetclass",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("scheme_code"),
    )
    op.create_table(
        "fund_metrics",
        sa.Column("scheme_code", sa.String(length=20), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("cagr", sa.Double(), nullable=False),
        sa.Column("volatility", sa.Double(), nullable=False),
        sa.Column("max_drawdown", sa.Double(), nullable=False),
        sa.Column("sharpe", sa.Double(), nullable=False),
        sa.Column("risk_free_rate", sa.Double(), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(["scheme_code"], ["schemes.scheme_code"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("scheme_code", "as_of"),
    )
    op.create_table(
        "nav_history",
        sa.Column("scheme_code", sa.String(length=20), nullable=False),
        sa.Column("nav_date", sa.Date(), nullable=False),
        sa.Column("nav", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("source", sa.String(length=100), nullable=False),
        sa.CheckConstraint("nav > 0", name="nav_positive"),
        sa.ForeignKeyConstraint(["scheme_code"], ["schemes.scheme_code"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("scheme_code", "nav_date"),
    )


def downgrade() -> None:
    """Undo this step."""
    op.drop_table("nav_history")
    op.drop_table("fund_metrics")
    op.drop_table("schemes")
