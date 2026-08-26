"""add statistical prediction fields, synthetic cohorts, and interventions"""

from alembic import op
import sqlalchemy as sa


revision = "0007_statistical_eval"
down_revision = "0006_trigger_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cases", sa.Column("synthetic_trajectory", sa.String(50), nullable=True))
    op.add_column("cases", sa.Column("synthetic_coverage_profile", sa.String(50), nullable=True))
    op.add_column("predictions", sa.Column("decision_threshold", sa.Numeric(5, 4), nullable=True))
    op.add_column("predictions", sa.Column("alert_triggered", sa.Boolean(), nullable=True))
    op.add_column("predictions", sa.Column("interval_lower", sa.Numeric(5, 4), nullable=True))
    op.add_column("predictions", sa.Column("interval_upper", sa.Numeric(5, 4), nullable=True))

    op.create_table(
        "intervention_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False),
        sa.Column("prediction_id", sa.Integer(), sa.ForeignKey("predictions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("intervention_type", sa.String(100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("adherence", sa.String(30), nullable=False),
        sa.Column("outcome_observed_at", sa.DateTime(), nullable=True),
        sa.Column("outcome", sa.String(30), nullable=True),
        sa.Column("outcome_notes", sa.Text(), nullable=True),
        sa.Column("client_intervention_id", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("client_intervention_id", name="uq_intervention_records_client_id"),
    )
    op.create_index("ix_intervention_records_case_id", "intervention_records", ["case_id"])
    op.create_index("ix_intervention_records_prediction_id", "intervention_records", ["prediction_id"])
    op.create_index("ix_intervention_records_occurred_at", "intervention_records", ["occurred_at"])
    op.create_index("ix_intervention_records_client_id", "intervention_records", ["client_intervention_id"], unique=True)


def downgrade():
    op.drop_index("ix_intervention_records_client_id", table_name="intervention_records")
    op.drop_index("ix_intervention_records_occurred_at", table_name="intervention_records")
    op.drop_index("ix_intervention_records_prediction_id", table_name="intervention_records")
    op.drop_index("ix_intervention_records_case_id", table_name="intervention_records")
    op.drop_table("intervention_records")
    op.drop_column("predictions", "interval_upper")
    op.drop_column("predictions", "interval_lower")
    op.drop_column("predictions", "alert_triggered")
    op.drop_column("predictions", "decision_threshold")
    op.drop_column("cases", "synthetic_coverage_profile")
    op.drop_column("cases", "synthetic_trajectory")
