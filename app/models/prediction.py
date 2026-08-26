from datetime import datetime
from decimal import Decimal
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base

class Prediction(Base):
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id_caso", ondelete="CASCADE"), index=True)
    prediction_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    data_cutoff: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    prediction_horizon_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_probability: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    wallet_score: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(50), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    trend: Mapped[str] = mapped_column(String(50), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(100), nullable=False)
    model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    decision_threshold: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    alert_triggered: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    interval_lower: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    interval_upper: Mapped[Decimal | None] = mapped_column(Numeric(5, 4), nullable=True)
    factors: Mapped[list["PredictionFactor"]] = relationship(back_populates="prediction", cascade="all, delete-orphan")
    missing_features: Mapped[list["PredictionMissingFeature"]] = relationship(back_populates="prediction", cascade="all, delete-orphan")
    interventions: Mapped[list["InterventionRecord"]] = relationship(back_populates="prediction")

class PredictionFactor(Base):
    __tablename__ = "prediction_factors"
    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    feature: Mapped[str] = mapped_column("factor", String(255), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=True)
    direction: Mapped[str] = mapped_column(String(20), nullable=False)
    relative_contribution: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    prediction: Mapped["Prediction"] = relationship(back_populates="factors")

class PredictionMissingFeature(Base):
    __tablename__ = "prediction_missing_features"
    id: Mapped[int] = mapped_column(primary_key=True)
    prediction_id: Mapped[int] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), index=True)
    feature: Mapped[str] = mapped_column(String(255), nullable=False)
    confidence_penalty: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False, default=0)
    reason: Mapped[str] = mapped_column(String(100), nullable=False, default="MISSING_INPUT")
    prediction: Mapped["Prediction"] = relationship(back_populates="missing_features")
