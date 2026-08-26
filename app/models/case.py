import enum
from sqlalchemy import Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

class DataOrigin(str, enum.Enum):
    REAL = "REAL"
    SYNTHETIC = "SYNTHETIC"

class Case(Base):
    __tablename__ = "cases"
    id_caso: Mapped[str] = mapped_column(String(50), primary_key=True)
    rango_edad: Mapped[str] = mapped_column(String(100), nullable=False)
    diagnostico_principal: Mapped[str] = mapped_column(String(255), nullable=False)
    perfil_sensorial_predominante: Mapped[str] = mapped_column(String(255), nullable=False)
    data_origin: Mapped[DataOrigin] = mapped_column(Enum(DataOrigin, name="data_origin"), nullable=False, default=DataOrigin.REAL)
    synthetic_trajectory: Mapped[str | None] = mapped_column(String(50), nullable=True)
    synthetic_coverage_profile: Mapped[str | None] = mapped_column(String(50), nullable=True)
    goals: Mapped[list["Goal"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    sessions: Mapped[list["ProfessionalSession"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    daily_followups: Mapped[list["DailyFollowup"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    dysregulation_events: Mapped[list["DysregulationEvent"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    trigger_reports: Mapped[list["DysregulationTriggerReport"]] = relationship(back_populates="case", cascade="all, delete-orphan")
    adaptive_responses: Mapped[list["AdaptiveResponse"]] = relationship(cascade="all, delete-orphan")
    interventions: Mapped[list["InterventionRecord"]] = relationship(back_populates="case", cascade="all, delete-orphan")
