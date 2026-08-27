"""normalize dysregulation severity for the UI level scale"""

from alembic import op
import sqlalchemy as sa


revision = "0008_severity_level"
down_revision = "0007_statistical_eval"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dysregulation_events", sa.Column("severity_level", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_dysregulation_events_severity_level",
        "dysregulation_events",
        "severity_level BETWEEN 0 AND 4",
    )
    op.execute(
        """
        UPDATE dysregulation_events
        SET severity_level = CASE
            WHEN lower(intensidad) ~ '^nivel[[:space:]]*4' OR lower(intensidad) LIKE '%crisis%'
                 OR lower(intensidad) LIKE '%riesgo de seguridad%' THEN 4
            WHEN lower(intensidad) ~ '^nivel[[:space:]]*3' OR lower(intensidad) LIKE 'severa%'
                 OR lower(intensidad) LIKE 'alta%' THEN 3
            WHEN lower(intensidad) ~ '^nivel[[:space:]]*2' OR lower(intensidad) LIKE 'moderada%' THEN 2
            WHEN lower(intensidad) ~ '^nivel[[:space:]]*1' OR lower(intensidad) LIKE 'leve%' THEN 1
            WHEN lower(intensidad) ~ '^nivel[[:space:]]*0' THEN 0
            ELSE NULL
        END
        """
    )
    op.create_index(
        "ix_dysregulation_events_severity_level",
        "dysregulation_events",
        ["severity_level"],
    )


def downgrade():
    op.drop_index("ix_dysregulation_events_severity_level", table_name="dysregulation_events")
    op.drop_constraint(
        "ck_dysregulation_events_severity_level",
        "dysregulation_events",
        type_="check",
    )
    op.drop_column("dysregulation_events", "severity_level")
