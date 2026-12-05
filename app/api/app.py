"""Aplicacion principal FastAPI, ciclo de vida y manejo de errores."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app import __version__
from app.api.dependencies import close_cached_resources, get_settings
from app.api.routes import router
from app.api.security import configure_security_middlewares
from app.config import (
    DEFAULT_CHAT_RATE_LIMIT_REQUESTS,
    DEFAULT_CHAT_RATE_LIMIT_WINDOW_SECONDS,
    DEFAULT_CORS_ALLOWED_ORIGINS,
    configure_logging,
)
from app.exceptions import (
    ConfigurationError,
    DataSourceError,
    ExternalAPIError,
    GeminiServiceError,
    InvalidParameterError,
)

logger = logging.getLogger(__name__)

GENERIC_DATA_SOURCE_ERROR = (
    "Error interno al acceder a la fuente de datos local."
)


@asynccontextmanager
async def _lifespan(_api: FastAPI) -> AsyncIterator[None]:
    """Inicializa logging al arrancar y libera sesiones HTTP al detenerse."""
    try:
        log_level = get_settings().log_level
    except ConfigurationError:
        log_level = "INFO"
    configure_logging(log_level)
    logger.info("EcoEconomy Analyzer API iniciada (v%s).", __version__)
    try:
        yield
    finally:
        close_cached_resources()
        logger.info("Recursos de EcoEconomy Analyzer API liberados.")


def create_app(
    cors_allowed_origins: tuple[str, ...] | None = None,
    rate_limit_requests: int | None = None,
    rate_limit_window_seconds: int | None = None,
) -> FastAPI:
    """Crea la instancia FastAPI con middlewares de seguridad y rutas."""
    try:
        settings = get_settings()
    except ConfigurationError:
        settings = None

    resolved_origins = (
        cors_allowed_origins
        if cors_allowed_origins is not None
        else (
            settings.cors_allowed_origins
            if settings is not None
            else DEFAULT_CORS_ALLOWED_ORIGINS
        )
    )
    resolved_rl_requests = (
        rate_limit_requests
        if rate_limit_requests is not None
        else (
            settings.chat_rate_limit_requests
            if settings is not None
            else DEFAULT_CHAT_RATE_LIMIT_REQUESTS
        )
    )
    resolved_rl_window = (
        rate_limit_window_seconds
        if rate_limit_window_seconds is not None
        else (
            settings.chat_rate_limit_window_seconds
            if settings is not None
            else DEFAULT_CHAT_RATE_LIMIT_WINDOW_SECONDS
        )
    )

    api = FastAPI(
        title="EcoEconomy Analyzer API",
        description=(
            "API REST para consultar crecimiento economico (Banco Mundial), "
            "emisiones de CO2 (Our World in Data) e interpretacion asistida "
            "con Gemini."
        ),
        version=__version__,
        lifespan=_lifespan,
    )

    configure_security_middlewares(
        api=api,
        cors_allowed_origins=resolved_origins,
        rate_limit_requests=resolved_rl_requests,
        rate_limit_window_seconds=resolved_rl_window,
    )

    # Traduce excepciones de dominio a codigos HTTP claros sin filtrar trazas.
    @api.exception_handler(InvalidParameterError)
    async def handle_invalid_parameter(
        _request: Request,
        exc: InvalidParameterError,
    ) -> JSONResponse:
        """Responde HTTP 400 cuando falla la validacion de parametros."""
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": str(exc)},
        )

    @api.exception_handler(ConfigurationError)
    async def handle_configuration_error(
        _request: Request,
        exc: ConfigurationError,
    ) -> JSONResponse:
        """Responde HTTP 503 ante configuracion incompleta o invalida."""
        logger.warning("Error de configuracion en API: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": str(exc)},
        )

    @api.exception_handler(DataSourceError)
    async def handle_data_source_error(
        _request: Request,
        exc: DataSourceError,
    ) -> JSONResponse:
        """Responde HTTP 500 sanitizado sin exponer rutas del servidor."""
        logger.error("Error en fuente de datos local: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": GENERIC_DATA_SOURCE_ERROR},
        )

    @api.exception_handler(GeminiServiceError)
    async def handle_gemini_error(
        _request: Request,
        exc: GeminiServiceError,
    ) -> JSONResponse:
        """Responde HTTP 502 cuando falla la comunicacion con Gemini."""
        logger.warning("Error al consultar Gemini API: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    @api.exception_handler(ExternalAPIError)
    async def handle_external_api_error(
        _request: Request,
        exc: ExternalAPIError,
    ) -> JSONResponse:
        """Responde HTTP 502 cuando falla una fuente externa de datos."""
        logger.warning("Error al consultar API externa: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    api.include_router(router)
    return api


# Instancia lista para ejecutar con: uvicorn app.api.app:app --reload
app = create_app()
