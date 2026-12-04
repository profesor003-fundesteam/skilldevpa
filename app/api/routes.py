"""Endpoints REST de EcoEconomy Analyzer (Fase 6 - FastAPI)."""

from __future__ import annotations

from typing import Annotated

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
from app.models.schemas import ChatMessage
from app.services.analysis_service import analyze_comparable_dataset
from app.services.data_integration_service import DataIntegrationService
from app.services.gemini_service import GeminiService
from app.services.owid_service import OwidService
from app.utils.context_builder import build_owid_context, dataset_to_series
from app.utils.helpers import normalize_iso_code

router = APIRouter()

SettingsDep = Annotated[Settings, Depends(get_settings)]
OwidDep = Annotated[OwidService, Depends(get_owid_service)]
IntegrationDep = Annotated[
    DataIntegrationService, Depends(get_integration_service)
]
GeminiDep = Annotated[GeminiService, Depends(get_gemini_service)]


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
    context["coverage"]["worldbank_years"] = list(
        dataset.coverage.worldbank_years
    )
    if include_series:
        context["series"] = dataset_to_series(dataset)
    return AnalysisResponse(**context)


@router.post("/chat", response_model=ChatResponse, tags=["Asistente"])
def chat_with_gemini(
    payload: ChatRequest,
    integration_service: IntegrationDep,
    gemini_service: GeminiDep,
) -> ChatResponse:
    """Consulta a Gemini usando el analisis calculado y contexto OWID."""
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
    owid_context = build_owid_context(dataset, max_rows=30)

    response = gemini_service.ask(
        question=payload.question,
        analysis=analysis,
        history=history,
        extra_context=owid_context,
    )
    return ChatResponse(**response.to_dict())
