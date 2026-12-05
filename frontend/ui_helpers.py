"""Funciones puras de formato y contexto OWID para la interfaz Streamlit."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

from app.exceptions import InvalidParameterError
from app.models.schemas import AnalysisResult, ChatMessage
from app.utils.context_builder import build_owid_context

__all__ = [
    "DECOUPLING_LABELS",
    "MAX_COUNTRY_SEARCH_CHARS",
    "SUGGESTED_QUESTIONS",
    "TREND_LABELS",
    "build_interpretation_text",
    "build_owid_context",
    "build_valid_chat_history",
    "filter_country_options",
    "format_carbon_intensity",
    "format_co2_mt",
    "format_decoupling_label",
    "format_gdp_usd",
    "format_trend_label",
    "format_variation_pct",
    "validate_country_search",
]

MAX_COUNTRY_SEARCH_CHARS = 20
# Permite solo letras (incluyendo acentos y n con tilde) y espacios.
COUNTRY_SEARCH_PATTERN = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ ]+$")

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


def _strip_accents(text: str) -> str:
    """Elimina tildes para comparar nombres de paises de forma flexible."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(
        ch for ch in normalized if not unicodedata.combining(ch)
    ).lower()


def validate_country_search(raw_query: str) -> str:
    """Valida el texto del buscador de paises (solo letras, max 20 chars)."""
    if not isinstance(raw_query, str):
        raise InvalidParameterError(
            "La búsqueda de país debe ser una cadena de texto."
        )
    cleaned = raw_query.strip()
    if not cleaned:
        return ""
    if len(cleaned) > MAX_COUNTRY_SEARCH_CHARS:
        raise InvalidParameterError(
            f"La búsqueda no puede superar {MAX_COUNTRY_SEARCH_CHARS} "
            "caracteres."
        )
    if not COUNTRY_SEARCH_PATTERN.fullmatch(cleaned):
        raise InvalidParameterError(
            "Solo se permiten letras y espacios (sin números ni caracteres "
            "especiales como *[]¨{}+)."
        )
    return cleaned


def filter_country_options(
    country_options: list[tuple[str, str]],
    query: str,
) -> list[tuple[str, str]]:
    """Filtra el catalogo de paises tras validar la consulta del usuario."""
    cleaned = validate_country_search(query)
    if not cleaned:
        return list(country_options)

    term = _strip_accents(cleaned)
    return [
        (iso, label)
        for iso, label in country_options
        if term in _strip_accents(label) or term in iso.lower()
    ]


def build_valid_chat_history(
    messages: list[dict[str, Any]],
) -> list[ChatMessage]:
    """Construye el historial del chat excluyendo mensajes con error."""
    history: list[ChatMessage] = []
    for msg in messages:
        if msg.get("is_error"):
            continue
        role = str(msg.get("role", "")).strip().lower()
        content = str(msg.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            history.append(ChatMessage(role=role, content=content))
    return history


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
