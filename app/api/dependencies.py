"""Proveedores de dependencias reutilizables para FastAPI."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from app.config import Settings
from app.services.data_integration_service import DataIntegrationService
from app.services.gemini_service import GeminiService
from app.services.owid_service import OwidService
from app.services.worldbank_service import WorldBankService


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Carga una sola vez la configuracion de variables de entorno."""
    return Settings.from_env()


@lru_cache(maxsize=1)
def get_owid_service() -> OwidService:
    """Reutiliza el servicio OWID en memoria para no releer el CSV."""
    settings = get_settings()
    return OwidService(
        data_path=settings.owid_data_path,
        data_url=settings.owid_data_url,
        timeout_seconds=settings.http_timeout_seconds,
    )


@lru_cache(maxsize=1)
def get_integration_service() -> DataIntegrationService:
    """Construye y cachea el servicio combinado OWID + Banco Mundial."""
    settings = get_settings()
    wb_service = WorldBankService(
        base_url=settings.worldbank_api_base_url,
        indicator=settings.worldbank_gdp_indicator,
        timeout_seconds=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    )
    return DataIntegrationService(
        owid_service=get_owid_service(),
        worldbank_service=wb_service,
    )


def get_gemini_service() -> Iterator[GeminiService]:
    """Construye y cierra el servicio de Gemini por cada solicitud."""
    service = GeminiService.from_settings(get_settings())
    try:
        yield service
    finally:
        service.close()


def close_cached_resources() -> None:
    """Cierra sesiones HTTP cacheadas y limpia los singletons al apagar."""
    if get_integration_service.cache_info().currsize > 0:
        get_integration_service().close()
    get_integration_service.cache_clear()
    get_owid_service.cache_clear()
    get_settings.cache_clear()
