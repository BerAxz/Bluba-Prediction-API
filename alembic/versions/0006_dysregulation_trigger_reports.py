"""add dysregulation trigger reports and idempotent event identifiers"""

from alembic import op
import sqlalchemy as sa


revision = "0006_trigger_reports"
down_revision = "0005_adaptive_responses"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dysregulation_events", sa.Column("client_event_id", sa.String(255), nullable=True))
    op.create_index("ix_dysregulation_events_client_event_id", "dysregulation_events", ["client_event_id"], unique=True)

    op.create_table(
        "dysregulation_trigger_reports",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("case_id", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.String(50), sa.ForeignKey("dysregulation_events.id_evento", ondelete="CASCADE"), nullable=False),
        sa.Column("raw_text", sa.Text, nullable=False),
        sa.Column("reported_by_type", sa.String(30), nullable=False),
        sa.Column("observed_at", sa.DateTime, nullable=False),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.Column("analysis_status", sa.String(20), nullable=False),
        sa.Column("analysis_model", sa.String(100), nullable=True),
        sa.Column("analysis_version", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("event_id", name="uq_dysregulation_trigger_reports_event_id"),
    )
    op.create_index("ix_dysregulation_trigger_reports_case_id", "dysregulation_trigger_reports", ["case_id"])
    op.create_index("ix_dysregulation_trigger_reports_recorded_at", "dysregulation_trigger_reports", ["recorded_at"])

    op.create_table(
        "dysregulation_trigger_tags",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("trigger_report_id", sa.Integer, sa.ForeignKey("dysregulation_trigger_reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tag", sa.String(50), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("extractor", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_dysregulation_trigger_tags_report_id", "dysregulation_trigger_tags", ["trigger_report_id"])
    op.create_index("ix_dysregulation_trigger_tags_tag", "dysregulation_trigger_tags", ["tag"])


def downgrade():
    op.drop_index("ix_dysregulation_trigger_tags_tag", table_name="dysregulation_trigger_tags")
    op.drop_index("ix_dysregulation_trigger_tags_report_id", table_name="dysregulation_trigger_tags")
    op.drop_table("dysregulation_trigger_tags")
    op.drop_index("ix_dysregulation_trigger_reports_recorded_at", table_name="dysregulation_trigger_reports")
    op.drop_index("ix_dysregulation_trigger_reports_case_id", table_name="dysregulation_trigger_reports")
    op.drop_table("dysregulation_trigger_reports")
    op.drop_index("ix_dysregulation_events_client_event_id", table_name="dysregulation_events")
    op.drop_column("dysregulation_events", "client_event_id")
