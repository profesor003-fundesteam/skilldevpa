"""Cliente en memoria para ejecutar Streamlit sin servidor FastAPI aparte."""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from dotenv import load_dotenv

from app import __version__
from app.config import Settings
from app.exceptions import InvalidParameterError
from app.models.schemas import (
    AnalysisResult,
    ChatMessage,
    ComparableDataset,
    GeminiResponse,
)
from app.services.analysis_service import analyze_comparable_dataset
from app.services.data_integration_service import DataIntegrationService
from app.services.gemini_service import GeminiService
from app.services.owid_service import OwidService
from app.services.worldbank_service import WorldBankService
from app.utils.context_builder import build_owid_context
from app.utils.helpers import normalize_iso_code
from frontend.api_client import (
    LOCAL_LOOPBACK_HOSTS,
    PROJECT_ROOT,
    EcoEconomyApiClient,
)

logger = logging.getLogger(__name__)

VALID_BACKEND_MODES = frozenset({"auto", "api", "local"})
MIN_API_KEY_LENGTH = 10
MAX_API_KEY_LENGTH = 200
STREAMLIT_SECRET_KEYS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "API_BASE_URL",
    "API_TIMEOUT_SECONDS",
    "BACKEND_MODE",
    "OWID_DATA_PATH",
    "OWID_DATA_URL",
    "WORLDBANK_API_BASE_URL",
    "WORLDBANK_GDP_INDICATOR",
    "HTTP_TIMEOUT_SECONDS",
    "HTTP_MAX_RETRIES",
    "LOG_LEVEL",
)


def validate_session_api_key(raw_key: str) -> str:
    """Valida el formato basico de una API key de sesion sin exponerla."""
    if not isinstance(raw_key, str):
        raise InvalidParameterError("La clave de Gemini API no es valida.")
    cleaned = raw_key.strip()
    if (
        len(cleaned) < MIN_API_KEY_LENGTH
        or len(cleaned) > MAX_API_KEY_LENGTH
        or not cleaned.isascii()
        or any(ch.isspace() for ch in cleaned)
    ):
        raise InvalidParameterError(
            "Formato de clave invalido. Pega tu GEMINI_API_KEY sin espacios."
        )
    return cleaned


def sync_streamlit_secrets_to_env(
    secrets: Mapping[str, Any] | None = None,
) -> None:
    """Copia claves permitidas desde st.secrets a os.environ si faltan."""
    source = secrets
    if source is None:
        try:
            import streamlit as st

            source = st.secrets
        except Exception as exc:
            logger.debug("No se pudieron leer st.secrets: %s", exc)
            return

    for key in STREAMLIT_SECRET_KEYS:
        if os.getenv(key):
            continue
        try:
            if key in source:
                raw_value = source[key]
                if isinstance(raw_value, (str, int, float)):
                    cleaned = str(raw_value).strip()
                    if cleaned:
                        os.environ[key] = cleaned
        except Exception as exc:
            logger.debug("No se pudo leer el secreto '%s': %s", key, exc)


class LocalEcoEconomyClient:
    """Cliente directo que invoca los servicios Python en el mismo proceso."""

    def __init__(
        self,
        settings: Settings,
        owid_service: OwidService | None = None,
        integration_service: DataIntegrationService | None = None,
    ) -> None:
        """Inicializa los servicios OWID y Banco Mundial en memoria."""
        self._settings = settings
        self._owid_service = owid_service or OwidService(
            data_path=settings.owid_data_path,
            data_url=settings.owid_data_url,
            timeout_seconds=settings.http_timeout_seconds,
        )
        if integration_service is not None:
            self._integration_service = integration_service
        else:
            wb_service = WorldBankService(
                base_url=settings.worldbank_api_base_url,
                indicator=settings.worldbank_gdp_indicator,
                timeout_seconds=settings.http_timeout_seconds,
                max_retries=settings.http_max_retries,
            )
            self._integration_service = DataIntegrationService(
                owid_service=self._owid_service,
                worldbank_service=wb_service,
            )

    @classmethod
    def from_env(
        cls,
        env_file: Path | None = None,
        base_dir: Path | None = None,
    ) -> LocalEcoEconomyClient:
        """Construye el cliente directo usando Settings.from_env()."""
        settings = Settings.from_env(env_file=env_file, base_dir=base_dir)
        return cls(settings=settings)

    @property
    def base_url(self) -> str:
        """Identificador descriptivo compatible con EcoEconomyApiClient."""
        return "direct://in-process"

    @property
    def backend_label(self) -> str:
        """Etiqueta legible del modo de ejecucion para la barra lateral."""
        return "Directo (servicios Python)"

    @property
    def supports_session_api_key(self) -> bool:
        """Permite usar una clave aislada en la sesion del navegador."""
        return True

    def close(self) -> None:
        """Libera la sesion HTTP interna del servicio del Banco Mundial."""
        self._integration_service.close()

    def get_health(self) -> dict[str, Any]:
        """Devuelve el estado del entorno local con el mismo formato API."""
        return {
            "status": "ok",
            "version": __version__,
            "owid_dataset_available": (
                self._settings.owid_data_path.is_file()
            ),
            "gemini_configured": bool(self._settings.gemini_api_key),
            "gemini_model": self._settings.gemini_model,
            "worldbank_indicator": self._settings.worldbank_gdp_indicator,
        }

    def get_countries(self) -> list[tuple[str, str]]:
        """Devuelve los paises del dataset OWID como pares (iso, etiqueta)."""
        countries = self._owid_service.get_available_countries()
        return [
            (item.iso_code, f"{item.country} ({item.iso_code})")
            for item in countries
        ]

    def get_country_years(self, iso_code: str) -> list[int]:
        """Devuelve los anos con datos de CO2 en OWID para un pais."""
        normalized_iso = normalize_iso_code(iso_code)
        return self._owid_service.get_available_years(
            normalized_iso,
            require_co2=True,
        )

    def get_analysis(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
        tolerance_pct: float = 1.0,
        only_comparable_years: bool = True,
    ) -> tuple[ComparableDataset, AnalysisResult]:
        """Ejecuta el cruce OWID + Banco Mundial y el analisis en memoria."""
        dataset = self._integration_service.get_comparable_dataset(
            iso_code=iso_code,
            start_year=start_year,
            end_year=end_year,
            only_comparable_years=only_comparable_years,
        )
        analysis = analyze_comparable_dataset(
            dataset=dataset,
            start_year=start_year,
            end_year=end_year,
            tolerance_pct=tolerance_pct,
        )
        return dataset, analysis

    def send_chat(
        self,
        country_code: str,
        start_year: int,
        end_year: int,
        question: str,
        tolerance_pct: float = 1.0,
        history: Sequence[ChatMessage] | None = None,
        api_key: str | None = None,
    ) -> GeminiResponse:
        """Consulta directamente a GeminiService con el analisis y OWID.

        Si se pasa ``api_key``, se usa solo para esta llamada sin guardarla en
        ``os.environ`` ni en ``self._settings`` para aislar cada sesion.
        """
        dataset = self._integration_service.get_comparable_dataset(
            iso_code=country_code,
            start_year=start_year,
            end_year=end_year,
            only_comparable_years=True,
        )
        analysis = analyze_comparable_dataset(
            dataset=dataset,
            start_year=start_year,
            end_year=end_year,
            tolerance_pct=tolerance_pct,
        )
        owid_context = build_owid_context(dataset, max_rows=30)

        cleaned_session_key = (
            api_key.strip() if isinstance(api_key, str) else ""
        )
        if cleaned_session_key:
            validated_key = validate_session_api_key(cleaned_session_key)
            gemini_service = GeminiService(
                api_key=validated_key,
                model=self._settings.gemini_model,
                timeout_seconds=self._settings.http_timeout_seconds,
            )
        else:
            gemini_service = GeminiService.from_settings(self._settings)

        try:
            return gemini_service.ask(
                question=question,
                analysis=analysis,
                history=history,
                extra_context=owid_context,
            )
        finally:
            gemini_service.close()


BackendClient = EcoEconomyApiClient | LocalEcoEconomyClient


def create_backend_client(
    env_file: Path | None = None,
    probe_timeout_seconds: float = 1.5,
) -> BackendClient:
    """Selecciona FastAPI (HTTP) o servicios locales segun BACKEND_MODE.

    - ``local``: usa siempre ``LocalEcoEconomyClient`` (ideal para Streamlit
      Community Cloud).
    - ``api``: usa siempre ``EcoEconomyApiClient`` hacia FastAPI.
    - ``auto`` (por defecto): si ``API_BASE_URL`` es remota, usa FastAPI; si
      es local y FastAPI responde ``/health``, usa FastAPI; en caso contrario
      cambia automaticamente al modo directo en memoria.
    """
    dotenv_path = env_file or (PROJECT_ROOT / ".env")
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path, override=False)

    mode = os.getenv("BACKEND_MODE", "auto").strip().lower() or "auto"
    if mode not in VALID_BACKEND_MODES:
        raise InvalidParameterError(
            f"BACKEND_MODE invalido: '{mode}'. "
            f"Valores validos: {sorted(VALID_BACKEND_MODES)}."
        )

    if mode == "local":
        return LocalEcoEconomyClient.from_env(env_file=env_file)

    api_client = EcoEconomyApiClient.from_env(env_file=env_file)
    if mode == "api":
        return api_client

    hostname = urlparse(api_client.base_url).hostname
    if hostname not in LOCAL_LOOPBACK_HOSTS:
        return api_client

    if api_client.is_available(timeout_seconds=probe_timeout_seconds):
        return api_client

    api_client.close()
    logger.info(
        "FastAPI no detectado en %s; usando modo directo en memoria.",
        api_client.base_url,
    )
    return LocalEcoEconomyClient.from_env(env_file=env_file)
