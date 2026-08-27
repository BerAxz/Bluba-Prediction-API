from fastapi import FastAPI
from app.api.routes import router
from app.core.config import settings

app = FastAPI(title="BLUBA Predict API", version=settings.api_contract_version)
app.include_router(router)
