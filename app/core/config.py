from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://bluba:bluba@localhost:5432/bluba"
    openai_enabled: bool = False
    openai_api_key: str = ""
    openai_model: str = ""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
