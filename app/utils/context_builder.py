"""Construccion compartida de series JSON y contexto OWID para API y UI."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from app.models.schemas import ComparableDataset
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN


def clean_json_float(value: Any, decimals: int = 4) -> float | None:
    """Convierte un valor numerico a float finito redondeado o None."""
    if pd.isna(value):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return round(numeric, decimals)


def clean_json_int(value: Any) -> int | None:
    """Convierte un valor numerico a entero valido o None."""
    cleaned = clean_json_float(value, decimals=0)
    return int(cleaned) if cleaned is not None else None


def sample_dataframe(df: pd.DataFrame, max_rows: int) -> pd.DataFrame:
    """Reduce filas de forma uniforme conservando el primer y ultimo ano."""
    if max_rows < 2 or len(df) <= max_rows:
        return df

    last_index = len(df) - 1
    step = last_index / (max_rows - 1)
    indices = sorted({round(i * step) for i in range(max_rows)})
    return df.iloc[indices]


def dataset_to_series(
    dataset: ComparableDataset,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """Convierte un ComparableDataset en una lista de filas listas para JSON.

    Args:
        dataset: Conjunto de datos unificado de OWID y Banco Mundial.
        max_rows: Limite opcional de filas muestreadas (conserva extremos).

    Returns:
        Lista de diccionarios ordenados por ``year`` con tipos JSON validos.
    """
    if dataset.data.empty:
        return []

    df = dataset.data.sort_values(by="year").reset_index(drop=True)
    if max_rows is not None:
        df = sample_dataframe(df, max_rows=max_rows)

    rows: list[dict[str, Any]] = []
    for row in df.itertuples(index=False):
        rows.append(
            {
                "year": int(getattr(row, "year", 0)),
                "co2": clean_json_float(getattr(row, "co2", None), 3),
                "co2_per_capita": clean_json_float(
                    getattr(row, "co2_per_capita", None), 3
                ),
                "population": clean_json_int(getattr(row, "population", None)),
                WORLDBANK_GDP_COLUMN: clean_json_float(
                    getattr(row, WORLDBANK_GDP_COLUMN, None), 2
                ),
            }
        )
    return rows


def build_owid_context(
    dataset: ComparableDataset,
    max_rows: int = 30,
) -> dict[str, Any]:
    """Construye un resumen estructurado OWID + Banco Mundial para Gemini.

    Calcula los valores extremos (pico maximo y minimo de CO2, poblacion y
    CO2 per capita inicial/final) sobre la serie completa antes de muestrear
    ``annual_series``, evitando sesgos en periodos largos.

    Args:
        dataset: Dataset unificado del pais y periodo consultado.
        max_rows: Numero maximo de filas incluidas en ``annual_series``.

    Returns:
        Diccionario serializable a JSON para contexto de Gemini.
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
                co2_pc_start = clean_json_float(
                    valid_pc.iloc[0]["co2_per_capita"], 3
                )
                co2_pc_end = clean_json_float(
                    valid_pc.iloc[-1]["co2_per_capita"], 3
                )

        if "population" in df.columns:
            valid_pop = df.dropna(subset=["population"])
            if not valid_pop.empty:
                pop_start = clean_json_int(valid_pop.iloc[0]["population"])
                pop_end = clean_json_int(valid_pop.iloc[-1]["population"])

        if "co2" in df.columns:
            valid_co2 = df.dropna(subset=["co2"])
            if not valid_co2.empty:
                max_row = valid_co2.loc[valid_co2["co2"].idxmax()]
                min_row = valid_co2.loc[valid_co2["co2"].idxmin()]
                peak_co2 = {
                    "year": int(max_row["year"]),
                    "co2": clean_json_float(max_row["co2"], 3),
                }
                min_co2 = {
                    "year": int(min_row["year"]),
                    "co2": clean_json_float(min_row["co2"], 3),
                }

    annual_series = dataset_to_series(dataset, max_rows=max_rows)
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
        "series_truncated": len(annual_series) < len(df),
        "annual_series": annual_series,
        "units": dict(dataset.units),
    }
