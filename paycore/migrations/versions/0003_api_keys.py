"""Add merchant API keys."""
from alembic import op
from paycore.db.base import Base
from paycore import models  # noqa: F401

revision = "0003_api_keys"
down_revision = "0002_reconciliation"
branch_labels = None
depends_on = None

def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), tables=[Base.metadata.tables["api_keys"]])

def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), tables=[Base.metadata.tables["api_keys"]])
