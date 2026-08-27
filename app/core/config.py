from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from pathlib import Path

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://bluba:bluba@localhost:5432/bluba"
    api_contract_version: str = "0.3.0"
    application_timezone: str = "America/Santiago"
    openai_enabled: bool = False
    openai_api_key: str = ""
    openai_model: str = ""
    openai_usage_log: Path = Path("artifacts/openai_usage.jsonl")
    confidence_data_coverage_weight: float = 0.35
    confidence_recency_weight: float = 0.20
    confidence_history_depth_weight: float = 0.15
    confidence_model_stability_weight: float = 0.30
    confidence_history_half_life_days: float = 180.0
    confidence_history_reference_size: float = 90.0
    prediction_false_negative_cost: float = 5.0
    prediction_false_positive_cost: float = 1.0
    model_calibration_fraction: float = 0.25
    model_min_calibration_positives: int = 10
    model_min_calibration_negatives: int = 20
    model_bootstrap_estimators: int = 20
    confidence_base_importance: dict[str, float] = Field(default_factory=lambda: {
        "sleep": 0.20, "wake": 0.18, "regulation": 0.22, "session_alert": 0.15,
        "recent_dysregulation": 0.10, "gastrointestinal": 0.07, "medication": 0.03,
        "sensory_profile": 0.05, "trigger_history": 0.10,
    })
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
