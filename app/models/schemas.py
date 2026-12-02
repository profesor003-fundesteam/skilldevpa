"""Modelos y contratos de datos compartidos entre servicios."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass(frozen=True)
class CountryInfo:
    """Representa un pais disponible para consulta."""

    iso_code: str
    country: str


@dataclass(frozen=True)
class SourceCoverage:
    """Resumen de cobertura temporal y disponibilidad por fuente de datos."""

    iso_code: str
    requested_start_year: int
    requested_end_year: int
    owid_years: tuple[int, ...]
    worldbank_years: tuple[int, ...]
    comparable_years: tuple[int, ...]
    missing_years: tuple[int, ...]

    @property
    def has_comparable_data(self) -> bool:
        """Indica si existe al menos un ano valido en ambas fuentes."""
        return len(self.comparable_years) > 0

    @property
    def has_boundary_years(self) -> bool:
        """Indica si ambos extremos solicitados tienen datos comparables."""
        comparable = set(self.comparable_years)
        return (
            self.requested_start_year in comparable
            and self.requested_end_year in comparable
        )


@dataclass(frozen=True)
class ComparableDataset:
    """Resultado unificado de emisiones (OWID) y PIB (Banco Mundial)."""

    iso_code: str
    country: str
    data: pd.DataFrame
    coverage: SourceCoverage
    units: dict[str, str] = field(default_factory=dict)
