"""add synthetic latent daily risk"""
from alembic import op
import sqlalchemy as sa

revision = "0002_synthetic_latent_risk"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

def upgrade():
    for column in ["calidad_sueno", "modo_despertar", "adherencia_medicacion", "estado_gastrointestinal", "nivel_regulacion_general_dia"]:
        op.alter_column("daily_followups", column, existing_type=sa.String(), nullable=True)
    op.add_column("daily_followups", sa.Column("latent_risk_probability", sa.Numeric(6, 5), nullable=True))

def downgrade():
    op.drop_column("daily_followups", "latent_risk_probability")
    for column in ["calidad_sueno", "modo_despertar", "adherencia_medicacion", "estado_gastrointestinal", "nivel_regulacion_general_dia"]:
        op.alter_column("daily_followups", column, existing_type=sa.String(), nullable=False)
