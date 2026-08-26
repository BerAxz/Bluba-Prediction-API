"""persist adaptive responses with receipt-time provenance"""
from alembic import op
import sqlalchemy as sa

revision = "0005_adaptive_responses"
down_revision = "0004_confidence_missing"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        "adaptive_responses",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("case_id", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False),
        sa.Column("prediction_id", sa.Integer, sa.ForeignKey("predictions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("question_id", sa.String(255), nullable=False),
        sa.Column("feature_name", sa.String(100), nullable=False),
        sa.Column("raw_answer", sa.Text, nullable=False),
        sa.Column("normalized_value", sa.String(150), nullable=False),
        sa.Column("observed_at", sa.DateTime, nullable=False),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.Column("source", sa.String(100), nullable=False),
        sa.Column("client_response_id", sa.String(255), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_adaptive_responses_case_id", "adaptive_responses", ["case_id"])
    op.create_index("ix_adaptive_responses_prediction_id", "adaptive_responses", ["prediction_id"])
    op.add_column("daily_followups", sa.Column("adaptive_response_id", sa.Integer, sa.ForeignKey("adaptive_responses.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_daily_followups_adaptive_response_id", "daily_followups", ["adaptive_response_id"])

def downgrade():
    op.drop_index("ix_daily_followups_adaptive_response_id", table_name="daily_followups")
    op.drop_column("daily_followups", "adaptive_response_id")
    op.drop_index("ix_adaptive_responses_prediction_id", table_name="adaptive_responses")
    op.drop_index("ix_adaptive_responses_case_id", table_name="adaptive_responses")
    op.drop_table("adaptive_responses")
