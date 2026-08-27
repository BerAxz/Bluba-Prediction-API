from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.services.timezone import as_utc

class GoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_objetivo: str; id_caso: str; profesion_responsable: str; area_intervencion: str; descripcion_objetivo: str; estado_objetivo: str
class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_sesion: str; id_caso: str; fecha_sesion: date; profesion: str; estado_asistencia: str; nivel_alerta_inicial: str; actividades_realizadas: str; nivel_alerta_final: str; observaciones_profesional: str
class DailyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_registro_diario: str; id_caso: str; fecha: date; calidad_sueno: str | None; modo_despertar: str | None; adherencia_medicacion: str | None; estado_gastrointestinal: str | None; nivel_regulacion_general_dia: str | None
class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_evento: str; id_caso: str; fecha_hora: datetime; tipo_evento: str; intensidad: str; severity_level: int | None = Field(None, ge=0, le=4); detonante_gatillante: str | None; estrategia_calma_aplicada: str; resultado_estrategia: str

    @field_serializer("fecha_hora")
    def serialize_fecha_hora(self, value: datetime) -> datetime:
        return as_utc(value)  # type: ignore[return-value]
class CaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_caso: str; rango_edad: str; diagnostico_principal: str; perfil_sensorial_predominante: str; data_origin: str
    goals: list[GoalOut] = Field(default_factory=list); sessions: list[SessionOut] = Field(default_factory=list); daily_followups: list[DailyOut] = Field(default_factory=list); dysregulation_events: list[EventOut] = Field(default_factory=list)
class TimelineItem(BaseModel):
    timestamp: datetime
    type: str
    id: str
    data: dict

class FeaturesOut(BaseModel):
    case_id: str
    cutoff: date
    features: dict

class PredictRequest(BaseModel):
    cutoff: date | datetime

class PredictionOut(BaseModel):
    prediction_id: int
    case_id: str
    cutoff: date
    risk_probability: float
    confidence: float
    risk_level: str
    wallet_score: int
    model_version: str
    training_source: str
    components: dict[str, float] | None = None
    missing_features: list[dict] = Field(default_factory=list)
    probability_interval: dict[str, float] | None = None
    decision_threshold: float | None = None
    alert_triggered: bool | None = None

class PredictionExplanationItem(BaseModel):
    feature: str
    value: str | None
    direction: str
    relative_contribution: float
    label: str | None = None

class ExplanationTextOut(BaseModel):
    explanation: str

class AdaptiveQuestionOut(BaseModel):
    needs_more_information: bool
    feature: str | None
    importance: float
    question: str | None
    reason: str | None
    question_id: str | None = None
    information_value: float | None = None
    possible_risk_range: dict[str, float] | None = None
    prediction_range: float | None = None
    options: list["AdaptiveOptionOut"] = Field(default_factory=list)


class AdaptiveOptionOut(BaseModel):
    code: str
    label: str

class AdaptiveResponseIn(BaseModel):
    question_id: str
    feature_name: str
    raw_answer: str = Field(min_length=1)
    observed_at: datetime
    source: str = "ADAPTIVE_QUESTION"
    client_response_id: str = Field(min_length=1)

class AdaptiveResponseOut(BaseModel):
    id: int
    case_id: str
    question_id: str
    feature_name: str
    raw_answer: str
    normalized_value: str
    observed_at: datetime
    recorded_at: datetime
    source: str
    client_response_id: str

class AdaptivePredictionOut(BaseModel):
    response: AdaptiveResponseOut
    prediction_before: PredictionOut
    prediction_after: PredictionOut

class StrategyRecommendation(BaseModel):
    strategy: str
    previous_outcome: str
    matched_signals: list[str]

class StrategiesOut(BaseModel):
    similar_previous_events: int
    strategies: list[StrategyRecommendation]

class BacktestingRunRequest(BaseModel):
    source: str = "SYNTHETIC"
    seed: int = 42


class InterventionCreateIn(BaseModel):
    occurred_at: datetime
    intervention_type: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1)
    adherence: Literal["APPLIED", "PARTIAL", "NOT_APPLIED", "UNKNOWN"]
    prediction_id: int | None = None
    client_intervention_id: str = Field(min_length=1)


class InterventionOutcomeIn(BaseModel):
    outcome_observed_at: datetime
    outcome: Literal["REGULATED", "PARTIAL", "NO_CHANGE", "WORSENED", "UNKNOWN"]
    notes: str | None = None


class InterventionOut(BaseModel):
    id: int
    case_id: str
    prediction_id: int | None
    occurred_at: datetime
    recorded_at: datetime
    intervention_type: str
    description: str
    adherence: str
    outcome_observed_at: datetime | None
    outcome: str | None
    outcome_notes: str | None
    client_intervention_id: str


class InterventionTypeEffectivenessOut(BaseModel):
    completed: int
    regulated: int
    worsened: int
    regulated_rate: float | None


class InterventionEffectivenessOut(BaseModel):
    case_id: str
    interventions: int
    completed_outcomes: int
    outcome_completion_rate: float
    regulated_rate: float | None
    outcomes: dict[str, int]
    by_intervention_type: dict[str, InterventionTypeEffectivenessOut]
    causal_effect_estimated: Literal[False]
    reason: Literal["DESCRIPTIVE_ONLY_NO_CONTROL_GROUP"]


class DysregulationCreateIn(BaseModel):
    occurred_at: datetime
    type: str = Field(min_length=1)
    intensity: str = Field(min_length=1)
    suspected_trigger_text: str | None = None
    strategy_applied: str = Field(min_length=1)
    strategy_result: str = Field(min_length=1)
    reported_by_type: Literal["FAMILY", "PROFESSIONAL", "EDUCATIONAL", "OTHER"]
    client_event_id: str = Field(min_length=1)


class TriggerTagOut(BaseModel):
    tag: str
    confidence: float | None = None


class TriggerReportOut(BaseModel):
    raw_text: str | None
    analysis_status: str
    reported_by_type: str | None = None
    observed_at: datetime | None = None
    recorded_at: datetime | None = None
    analysis_model: str | None = None
    analysis_version: str | None = None
    tags: list[TriggerTagOut] = Field(default_factory=list)


class TriggerSummaryOut(BaseModel):
    raw_text: str | None
    tags: list[str] = Field(default_factory=list)


class DysregulationEventApiOut(BaseModel):
    id: str
    case_id: str
    occurred_at: datetime
    type: str
    intensity: str
    severity_level: int | None = Field(None, ge=0, le=4)
    client_event_id: str | None = None


class DysregulationCreateOut(BaseModel):
    event: DysregulationEventApiOut
    trigger_report: TriggerReportOut | None = None


class DysregulationStrategyOut(BaseModel):
    description: str
    result: str


class DysregulationContextOut(BaseModel):
    prediction_before_event: "PredictionSnapshotOut | None" = None


class DysregulationDetailOut(BaseModel):
    event: DysregulationEventApiOut
    trigger_analysis: TriggerReportOut
    strategy: DysregulationStrategyOut
    context: DysregulationContextOut


class DysregulationHistoryItemOut(BaseModel):
    event_id: str
    occurred_at: datetime
    type: str
    intensity: str
    severity_level: int | None = Field(None, ge=0, le=4)
    suspected_trigger: TriggerSummaryOut
    strategy: DysregulationStrategyOut


class DysregulationHistoryOut(BaseModel):
    case_id: str
    total: int
    items: list[DysregulationHistoryItemOut]


class PredictionSnapshotOut(BaseModel):
    id: int
    risk_probability: float
    confidence: float
    created_at: datetime
    model_version: str


class RiskChangeItemOut(BaseModel):
    feature: str
    label: str
    previous_value: str | None
    current_value: str | None
    direction: str
    relative_change_contribution: float


class RiskChangeExplanationOut(BaseModel):
    case_id: str
    comparison_supported: bool
    reason: str | None = None
    previous_prediction: PredictionSnapshotOut | None = None
    current_prediction: PredictionSnapshotOut
    risk_change: dict
    main_changes: list[RiskChangeItemOut] = Field(default_factory=list)


class HealthOut(BaseModel):
    status: str
    database: str
    model: str
    contract_version: str
    timezone: str
