from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field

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
    id_evento: str; id_caso: str; fecha_hora: datetime; tipo_evento: str; intensidad: str; detonante_gatillante: str; estrategia_calma_aplicada: str; resultado_estrategia: str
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
    cutoff: date

class PredictionOut(BaseModel):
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

class PredictionExplanationItem(BaseModel):
    feature: str
    value: str | None
    direction: str
    relative_contribution: float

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
