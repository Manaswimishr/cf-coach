from fastapi import FastAPI

from app.api import health

app = FastAPI(title="CF Coach")
app.include_router(health.router)
