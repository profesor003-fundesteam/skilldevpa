"""Utilidades puras de validacion y normalizacion."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from app.exceptions import InvalidParameterError

ISO3_PATTERN = re.compile(r"^[A-Z]{3}$")
MIN_SUPPORTED_YEAR = 1750


def normalize_iso_code(iso_code: str) -> str:
    """Normaliza y valida un codigo de pais en formato ISO 3166-1 alpha-3.

    Args:
        iso_code: Codigo de pais recibido como entrada.

    Returns:
        Codigo ISO3 en mayusculas y sin espacios externos.

    Raises:
        InvalidParameterError: Si el valor no corresponde a 3 letras ASCII.
    """
    if not isinstance(iso_code, str):
        raise InvalidParameterError(
            "El codigo ISO3 debe ser una cadena de texto."
        )

    normalized = iso_code.strip().upper()
    if not ISO3_PATTERN.match(normalized):
        raise InvalidParameterError(
            f"Codigo ISO3 invalido: '{iso_code}'. Se esperan 3 letras "
            "(ejemplo: 'PAN')."
        )
    return normalized


def validate_year_range(
    start_year: int,
    end_year: int,
    min_year: int = MIN_SUPPORTED_YEAR,
    max_year: int | None = None,
) -> tuple[int, int]:
    """Valida un rango cerrado de anos para consultas de series temporales.

    Args:
        start_year: Ano inicial del analisis.
        end_year: Ano final del analisis.
        min_year: Limite inferior permitido.
        max_year: Limite superior permitido. Por defecto usa el ano actual.

    Returns:
        Tupla ``(start_year, end_year)`` validada.

    Raises:
        InvalidParameterError: Si los valores no son enteros validos o el
            rango resulta inconsistente.
    """
    if isinstance(start_year, bool) or not isinstance(start_year, int):
        raise InvalidParameterError("El ano inicial debe ser un entero.")
    if isinstance(end_year, bool) or not isinstance(end_year, int):
        raise InvalidParameterError("El ano final debe ser un entero.")

    upper_bound = max_year if max_year is not None else datetime.now().year

    if start_year < min_year or end_year < min_year:
        raise InvalidParameterError(
            f"Los anos deben ser mayores o iguales a {min_year}."
        )
    if start_year > upper_bound or end_year > upper_bound:
        raise InvalidParameterError(
            f"Los anos no pueden superar {upper_bound}."
        )
    if start_year > end_year:
        raise InvalidParameterError(
            "El ano inicial no puede ser mayor que el ano final."
        )

    return start_year, end_year


def validate_https_url(url: str) -> str:
    """Verifica que una URL utilice el esquema HTTPS y tenga host valido.

    Args:
        url: Direccion URL a validar.

    Returns:
        URL limpia sin espacios externos ni barra final redundante.

    Raises:
        InvalidParameterError: Si la URL no usa HTTPS o carece de dominio.
    """
    if not isinstance(url, str) or not url.strip():
        raise InvalidParameterError("La URL no puede estar vacia.")

    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme != "https" or not parsed.netloc:
        raise InvalidParameterError(
            f"URL insegura o invalida: '{url}'. Solo se permite HTTPS."
        )
    return cleaned


def resolve_safe_path(target: str | Path, base_dir: Path) -> Path:
    """Resuelve una ruta garantizando que no escape del directorio base.

    Las rutas relativas se resuelven respecto a ``base_dir`` y se valida que
    permanezcan contenidas dentro de ese directorio para prevenir ataques de
    *path traversal*.

    Args:
        target: Ruta relativa o absoluta solicitada.
        base_dir: Directorio raiz permitido para rutas relativas.

    Returns:
        Objeto ``Path`` resuelto de forma canonica.

    Raises:
        InvalidParameterError: Si una ruta relativa escapa de ``base_dir``.
    """
    base_resolved = base_dir.resolve()
    raw_path = Path(target)
    candidate = (
        raw_path.resolve()
        if raw_path.is_absolute()
        else (base_resolved / raw_path).resolve()
    )

    if not raw_path.is_absolute():
        try:
            candidate.relative_to(base_resolved)
        except ValueError as exc:
            raise InvalidParameterError(
                f"La ruta '{target}' escapa del directorio base del proyecto."
            ) from exc

    return candidate
