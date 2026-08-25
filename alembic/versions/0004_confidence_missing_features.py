"""store confidence penalties for missing features"""
from alembic import op
import sqlalchemy as sa

revision = "0004_confidence_missing"
down_revision = "0003_factor_contrib"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("prediction_missing_features", sa.Column("confidence_penalty", sa.Numeric(8, 6), nullable=True))
    op.add_column("prediction_missing_features", sa.Column("reason", sa.String(100), nullable=True))
    op.execute("UPDATE prediction_missing_features SET confidence_penalty = 0, reason = 'MISSING_INPUT' WHERE confidence_penalty IS NULL")
    op.alter_column("prediction_missing_features", "confidence_penalty", nullable=False)
    op.alter_column("prediction_missing_features", "reason", nullable=False)

def downgrade():
    op.drop_column("prediction_missing_features", "reason")
    op.drop_column("prediction_missing_features", "confidence_penalty")
