"""Add processing fee assessments and dispute lifecycle."""
from alembic import op
from paycore.db.base import Base
from paycore import models  # noqa: F401

revision = "0004_fees_disputes"
down_revision = "0003_api_keys"
branch_labels = None
depends_on = None

def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind, tables=[
        Base.metadata.tables["processing_fees"],
        Base.metadata.tables["disputes"],
    ])

def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind, tables=[
        Base.metadata.tables["disputes"],
        Base.metadata.tables["processing_fees"],
    ])
