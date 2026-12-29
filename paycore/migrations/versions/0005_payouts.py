"""Add payout instructions."""
from alembic import op
from paycore.db.base import Base
from paycore import models  # noqa: F401
revision = "0005_payouts"
down_revision = "0004_fees_disputes"
branch_labels = None
depends_on = None
def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables["payouts"]])
def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables["payouts"]])
