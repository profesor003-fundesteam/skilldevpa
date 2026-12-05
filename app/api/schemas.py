"""Esquemas Pydantic de entrada y salida para la API REST (Fase 6)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class HealthResponse(BaseModel):
    """Estado general de la aplicacion y sus fuentes configuradas."""

    status: str
    version: str
    owid_dataset_available: bool
    gemini_configured: bool
    gemini_model: str
    worldbank_indicator: str


class CountrySchema(BaseModel):
    """Datos basicos de un pais disponible en el catalogo OWID."""

    iso_code: str
    country: str


class CountriesResponse(BaseModel):
    """Lista de paises disponibles para consulta."""

    total: int
    countries: list[CountrySchema]


class CountryYearsResponse(BaseModel):
    """Anos reales con datos de CO2 disponibles en OWID para un pais."""

    iso_code: str
    years: list[int]
    min_year: int | None
    max_year: int | None


class PeriodSchema(BaseModel):
    """Rango de anos analizado."""

    start_year: int
    end_year: int


class IndicatorsSchema(BaseModel):
    """Indicadores economicos y ambientales calculados por Python."""

    gdp_start: float | None
    gdp_end: float | None
    gdp_variation_pct: float | None
    co2_start: float | None
    co2_end: float | None
    co2_variation_pct: float | None
    carbon_intensity_start: float | None
    carbon_intensity_end: float | None
    carbon_intensity_variation_pct: float | None


class TrendsSchema(BaseModel):
    """Tendencias individuales y tolerancia aplicada."""

    gdp_trend: str
    co2_trend: str
    tolerance_pct: float


class CoverageSchema(BaseModel):
    """Cobertura temporal entre OWID y el Banco Mundial."""

    owid_years: list[int] = Field(default_factory=list)
    worldbank_years: list[int] = Field(default_factory=list)
    comparable_years: list[int]
    missing_years: list[int]


class AnalysisResponse(BaseModel):
    """Respuesta completa del endpoint GET /analysis/{country_code}."""

    country_code: str
    country: str
    period: PeriodSchema
    indicators: IndicatorsSchema
    trends: TrendsSchema
    classification: str
    decoupling_status: str
    coverage: CoverageSchema
    units: dict[str, str]
    series: list[dict[str, Any]] | None = None


class ChatMessageSchema(BaseModel):
    """Mensaje individual del historial de conversacion."""

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


MAX_CHAT_QUESTION_LENGTH = 300
MAX_CHAT_HISTORY_ITEMS = 20


class ChatRequest(BaseModel):
    """Cuerpo de entrada para el endpoint POST /chat."""

    country_code: str = Field(..., min_length=3, max_length=10)
    start_year: int = Field(..., ge=1750)
    end_year: int = Field(..., ge=1750)
    question: str = Field(
        ..., min_length=1, max_length=MAX_CHAT_QUESTION_LENGTH
    )
    tolerance_pct: float = Field(default=1.0, ge=0.0, le=100.0)
    history: list[ChatMessageSchema] = Field(
        default_factory=list,
        max_length=MAX_CHAT_HISTORY_ITEMS,
    )

    @field_validator("question")
    @classmethod
    def validate_non_blank_question(cls, value: str) -> str:
        """Rechaza preguntas que solo contengan espacios en blanco."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("La pregunta no puede estar vacia.")
        return cleaned


class ChatResponse(BaseModel):
    """Respuesta del asistente Gemini devuelta por POST /chat."""

    answer: str
    model: str
    country_code: str
    start_year: int
    end_year: int
