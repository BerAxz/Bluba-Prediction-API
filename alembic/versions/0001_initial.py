"""initial schema"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    origin = sa.Enum("REAL", "SYNTHETIC", name="data_origin")
    op.create_table("cases", sa.Column("id_caso", sa.String(50), primary_key=True), sa.Column("rango_edad", sa.String(100), nullable=False), sa.Column("diagnostico_principal", sa.String(255), nullable=False), sa.Column("perfil_sensorial_predominante", sa.String(255), nullable=False), sa.Column("data_origin", origin, nullable=False))
    op.create_table("goals", sa.Column("id_objetivo", sa.String(50), primary_key=True), sa.Column("id_caso", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False), sa.Column("profesion_responsable", sa.String(150), nullable=False), sa.Column("area_intervencion", sa.String(255), nullable=False), sa.Column("descripcion_objetivo", sa.Text, nullable=False), sa.Column("estado_objetivo", sa.String(100), nullable=False))
    op.create_table("professional_sessions", sa.Column("id_sesion", sa.String(50), primary_key=True), sa.Column("id_caso", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False), sa.Column("fecha_sesion", sa.Date, nullable=False), sa.Column("profesion", sa.String(150), nullable=False), sa.Column("estado_asistencia", sa.String(100), nullable=False), sa.Column("nivel_alerta_inicial", sa.String(150), nullable=False), sa.Column("actividades_realizadas", sa.Text, nullable=False), sa.Column("nivel_alerta_final", sa.String(150), nullable=False), sa.Column("observaciones_profesional", sa.Text, nullable=False))
    op.create_table("daily_followups", sa.Column("id_registro_diario", sa.String(50), primary_key=True), sa.Column("id_caso", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False), sa.Column("fecha", sa.Date, nullable=False), sa.Column("calidad_sueno", sa.String(100), nullable=False), sa.Column("modo_despertar", sa.String(150), nullable=False), sa.Column("adherencia_medicacion", sa.String(100), nullable=False), sa.Column("estado_gastrointestinal", sa.String(100), nullable=False), sa.Column("nivel_regulacion_general_dia", sa.String(150), nullable=False))
    op.create_table("dysregulation_events", sa.Column("id_evento", sa.String(50), primary_key=True), sa.Column("id_caso", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False), sa.Column("fecha_hora", sa.DateTime, nullable=False), sa.Column("tipo_evento", sa.String(150), nullable=False), sa.Column("intensidad", sa.String(100), nullable=False), sa.Column("detonante_gatillante", sa.Text, nullable=False), sa.Column("estrategia_calma_aplicada", sa.Text, nullable=False), sa.Column("resultado_estrategia", sa.String(150), nullable=False))
    op.create_table("predictions", sa.Column("id", sa.Integer, primary_key=True), sa.Column("case_id", sa.String(50), sa.ForeignKey("cases.id_caso", ondelete="CASCADE"), nullable=False), sa.Column("prediction_time", sa.DateTime, nullable=False), sa.Column("data_cutoff", sa.DateTime, nullable=False), sa.Column("prediction_horizon_hours", sa.Integer, nullable=False), sa.Column("risk_probability", sa.Numeric(5,4), nullable=False), sa.Column("wallet_score", sa.Numeric(7,2), nullable=False), sa.Column("risk_level", sa.String(50), nullable=False), sa.Column("confidence", sa.Numeric(5,4), nullable=False), sa.Column("trend", sa.String(50), nullable=False), sa.Column("alert_type", sa.String(100), nullable=False), sa.Column("model_version", sa.String(100), nullable=False))
    op.create_table("prediction_factors", sa.Column("id", sa.Integer, primary_key=True), sa.Column("prediction_id", sa.Integer, sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False), sa.Column("factor", sa.String(255), nullable=False), sa.Column("value", sa.Text))
    op.create_table("prediction_missing_features", sa.Column("id", sa.Integer, primary_key=True), sa.Column("prediction_id", sa.Integer, sa.ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False), sa.Column("feature", sa.String(255), nullable=False))
    for table, column in [("goals","id_caso"),("professional_sessions","id_caso"),("daily_followups","id_caso"),("dysregulation_events","id_caso"),("predictions","case_id")]: op.create_index(f"ix_{table}_{column}", table, [column])

def downgrade():
    for table in ["prediction_missing_features","prediction_factors","predictions","dysregulation_events","daily_followups","professional_sessions","goals","cases"]: op.drop_table(table)
    sa.Enum(name="data_origin").drop(op.get_bind())
