"""Endpoints REST de EcoEconomy Analyzer (Fase 6 - FastAPI)."""

from __future__ import annotations

import math
from typing import Annotated, Any

import pandas as pd
from fastapi import APIRouter, Depends, Query

from app import __version__
from app.api.dependencies import (
    get_gemini_service,
    get_integration_service,
    get_owid_service,
    get_settings,
)
from app.api.schemas import (
    AnalysisResponse,
    ChatRequest,
    ChatResponse,
    CountriesResponse,
    CountrySchema,
    CountryYearsResponse,
    HealthResponse,
)
from app.config import Settings
from app.models.schemas import ChatMessage, ComparableDataset
from app.services.analysis_service import analyze_comparable_dataset
from app.services.data_integration_service import DataIntegrationService
from app.services.gemini_service import GeminiService
from app.services.owid_service import OwidService
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN
from app.utils.helpers import normalize_iso_code

router = APIRouter()

SettingsDep = Annotated[Settings, Depends(get_settings)]
OwidDep = Annotated[OwidService, Depends(get_owid_service)]
IntegrationDep = Annotated[
    DataIntegrationService, Depends(get_integration_service)
]
GeminiDep = Annotated[GeminiService, Depends(get_gemini_service)]


def _clean_json_number(value: Any, decimals: int = 4) -> float | None:
    """Convierte un valor de Pandas a float valido para JSON o None."""
    if pd.isna(value):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric):
        return None
    return round(numeric, decimals)


def _dataset_to_series(
    dataset: ComparableDataset,
    max_rows: int | None = None,
) -> list[dict[str, Any]]:
    """Convierte las filas del dataset en diccionarios listos para JSON."""
    df = dataset.data.sort_values(by="year").reset_index(drop=True)
    if max_rows is not None and max_rows >= 2 and len(df) > max_rows:
        step = (len(df) - 1) / (max_rows - 1)
        indices = sorted({round(i * step) for i in range(max_rows)})
        df = df.iloc[indices]

    rows: list[dict[str, Any]] = []
    for row in df.itertuples(index=False):
        pop = _clean_json_number(getattr(row, "population", None), decimals=0)
        rows.append(
            {
                "year": int(getattr(row, "year", 0)),
                "co2": _clean_json_number(getattr(row, "co2", None), 3),
                "co2_per_capita": _clean_json_number(
                    getattr(row, "co2_per_capita", None), 3
                ),
                "population": int(pop) if pop is not None else None,
                WORLDBANK_GDP_COLUMN: _clean_json_number(
                    getattr(row, WORLDBANK_GDP_COLUMN, None), 2
                ),
            }
        )
    return rows


def _build_chat_owid_context(dataset: ComparableDataset) -> dict[str, Any]:
    """Arma un resumen OWID compacto para acompañar las consultas de /chat."""
    series = _dataset_to_series(dataset, max_rows=30)
    return {
        "source": "Our World in Data (OWID) y Banco Mundial",
        "country": dataset.country,
        "iso_code": dataset.iso_code,
        "total_comparable_years": len(dataset.coverage.comparable_years),
        "missing_years": list(dataset.coverage.missing_years),
        "annual_series": series,
        "units": dict(dataset.units),
    }


@router.get("/health", response_model=HealthResponse, tags=["Sistema"])
def health_check(settings: SettingsDep) -> HealthResponse:
    """Verifica el estado base del backend y sus dependencias."""
    return HealthResponse(
        status="ok",
        version=__version__,
        owid_dataset_available=settings.owid_data_path.is_file(),
        gemini_configured=bool(settings.gemini_api_key),
        gemini_model=settings.gemini_model,
        worldbank_indicator=settings.worldbank_gdp_indicator,
    )


@router.get("/countries", response_model=CountriesResponse, tags=["Datos"])
def list_countries(
    owid_service: OwidDep,
    search: Annotated[
        str | None,
        Query(description="Filtro opcional por nombre o codigo ISO3."),
    ] = None,
) -> CountriesResponse:
    """Devuelve los paises disponibles en el dataset local de OWID."""
    countries = owid_service.get_available_countries()
    if search and search.strip():
        term = search.strip().lower()
        countries = [
            item
            for item in countries
            if term in item.country.lower() or term in item.iso_code.lower()
        ]

    payload = [
        CountrySchema(iso_code=item.iso_code, country=item.country)
        for item in countries
    ]
    return CountriesResponse(total=len(payload), countries=payload)


@router.get(
    "/countries/{country_code}/years",
    response_model=CountryYearsResponse,
    tags=["Datos"],
)
def list_country_years(
    country_code: str,
    owid_service: OwidDep,
) -> CountryYearsResponse:
    """Devuelve los anos con emisiones validas en OWID para un pais."""
    normalized_iso = normalize_iso_code(country_code)
    years = owid_service.get_available_years(normalized_iso, require_co2=True)
    return CountryYearsResponse(
        iso_code=normalized_iso,
        years=years,
        min_year=years[0] if years else None,
        max_year=years[-1] if years else None,
    )


@router.get(
    "/analysis/{country_code}",
    response_model=AnalysisResponse,
    tags=["Analisis"],
)
def get_analysis(
    country_code: str,
    integration_service: IntegrationDep,
    start_year: Annotated[
        int,
        Query(ge=1750, description="Ano inicial del analisis."),
    ] = 2000,
    end_year: Annotated[
        int,
        Query(ge=1750, description="Ano final del analisis."),
    ] = 2022,
    tolerance_pct: Annotated[
        float,
        Query(
            ge=0.0,
            le=100.0,
            description="Tolerancia porcentual para tendencia estable.",
        ),
    ] = 1.0,
    include_series: Annotated[
        bool,
        Query(description="Si es true, incluye la serie anual completa."),
    ] = False,
    only_comparable_years: Annotated[
        bool,
        Query(
            description=(
                "Si es false, conserva anos incompletos en la serie."
            )
        ),
    ] = True,
) -> AnalysisResponse:
    """Ejecuta el cruce OWID + Banco Mundial y devuelve el analisis."""
    dataset = integration_service.get_comparable_dataset(
        iso_code=country_code,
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
    context = analysis.to_context_dict()
    context["coverage"]["owid_years"] = list(dataset.coverage.owid_years)
    if include_series:
        context["series"] = _dataset_to_series(dataset)
    return AnalysisResponse(**context)


@router.post("/chat", response_model=ChatResponse, tags=["Asistente"])
def chat_with_gemini(
    payload: ChatRequest,
    integration_service: IntegrationDep,
    gemini_service: GeminiDep,
) -> ChatResponse:
    """Consulta a Gemini usando el analisis calculado y datos OWID."""
    dataset = integration_service.get_comparable_dataset(
        iso_code=payload.country_code,
        start_year=payload.start_year,
        end_year=payload.end_year,
        only_comparable_years=True,
    )
    analysis = analyze_comparable_dataset(
        dataset=dataset,
        start_year=payload.start_year,
        end_year=payload.end_year,
        tolerance_pct=payload.tolerance_pct,
    )
    history = [
        ChatMessage(role=item.role, content=item.content)
        for item in payload.history
    ]
    owid_context = _build_chat_owid_context(dataset)

    response = gemini_service.ask(
        question=payload.question,
        analysis=analysis,
        history=history,
        extra_context=owid_context,
    )
    return ChatResponse(**response.to_dict())
