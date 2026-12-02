"""Motor de analisis economico y de emisiones de CO2 (Fase 3)."""

from __future__ import annotations

import math

import pandas as pd

from app.exceptions import InvalidParameterError
from app.models.schemas import AnalysisResult, ComparableDataset
from app.services.owid_service import OWID_UNITS
from app.services.worldbank_service import (
    WORLDBANK_GDP_COLUMN,
    WORLDBANK_GDP_UNIT,
)
from app.utils.helpers import normalize_iso_code, validate_year_range

# Unidades por defecto para que Gemini y la interfaz sepan que mide cada dato.
CARBON_INTENSITY_UNIT = "million_tonnes_co2_per_constant_2015_usd"
DEFAULT_ANALYSIS_UNITS: dict[str, str] = {
    "co2": OWID_UNITS["co2"],
    WORLDBANK_GDP_COLUMN: WORLDBANK_GDP_UNIT,
    "carbon_intensity": CARBON_INTENSITY_UNIT,
    "variation_pct": "percent",
}


def _is_valid_number(value: float | None) -> bool:
    """Devuelve True solo si el valor es un numero real y finito."""
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


def _validate_tolerance(tolerance_pct: float) -> float:
    """Valida que la tolerancia sea un numero finito mayor o igual a cero."""
    if not _is_valid_number(tolerance_pct) or tolerance_pct < 0:
        raise InvalidParameterError(
            "La tolerancia debe ser un numero mayor o igual a 0."
        )
    return float(tolerance_pct)


def calculate_variation_pct(
    start_value: float | None,
    end_value: float | None,
) -> float | None:
    """Calcula el cambio porcentual entre un valor inicial y uno final."""
    # Si falta un dato, es NaN o el valor inicial es 0, no se puede dividir.
    if not _is_valid_number(start_value) or not _is_valid_number(end_value):
        return None
    if start_value == 0:
        return None
    return ((float(end_value) - float(start_value)) / float(start_value)) * 100


def classify_trend(
    variation_pct: float | None,
    tolerance_pct: float = 1.0,
) -> str:
    """Clasifica una variacion como aumenta, disminuye, estable o sin_datos."""
    valid_tolerance = _validate_tolerance(tolerance_pct)

    # Evita que valores vacios o NaN caigan por error en "disminuye".
    if not _is_valid_number(variation_pct):
        return "sin_datos"

    value = float(variation_pct)
    if abs(value) <= valid_tolerance:
        return "estable"
    if value > valid_tolerance:
        return "aumenta"
    return "disminuye"


def calculate_carbon_intensity(
    co2_value: float | None,
    gdp_value: float | None,
) -> float | None:
    """Calcula la intensidad de carbono dividiendo emisiones de CO2 entre PIB.

    Si falta algun dato o el PIB no es mayor que cero, devuelve None.
    """
    if not _is_valid_number(co2_value) or not _is_valid_number(gdp_value):
        return None
    if float(gdp_value) <= 0:
        return None
    return float(co2_value) / float(gdp_value)


def classify_joint_behavior(gdp_trend: str, co2_trend: str) -> str:
    """Combina la tendencia del PIB y del CO2 en una etiqueta simple."""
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


def classify_decoupling(
    gdp_trend: str,
    co2_trend: str,
    carbon_intensity_variation_pct: float | None = None,
) -> str:
    """Determina si hay desacoplamiento absoluto, relativo o ninguno.

    - desacoplamiento_absoluto: el PIB sube y las emisiones bajan.
    - desacoplamiento_relativo: el PIB sube y las emisiones se mantienen
      estables o crecen mas lento que el PIB (baja la intensidad de carbono).
    - sin_desacoplamiento: el PIB y las emisiones suben sin bajar la
      intensidad de carbono.
    """
    if gdp_trend == "sin_datos" or co2_trend == "sin_datos":
        return "datos_insuficientes"

    if gdp_trend != "aumenta":
        return "no_aplica"

    if co2_trend == "disminuye":
        return "desacoplamiento_absoluto"

    if co2_trend == "estable":
        return "desacoplamiento_relativo"

    if (
        co2_trend == "aumenta"
        and _is_valid_number(carbon_intensity_variation_pct)
        and float(carbon_intensity_variation_pct) < 0
    ):
        return "desacoplamiento_relativo"

    return "sin_desacoplamiento"


def _extract_year_value(
    df: pd.DataFrame,
    year: int,
    column: str,
) -> float | None:
    """Saca un numero valido del DataFrame para un ano y columna dados."""
    if df.empty or "year" not in df.columns or column not in df.columns:
        return None
    rows = df.loc[df["year"] == year, column].dropna()
    if rows.empty:
        return None
    value = float(rows.iloc[0])
    return value if _is_valid_number(value) else None


def analyze_period(
    country_code: str,
    start_year: int,
    end_year: int,
    gdp_start: float | None,
    gdp_end: float | None,
    co2_start: float | None,
    co2_end: float | None,
    tolerance_pct: float = 1.0,
    country: str = "",
    units: dict[str, str] | None = None,
    comparable_years: tuple[int, ...] = (),
    missing_years: tuple[int, ...] = (),
) -> AnalysisResult:
    """Calcula variaciones, intensidad y clasificacion entre dos anos."""
    # Validamos los datos de entrada igual que en los demas servicios.
    normalized_code = normalize_iso_code(country_code)
    valid_start, valid_end = validate_year_range(start_year, end_year)
    valid_tolerance = _validate_tolerance(tolerance_pct)

    # Limpiamos posibles valores NaN antes de guardarlos en el resultado.
    clean_gdp_start = float(gdp_start) if _is_valid_number(gdp_start) else None
    clean_gdp_end = float(gdp_end) if _is_valid_number(gdp_end) else None
    clean_co2_start = float(co2_start) if _is_valid_number(co2_start) else None
    clean_co2_end = float(co2_end) if _is_valid_number(co2_end) else None

    gdp_var = calculate_variation_pct(clean_gdp_start, clean_gdp_end)
    co2_var = calculate_variation_pct(clean_co2_start, clean_co2_end)

    intensity_start = calculate_carbon_intensity(
        clean_co2_start, clean_gdp_start
    )
    intensity_end = calculate_carbon_intensity(clean_co2_end, clean_gdp_end)
    intensity_var = calculate_variation_pct(intensity_start, intensity_end)

    gdp_trend = classify_trend(gdp_var, tolerance_pct=valid_tolerance)
    co2_trend = classify_trend(co2_var, tolerance_pct=valid_tolerance)
    classification = classify_joint_behavior(gdp_trend, co2_trend)
    decoupling_status = classify_decoupling(
        gdp_trend=gdp_trend,
        co2_trend=co2_trend,
        carbon_intensity_variation_pct=intensity_var,
    )

    resolved_units = dict(DEFAULT_ANALYSIS_UNITS)
    if units:
        resolved_units.update(units)

    return AnalysisResult(
        country_code=normalized_code,
        country=country.strip() or normalized_code,
        start_year=valid_start,
        end_year=valid_end,
        gdp_start=clean_gdp_start,
        gdp_end=clean_gdp_end,
        co2_start=clean_co2_start,
        co2_end=clean_co2_end,
        gdp_variation_pct=gdp_var,
        co2_variation_pct=co2_var,
        carbon_intensity_start=intensity_start,
        carbon_intensity_end=intensity_end,
        carbon_intensity_variation_pct=intensity_var,
        gdp_trend=gdp_trend,
        co2_trend=co2_trend,
        classification=classification,
        decoupling_status=decoupling_status,
        tolerance_pct=valid_tolerance,
        units=resolved_units,
        comparable_years=tuple(comparable_years),
        missing_years=tuple(missing_years),
    )


def analyze_comparable_dataset(
    dataset: ComparableDataset,
    start_year: int | None = None,
    end_year: int | None = None,
    tolerance_pct: float = 1.0,
) -> AnalysisResult:
    """Ejecuta el analisis usando un ComparableDataset de la Fase 2."""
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
        country=dataset.country,
        units=dataset.units,
        comparable_years=dataset.coverage.comparable_years,
        missing_years=dataset.coverage.missing_years,
    )
