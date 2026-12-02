"""Motor de análisis económico y de emisiones de CO2 (Fase 3)."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from app.models.schemas import ComparableDataset
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN


@dataclass(frozen=True)
class AnalysisResult:
    """Resultado estructurado del análisis entre dos años."""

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


def calculate_variation_pct(
    start_value: float | None,
    end_value: float | None,
) -> float | None:
    """Calcula ((final - inicial) / inicial) * 100 de forma segura."""
    if start_value is None or end_value is None:
        return None
    if start_value == 0:
        return None
    return ((end_value - start_value) / start_value) * 100.0


def classify_trend(
    variation_pct: float | None,
    tolerance_pct: float = 1.0,
) -> str:
    """Clasifica variación: 'aumenta', 'disminuye', 'estable' o 'sin_datos'."""
    if variation_pct is None:
        return "sin_datos"
    if abs(variation_pct) <= tolerance_pct:
        return "estable"
    if variation_pct > tolerance_pct:
        return "aumenta"
    return "disminuye"


def calculate_carbon_intensity(
    co2_value: float | None,
    gdp_value: float | None,
) -> float | None:
    """Calcula intensidad de carbono como emisiones CO2 / PIB."""
    if co2_value is None or gdp_value is None or gdp_value <= 0:
        return None
    return co2_value / gdp_value


def classify_joint_behavior(gdp_trend: str, co2_trend: str) -> str:
    """Clasifica el comportamiento conjunto del PIB y las emisiones de CO2."""
    if gdp_trend == "sin_datos" or co2_trend == "sin_datos":
        return "Datos insuficientes"
    if gdp_trend == "estable":
        return "Evaluación adicional o datos insuficientes"
    if gdp_trend == "aumenta" and co2_trend == "aumenta":
        return "Crecimiento con mayores emisiones"
    if gdp_trend == "aumenta" and co2_trend == "disminuye":
        return "Desacoplamiento absoluto"
    if gdp_trend == "aumenta" and co2_trend == "estable":
        return "Crecimiento con emisiones estables"
    if gdp_trend == "disminuye" and co2_trend == "aumenta":
        return "Deterioro económico y ambiental"
    if gdp_trend == "disminuye" and co2_trend == "disminuye":
        return "Descenso económico y de emisiones"
    return "Evaluación adicional"


def _extract_year_value(
    df: pd.DataFrame,
    year: int,
    column: str,
) -> float | None:
    """Extrae un valor numérico limpio para un año y columna dados."""
    if df.empty or "year" not in df.columns or column not in df.columns:
        return None
    rows = df.loc[df["year"] == year, column].dropna()
    if rows.empty:
        return None
    return float(rows.iloc[0])


def analyze_period(
    country_code: str,
    start_year: int,
    end_year: int,
    gdp_start: float | None,
    gdp_end: float | None,
    co2_start: float | None,
    co2_end: float | None,
    tolerance_pct: float = 1.0,
) -> AnalysisResult:
    """Ejecuta el análisis completo entre año inicial y año final."""
    gdp_var = calculate_variation_pct(gdp_start, gdp_end)
    co2_var = calculate_variation_pct(co2_start, co2_end)

    intensity_start = calculate_carbon_intensity(co2_start, gdp_start)
    intensity_end = calculate_carbon_intensity(co2_end, gdp_end)
    intensity_var = calculate_variation_pct(intensity_start, intensity_end)

    gdp_trend = classify_trend(gdp_var, tolerance_pct=tolerance_pct)
    co2_trend = classify_trend(co2_var, tolerance_pct=tolerance_pct)
    classification = classify_joint_behavior(gdp_trend, co2_trend)

    return AnalysisResult(
        country_code=country_code.upper(),
        start_year=start_year,
        end_year=end_year,
        gdp_start=gdp_start,
        gdp_end=gdp_end,
        co2_start=co2_start,
        co2_end=co2_end,
        gdp_variation_pct=gdp_var,
        co2_variation_pct=co2_var,
        carbon_intensity_start=intensity_start,
        carbon_intensity_end=intensity_end,
        carbon_intensity_variation_pct=intensity_var,
        gdp_trend=gdp_trend,
        co2_trend=co2_trend,
        classification=classification,
    )


def analyze_comparable_dataset(
    dataset: ComparableDataset,
    start_year: int | None = None,
    end_year: int | None = None,
    tolerance_pct: float = 1.0,
) -> AnalysisResult:
    """Analiza un ``ComparableDataset`` entre el año inicial y final."""
    resolved_start = (
        start_year
        if start_year is not None
        else dataset.coverage.requested_start_year
    )
    resolved_end = (
        end_year
        if end_year is not None
        else dataset.coverage.requested_end_year
    )

    df = dataset.data
    gdp_start = _extract_year_value(df, resolved_start, WORLDBANK_GDP_COLUMN)
    gdp_end = _extract_year_value(df, resolved_end, WORLDBANK_GDP_COLUMN)
    co2_start = _extract_year_value(df, resolved_start, "co2")
    co2_end = _extract_year_value(df, resolved_end, "co2")

    return analyze_period(
        country_code=dataset.iso_code,
        start_year=resolved_start,
        end_year=resolved_end,
        gdp_start=gdp_start,
        gdp_end=gdp_end,
        co2_start=co2_start,
        co2_end=co2_end,
        tolerance_pct=tolerance_pct,
    )
