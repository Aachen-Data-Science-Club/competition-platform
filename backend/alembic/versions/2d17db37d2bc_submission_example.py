"""Store an optional submission example for each competition."""

from alembic import op
import sqlalchemy as sa

revision = "2d17db37d2bc"
down_revision = "749fa66ca8b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # seed.py can create the current schema before Alembic runs.
    columns = sa.inspect(op.get_bind()).get_columns("competitions")
    if not any(column["name"] == "submission_example" for column in columns):
        op.add_column(
            "competitions",
            sa.Column("submission_example", sa.Text(), nullable=False, server_default=""),
        )


def downgrade() -> None:
    op.drop_column("competitions", "submission_example")
