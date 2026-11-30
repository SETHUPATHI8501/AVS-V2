from contextlib import asynccontextmanager
import time

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import Base, engine, ensure_schema_columns
from routers.cases import router as cases_router
from routers.dashboard import router as dashboard_router
from routers.devices import router as devices_router
from routers.fingerprinting import router as fingerprinting_router
from routers.verification import router as verification_router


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
    yield


app = FastAPI(title="ASVRF Platform", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
