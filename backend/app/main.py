from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import get_settings
from .database import init_db
from .routers import deployments, health, security, targets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("bridgeops.api")


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        logger.info("Nexora database initialized (env=%s)", settings.app_env)
        yield

    application = FastAPI(
        title="Nexora Control Plane API",
        version="0.1.0",
        description="Hybrid Cloud Deployment Management Platform coordinating Jenkins, AWS EC2, AWS Lambda, and VirtualBox.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins_list(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Nexora-Callback-Token", "X-BridgeOps-Callback-Token"],
    )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An internal server error occurred. Check backend logs for details."},
        )

    application.include_router(health.router)
    application.include_router(targets.router)
    application.include_router(deployments.router)
    application.include_router(security.router)

    return application


app = create_app()
