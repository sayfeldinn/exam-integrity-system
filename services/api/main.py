from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from sqlalchemy import text

from core.config import settings
from core.database import engine
from routers import auth, courses, enrollment, exams, liveness, students
from schemas.health import HealthResponse
from services.cv_identity import close_cv_identity_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_cv_identity_client()
    await engine.dispose()


app = FastAPI(
    title=settings.PROJECT_NAME, version=settings.API_VERSION, lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
async def health_redirect():
    return RedirectResponse(url="/api/v1/health", status_code=307)


@app.get(
    "/api/v1/health", status_code=status.HTTP_200_OK, response_model=HealthResponse
)
async def health_check():
    """Health check endpoint verifying API and Database connectivity."""
    db_status = "healthy"
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:  # noqa: BLE001
        db_status = f"unhealthy: {e!s}"

    return HealthResponse(
        status="ok" if db_status == "healthy" else "degraded",
        database=db_status,
    )


api_prefix = "/api/v1"
app.include_router(auth.router, prefix=api_prefix)
app.include_router(students.router, prefix=api_prefix)
app.include_router(courses.router, prefix=api_prefix)
app.include_router(exams.router, prefix=api_prefix)
app.include_router(liveness.router, prefix=api_prefix)
app.include_router(enrollment.router, prefix=api_prefix)
