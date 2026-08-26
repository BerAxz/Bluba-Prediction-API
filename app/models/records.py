from datetime import date, datetime
from sqlalchemy import Date, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

class Goal(Base):
    __tablename__ = "goals"
    id_objetivo: Mapped[str] = mapped_column(String(50), primary_key=True)
    id_caso: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    profesion_responsable: Mapped[str] = mapped_column(String(150), nullable=False)
    area_intervencion: Mapped[str] = mapped_column(String(255), nullable=False)
    descripcion_objetivo: Mapped[str] = mapped_column(Text, nullable=False)
    estado_objetivo: Mapped[str] = mapped_column(String(100), nullable=False)
    case: Mapped["Case"] = relationship(back_populates="goals")

class ProfessionalSession(Base):
    __tablename__ = "professional_sessions"
    id_sesion: Mapped[str] = mapped_column(String(50), primary_key=True)
    id_caso: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    fecha_sesion: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    profesion: Mapped[str] = mapped_column(String(150), nullable=False)
    estado_asistencia: Mapped[str] = mapped_column(String(100), nullable=False)
    nivel_alerta_inicial: Mapped[str] = mapped_column(String(150), nullable=False)
    actividades_realizadas: Mapped[str] = mapped_column(Text, nullable=False)
    nivel_alerta_final: Mapped[str] = mapped_column(String(150), nullable=False)
    observaciones_profesional: Mapped[str] = mapped_column(Text, nullable=False)
    case: Mapped["Case"] = relationship(back_populates="sessions")

class DailyFollowup(Base):
    __tablename__ = "daily_followups"
    id_registro_diario: Mapped[str] = mapped_column(String(50), primary_key=True)
    id_caso: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    fecha: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    calidad_sueno: Mapped[str | None] = mapped_column(String(100), nullable=True)
    modo_despertar: Mapped[str | None] = mapped_column(String(150), nullable=True)
    adherencia_medicacion: Mapped[str | None] = mapped_column(String(100), nullable=True)
    estado_gastrointestinal: Mapped[str | None] = mapped_column(String(100), nullable=True)
    nivel_regulacion_general_dia: Mapped[str | None] = mapped_column(String(150), nullable=True)
    latent_risk_probability: Mapped[float | None] = mapped_column(nullable=True)
    adaptive_response_id: Mapped[int | None] = mapped_column(ForeignKey("adaptive_responses.id", ondelete="SET NULL"), nullable=True, index=True)
    case: Mapped["Case"] = relationship(back_populates="daily_followups")

class DysregulationEvent(Base):
    __tablename__ = "dysregulation_events"
    id_evento: Mapped[str] = mapped_column(String(50), primary_key=True)
    id_caso: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    tipo_evento: Mapped[str] = mapped_column(String(150), nullable=False)
    intensidad: Mapped[str] = mapped_column(String(100), nullable=False)
    detonante_gatillante: Mapped[str] = mapped_column(Text, nullable=False)
    estrategia_calma_aplicada: Mapped[str] = mapped_column(Text, nullable=False)
    resultado_estrategia: Mapped[str] = mapped_column(String(150), nullable=False)
    case: Mapped["Case"] = relationship(back_populates="dysregulation_events")

class AdaptiveResponse(Base):
    __tablename__ = "adaptive_responses"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    prediction_id: Mapped[int | None] = mapped_column(ForeignKey("predictions.id", ondelete="SET NULL"), nullable=True, index=True)
    question_id: Mapped[str] = mapped_column(String(255), nullable=False)
    feature_name: Mapped[str] = mapped_column(String(100), nullable=False)
    raw_answer: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_value: Mapped[str] = mapped_column(String(150), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False)
    client_response_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
