"""Funciones puras de formato y contexto OWID para la interfaz Streamlit."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from app.models.schemas import AnalysisResult, ComparableDataset
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN

# Preguntas rapidas para los botones del chatbot en la interfaz.
SUGGESTED_QUESTIONS: tuple[str, ...] = (
    "¿Qué ocurrió con el PIB y las emisiones de CO2 en este período?",
    "¿Existe desacoplamiento entre crecimiento económico y emisiones?",
    "¿Cómo evolucionó la intensidad de carbono?",
    "¿Cómo cambiaron el CO2 per cápita y la población según OWID?",
    "¿En qué año se registraron más emisiones y qué datos faltan?",
)

# Etiquetas legibles para mostrar el estado de desacoplamiento.
DECOUPLING_LABELS: dict[str, str] = {
    "desacoplamiento_absoluto": "Desacoplamiento absoluto",
    "desacoplamiento_relativo": "Desacoplamiento relativo",
    "sin_desacoplamiento": "Sin desacoplamiento",
    "datos_insuficientes": "Datos insuficientes",
    "no_aplica": "No aplica",
}

# Etiquetas legibles para las tendencias individuales.
TREND_LABELS: dict[str, str] = {
    "aumenta": "Aumenta",
    "disminuye": "Disminuye",
    "estable": "Estable",
    "sin_datos": "Sin datos",
}


def _is_valid_number(value: Any) -> bool:
    """Devuelve True solo si el valor es un numero real y finito."""
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(value)


def _clean_float(value: Any, decimals: int = 4) -> float | None:
    """Convierte un valor numerico a float redondeado o None si falta."""
    if pd.isna(value):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return round(numeric, decimals)


def _clean_int(value: Any) -> int | None:
    """Convierte un valor numerico a entero o None si falta."""
    cleaned = _clean_float(value, decimals=0)
    return int(cleaned) if cleaned is not None else None


def _sample_dataframe(df: pd.DataFrame, max_rows: int) -> pd.DataFrame:
    """Reduce filas manteniendo siempre el primer y el ultimo ano."""
    if max_rows < 2 or len(df) <= max_rows:
        return df

    # Toma indices repartidos de forma uniforme incluyendo extremos.
    last_index = len(df) - 1
    step = last_index / (max_rows - 1)
    indices = sorted({round(i * step) for i in range(max_rows)})
    return df.iloc[indices]


def build_owid_context(
    dataset: ComparableDataset,
    max_rows: int = 30,
) -> dict[str, Any]:
    """Construye un resumen estructurado del dataset OWID para el chatbot.

    Incluye CO2 per capita, poblacion, picos de emisiones y una serie anual
    compacta para que Gemini responda sobre el contenido real del CSV.
    """
    df = dataset.data.sort_values(by="year").reset_index(drop=True)

    co2_pc_start = None
    co2_pc_end = None
    pop_start = None
    pop_end = None
    peak_co2 = None
    min_co2 = None

    if not df.empty:
        if "co2_per_capita" in df.columns:
            valid_pc = df.dropna(subset=["co2_per_capita"])
            if not valid_pc.empty:
                co2_pc_start = _clean_float(
                    valid_pc.iloc[0]["co2_per_capita"], 3
                )
                co2_pc_end = _clean_float(
                    valid_pc.iloc[-1]["co2_per_capita"], 3
                )

        if "population" in df.columns:
            valid_pop = df.dropna(subset=["population"])
            if not valid_pop.empty:
                pop_start = _clean_int(valid_pop.iloc[0]["population"])
                pop_end = _clean_int(valid_pop.iloc[-1]["population"])

        if "co2" in df.columns:
            valid_co2 = df.dropna(subset=["co2"])
            if not valid_co2.empty:
                max_row = valid_co2.loc[valid_co2["co2"].idxmax()]
                min_row = valid_co2.loc[valid_co2["co2"].idxmin()]
                peak_co2 = {
                    "year": int(max_row["year"]),
                    "co2": _clean_float(max_row["co2"], 3),
                }
                min_co2 = {
                    "year": int(min_row["year"]),
                    "co2": _clean_float(min_row["co2"], 3),
                }

    sampled = _sample_dataframe(df, max_rows=max_rows)
    annual_series: list[dict[str, Any]] = []
    for row in sampled.itertuples(index=False):
        annual_series.append(
            {
                "year": int(getattr(row, "year", 0)),
                "co2": _clean_float(getattr(row, "co2", None), 3),
                "co2_per_capita": _clean_float(
                    getattr(row, "co2_per_capita", None), 3
                ),
                "population": _clean_int(getattr(row, "population", None)),
                WORLDBANK_GDP_COLUMN: _clean_float(
                    getattr(row, WORLDBANK_GDP_COLUMN, None), 2
                ),
            }
        )

    return {
        "source": "Our World in Data (OWID) y Banco Mundial",
        "country": dataset.country,
        "iso_code": dataset.iso_code,
        "requested_period": {
            "start_year": dataset.coverage.requested_start_year,
            "end_year": dataset.coverage.requested_end_year,
        },
        "total_comparable_years": len(dataset.coverage.comparable_years),
        "missing_years": list(dataset.coverage.missing_years),
        "owid_summary": {
            "co2_per_capita_start": co2_pc_start,
            "co2_per_capita_end": co2_pc_end,
            "population_start": pop_start,
            "population_end": pop_end,
            "peak_co2": peak_co2,
            "min_co2": min_co2,
        },
        "series_truncated": len(sampled) < len(df),
        "annual_series": annual_series,
        "units": dict(dataset.units),
    }


def format_gdp_usd(value: float | None) -> str:
    """Formatea un valor de PIB en USD de manera facil de leer."""
    if not _is_valid_number(value):
        return "Sin datos"

    amount = float(value)
    abs_amount = abs(amount)
    if abs_amount >= 1e12:
        return f"USD {amount / 1e12:,.2f} billones"
    if abs_amount >= 1e9:
        return f"USD {amount / 1e9:,.2f} mil millones"
    if abs_amount >= 1e6:
        return f"USD {amount / 1e6:,.2f} millones"
    return f"USD {amount:,.2f}"


def format_co2_mt(value: float | None) -> str:
    """Formatea emisiones de CO2 expresadas en millones de toneladas."""
    if not _is_valid_number(value):
        return "Sin datos"
    return f"{float(value):,.2f} Mt CO2"


def format_variation_pct(value: float | None) -> str:
    """Formatea una variacion porcentual con signo positivo o negativo."""
    if not _is_valid_number(value):
        return "Sin datos"
    return f"{float(value):+.2f}%"


def format_carbon_intensity(value: float | None) -> str:
    """Formatea intensidad de carbono en toneladas CO2 por millon de USD."""
    if not _is_valid_number(value):
        return "Sin datos"
    # Convierte millones de toneladas / USD a toneladas / millon de USD.
    tonnes_per_million_usd = float(value) * 1e12
    return f"{tonnes_per_million_usd:,.2f} t CO2 / millón USD"


def format_decoupling_label(status: str) -> str:
    """Traduce el codigo de desacoplamiento a una etiqueta legible."""
    return DECOUPLING_LABELS.get(status, status)


def format_trend_label(trend: str) -> str:
    """Traduce una tendencia interna a texto legible."""
    return TREND_LABELS.get(trend, trend)


def build_interpretation_text(analysis: AnalysisResult) -> str:
    """Genera una explicacion corta del resultado calculado por Python."""
    country_name = analysis.country or analysis.country_code
    if analysis.classification == "Datos insuficientes":
        return (
            f"No hay datos comparables en los años límite "
            f"({analysis.start_year} y {analysis.end_year}) para "
            f"{country_name}. Selecciona otro rango con cobertura en ambas "
            "fuentes."
        )

    gdp_text = format_variation_pct(analysis.gdp_variation_pct)
    co2_text = format_variation_pct(analysis.co2_variation_pct)
    intensity_text = format_variation_pct(
        analysis.carbon_intensity_variation_pct
    )
    decoupling_text = format_decoupling_label(analysis.decoupling_status)

    return (
        f"Entre {analysis.start_year} y {analysis.end_year}, {country_name} "
        f"registró una variación del PIB de {gdp_text} "
        f"({format_trend_label(analysis.gdp_trend).lower()}) y una variación "
        f"de emisiones de CO2 de {co2_text} "
        f"({format_trend_label(analysis.co2_trend).lower()}). "
        f"La intensidad de carbono cambió {intensity_text}. "
        f"Clasificación del motor: {analysis.classification} "
        f"({decoupling_text})."
    )
