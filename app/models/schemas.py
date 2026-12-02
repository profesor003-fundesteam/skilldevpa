"""Modelos y contratos de datos compartidos entre servicios."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CountryInfo:
    """Representa un pais disponible para consulta."""

    iso_code: str
    country: str
