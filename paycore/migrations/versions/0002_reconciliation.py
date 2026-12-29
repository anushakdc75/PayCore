"""Add settlement reconciliation batch and item tables."""
from alembic import op
from paycore.db.base import Base
from paycore import models  # noqa: F401

revision = "0002_reconciliation"
down_revision = "0001_database_foundation"
branch_labels = None
depends_on = None

def upgrade() -> None:
    # Metadata create_all(checkfirst) creates only the two new reconciliation tables.
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[
        Base.metadata.tables["reconciliation_batches"],
        Base.metadata.tables["reconciliation_items"],
    ])

def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=[
        Base.metadata.tables["reconciliation_items"],
        Base.metadata.tables["reconciliation_batches"],
    ])
