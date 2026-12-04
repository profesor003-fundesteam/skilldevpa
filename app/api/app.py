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
from app.config import configure_logging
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


def create_app() -> FastAPI:
    """Crea y configura la instancia principal de la API REST."""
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

    # Traduce excepciones de dominio a codigos HTTP claros sin filtrar trazas.
    @api.exception_handler(InvalidParameterError)
    async def handle_invalid_parameter(
        _request: Request,
        exc: InvalidParameterError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": str(exc)},
        )

    @api.exception_handler(ConfigurationError)
    async def handle_configuration_error(
        _request: Request,
        exc: ConfigurationError,
    ) -> JSONResponse:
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
        # Registra el detalle tecnico en el servidor sin exponer rutas locales.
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
        logger.warning("Error al consultar API externa: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    api.include_router(router)
    return api


# Instancia lista para ejecutar con: uvicorn app.api.app:app --reload
app = create_app()
