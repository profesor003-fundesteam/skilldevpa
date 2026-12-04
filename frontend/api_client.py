"""Cliente HTTP para que Streamlit consuma la API REST de FastAPI."""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pandas as pd
import requests
from dotenv import load_dotenv

from app.exceptions import (
    ExternalAPIError,
    GeminiServiceError,
    InvalidParameterError,
)
from app.models.schemas import (
    AnalysisResult,
    ChatMessage,
    ComparableDataset,
    GeminiResponse,
    SourceCoverage,
)
from app.services.worldbank_service import WORLDBANK_GDP_COLUMN

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_API_TIMEOUT_SECONDS = 65
LOCAL_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _validate_api_url(url: str) -> str:
    """Valida que la URL de la API sea http o https y tenga host."""
    cleaned = url.strip().rstrip("/") if isinstance(url, str) else ""
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise InvalidParameterError(
            f"API_BASE_URL invalida: '{url}'. Usa http:// o https://."
        )
    return cleaned


def _extract_error_detail(response: requests.Response) -> str:
    """Saca un mensaje legible del JSON de error devuelto por FastAPI."""
    try:
        payload = response.json()
    except ValueError:
        return f"Error HTTP {response.status_code} en la API."

    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str) and detail.strip():
        return detail.strip()
    if isinstance(detail, list) and detail:
        first = detail[0]
        if isinstance(first, dict) and first.get("msg"):
            return str(first["msg"])
    return f"Error HTTP {response.status_code} en la API."


def _series_to_dataframe(
    iso_code: str,
    country: str,
    series: list[dict[str, Any]],
) -> pd.DataFrame:
    """Convierte la serie JSON de la API en un DataFrame tipado."""
    if not series:
        return pd.DataFrame(
            {
                "iso_code": pd.Series(dtype="string"),
                "country": pd.Series(dtype="string"),
                "year": pd.Series(dtype="int64"),
                "co2": pd.Series(dtype="float64"),
                "co2_per_capita": pd.Series(dtype="float64"),
                "population": pd.Series(dtype="float64"),
                WORLDBANK_GDP_COLUMN: pd.Series(dtype="float64"),
            }
        )

    rows = [
        {
            "iso_code": iso_code,
            "country": country,
            "year": item.get("year"),
            "co2": item.get("co2"),
            "co2_per_capita": item.get("co2_per_capita"),
            "population": item.get("population"),
            WORLDBANK_GDP_COLUMN: item.get(WORLDBANK_GDP_COLUMN),
        }
        for item in series
    ]
    df = pd.DataFrame(rows)
    df["iso_code"] = df["iso_code"].astype("string")
    df["country"] = df["country"].astype("string")
    df["year"] = pd.to_numeric(df["year"], errors="coerce").astype("int64")
    for col in ("co2", "co2_per_capita", "population", WORLDBANK_GDP_COLUMN):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.sort_values(by="year").reset_index(drop=True)


class EcoEconomyApiClient:
    """Cliente HTTP simple para comunicar el frontend con FastAPI."""

    def __init__(
        self,
        base_url: str = DEFAULT_API_BASE_URL,
        timeout_seconds: int = DEFAULT_API_TIMEOUT_SECONDS,
        session: requests.Session | None = None,
    ) -> None:
        """Guarda la URL base de FastAPI y reutiliza una sesion HTTP."""
        self._base_url = _validate_api_url(base_url)
        self._timeout_seconds = timeout_seconds
        self._owns_session = session is None
        self._session = session or requests.Session()
        if (
            self._owns_session
            and urlparse(self._base_url).hostname in LOCAL_LOOPBACK_HOSTS
        ):
            # Evita que variables HTTP_PROXY del entorno intercepten localhost.
            self._session.trust_env = False

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> EcoEconomyApiClient:
        """Lee API_BASE_URL y API_TIMEOUT_SECONDS desde .env."""
        dotenv_path = env_file or (PROJECT_ROOT / ".env")
        if dotenv_path.exists():
            load_dotenv(dotenv_path=dotenv_path, override=False)
        base_url = os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL)
        raw_timeout = os.getenv("API_TIMEOUT_SECONDS", "").strip()
        timeout_seconds = DEFAULT_API_TIMEOUT_SECONDS
        if raw_timeout:
            try:
                parsed_timeout = int(raw_timeout)
                if 5 <= parsed_timeout <= 180:
                    timeout_seconds = parsed_timeout
            except ValueError:
                pass
        return cls(base_url=base_url, timeout_seconds=timeout_seconds)

    @property
    def base_url(self) -> str:
        """URL base del servidor FastAPI configurado."""
        return self._base_url

    @property
    def backend_label(self) -> str:
        """Etiqueta legible del backend HTTP para mostrar en la interfaz."""
        return f"FastAPI ({self._base_url})"

    @property
    def supports_session_api_key(self) -> bool:
        """Indica que las claves de sesion no se envian por HTTP."""
        return False

    def is_available(self, timeout_seconds: float = 1.5) -> bool:
        """Verifica rapidamente si el servidor FastAPI responde en /health."""
        try:
            response = self._session.request(
                method="GET",
                url=f"{self._base_url}/health",
                timeout=timeout_seconds,
            )
            return response.status_code == 200
        except requests.RequestException:
            return False

    def close(self) -> None:
        """Cierra la sesion HTTP interna si fue creada por el cliente."""
        if self._owns_session:
            self._session.close()

    def get_health(self) -> dict[str, Any]:
        """Consulta GET /health para verificar si FastAPI esta activo."""
        return self._request("GET", "/health")

    def get_countries(self) -> list[tuple[str, str]]:
        """Consulta GET /countries y devuelve pares (iso_code, etiqueta)."""
        payload = self._request("GET", "/countries")
        countries = payload.get("countries", [])
        return [
            (item["iso_code"], f"{item['country']} ({item['iso_code']})")
            for item in countries
        ]

    def get_country_years(self, iso_code: str) -> list[int]:
        """Consulta GET /countries/{iso_code}/years para validar el rango."""
        payload = self._request("GET", f"/countries/{iso_code}/years")
        return [int(year) for year in payload.get("years", [])]

    def get_analysis(
        self,
        iso_code: str,
        start_year: int,
        end_year: int,
        tolerance_pct: float = 1.0,
        only_comparable_years: bool = True,
    ) -> tuple[ComparableDataset, AnalysisResult]:
        """Consulta GET /analysis/{iso_code} y reconstruye los modelos."""
        payload = self._request(
            "GET",
            f"/analysis/{iso_code}",
            params={
                "start_year": start_year,
                "end_year": end_year,
                "tolerance_pct": tolerance_pct,
                "include_series": True,
                "only_comparable_years": only_comparable_years,
            },
        )

        country_code = str(payload["country_code"])
        country = str(payload["country"])
        period = payload["period"]
        indicators = payload["indicators"]
        trends = payload["trends"]
        coverage_data = payload["coverage"]
        units = dict(payload.get("units", {}))
        series = payload.get("series") or []

        df = _series_to_dataframe(country_code, country, series)
        wb_years_raw = coverage_data.get(
            "worldbank_years",
            coverage_data.get("comparable_years", []),
        )
        coverage = SourceCoverage(
            iso_code=country_code,
            requested_start_year=int(period["start_year"]),
            requested_end_year=int(period["end_year"]),
            owid_years=tuple(
                int(y) for y in coverage_data.get("owid_years", [])
            ),
            worldbank_years=tuple(int(y) for y in wb_years_raw),
            comparable_years=tuple(
                int(y) for y in coverage_data.get("comparable_years", [])
            ),
            missing_years=tuple(
                int(y) for y in coverage_data.get("missing_years", [])
            ),
        )
        dataset = ComparableDataset(
            iso_code=country_code,
            country=country,
            data=df,
            coverage=coverage,
            units=units,
        )
        analysis = AnalysisResult(
            country_code=country_code,
            country=country,
            start_year=int(period["start_year"]),
            end_year=int(period["end_year"]),
            gdp_start=indicators["gdp_start"],
            gdp_end=indicators["gdp_end"],
            co2_start=indicators["co2_start"],
            co2_end=indicators["co2_end"],
            gdp_variation_pct=indicators["gdp_variation_pct"],
            co2_variation_pct=indicators["co2_variation_pct"],
            carbon_intensity_start=indicators["carbon_intensity_start"],
            carbon_intensity_end=indicators["carbon_intensity_end"],
            carbon_intensity_variation_pct=indicators[
                "carbon_intensity_variation_pct"
            ],
            gdp_trend=str(trends["gdp_trend"]),
            co2_trend=str(trends["co2_trend"]),
            classification=str(payload["classification"]),
            decoupling_status=str(payload["decoupling_status"]),
            tolerance_pct=float(trends["tolerance_pct"]),
            units=units,
            comparable_years=coverage.comparable_years,
            missing_years=coverage.missing_years,
        )
        return dataset, analysis

    def send_chat(
        self,
        country_code: str,
        start_year: int,
        end_year: int,
        question: str,
        tolerance_pct: float = 1.0,
        history: Sequence[ChatMessage] | None = None,
        api_key: str | None = None,
    ) -> GeminiResponse:
        """Envia la consulta del chatbot al endpoint POST /chat."""
        # En modo HTTP la clave siempre vive en el servidor FastAPI, nunca
        # se envia desde el cliente por la red.
        _ = api_key
        history_payload = [
            {"role": item.role, "content": item.content}
            for item in (history or [])
        ]
        payload = self._request(
            "POST",
            "/chat",
            json_body={
                "country_code": country_code,
                "start_year": start_year,
                "end_year": end_year,
                "question": question,
                "tolerance_pct": tolerance_pct,
                "history": history_payload,
            },
            is_chat=True,
        )
        return GeminiResponse(
            answer=str(payload["answer"]),
            model=str(payload["model"]),
            country_code=str(payload["country_code"]),
            start_year=int(payload["start_year"]),
            end_year=int(payload["end_year"]),
        )

    def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        is_chat: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta la peticion HTTP contra FastAPI y traduce errores."""
        url = f"{self._base_url}{path}"
        try:
            response = self._session.request(
                method=method,
                url=url,
                params=params,
                json=json_body,
                timeout=self._timeout_seconds,
            )
        except requests.ConnectionError as exc:
            raise ExternalAPIError(
                f"No se pudo conectar con FastAPI en {self._base_url}. "
                "Inicia la API con: uvicorn app.api.app:app --reload"
            ) from exc
        except requests.Timeout as exc:
            raise ExternalAPIError(
                "Tiempo de espera agotado al consultar la API FastAPI."
            ) from exc
        except requests.RequestException as exc:
            raise ExternalAPIError(
                f"Error de red al consultar la API FastAPI: {exc}"
            ) from exc

        if response.status_code >= 400:
            detail = _extract_error_detail(response)
            if is_chat:
                raise GeminiServiceError(detail)
            raise ExternalAPIError(detail)

        try:
            data = response.json()
        except ValueError as exc:
            raise ExternalAPIError(
                "La API FastAPI devolvio una respuesta JSON invalida."
            ) from exc

        if not isinstance(data, dict):
            raise ExternalAPIError(
                "Formato inesperado en la respuesta de la API FastAPI."
            )
        return data
