from contextlib import asynccontextmanager
import os
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import Base, SessionLocal, engine, ensure_schema_columns
from routers.auth import router as auth_router
from routers.cases import router as cases_router
from routers.dashboard import router as dashboard_router
from routers.devices import router as devices_router
from routers.fingerprinting import router as fingerprinting_router
from routers.verification import router as verification_router
from services.auth import initialize_bootstrap_admin


@asynccontextmanager
async def lifespan(_: FastAPI):
    last_error: Exception | None = None
    for _ in range(10):
        try:
            Base.metadata.create_all(bind=engine)
            ensure_schema_columns(engine)
            break
        except Exception as error:
            last_error = error
            time.sleep(2)
    else:
        if last_error is not None:
            raise last_error
    with SessionLocal() as db:
        initialize_bootstrap_admin(db)
    yield


app = FastAPI(title="ASVRF Platform", version="1.0.0", lifespan=lifespan)
cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "ASVRF_CORS_ORIGINS",
        "http://localhost:5173,http://localhost:3000",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(auth_router, prefix="/api")
app.include_router(verification_router, prefix="/api", tags=["verification"])
app.include_router(devices_router, prefix="/api")
app.include_router(fingerprinting_router, prefix="/api")
app.include_router(cases_router, prefix="/api")
app.include_router(dashboard_router, prefix="/api")


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "ASVRF Platform API is running"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
