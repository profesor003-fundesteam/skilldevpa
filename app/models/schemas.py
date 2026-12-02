"""Modelos y contratos de datos compartidos entre servicios."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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


@dataclass(frozen=True)
class AnalysisResult:
    """Resultado completo del analisis entre dos anos para un pais."""

    country_code: str
    start_year: int
    end_year: int
    gdp_start: float | None
    gdp_end: float | None
    co2_start: float | None
    co2_end: float | None
    gdp_variation_pct: float | None
    co2_variation_pct: float | None
    carbon_intensity_start: float | None
    carbon_intensity_end: float | None
    carbon_intensity_variation_pct: float | None
    gdp_trend: str
    co2_trend: str
    classification: str
    country: str = ""
    decoupling_status: str = "no_aplica"
    tolerance_pct: float = 1.0
    units: dict[str, str] = field(default_factory=dict)
    comparable_years: tuple[int, ...] = ()
    missing_years: tuple[int, ...] = ()

    def to_context_dict(self) -> dict[str, Any]:
        """Convierte el resultado en un diccionario simple para Gemini y API.

        Usa solo tipos basicos de Python para poder pasarlo a JSON sin
        problemas.
        """
        # Si no hay nombre de pais, usamos el codigo ISO3 como respaldo.
        country_name = self.country or self.country_code
        return {
            "country_code": self.country_code,
            "country": country_name,
            "period": {
                "start_year": self.start_year,
                "end_year": self.end_year,
            },
            "indicators": {
                "gdp_start": self.gdp_start,
                "gdp_end": self.gdp_end,
                "gdp_variation_pct": self.gdp_variation_pct,
                "co2_start": self.co2_start,
                "co2_end": self.co2_end,
                "co2_variation_pct": self.co2_variation_pct,
                "carbon_intensity_start": self.carbon_intensity_start,
                "carbon_intensity_end": self.carbon_intensity_end,
                "carbon_intensity_variation_pct": (
                    self.carbon_intensity_variation_pct
                ),
            },
            "trends": {
                "gdp_trend": self.gdp_trend,
                "co2_trend": self.co2_trend,
                "tolerance_pct": self.tolerance_pct,
            },
            "classification": self.classification,
            "decoupling_status": self.decoupling_status,
            "coverage": {
                "comparable_years": list(self.comparable_years),
                "missing_years": list(self.missing_years),
            },
            "units": dict(self.units),
        }


# Representa un mensaje del chat para guardar el historial de preguntas.
@dataclass(frozen=True)
class ChatMessage:
    """Turno simple de conversacion entre el usuario y el asistente."""

    role: str
    content: str


# Respuesta estructurada que devuelve el servicio de Gemini.
@dataclass(frozen=True)
class GeminiResponse:
    """Respuesta generada por Gemini sobre un resultado de analisis."""

    answer: str
    model: str
    country_code: str
    start_year: int
    end_year: int

    def to_dict(self) -> dict[str, Any]:
        """Convierte la respuesta en un diccionario listo para JSON o API."""
        return {
            "answer": self.answer,
            "model": self.model,
            "country_code": self.country_code,
            "start_year": self.start_year,
            "end_year": self.end_year,
        }
