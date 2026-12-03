"""Aplicacion principal FastAPI y manejo centralizado de errores."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app import __version__
from app.api.routes import router
from app.exceptions import (
    ConfigurationError,
    DataSourceError,
    ExternalAPIError,
    GeminiServiceError,
    InvalidParameterError,
)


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
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": str(exc)},
        )

    @api.exception_handler(DataSourceError)
    async def handle_data_source_error(
        _request: Request,
        exc: DataSourceError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": str(exc)},
        )

    @api.exception_handler(GeminiServiceError)
    async def handle_gemini_error(
        _request: Request,
        exc: GeminiServiceError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    @api.exception_handler(ExternalAPIError)
    async def handle_external_api_error(
        _request: Request,
        exc: ExternalAPIError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": str(exc)},
        )

    api.include_router(router)
    return api


# Instancia lista para ejecutar con: uvicorn app.api.app:app --reload
app = create_app()
