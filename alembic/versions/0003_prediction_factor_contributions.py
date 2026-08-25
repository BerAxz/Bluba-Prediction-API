"""store prediction factor contribution details"""
from alembic import op
import sqlalchemy as sa

revision = "0003_factor_contrib"
down_revision = "0002_synthetic_latent_risk"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("prediction_factors", sa.Column("direction", sa.String(20), nullable=True))
    op.add_column("prediction_factors", sa.Column("relative_contribution", sa.Numeric(8, 6), nullable=True))
    op.execute("UPDATE prediction_factors SET direction = 'INCREASE', relative_contribution = 0 WHERE direction IS NULL")
    op.alter_column("prediction_factors", "direction", nullable=False)
    op.alter_column("prediction_factors", "relative_contribution", nullable=False)

def downgrade():
    op.drop_column("prediction_factors", "relative_contribution")
    op.drop_column("prediction_factors", "direction")
