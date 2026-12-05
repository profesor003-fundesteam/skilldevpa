"""Carga y validacion centralizada de configuracion del proyecto."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

from app.exceptions import ConfigurationError, InvalidParameterError
from app.utils.helpers import resolve_safe_path, validate_https_url

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VALID_LOG_LEVELS = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}

DEFAULT_OWID_DATA_PATH = "data/owid_co2.csv"
DEFAULT_OWID_DATA_URL = (
    "https://owid-public.owid.io/data/co2/owid-co2-data.csv"
)
DEFAULT_WORLDBANK_BASE_URL = "https://api.worldbank.org/v2"
DEFAULT_WORLDBANK_INDICATOR = "NY.GDP.MKTP.KD"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_CORS_ALLOWED_ORIGINS: tuple[str, ...] = (
    "http://localhost:8501",
    "http://127.0.0.1:8501",
)
DEFAULT_CHAT_RATE_LIMIT_REQUESTS = 20
DEFAULT_CHAT_RATE_LIMIT_WINDOW_SECONDS = 60
DEPRECATED_GEMINI_MODEL_PREFIXES: tuple[str, ...] = ("gemini-1.5-",)
DEPRECATED_GEMINI_MODELS: frozenset[str] = frozenset({"gemini-2.5-flash"})

logger = logging.getLogger(__name__)


def is_deprecated_gemini_model(model: str) -> bool:
    """Devuelve True si el modelo Gemini configurado es obsoleto."""
    normalized = model.strip().lower()
    return normalized in DEPRECATED_GEMINI_MODELS or any(
        normalized.startswith(prefix)
        for prefix in DEPRECATED_GEMINI_MODEL_PREFIXES
    )


def _parse_int_env(
    name: str,
    default: int,
    min_value: int,
    max_value: int,
) -> int:
    """Lee y valida una variable de entorno entera dentro de un rango."""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default

    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(
            f"La variable de entorno '{name}' debe ser un numero entero."
        ) from exc

    if value < min_value or value > max_value:
        raise ConfigurationError(
            f"La variable '{name}' debe estar entre {min_value} y {max_value}."
        )
    return value


def _parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    """Lee y valida la lista de origenes CORS permitidos separados por coma."""
    if raw is None or not raw.strip():
        return DEFAULT_CORS_ALLOWED_ORIGINS

    origins: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip().rstrip("/")
        if not cleaned:
            continue
        if cleaned == "*":
            raise ConfigurationError(
                "CORS_ALLOWED_ORIGINS no permite el comodin '*'. "
                "Indica origenes explicitos (ej: http://localhost:8501)."
            )
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ConfigurationError(
                f"Origen CORS invalido: '{cleaned}'. Usa http:// o https://."
            )
        origins.append(cleaned)

    if not origins:
        return DEFAULT_CORS_ALLOWED_ORIGINS
    return tuple(origins)


@dataclass(frozen=True)
class Settings:
    """Parametros de configuracion inmutables para EcoEconomy Analyzer."""

    base_dir: Path
    owid_data_path: Path
    owid_data_url: str
    worldbank_api_base_url: str
    worldbank_gdp_indicator: str
    gemini_model: str
    http_timeout_seconds: int
    http_max_retries: int
    log_level: str
    # Se excluye de repr para evitar filtraciones accidentales en logs.
    gemini_api_key: str = field(default="", repr=False)
    cors_allowed_origins: tuple[str, ...] = DEFAULT_CORS_ALLOWED_ORIGINS
    chat_rate_limit_requests: int = DEFAULT_CHAT_RATE_LIMIT_REQUESTS
    chat_rate_limit_window_seconds: int = (
        DEFAULT_CHAT_RATE_LIMIT_WINDOW_SECONDS
    )

    @classmethod
    def from_env(
        cls,
        env_file: Path | None = None,
        base_dir: Path | None = None,
    ) -> Settings:
        """Construye la configuracion a partir de variables de entorno.

        Args:
            env_file: Ruta opcional a un archivo ``.env``. Si se omite, se
                busca ``.env`` en la raiz del proyecto.
            base_dir: Directorio base para resolver rutas relativas.

        Returns:
            Instancia validada de ``Settings``.

        Raises:
            ConfigurationError: Si alguna variable tiene un formato invalido.
        """
        root = (base_dir or PROJECT_ROOT).resolve()
        dotenv_path = env_file or (root / ".env")
        if dotenv_path.exists():
            load_dotenv(dotenv_path=dotenv_path, override=False)

        raw_owid_path = os.getenv(
            "OWID_DATA_PATH", DEFAULT_OWID_DATA_PATH
        ).strip()
        raw_owid_url = os.getenv(
            "OWID_DATA_URL", DEFAULT_OWID_DATA_URL
        ).strip()
        raw_wb_url = os.getenv(
            "WORLDBANK_API_BASE_URL", DEFAULT_WORLDBANK_BASE_URL
        ).strip()
        wb_indicator = os.getenv(
            "WORLDBANK_GDP_INDICATOR", DEFAULT_WORLDBANK_INDICATOR
        ).strip()
        gemini_model = os.getenv(
            "GEMINI_MODEL", DEFAULT_GEMINI_MODEL
        ).strip()
        gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        log_level = os.getenv("LOG_LEVEL", "INFO").strip().upper()

        if not wb_indicator:
            raise ConfigurationError(
                "WORLDBANK_GDP_INDICATOR no puede estar vacio."
            )
        if not gemini_model:
            raise ConfigurationError("GEMINI_MODEL no puede estar vacio.")
        if is_deprecated_gemini_model(gemini_model):
            logger.warning(
                "El modelo Gemini configurado ('%s') esta obsoleto. "
                "Actualiza GEMINI_MODEL a '%s'.",
                gemini_model,
                DEFAULT_GEMINI_MODEL,
            )
        if log_level not in VALID_LOG_LEVELS:
            raise ConfigurationError(
                f"LOG_LEVEL invalido: '{log_level}'. Valores validos: "
                f"{sorted(VALID_LOG_LEVELS)}."
            )

        try:
            owid_path = resolve_safe_path(raw_owid_path, root)
            owid_url = validate_https_url(raw_owid_url)
            wb_url = validate_https_url(raw_wb_url)
        except InvalidParameterError as exc:
            raise ConfigurationError(str(exc)) from exc

        timeout = _parse_int_env(
            "HTTP_TIMEOUT_SECONDS", default=15, min_value=1, max_value=120
        )
        retries = _parse_int_env(
            "HTTP_MAX_RETRIES", default=3, min_value=0, max_value=10
        )
        cors_origins = _parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS"))
        chat_rl_requests = _parse_int_env(
            "CHAT_RATE_LIMIT_REQUESTS",
            default=DEFAULT_CHAT_RATE_LIMIT_REQUESTS,
            min_value=1,
            max_value=1000,
        )
        chat_rl_window = _parse_int_env(
            "CHAT_RATE_LIMIT_WINDOW_SECONDS",
            default=DEFAULT_CHAT_RATE_LIMIT_WINDOW_SECONDS,
            min_value=1,
            max_value=3600,
        )

        return cls(
            base_dir=root,
            owid_data_path=owid_path,
            owid_data_url=owid_url,
            worldbank_api_base_url=wb_url,
            worldbank_gdp_indicator=wb_indicator,
            gemini_model=gemini_model,
            http_timeout_seconds=timeout,
            http_max_retries=retries,
            log_level=log_level,
            gemini_api_key=gemini_api_key,
            cors_allowed_origins=cors_origins,
            chat_rate_limit_requests=chat_rl_requests,
            chat_rate_limit_window_seconds=chat_rl_window,
        )


def configure_logging(level: str = "INFO") -> None:
    """Configura el formato estandar de registros de la aplicacion.

    Args:
        level: Nivel de severidad compatible con el modulo ``logging``.
    """
    normalized = level.strip().upper()
    if normalized not in VALID_LOG_LEVELS:
        normalized = "INFO"

    logging.basicConfig(
        level=getattr(logging, normalized),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
