"""Add optional submission instructions to competitions."""

from alembic import op
import sqlalchemy as sa

revision = "749fa66ca8b1"
down_revision = "30b4922ebf85"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Fresh installations may already have the column via seed.py's create_all.
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("competitions") and not any(
        col["name"] == "submission_format" for col in inspector.get_columns("competitions")
    ):
        op.add_column(
            "competitions",
            sa.Column("submission_format", sa.Text(), nullable=False, server_default=""),
        )


def downgrade() -> None:
    op.drop_column("competitions", "submission_format")
