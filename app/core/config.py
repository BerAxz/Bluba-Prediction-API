from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://bluba:bluba@localhost:5432/bluba"
    openai_enabled: bool = False
    openai_api_key: str = ""
    openai_model: str = ""
    confidence_data_coverage_weight: float = 0.60
    confidence_recency_weight: float = 0.25
    confidence_history_depth_weight: float = 0.15
    confidence_base_importance: dict[str, float] = Field(default_factory=lambda: {
        "sleep": 0.20, "wake": 0.18, "regulation": 0.22, "session_alert": 0.15,
        "recent_dysregulation": 0.10, "gastrointestinal": 0.07, "medication": 0.03,
        "sensory_profile": 0.05,
    })
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
